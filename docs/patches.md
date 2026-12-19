# Engine changes · 引擎改动

[English guide](../README.md) · [中文指南](../README.zh-CN.md) · [Manifest](../patches/series.json) · [Preset](../configs/p10.json)

## Source boundary · 源码边界

Start with `unixyo/Strata` revision `ae1efb1629aeaaace905b3eb56e86ce36c975434`. The reference source ZIP used the branch name `research/qwen4-rdna2-20261204`. Archive names and compression can differ. [prepare.py](../scripts/prepare.py) checks the 2,640-file engine tree plus two HIP tool sources required by CMake. The archive SHA-256 in the manifest identifies the original ZIP. The acceptance check uses file content.

The digest includes sorted relative UTF-8 paths, a zero byte after each name, and the raw SHA-256 of each file. CRLF becomes LF for files without NUL bytes. Patches apply in manifest order with Git. Three new files under `src/engine` complete the source tree. The resulting 2,643-file digest must match the reference merged P10 tree. This checks source identity. Compiler versions, link order and paths can change binary bytes.

构建使用固定的上游提交。压缩方式改变不会导致拒绝，真正检查的是引擎源码树和两个 HIP 辅助文件。14 个原文件有改动，另加 3 个新文件。校验通过说明源码与合并版一致，二进制仍受工具链和链接顺序影响。

| Patch | Runtime effect | 主要变化 |
|---|---|---|
| [00](../patches/00-windows-hip.patch) | Device-safe copy and Windows environment setter in the parity tool | 修复 HIP 设备端拷贝和 Windows 环境变量接口 |
| [01](../patches/01-expert-int8.patch) | Allow aligned Q4_K down projections in the existing native expert INT8 path, opt in with `STRATA_EXPERT_I8=1` | 补齐 Q4_K down 分派、对齐检查和测试组合，保留原 GGUF |
| [02](../patches/02-prefill.patch) | Fuse inverse rotation and gating, coordinate attention scratch and query slices | 融合预填充逆旋转与门控，按 128 查询分批分配和执行 |
| [03](../patches/03-route-refill.patch) | Rank candidates for borrowed slots by observed per-layer prompt routes | 用提示词热点回填临时借出的槽位，保持层归属和复制数 |
| [05](../patches/05-cpu-misses.patch) | Skip redundant CPU work on GPU hits in eligible verification batches | 只为未命中专家做必要的 CPU 处理，其他路径保留原逻辑 |
| [08](../patches/08-verify.patch) | Select GDN, Hyper-Connection, Q6_K head and row-copy paths by width | 按实际验证宽度选择融合、交错和等待策略 |
| [09](../patches/09-expert-upload.patch) | Reuse an upload worker with bounded pinned staging and a per-window swap cap | 复用换入线程，64 个中转槽约 104 MiB，串行自适应窗口最多换入 64 个 |
| [10](../patches/10-draft-guard.patch) | Guard draft step completion, output ranges and publication of uploaded experts | 验证草稿事件与输出，避免在上传失败后发布缓存项 |

The new [refill helper](../src/engine/include/strata/core/route_refill.hpp), [guard](../src/engine/include/p10_guard.hpp) and [guarded draft branch](../src/engine/src/core/p10_draft.inc) are copied into the engine. Patch numbers retain experimental milestones. P4 is the [slim MTP packer](../scripts/slim_mtp.py) and profile changes. P6 is a memory and model preset. P7 experiments were dropped.

P4 主要精简草稿包，P6 更换主干并调整内存预算，P7 候选方案未保留，故补丁编号有间隔。K8V4、原生 INT8 点积等基础能力来自上游。

## Execution · 执行方式

- SC117 uses IQ4_XS routed gate/up and Q4_K down, Q8_0 shared projections and Q6_K output. The short draft vocabulary only restricts proposals. The main verification head covers 248,320 entries. No weight requantization is part of this release.
- Mask bit `1 << T` refers to the actual verification width, including the input. The preset requests GDN fusion for T=2–6, HC for T=3–6, the interleaved full head for T=4–6 and fused wait/copy for T=1–3. Per-kernel eligibility checks still apply.
- `STRATA_P10_MTP=1` selects guarded graph replay. Mode 2 exercises direct launches. This setting is independent of `STRATA_P10_ISOLATE`. Fence (3) joins the upload worker and orders the draft stream behind the upload event. Join (1) waits for host submission and leaves transfer overlap possible.
- `STRATA_P10_TIMEOUT_MS=5000` bounds guarded polling. The existing serial service watchdog can detect blocked calls after an additional 1,500 ms plus polling latency. Fatal exit can discard the current request. Automatic driver recovery is outside this patch set.

主干专家仍为 IQ4_XS gate/up 与 Q4_K down。106,299 项草稿词表只影响候选，主干验证保留 248,320 项。`MTP` 控制图回放或直接执行，`ISOLATE` 控制上传与草稿之间的依赖。默认超时 5 秒，服务看门狗另留约 1.5 秒和轮询间隔。故障可能终止当前请求。

## Build notes · 构建与排错

| Symptom | Action | 处理 |
|---|---|---|
| Wrong upstream or helper checksum | Use the exact revision without local edits or generated files under `engine` | 换用指定提交的干净源码，保留 `terminal/tools/hip` |
| Existing output changed | Use a fresh `-WorkDir`. Intact prepared trees are reused | 修改过源码或切换 SDK 时另选构建目录 |
| Compiler or SDK discovery fails | Pass `-VisualStudio`, `-WindowsSdk`, `-SdkVersion` or `-Python` explicitly | 指向 VS 安装根目录、Windows SDK 根目录、版本号或 Python 程序 |
| Missing HIP runtime DLL | Check SDK versions and both `bin` and `lib/llvm/bin` in the launcher environment | 确认运行库与编译 SDK 一致，核对配置的两个 DLL 目录 |
| Plan mismatch | Check Control version, assets and effective flags locally | 先检查 Control 版本和本地资源，避免把完整启动计划贴到公开讨论里 |

The Release build uses Ninja, HIP, `gfx1030`, portable `q4_lite` geometry and native experts. CUDA, SYCL and split builds are disabled. Only the `strata` target is built. Source preparation can also run independently.

```powershell
python -B scripts/prepare.py --upstream local/upstream.zip --destination out/source
```

Run `python -B scripts/check_release.py --archive` from a fresh source ZIP extraction before distributing it. This mode includes all folders, even `out` and `local`. Always visually review the staged diff and public commit identity.
