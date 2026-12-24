#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory, ParameterSetName='Engine')][string]$Upstream,
    [Parameter(Mandatory, ParameterSetName='Guard')][switch]$GuardOnly,
    [string]$Rocm = $env:ROCM_PATH,
    [string]$WorkDir = (Join-Path $PSScriptRoot '../out'),
    [string]$VisualStudio,
    [string]$WindowsSdk,
    [string]$SdkVersion,
    [string]$Python = 'python',
    [ValidateRange(1,32)][int]$Jobs = 2
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($WorkDir)
$source = Join-Path $work 'source\engine'
if ($GuardOnly -and (!(Test-Path -LiteralPath "$source\include\p10_guard.hpp" -PathType Leaf) -or
    !(Test-Path -LiteralPath "$source\src\core\p10_draft.inc" -PathType Leaf))) {
    throw 'Run scripts/prepare.py --upstream <input> --destination <WorkDir>/source or build with -Upstream before -GuardOnly.'
}
if ($work -match '[^\x20-\x7e]') { throw 'Select an ASCII-only -WorkDir for the Windows HIP compiler.' }
if (!$Rocm) { $Rocm = $env:HIP_PATH }
if (!$Rocm) { throw 'Supply -Rocm or set ROCM_PATH to the extracted TheRock SDK.' }
$Rocm = (Resolve-Path -LiteralPath $Rocm).Path.TrimEnd('\')
$pf = [Environment]::GetFolderPath('ProgramFilesX86')
if (!$VisualStudio) {
    $vswhere = Join-Path $pf 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $vswhere) {
        $VisualStudio = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
    if (!$VisualStudio) { throw 'Install MSVC x64 tools or pass -VisualStudio.' }
}
$vcvars = Join-Path $VisualStudio 'VC\Auxiliary\Build\vcvars64.bat'
$clang = Join-Path $Rocm 'lib\llvm\bin\clang++.exe'
foreach ($file in $vcvars,$clang) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing $file" }
}
$sdk = if ($WindowsSdk) { $WindowsSdk } else { Join-Path $pf 'Windows Kits\10' }
$version = $SdkVersion
if (!$version) {
    $version = Get-ChildItem -LiteralPath "$sdk\Include" -Directory |
        Where-Object { $_.Name -match '^\d+\.\d+\.\d+\.\d+$' -and (Test-Path -LiteralPath "$sdk\bin\$($_.Name)\x64\rc.exe") } |
        Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1 -ExpandProperty Name
}
$rc = "$sdk\bin\$version\x64\rc.exe"
if (!(Test-Path -LiteralPath $rc)) { throw 'Install Windows SDK including rc.exe.' }
if (!$GuardOnly) {
    $ninja = Join-Path $VisualStudio 'Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe'
    if (!(Test-Path -LiteralPath $ninja)) { $ninja = (Get-Command ninja.exe).Source }
    $cmake = (Get-Command cmake.exe).Source
    & $Python -B "$PSScriptRoot/prepare.py" --upstream $Upstream --destination "$work/source"
    if ($LASTEXITCODE) { throw 'Source preparation failed.' }
}
$build = Join-Path $work 'gfx1030'
New-Item -ItemType Directory -Force -Path $build | Out-Null
# Invoke this script from a separate pwsh -File process to scope vcvars changes.
$env:BOOST_VCVARS = $vcvars
$lines = & "$env:SystemRoot\System32\cmd.exe" /d /c 'call "%BOOST_VCVARS%" >nul && set'
if ($LASTEXITCODE) { throw 'Cannot load the MSVC environment' }
foreach ($line in $lines) {
    if ($line -match '^([^=]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
$env:INCLUDE = @($env:INCLUDE, "$sdk\Include\$version\ucrt", "$sdk\Include\$version\shared", "$sdk\Include\$version\um", "$sdk\Include\$version\winrt", "$sdk\Include\$version\cppwinrt") -join ';'
$env:LIB = @($env:LIB, "$sdk\Lib\$version\um\x64", "$sdk\Lib\$version\ucrt\x64") -join ';'
$env:PATH = "$Rocm\bin;$Rocm\lib\llvm\bin;$sdk\bin\$version\x64;$env:PATH"
$env:HIP_PATH = $Rocm
$env:ROCM_PATH = $Rocm

if ($GuardOnly) {
    $test = Join-Path $build 'test_guard.exe'
    & $clang -std=c++20 -DNOMINMAX -O2 "-I$source\include" "-I$source\src\core" "$root\tests\test_guard.cpp" -o $test
    if ($LASTEXITCODE) { throw 'P10 guard compilation failed' }
    foreach ($mode in 1, 2) {
        & $test $mode
        if ($LASTEXITCODE) { throw "Guard test failed in mode $mode" }
    }
    return
}

$prefix = $Rocm.Replace('\', '/')
$options = @(
    '-G', 'Ninja', '-S', $source, '-B', $build,
    "-DCMAKE_MAKE_PROGRAM=$ninja", '-DCMAKE_BUILD_TYPE=Release',
    '-DSTRATA_ENABLE_HIP=ON', '-DSTRATA_ENABLE_CUDA=OFF', '-DSTRATA_ENABLE_SYCL=OFF',
    '-DSTRATA_BUILD_TESTS=ON', '-DSTRATA_I8_FOLD=ON', '-DSTRATA_BUILD_SPLIT=OFF',
    '-DSTRATA_NATIVE_EXPERTS=ON', '-DSTRATA_PORTABLE=ON', '-DSTRATA_GEOMETRY=q4_lite',
    '-DCMAKE_HIP_ARCHITECTURES=gfx1030',
    "-DCMAKE_C_COMPILER=$prefix/lib/llvm/bin/clang.exe",
    "-DCMAKE_CXX_COMPILER=$prefix/lib/llvm/bin/clang++.exe",
    "-DCMAKE_HIP_COMPILER=$prefix/lib/llvm/bin/clang++.exe",
    "-DCMAKE_HIP_COMPILER_ROCM_ROOT=$prefix", "-DCMAKE_HIP_COMPILER_ROCM_LIB=$prefix/lib",
    "-DCMAKE_PREFIX_PATH=$prefix", "-Dhip-lang_DIR=$prefix/lib/cmake/hip-lang",
    "-Dhip_DIR=$prefix/lib/cmake/hip", "-Dhipblas_DIR=$prefix/lib/cmake/hipblas",
    "-Drocblas_DIR=$prefix/lib/cmake/rocblas", "-DCMAKE_RC_COMPILER=$($rc.Replace('\','/'))",
    "-DCMAKE_HIP_FLAGS=--rocm-path=$prefix --rocm-device-lib-path=$prefix/lib/llvm/amdgcn/bitcode"
)
& $cmake @options
if ($LASTEXITCODE) { throw 'CMake configuration failed' }
& $cmake --build $build --target strata --parallel $Jobs
if ($LASTEXITCODE) { throw 'HIP engine build failed' }
& "$build\strata.exe" --help *> "$build\help.txt"
if ($LASTEXITCODE) { throw 'CLI startup check failed.' }
Get-FileHash -LiteralPath "$build\strata.exe" -Algorithm SHA256
