# Notices · 署名与许可

## Strata

[Niko1221/Strata v0.2.40](https://github.com/Niko1221/Strata/releases/tag/v0.2.40) supplies the engine baseline and the two HIP tuning tools. Copyright (c) 2026 Niko1221 and the Strata contributors. See the original [MIT license](LICENSE). The archived v0.1.0-beta series used [unixyo/Strata at ae1efb1](https://github.com/unixyo/Strata/tree/ae1efb1629aeaaace905b3eb56e86ce36c975434) (MIT).

本版基于 Niko1221/Strata v0.2.40 及同版 HIP 调优工具。旧版 v0.1.0-beta 的基线为 unixyo/Strata 的 `ae1efb1`，两者均采用 MIT 许可。

## Vop3p

**[Vop3p/dual-6900xt-flash-next-tuning](https://github.com/Vop3p/dual-6900xt-flash-next-tuning)** · Copyright (c) 2026 Vop3p. Patch 11 adapts `patches/strata/0018-v0238-production-2x6900xt.patch`. Vop3p licenses the patches and benchmark code under MIT. Keep the [Vop3p MIT License](licenses/Vop3p-LICENSE-MIT.txt) with copies.

Vop3p's README, documentation, images, charts and `bench/results/` data are licensed under CC BY-NC 4.0. They are excluded from this MIT distribution. Both CSVs here contain local measurements only.

补丁 11 移植了 Vop3p 的 MIT 许可代码。Vop3p 的 README、文档、图片、图表和 `bench/results/` 数据采用 CC BY-NC 4.0，不包含在此 MIT 仓库内。两份 CSV 均来自本地实测。

## Additional terms and scope · 其他许可与范围

Patch 11 retains `engine/src/prefill/LICENSE.unixyo-int8-gemm` for the INT8 GEMM code. Preserve it and the notices in the upstream source when redistributing derived work.

补丁保留上述 INT8 GEMM 许可。分发衍生版本时请同时保留上游源码中的许可声明。

This independent community project has no affiliation with Niko1221, Strata or Vop3p. No models, weights, executables, Strata Control or SDKs are bundled. Obtain those separately under their own terms.

本项目为独立社区补丁集，与 Niko1221、Strata 及 Vop3p 无隶属关系。模型、权重、可执行文件、Control 和 SDK 均需自行获取。
