# Measurements · 本机实测

[English](../README.md) · [中文](../README.zh-CN.md) · [ABBA summaries](../benchmarks/windows-gfx1030-p14-c0e2b.csv) · [Historical CSV](../benchmarks/windows-gfx1030.csv)

## v0.2.0 · P11

Windows x64, one RX 6900 XT 16 GiB, Ryzen 7 9800X3D, Abiray Qwen4-35B-A3B GSQ-RCO Q4_K_S, CPU vision, INT8 KV, 217,088 context, no conversation cache. One request at each length in ascending order, zero reuse, temperature 0, seed 42, thinking off, 256 output tokens. Rates are engine measurements from the earlier local P11 executable.

| Input tokens | Prefill tok/s | Decode tok/s | Expert hit rate |
|---:|---:|---:|---:|
| 4,096 | 2,325.4 | 131.1 | 88.5% |
| 16,384 | 3,137.6 | 132.5 | 95.9% |
| 32,768 | 3,136.4 | 136.3 | 96.6% |
| 65,536 | 3,127.9 | 120.0 | 95.0% |

各长度仅测一次。另一次容量验证输入 216,832、生成 128，不能据此推断长文召回率或持续稳定性。以下消融各自配对，百分比不能相加。

### Paired ablations · 关键消融

| Change | Slots | 32K prefill tok/s | 64K prefill tok/s |
|---|---:|---:|---:|
| Chunk 6,144 → 16,384 | 6,000 | 2,430.6 → 2,877.0 (+18.4%) | 2,498.5 → 2,915.3 (+16.7%) |
| Mode 8, Split-K, QV3 and HC_QF | 6,000 | 2,494.0 → 2,877.0 (+15.4%) | 2,518.4 → 2,915.3 (+15.8%) |
| Copy ring, event grouping, deduplicated waits, I8_DEFER, queue priming and queue limit | 6,144 | 2,640.4 → 2,974.3 (+12.6%) | 2,690.1 → 2,953.5 (+9.8%) |

With 32K instrumentation and the draft guard enabled, GPU copy waits fell from 802 ms (9 GiB, skip 6,021) to 403 ms (9 GiB, skip 4,680) and 162 ms (10 GiB, skip 4,040). The last step changed two variables. All three output hashes matched. Disabling the guard changed both output and draft acceptance, so the full decode difference cannot be attributed to guard overhead.

[Vop3p E1251](https://github.com/Vop3p/dual-6900xt-flash-next-tuning/blob/d139becab83366e07786cb1eb86495bb297520f6/data/qwen4-35b-single-card-e1251.csv) (reference: Vop3p, CC BY-NC 4.0, non-commercial; raw data not redistributed here)

## v0.2.0 · P14 C0+E2b ABBA

The local experiment compared the original P11 reference binary with two Wave 2 configurations. The source release reconstructs Wave 2 for both profiles. No GPU benchmark was repeated on a release rebuild.

Each arm ran twice on a 31.66 GiB system. Round A ran P11 → C0 → C0+E2b. Round B reversed that order. Each run restarted Control, vision and the engine without flushing the OS cache. Exclude warm-up and diagnostics. Each suite covered repeat5, code, synth4096, zh, long, synth32768, high and synth65536. No reuse, temperature 0, seed 42, high effort only on high. Each case allowed 384 generated tokens except the last (256).

| Arm | Prefill tok/s | Decode tok/s | Accepted / offered | Acceptance | RAM free after load / last case (GiB) | Load s | HTTP s/suite |
|---|---:|---:|---:|---:|---:|---:|---:|
| P11 (base) | 2,927.03 | 140.65 | 3,514 / 5,121 | 68.62% | 2.39 / 2.11 | 14.39 | 64.31 |
| C0 only | 2,924.26 | 146.96 | 3,595 / 5,216 | 68.92% | 2.41 / 2.03 | 14.35 | 63.45 |
| C0+E2b | 2,869.66 | 143.16 | 3,628 / 5,201 | 69.76% | 7.21 / 6.83 | 17.61 | 64.81 |

**C0+E2b vs P11** · +4.81 GiB available after load, +4.73 GiB at the end. Decode +1.78%, acceptance +1.14 percentage points, prefill −1.96%. A window took 3.20% longer but yielded 2.605 vs 2.480 tokens. Loading took 3.22 s longer and the HTTP suite took 0.50 s longer. Decode fell 4.97% on zh and 4.99% on 65K. Zero SSD expert fallbacks and zero observed GPU resets (no fatal GPU errors or event 4101). All three arms reached 0 MiB reported post-graph budget headroom in round B.

**C0 alone is not recommended.** Despite +4.49% aggregate decode, zh and 65K acceptance fell 10.12 and 9.68 percentage points. Decode fell 8.02% on 65K. The code case accounted for about 90% of HTTP time saved. Both candidates differed from the corresponding P11 output on all 16 requests. The high case produced no final answer. These timings cannot establish equivalent output quality.

组合档主要收益是释放主机内存。两轮共 16 条请求，中文和 65K 解码均有回退。C0 单开虽有总吞吐增益，却高度依赖代码题，中文与长文接受率下降明显，因此未提供独立预设。未观察到 SSD 专家回退或 GPU 重置，仍须留意显存余量。

The [24 rows](../benchmarks/windows-gfx1030-p14-c0e2b.csv) are case totals across two runs (`runs=2`). There is no per-round split. Each arm sums to 252,998 prompt and 5,888 generated tokens. For each phase, compute 1,000 × total tokens / total engine milliseconds. Divide total accepted drafts by total offered. Compute changes before rounding. `ram_gib` and `last_ram_gib` repeat arm-level means, so count each once. Load, HTTP, GPU events and output comparisons come from the experiment report and cannot be recovered from the CSV alone.

## v0.1.0-beta · Historical measurements · 历史实测

### Long requests · 长请求实测

Historical P10 Fence service snapshot. We selected completed requests with at least 32,768 input tokens, zero reused prefix tokens and at least 1,024 generated tokens. Each example pairs both phases of one request. The headline sample had the fastest prefill in this subset. Its unusually high draft acceptance also helped decode. No prompt or response content is published.

以下为历史服务日志中满足筛选条件的 315 条已完成请求。每条输入至少 32,768 token，前缀复用为零，输出至少 1,024 token。首行是其中预填充最快的一条，草稿接受率也很高。两阶段分别计时，不含排队和网络时间。

| Sample · 样本 | Input tokens / ms | Output tokens / ms | Drafts accepted | Prefill tok/s | Decode tok/s |
|---|---:|---:|---:|---:|---:|
| A | 59,801 / 23,451 | 1,879 / 9,455 | 1,537 / 1,588 | 2,550.0 | 198.7 |
| B | 68,047 / 27,142 | 3,782 / 23,086 | 2,835 / 3,410 | 2,507.1 | 163.8 |
| All 315 · 合计 | 31,206,444 / 12,691,401 | 1,522,256 / 11,615,903 | — | 2,458.9 | 131.0 |

Individual rates come from engine logs. Millisecond counts are rounded. Aggregate rates use total tokens divided by total seconds per phase. In 39 of 315 requests both logged rates reached at least 2,500 and 160 tok/s respectively. This is a selected workload, with no estimate of failure frequency or full-context performance.

单条速度沿用引擎报告值，毫秒数已取整。汇总按各阶段总 token 数除以总秒数计算。39 条请求同时达到预填充 2,500 和解码 160 tok/s。该样本无法估计失败率或满上下文速度。下方 CSV 仅覆盖独立的六任务对照测试。

### Six-task comparison · 六任务对照

Reference system — RX 6900 XT 16 GiB (`gfx1030`), Ryzen 7 9800X3D, 32 GiB RAM, Windows x64, driver `32.0.21045.29003`. The reported runs used earlier locally built executables. P10 Fence and Join used the same executable with different upload ordering. The clean beta build has been checked for source equivalence, compilation, CLI startup and Control planning. A new GPU throughput run is pending.

参考配置为 SC117 IQ4_XS 主干、212K 上下文上限、4,480 个专家槽、6,144 预填充分块、K8V4、4 步 MTP 和 CPU 视觉。历史数据来自之前编译的程序。两种 P10 模式共用一个程序。新构建尚未重跑 GPU 吞吐测试。

| Metric · 指标 | P9 | P10 Fence | P10 Join |
|---|---:|---:|---:|
| Cases per mode · 每组请求数 | 12 | 12 | 12 |
| Generated tokens · 输出总数 | 7,680 | 7,680 | 7,680 |
| Decode · 解码 tok/s | 123.89 | 120.35 | 123.80 |
| Prefill · 预填充 tok/s | 1,466.13 | 1,477.00 | 1,478.91 |
| Highest reported decode VRAM · 解码峰值 MiB | 13,673.64 | 13,673.64 | 13,673.64 |
| Whole outputs identical to paired P9 · 与配对 P9 输出相同 | 12/12 | 2/12 | 8/12 |

Two rounds covered chat, code, prose, Chinese text, conversation and a sixth domain task. Prompts ranged from 47 to 6,217 tokens. The CSV retains category names, counts, timing in milliseconds, and memory in MiB. It omits prompt text, generated content, run timestamps and machine identifiers. Output matches come from the historical comparison and cannot be regenerated from the CSV.

Decode rate = `1000 × sum(generated) / sum(tg_ms)`. Prefill rate = `1000 × sum(read) / sum(pp_ms)`. `ttft_ms` records time to first token separately. The release checker recomputes decode rates. These short samples do not establish full-context speed, output quality, power efficiency or general stability.

每轮 6 个任务。以各组 token 总数除以总耗时，首 token 延迟单列。CSV 已去除原始输入输出、时间戳和机器标识。输出一致数来自当时的对比，无法用脱敏表还原。采样路径有差异，不能从一致率推断质量、困惑度或 KL 损失。最长输入只有 6,217 token，不能据此推算 212K 满上下文速度。

### Earlier experiments · 分阶段记录

| Scope | Observed change | Interpretation · 解读 |
|---|---|---|
| P1 native INT8 | 1,870.13 → 2,295.17 tok/s | 16K prefill on an earlier trunk · 较早主干的预填充 |
| P4 draft pack and preset | 2,218 → 1,358 MiB | MTP-related VRAM · 草稿相关显存 |
| P6 slot budget | 5,012 → 4,480 slots | 864.5 MiB lower allocation · 降低显存压力 |
| P8 width dispatch | 117.60 → 119.95 tok/s | Separate decode A/B · 独立解码对照 |
| P9 upload scheduling | 0.4489 → 0.2285 ms/window | Adaptive wait component · 每窗口换入等待分量 |

Each stage used its own baseline and workload. These figures do not add up to an end-to-end speedup. 各阶段主干、负载和参照版本不同，收益不能相加。

### Failure history · 故障记录

After 95 normal requests across the two P10 policies without an unexpected exit in that test, two later runs hit the draft event deadline with `T=6, a=5, j=0`. HIP returned pending status 600 for five seconds. That identifies the observation point. The cause could be an earlier dependency, graph execution or the driver. CPU fault injection cannot distinguish these cases.

两种策略在前期 95 次正常请求中未见意外退出，后续仍出现两次草稿事件超时。5 秒内事件持续未完成，触发退出。现有数据无法确定根因，也不能证明驱动能自动恢复。
