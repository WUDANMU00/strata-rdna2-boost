# Source and patch guide · 补丁说明

[English](../README.md) · [中文](../README.zh-CN.md) · [Manifest](../patches/series.json) · [Notices](../NOTICE.md)

## Provenance · 来源

Use [Niko1221/Strata v0.2.40](https://github.com/Niko1221/Strata/releases/tag/v0.2.40) at [715c2c3b](https://github.com/Niko1221/Strata/commit/715c2c3b1d19d4b87b1a930e20a3286d25765d11) ([MIT](../LICENSE)). The short IDs below refer to a local import history. Its first snapshot contains `LICENSE` and `engine/`. All 3,644 engine paths and Git blob IDs matched the upstream inventory. Eight shell scripts lost the executable bit on Windows. The manifest checks paths and contents independently of mode.

| Order | Local source | Files | Origin and purpose |
|---|---|---:|---|
| [11](../patches/11-vop3p-0018-v0240.patch) | `f51750f..525de0a` | 72 | [Vop3p 0018](https://github.com/Vop3p/dual-6900xt-flash-next-tuning/blob/main/patches/strata/0018-v0238-production-2x6900xt.patch) for v0.2.38, adapted to v0.2.40. [Vop3p MIT](../licenses/Vop3p-LICENSE-MIT.txt). Retains HIP per-granule permissions and fatal error handling. |
| [12](../patches/12-hip-tune-tools.patch) | `525de0a..bc648d7` | 2 | Niko1221/Strata MIT. Restores the official `tune_hipblaslt.cpp` and `tune_rocblas.cpp` CMake inputs. |
| [13](../patches/13-carry-p8-p9-p10.patch) | `bc648d7..878a915` | 8 | Local MIT carry-over. CPU expert misses, P8 width selection, P9 upload staging and optional P10 draft guard. |
| [14](../patches/14-p14w2-c0-e2b.patch) | `P14W2.patch` on `878a915` | 15 | Local MIT Wave 2 changes, 518 insertions and 35 deletions. Includes opt-in experiments and tests. |

Keep `engine/src/prefill/LICENSE.unixyo-int8-gemm` from patch 11. P14 Wave 1 and MTP45/bands experiments are excluded. 本版不含第一波补丁或动态草稿窗口实验。

## Reproduction · 离线复现

`prepare.py` copies only `engine/` from the supplied source root or ZIP. Even if the input includes `terminal/tools/hip/`, patch 12 creates both files in an empty location. The script validates the entire input engine, 63 preimages, each ordered patch, 82 final files, the engine alone, then the combined engine and terminal trees. It copies the license notices separately. Existing output must pass verification to be reused.

For each tree, sort relative paths lexically using forward slashes. Feed the UTF-8 path, a zero byte and the raw SHA-256 digest of each file into SHA-256. Normalize CRLF to LF in files without NUL. `upstream_tree` and `result_engine` use engine-relative paths. `result_tree` includes the `engine/` and `terminal/` prefixes. Keep the destination free of build products. If a checksum fails, check the revision and use a fresh output directory.

仅提取上游 `engine/`，工具由补丁 12 创建。全树校验覆盖文件名、内容和两个 HIP 工具。若摘要不符，请核对版本和换行，使用新的输出目录。

## P11 · single-card execution

Vop3p's RDNA2 prompt attention mode 8 and dense INT8 paths (Split-K, QV3, UPMIX, ROT and F32O) accelerate the prompt pass. Mixed K-quant experts use native INT8 including Q4_K down projection. The port tunes `fused_gr`, GDN and HC, builds MTP KV in 128-row batches and groups expert-copy completion events. P11 uses a 256-slot ring, one event per 16 experts and deduplicated waits. The 10 GiB pin budget skips the first 4,040 ranked experts for priority purposes. This does not set GPU capacity.

P8 chooses verification kernels by width. P9 stages uploads through a 64-slot pinned buffer and a worker. Both presets disable `STRATA_P10_MTP` and `STRATA_P10_ISOLATE` while keeping native four-step MTP. Guard tests simulate event failures on the CPU. They cannot establish driver recovery.

P11 的预填块和显存 KV 均为 16,384 token。命令行专家预算 5,791 在实测混合量化模型中对应 6,144 槽，预填时借出 3,216 槽。锁页优先级影响的是主机侧传输等待。

## P14 Wave 2 · 机制与开关

| Path | Mechanism | Selected in `p14-c0-e2b` |
|---|---|---|
| C0 | Persistent HC reads can reuse valid `q8_1` activations with QFUSE. The staged counter alone cannot tell whether those outputs are ready. | `STRATA_HC_PERSIST=1`, `STRATA_HCP_Q81=1`, `STRATA_P14_HCP_QFUSE=1` |
| E1 | A two-tier draft vocabulary promotes the base prefix to a larger subset after an out-of-prefix token. Adds hold-round control and graph counters. | Off. Neither `STRATA_MTP_2TIER_VOCAB` nor `STRATA_MTP_2TIER_HOLD` is requested. |
| E2a | Reorders padded arena blobs into contiguous priority tiers to reduce host registration calls and preserve lookup offsets. | Off. `STRATA_ARENA_TIER_ORDER` is unset. |
| E2b | Keeps the RAM complement of GPU-resident experts, accounting for prefill loans. Places borrowed experts first, then ranks by heat within each group. Maps a contiguous prefix subject to the WDDM shared budget and locks the remainder in RAM. | `--resident-experts`, `STRATA_COMPLEMENT_PIN_GIB=9`, `STRATA_COMPLEMENT_HEAT_ORDER=1` |

组合档启用 C0 和 E2b。9 GiB 限制补集注册前缀，不代表进程内存上限。E1 双层草稿词表与 E2a 分层重排仅保留代码。测试时请排除从父进程继承的实验环境变量。

The build enables `STRATA_I8_FOLD` and `STRATA_BUILD_TESTS`, then builds the `strata` target. Enabling test targets does not run the upstream test suite. Use `-GuardOnly` after preparation with the same work directory.
