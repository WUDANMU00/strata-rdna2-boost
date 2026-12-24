# Changelog

## v0.2.0

- Port [Vop3p's 0018](patches/11-vop3p-0018-v0240.patch) to [Niko1221/Strata v0.2.40](https://github.com/Niko1221/Strata/releases/tag/v0.2.40). Thanks to Vop3p for the RDNA2 prefill work. Carry forward P8/P9/P10 and integrate P14 Wave 2 C0+E2b memory and decode changes.
- Reconstruct the engine and HIP tuning tools with four checksummed patches. Add P11 and P14 C0+E2b presets for Control 0.1.92.
- Document local [measurements and trade-offs](docs/benchmarks.md). Add two-run case summaries, privacy checks and offline tests.

## v0.1.0-beta

First source preview for Windows x64, HIP and `gfx1030`.

- Reconstruct the P10 engine from a pinned Strata source tree with eight patches and three added files.
- Build the single-GPU `q4_lite` target and run host-side draft fault tests.
- Generate private Fence or Join profiles and an optional slim draft pack from compatible local inputs.
- Include English and Chinese setup guides, historical measurements, privacy checks and offline tests.

Known limitation — MTP event timeouts may terminate inference. See [failure history](docs/benchmarks.md). No GPU benchmark was rerun on the release binary.
