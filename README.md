# Strata RDNA2 Boost

[简体中文](README.zh-CN.md) · [Patch guide](docs/patches.md) · [Measurements](docs/benchmarks.md) · [Changelog](CHANGELOG.md)

**v0.1.0-beta** · Windows x64 · AMD HIP · Radeon RX 6900 XT (`gfx1030`)

## 2,550 tok/s prefill · 198.7 tok/s decode

**Qwen4-35B-A3B on one Radeon RX 6900 XT · 16 GiB VRAM · 212K context configured**

Both rates came from the **same P10 Fence request**. The engine read 59,801 fresh tokens in 23.45 seconds and generated 1,879 tokens in 9.46 seconds. MTP accepted 96.8% of draft tokens on this run.

| P10 Fence · zero prefix reuse | Prefill (tok/s) | Decode (tok/s) |
|---|---:|---:|
| 59,801 in → 1,879 out · high draft acceptance | **2,550.0** | **198.7** |
| 68,047 in → 3,782 out · 83.1% acceptance | **2,507.1** | **163.8** |
| 315 long requests · aggregate | 2,458.9 | 131.0 |

**39 of 315** long requests cleared both 2,500 prefill and 160 decode tok/s. Short prompts and less predictable outputs change the picture. The separate six-task suite averaged 1,477 prefill and 120.35 decode tok/s on Fence. [See selection criteria, timings and the P9/Join comparison](docs/benchmarks.md).

**What fits in 16 GiB?** The GPU caches 4,480 experts while the CPU handles misses. HIP kernels adapt to verification width, and a slim MTP pack shares the main output head. The SC117 IQ4_XS weights stay unchanged. These historical results used a Ryzen 7 9800X3D and 32 GiB of system RAM. The release rebuild still awaits a GPU benchmark.

> **Known failure** · Two later MTP events remained pending past the deadline on the reference machine. A fatal error can terminate the engine and interrupt a request. Guard checks cannot recover a stalled driver. Keep a working deployment separate.

## 1. Build from local sources

The repository contains eight ordered patches, three new engine source files, presets and tests. Supply a clean checkout or source ZIP of [unixyo/Strata at ae1efb1](https://github.com/unixyo/Strata/tree/ae1efb1629aeaaace905b3eb56e86ce36c975434). The build reads local files only. The exact revision and tree digests are in [series.json](patches/series.json).

- Use 64-bit PowerShell 7, Python 3.11+, Git, CMake (tested with 4.4.2), Ninja, MSVC x64 Build Tools and a Windows SDK with `rc.exe`. The script can find Visual Studio's bundled Ninja.
- Supply an extracted AMD TheRock SDK with HIP, hipBLAS, rocBLAS, LLVM and the `gfx1030` device libraries. The reference SDK was `10.2.0a20260930` with AMD Clang `24.0.0git`. Prefer short ASCII paths without spaces for the SDK and build directory.
- Run the following from this repository. Put the upstream ZIP in `local/upstream.zip` and the SDK under `local/rocm`, or substitute your own paths. No model is needed to compile.

```powershell
$rocm = (Resolve-Path ./local/rocm).Path
$work = Join-Path $PWD 'out'
pwsh -NoProfile -File ./scripts/build.ps1 -Upstream ./local/upstream.zip -Rocm $rocm -WorkDir $work -Jobs 2
pwsh -NoProfile -File ./scripts/build.ps1 -GuardOnly -Rocm $rocm -WorkDir $work
python -B -m unittest discover -s tests -v
python -B scripts/check_release.py
```

The build verifies the input, applies patches in a new directory, checks the entire resulting engine tree, builds `gfx1030/strata.exe` under `$work` and runs `--help`. The CPU guard test intentionally logs errors. Look for both `PASS mode=1` and `PASS mode=2`. For non-ASCII checkout paths set `$work` to an external ASCII directory and update the engine path in your private asset file. See [build options and troubleshooting](docs/patches.md).

## 2. Prepare a private profile

**Optional for building.** The reference setup uses Strata Control 0.1.76 for Windows with its bundled Python and a compatible CPU vision executable. Supply your own SC117 abliterated IQ4_XS 40-layer trunk, compatible native pack with tokenizer, PLE GGUF, 40×256 expert profile, MTP pack, and BF16 vision projector. Matching model assets must already be available. These tools do not convert a generic GGUF into a Strata pack.

For the supported full native draft pack, the optional command below removes the two duplicate tables, keeps the expert files and copies the 106,299-entry multilingual draft vocabulary. Skip it if a compatible slim pack already exists. The script rejects unfamiliar index files and requires a new output directory.

```powershell
python -B scripts/slim_mtp.py --source local/assets/mtp-full --vocab local/control/data/draft_vocab.bin --output local/assets/mtp-slim
New-Item -ItemType Directory -Force ./local | Out-Null
if (!(Test-Path ./local/assets.json)) { Copy-Item ./configs/assets.example.json ./local/assets.json }
```

Edit your private copy of [the example](configs/assets.example.json) in `local/assets.json`. Paths are relative to that JSON file, or absolute. Use forward slashes in JSON. Then verify a launch plan without loading weights or binding a port.

```powershell
python -B scripts/make_profile.py --assets local/assets.json --mode fence --output local/fence.json --plan
```

The [P10 preset](configs/p10.json) sets 217,088 tokens (212K), 4,480 resident expert slots, K8V4, 6,144 prefill tokens per chunk, four draft steps and CPU vision. Its 13 GiB pinned arena and zero memory reserves are aggressive. Check available RAM and VRAM first. For the experimental policy, use `--mode join --output local/join.json`. Generated profiles contain private paths and the tool refuses to overwrite them.

## 3. Optional local run

With the example Control layout, start a foreground server on loopback only. Stop it with Ctrl+C. Use the same port in the profile and the command.

```powershell
$control = (Resolve-Path ./local/control).Path
$profileFile = (Resolve-Path ./local/fence.json).Path
& "$control/python/python.exe" -B "$control/strata.py" serve --config $profileFile --host 127.0.0.1 --port 18087 --parallel 1
```

This beta targets one card and one serial stream. Multi-GPU execution, other GPUs and the full 212K context have no release qualification. For rollback, stop the test instance and return to your original binary and profile.

## Sharing changes

Keep builds, weights, runtime profiles, logs and prompts outside version control. Share sanitized measurements and the smallest relevant diff. Run the release checks and inspect `git diff --cached` before publishing. The scanner cannot identify every private string.

[MIT license](LICENSE) · [Upstream attribution and third-party assets](NOTICE.md)
