# Historical measurements · 历史实测

[English guide](../README.md) · [中文指南](../README.zh-CN.md) · [36 sanitized rows](../benchmarks/windows-gfx1030.csv)

## Long requests · 长请求实测

Historical P10 Fence service snapshot. We selected completed requests with at least 32,768 input tokens, zero reused prefix tokens and at least 1,024 generated tokens. Each example pairs both phases of one request. The headline sample had the fastest prefill in this subset. Its unusually high draft acceptance also helped decode. No prompt or response content is published.

以下为历史服务日志中满足筛选条件的 315 条已完成请求。每条输入至少 32,768 token，前缀复用为零，输出至少 1,024 token。首行是其中预填充最快的一条，草稿接受率也很高。两阶段分别计时，不含排队和网络时间。

| Sample · 样本 | Input tokens / ms | Output tokens / ms | Drafts accepted | Prefill tok/s | Decode tok/s |
|---|---:|---:|---:|---:|---:|
| A | 59,801 / 23,451 | 1,879 / 9,455 | 1,537 / 1,588 | 2,550.0 | 198.7 |
| B | 68,047 / 27,142 | 3,782 / 23,086 | 2,835 / 3,410 | 2,507.1 | 163.8 |
| All 315 · 合计 | 31,206,444 / 12,691,401 | 1,522,256 / 11,615,903 | — | 2,458.9 | 131.0 |

Individual rates come from engine logs. Millisecond counts are rounded. Aggregate rates use total tokens divided by total seconds per phase. In 39 of 315 requests both logged rates reached at least 2,500 and 160 tok/s respectively. This is a selected workload, with no estimate of failure frequency or full-context performance.

单条速度沿用引擎报告值，毫秒数已取整。汇总按各阶段总 token 数除以总秒数计算。39 条请求同时达到预填充 2,500 和解码 160 tok/s。该样本无法估计失败率或满上下文速度。下方 CSV 仅覆盖独立的六任务对照测试。

## Six-task comparison · 六任务对照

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

## Earlier experiments · 分阶段记录

| Scope | Observed change | Interpretation · 解读 |
|---|---|---|
| P1 native INT8 | 1,870.13 → 2,295.17 tok/s | 16K prefill on an earlier trunk · 较早主干的预填充 |
| P4 draft pack and preset | 2,218 → 1,358 MiB | MTP-related VRAM · 草稿相关显存 |
| P6 slot budget | 5,012 → 4,480 slots | 864.5 MiB lower allocation · 降低显存压力 |
| P8 width dispatch | 117.60 → 119.95 tok/s | Separate decode A/B · 独立解码对照 |
| P9 upload scheduling | 0.4489 → 0.2285 ms/window | Adaptive wait component · 每窗口换入等待分量 |

Each stage used its own baseline and workload. These figures do not add up to an end-to-end speedup. 各阶段主干、负载和参照版本不同，收益不能相加。

## Failure history · 故障记录

After 95 normal requests across the two P10 policies without an unexpected exit in that test, two later runs hit the draft event deadline with `T=6, a=5, j=0`. HIP returned pending status 600 for five seconds. That identifies the observation point. The cause could be an earlier dependency, graph execution or the driver. CPU fault injection cannot distinguish these cases.

两种策略在前期 95 次正常请求中未见意外退出，后续仍出现两次草稿事件超时。5 秒内事件持续未完成，触发退出。现有数据无法确定根因，也不能证明驱动能自动恢复。
