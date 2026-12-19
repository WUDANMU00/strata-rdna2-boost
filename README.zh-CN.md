# Strata RDNA2 Boost

[English](README.md) · [补丁说明](docs/patches.md) · [性能数据](docs/benchmarks.md) · [版本记录](CHANGELOG.md)

**v0.1.0-beta** · Windows x64 · AMD HIP · Radeon RX 6900 XT（`gfx1030`）

## 预填充 2,550 tok/s · 解码 198.7 tok/s

**单张 RX 6900 XT · 16 GiB 显存 · Qwen4-35B-A3B · 配置 212K 上下文**

这两项速度来自**同一条 P10 Fence 请求**。引擎用 23.45 秒读完 59,801 个全新输入 token，再用 9.46 秒生成 1,879 个 token。这次 MTP 草稿接受率达到 96.8%。

| P10 Fence · 零前缀复用 | 预填充 (tok/s) | 解码 (tok/s) |
|---|---:|---:|
| 输入 59,801 → 输出 1,879 · 高接受率样本 | **2,550.0** | **198.7** |
| 输入 68,047 → 输出 3,782 · 接受率 83.1% | **2,507.1** | **163.8** |
| 315 条长请求汇总 | 2,458.9 | 131.0 |

315 条长请求中，有 **39 条**同时达到预填充 2,500 和解码 160 tok/s。短提示词和较难预测的输出会影响吞吐。另一组六任务混测中，Fence 的预填充为 1,477 tok/s，解码为 120.35 tok/s。[查看筛选条件、原始计时与 P9、Join 对比](docs/benchmarks.md)。

**16 GiB 显存如何跑 35B？** GPU 缓存 4,480 个专家，CPU 计算未命中的专家。HIP 按验证窗口宽度选择内核，精简的 MTP 草稿包与主干共享输出头。SC117 IQ4_XS 权重保持原样。以上历史实测使用 Ryzen 7 9800X3D 和 32 GiB 系统内存，发布版重新编译后尚未复测 GPU 吞吐。

> **已知故障**　参考机器后续曾两次出现 MTP 事件超时。引擎可能退出并中断正在处理的请求。保护逻辑无法恢复已经卡死的驱动。请保留原有可用部署，单独测试本版本。

## 1. 从本地源码构建

仓库包含 8 组有序补丁、3 个新增引擎源码文件、配置模板和测试。请准备 [unixyo/Strata 指定提交 ae1efb1](https://github.com/unixyo/Strata/tree/ae1efb1629aeaaace905b3eb56e86ce36c975434) 的干净源码目录或 ZIP。构建过程只读本地输入。完整提交号、文件和目录摘要见 [series.json](patches/series.json)。

- 需要 64 位 PowerShell 7、Python 3.11 及以上、Git、CMake（本次使用 4.4.2）、Ninja、MSVC x64 编译工具及带 `rc.exe` 的 Windows SDK。脚本会查找 Visual Studio 自带的 Ninja。
- 自备解压好的 AMD TheRock SDK，包含 HIP、hipBLAS、rocBLAS、LLVM 及支持 `gfx1030` 的设备库。参考版本为 `10.2.0a20260930`，使用 AMD Clang `24.0.0git`。SDK 和构建目录建议使用不含空格的短 ASCII 路径。
- 下方命令都从仓库根目录执行。示例将上游 ZIP 放在 `local/upstream.zip`、SDK 放在 `local/rocm`，也可替换成已有路径。编译无需模型。

```powershell
$rocm = (Resolve-Path ./local/rocm).Path
$work = Join-Path $PWD 'out'
pwsh -NoProfile -File ./scripts/build.ps1 -Upstream ./local/upstream.zip -Rocm $rocm -WorkDir $work -Jobs 2
pwsh -NoProfile -File ./scripts/build.ps1 -GuardOnly -Rocm $rocm -WorkDir $work
python -B -m unittest discover -s tests -v
python -B scripts/check_release.py
```

脚本检查输入，在新目录依次打补丁，校验完整引擎源码树，构建 `$work` 下的 `gfx1030/strata.exe`，最后执行 `--help`。CPU 保护测试会主动注入故障，看到 `PASS mode=1` 和 `PASS mode=2` 才算通过。若仓库路径含中文，请把 `$work` 改为外部纯 ASCII 目录，并在私有配置里修改引擎路径。详见[构建选项和排错说明](docs/patches.md)。

## 2. 生成私有配置

**只编译可以跳过本节。** 参考环境使用 Windows 版 Strata Control 0.1.76、自带的 Python 和兼容的 CPU 视觉程序。还需要 SC117 abliterated IQ4_XS 40 层主干、带 tokenizer 的配套原生 pack、PLE GGUF、40×256 专家分布文件、MTP 包和 BF16 视觉投影文件。请先准备好兼容的模型资产。脚本没有通用 GGUF 转 Strata pack 功能。

已有兼容的精简 MTP 包可以跳过第一条命令。对于支持的完整原生草稿包，脚本会去掉两张重复的表，保留专家文件，复制含 106,299 项的多语草稿词表。索引不匹配或输出目录已存在时会停止。

```powershell
python -B scripts/slim_mtp.py --source local/assets/mtp-full --vocab local/control/data/draft_vocab.bin --output local/assets/mtp-slim
New-Item -ItemType Directory -Force ./local | Out-Null
if (!(Test-Path ./local/assets.json)) { Copy-Item ./configs/assets.example.json ./local/assets.json }
```

对照[资产模板](configs/assets.example.json)编辑 `local/assets.json`。相对路径以该 JSON 所在目录为基准，也可用绝对路径。JSON 路径建议用正斜杠。下面的命令只生成配置并验证启动计划，不加载权重、不监听端口。

```powershell
python -B scripts/make_profile.py --assets local/assets.json --mode fence --output local/fence.json --plan
```

[P10 配置](configs/p10.json)使用 217,088 token（212K）上下文、4,480 个专家槽、K8V4、6,144 token 预填充分块、4 步草稿和 CPU 视觉。预设会尝试锁页 13 GiB，内存和显存预留参数均为 0，请先确认机器余量。若要试验 Join，将参数换为 `--mode join --output local/join.json`。生成的配置含私人路径，脚本拒绝覆盖已有文件。

## 3. 可选的本地运行

沿用示例的 Control 目录时，以下命令在前台启动服务，仅绑定本机回环地址。端口需与生成配置时一致。按 Ctrl+C 停止。

```powershell
$control = (Resolve-Path ./local/control).Path
$profileFile = (Resolve-Path ./local/fence.json).Path
& "$control/python/python.exe" -B "$control/strata.py" serve --config $profileFile --host 127.0.0.1 --port 18087 --parallel 1
```

当前 beta 面向单卡、单路串行请求。多 GPU、其他型号和完整 212K 长度尚未完成发布验证。回滚时停止测试实例，继续使用原来的程序和配置。

## 分享改动

构建目录、模型、运行配置、日志和提示词都应留在本地。分享时只提供脱敏数据和必要差异。发布前运行检查脚本并人工检查 `git diff --cached`，自动扫描无法识别所有隐私内容。

[MIT 许可证](LICENSE) · [上游署名和第三方资产](NOTICE.md)
