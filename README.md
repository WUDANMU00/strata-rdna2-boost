# Strata RDNA2 Boost

**v0.2.0** · Windows x64 · single RX 6900 XT 16 GiB · HIP gfx1030 · [简体中文](README.zh-CN.md)

## Credits and upstream

**[Vop3p/dual-6900xt-flash-next-tuning](https://github.com/Vop3p/dual-6900xt-flash-next-tuning)** laid the foundation for the prefill gains here. Vop3p's work covers RDNA2 Prompt Attention (mode 8), Dense INT8 (Split-K / QV3 / UPMIX / ROT / F32O), K-quant INT8 expert kernels and Q4_K down projection, `fused_gr` / GDN / HC tuning, batched MTP prefill and KV construction, and expert-copy event coalescing.

Our [`11-vop3p-0018-v0240.patch`](patches/11-vop3p-0018-v0240.patch) adapts Vop3p's [`patches/strata/0018-v0238-production-2x6900xt.patch`](https://github.com/Vop3p/dual-6900xt-flash-next-tuning/blob/main/patches/strata/0018-v0238-production-2x6900xt.patch) to Strata v0.2.40. © 2026 Vop3p · [Vop3p MIT License](licenses/Vop3p-LICENSE-MIT.txt).

**[Niko1221/Strata](https://github.com/Niko1221/Strata) v0.2.40** supplies the engine and HIP tuning tools under the original [MIT license](LICENSE). This independent community patch set has no affiliation with Strata or Vop3p. [Third-party notices](NOTICE.md)

## Choosing a preset

On one RX 6900 XT with Abiray Qwen4-35B-A3B GSQ-RCO Q4_K_S, P11 measured **2,325 → 3,138 tok/s** prefill from 4K to 16K inputs and stayed above 3,120 tok/s at 32K and 64K. A separate eight-case ABBA comparison measured the following two-run totals and mean free system memory.

| Profile | Prefill tok/s | Decode tok/s | Draft acceptance | Free RAM after load | HTTP per suite |
|---|---:|---:|---:|---:|---:|
| P11 | 2,927.03 | 140.65 | 68.62% | 2.39 GiB | 64.31 s |
| P14 C0+E2b | 2,869.66 | 143.16 | 69.76% | 7.21 GiB | 64.81 s |

- Choose [P11](configs/p11.json) for higher prefill throughput and shorter load time. Use this as the baseline for your own prompts.
- Choose [P14 C0+E2b](configs/p14-c0-e2b.json) when other applications need RAM. The profile generator defaults to this preset. **+4.81 GiB free RAM**, +1.78% decode, +1.14 percentage points acceptance and −1.96% prefill. Load time rose 3.22 s. Decode slowed about 5% on Chinese and 65K inputs.

Both presets use one Wave 2 build. Measurements used the original P11 executable and Wave 2 candidate. C0 alone regressed on Chinese and long inputs. See [ablations, trade-offs and historical P9/P10 results](docs/benchmarks.md).

## 1. Build offline

Use PowerShell 7 x64, Python 3.11+, Git, CMake, Ninja, MSVC x64 Build Tools and a Windows SDK with `rc.exe`. Supply an extracted AMD TheRock SDK with HIP, hipBLAS, rocBLAS, LLVM and gfx1030 device libraries. Use short ASCII paths without spaces for the SDK and work directory.

Run from the repository root. Put the clean Strata [v0.2.40](https://github.com/Niko1221/Strata/commit/715c2c3b1d19d4b87b1a930e20a3286d25765d11) source ZIP in `local/upstream.zip` and SDK in `local/rocm`. Alternatively pass the directory containing `engine/` to `-Upstream`. No weights are needed to build.

```powershell
$work = Join-Path $PWD 'out'
$rocm = (Resolve-Path ./local/rocm).Path
pwsh -NoProfile -File ./scripts/build.ps1 -Upstream ./local/upstream.zip -Rocm $rocm -WorkDir $work -Jobs 2
pwsh -NoProfile -File ./scripts/build.ps1 -GuardOnly -Rocm $rocm -WorkDir $work
python -B -m unittest discover -s tests -v
python -B scripts/check_release.py
```

The build verifies and patches `engine/`, restores the HIP tools, compiles `out/gfx1030/strata.exe` and checks CLI startup. For source verification alone run `python -B scripts/prepare.py --upstream local/upstream.zip --destination out/source`. Run `-GuardOnly` after preparation. Injected errors are expected before `PASS mode=1` and `PASS mode=2`. [Patch details and checksums](docs/patches.md)

## 2. Configure Control 0.1.92

Supply Windows Strata Control and its bundled Python, a matching native pack with tokenizer, 40-layer Q4_K_S trunk, PLE GGUF, 40×256 expert profile, slim MTP pack with `multilingual.bin`, CPU vision executable and BF16 projector. The optional [slim pack tool](scripts/slim_mtp.py) accepts only its pinned native layout. No generic GGUF conversion is provided.

```powershell
New-Item -ItemType Directory -Force ./local | Out-Null
if (!(Test-Path ./local/assets.json)) { Copy-Item ./configs/assets.example.json ./local/assets.json }
```

Edit the private copy of [assets.example.json](configs/assets.example.json). Paths resolve relative to the JSON file. Update `engine` if you changed `$work`. Use a new output filename for each profile. These files contain private paths. The following commands validate launch plans without binding a port or loading weights.

```powershell
python -B scripts/make_profile.py --assets local/assets.json --preset p11 --output local/p11.json --plan
python -B scripts/make_profile.py --assets local/assets.json --preset p14-c0-e2b --output local/p14.json --plan
```

Both profiles use 217,088 context, 16,384 prefill and GPU-resident INT8 KV tokens, four draft steps and a 0.5 threshold. The 5,791 expert budget yielded 6,144 slots on this model. P14 adds `--resident-experts` and five [environment settings](docs/patches.md).

## 3. Run one local instance

Use `p11.json` instead of `p14.json` to switch presets. Keep the profile and serve ports equal. The model names are `qwen4-rdna2-boost-p11` and `qwen4-rdna2-boost-p14-c0-e2b`.

```powershell
$control = (Resolve-Path ./local/control).Path
$profileFile = (Resolve-Path ./local/p14.json).Path
& "$control/python/python.exe" -B "$control/strata.py" serve --config $profileFile --host 127.0.0.1 --port 18087 --parallel 1
```

Stop with Ctrl+C before switching. Keep the previous binary and profile for rollback.

## Limits

The presets set RAM and VRAM reserves to zero. The comparison saw zero SSD expert fallbacks and zero GPU resets, but every arm reported zero post-graph budget headroom in one round. Monitor memory pressure. Windows HIP can warn about large prefill chunks. Native MTP is active with the old P10 guard disabled. Historical draft stalls could terminate requests. Two rounds cannot establish output quality, long-term stability, full-context throughput or compatibility with other GPUs. Keep private profiles, logs, prompts and binaries outside source control.
