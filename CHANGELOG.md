# Changelog

## v0.1.0-beta

First source preview for Windows x64, HIP and `gfx1030`.

- Reconstruct the P10 engine from a pinned Strata source tree with eight patches and three added files.
- Build the single-GPU `q4_lite` target and run host-side draft fault tests.
- Generate private Fence or Join profiles and an optional slim draft pack from compatible local inputs.
- Include English and Chinese setup guides, historical measurements, privacy checks and offline tests.

Known limitation — MTP event timeouts may terminate inference. See [failure history](docs/benchmarks.md). No GPU benchmark was rerun on the release binary.
