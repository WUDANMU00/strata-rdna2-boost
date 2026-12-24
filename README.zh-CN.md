# Strata RDNA2 Boost

**v0.2.0** · Windows x64 · 单卡 RX 6900 XT 16 GiB · HIP gfx1030 · [English](README.md)

## 致谢与上游来源

**[Vop3p/dual-6900xt-flash-next-tuning](https://github.com/Vop3p/dual-6900xt-flash-next-tuning)** 的工作是本仓预填充大幅提速的核心基础。感谢 Vop3p 贡献 RDNA2 Prompt Attention（模式 8）、Dense INT8（Split-K / QV3 / UPMIX / ROT / F32O）、K-quant INT8 专家内核与 Q4_K down 下投影、`fused_gr` / GDN / HC 调优、MTP 批量预填与 KV 构建，以及专家拷贝事件合并。

本仓 [`11-vop3p-0018-v0240.patch`](patches/11-vop3p-0018-v0240.patch) 将 Vop3p 的 [`patches/strata/0018-v0238-production-2x6900xt.patch`](https://github.com/Vop3p/dual-6900xt-flash-next-tuning/blob/main/patches/strata/0018-v0238-production-2x6900xt.patch) 移植并适配到 Strata v0.2.40。© 2026 Vop3p · [Vop3p MIT License](licenses/Vop3p-LICENSE-MIT.txt)。

**[Niko1221/Strata](https://github.com/Niko1221/Strata) v0.2.40** 提供引擎和 HIP 调优工具，沿用原 [MIT 许可证](LICENSE)。本仓为独立社区补丁集，与上游及 Vop3p 无隶属关系。详见[第三方声明](NOTICE.md)。

## 两档如何选

单卡 RX 6900 XT 搭配 Abiray Qwen4-35B-A3B GSQ-RCO Q4_K_S，P11 在 4K 和 16K 输入下的预填速度为 **2,325 → 3,138 tok/s**，32K 和 64K 均超过 3,120 tok/s。下表来自另一组八场景 ABBA 正反序测试，吞吐按两轮合计计算，可用内存取两轮均值。

| 预设 | 预填 tok/s | 解码 tok/s | 草稿接受率 | 加载后可用内存 | 每套 HTTP 耗时 |
|---|---:|---:|---:|---:|---:|
| P11 | 2,927.03 | 140.65 | 68.62% | 2.39 GiB | 64.31 s |
| P14 C0+E2b | 2,869.66 | 143.16 | 69.76% | 7.21 GiB | 64.81 s |

- [P11](configs/p11.json) 适合优先考虑预填速度和加载时间的用户，也适合作为本机对照。
- [P14 C0+E2b](configs/p14-c0-e2b.json) 适合需要给其他应用留内存的用户，是配置生成器的默认档。加载后**多出 4.81 GiB 可用内存**，解码 +1.78%，接受率 +1.14 个百分点，预填 −1.96%。加载增加 3.22 秒，中文与 65K 解码均慢约 5%。

两个预设共用本版 Wave 2 构建。历史对照使用原 P11 程序与 Wave 2 候选程序。C0 单开在中文与长文上有退化，不推荐单用。详见[消融、分项代价与 P9/P10 历史实测](docs/benchmarks.md)。

## 1. 离线构建

准备 64 位 PowerShell 7、Python 3.11+、Git、CMake、Ninja、MSVC x64 生成工具和带 `rc.exe` 的 Windows SDK。另需解压好的 AMD TheRock SDK，包含 HIP、hipBLAS、rocBLAS、LLVM 和 gfx1030 设备库。SDK 和构建目录建议使用较短、无空格的纯 ASCII 路径。

在仓库根目录执行。将 Strata [v0.2.40](https://github.com/Niko1221/Strata/commit/715c2c3b1d19d4b87b1a930e20a3286d25765d11) 干净源码 ZIP 放在 `local/upstream.zip`，SDK 放在 `local/rocm`。也可把 `-Upstream` 指向包含 `engine/` 的源码根目录。构建无需模型权重。

```powershell
$work = Join-Path $PWD 'out'
$rocm = (Resolve-Path ./local/rocm).Path
pwsh -NoProfile -File ./scripts/build.ps1 -Upstream ./local/upstream.zip -Rocm $rocm -WorkDir $work -Jobs 2
pwsh -NoProfile -File ./scripts/build.ps1 -GuardOnly -Rocm $rocm -WorkDir $work
python -B -m unittest discover -s tests -v
python -B scripts/check_release.py
```

脚本校验输入，应用补丁，恢复 HIP 工具，编译 `out/gfx1030/strata.exe` 并检查命令行启动。若只复现源码，运行 `python -B scripts/prepare.py --upstream local/upstream.zip --destination out/source`。准备源码后再用同一工作目录运行 `-GuardOnly`。故障注入会打印预期错误，请确认出现 `PASS mode=1` 和 `PASS mode=2`。详见[补丁机制与校验方法](docs/patches.md)。

## 2. 配置 Control 0.1.92

自行准备 Windows 版 Strata Control 及其内置 Python、配套原生 pack 与 tokenizer、40 层 Q4_K_S 主干、PLE GGUF、40×256 专家排序文件、含 `multilingual.bin` 的精简 MTP 包、CPU 视觉程序和 BF16 投影权重。可选的[草稿精简工具](scripts/slim_mtp.py)只支持指定原生布局，无法直接转换通用 GGUF。

```powershell
New-Item -ItemType Directory -Force ./local | Out-Null
if (!(Test-Path ./local/assets.json)) { Copy-Item ./configs/assets.example.json ./local/assets.json }
```

编辑私有的 `local/assets.json`，参照[示例](configs/assets.example.json)填写相对该文件的路径。若更改 `$work`，同步修改 `engine`。每次生成请使用新文件名，配置含本机路径。以下命令只校验启动计划，不绑定端口或加载模型。

```powershell
python -B scripts/make_profile.py --assets local/assets.json --preset p11 --output local/p11.json --plan
python -B scripts/make_profile.py --assets local/assets.json --preset p14-c0-e2b --output local/p14.json --plan
```

两档均设置 217,088 上下文、16,384 预填块、16,384 显存常驻 INT8 KV、四步草稿和 0.5 概率阈值。专家预算 5,791 在该模型上实测对应 6,144 槽。P14 另加 `--resident-experts` 及[五项环境变量](docs/patches.md)。

## 3. 启动本机单实例

若使用 P11，将下方 `p14.json` 换成 `p11.json`。配置和命令行端口须一致。两档模型名分别为 `qwen4-rdna2-boost-p11` 和 `qwen4-rdna2-boost-p14-c0-e2b`。

```powershell
$control = (Resolve-Path ./local/control).Path
$profileFile = (Resolve-Path ./local/p14.json).Path
& "$control/python/python.exe" -B "$control/strata.py" serve --config $profileFile --host 127.0.0.1 --port 18087 --parallel 1
```

切换前用 Ctrl+C 停止进程。保留旧程序和配置以便回退。

## 风险与限制

两档的内存和显存预留均为零。对照中 SSD 专家回退与 GPU 重置均为零，但三组在 B 轮建图后的显存预算余量均曾为 0 MiB。请监控内存压力。Windows HIP 可能对大预填块发出警告。两档启用原生 MTP，关闭旧 P10 守护。历史草稿事件曾超时并导致请求中断。两轮测试无法证明输出质量、长期稳定性、满上下文速度或其他显卡兼容性。请勿提交私有配置、日志、提示词或程序。
