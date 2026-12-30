# 图码直通 · B3 离线候选与复现记录

[方法复核](results.md) · [反例与对照](cases.md) · [下一轮协议草案](protocol.md) · [B2 原候选](../fw10-application/candidate.md#freeze)

**AV09 离线核验通过。** 本机候选沿用版本 0.1.1，用下表完整摘要区别 B2 与 B3。没有覆盖历史包，没有发布。AV10 的返工、开发、只读评测与读图效率均为 `NOT_RUN`。

<a id="freeze"></a>

## 1　候选身份

使用 B2 的 262 项公开文件清单建立隔离副本，四篇方法实际改动后，只替换 `inputs.json` 中相应摘要。其余 257 项逐字节保留，当前材料 27 项、审阅材料 3 项及原题保持原范围。工作区与封存副本原有的 11 项换行差异没有改写。工作区起点为 `d179c91740ce82196e7a3253ed0d52dde24ce928`，另含此前未提交的内容，因此不能仅按提交号复原 B2 或 B3。

| 产物或文件 | SHA-256 |
| --- | --- |
| 核心包 `schfirm-core-0.1.1.zip` | `6da876e97a03402e7bf6413bf7b4a1aac848883a63bf043403cb17c8970e93cc` |
| 独立包 `schfirm-skill-0.1.1.zip` | `461c7f22fb4bc9cedbb2bfff2eb0b34940bd6bda657f5c3bd4303a1fd0fbef39` |
| 核心包内 wheel | `d6c82a26d9eef2fcae0582acaf9d226a3049641a8452fab8e8a9cf84585c2ea6` |
| `skills/schfirm/SKILL.md` | `043bdc34ac626f7d8e7957504e1215268148b7c0c9f261882d874917a44ee6e2` |
| `skills/schfirm/references/firmware-design.md` | `55b97a76586b4f467383a58ad184a5b18386697df4ea6dd079e45890c11a61cb` |
| `skills/schfirm/references/schematic-analysis.md` | `cbd68892afd5696be7fa205be1f7889b2f5c888249a706e1c2b9b4d66de9a8de` |
| `skills/schfirm/references/verification.md` | `de591927a7aedba5ad72c987d15ef93ce616102a7790dda304eb09f0ce231b42` |
| `evals/contest/fixtures/inputs.json` | `fee19b4bf1f6fb5517048c41a6c95b74bbaab47f7e3a417172fbfff35b0580d4` |
| 公开输入清单 `source-candidate.json` | `9a2f4c7c85013663d2b8aef111588701e8f80988830d41c8cfe3bb9bb097bceb` |
| 定向回归 JUnit XML | `1cd9d6ae55ddb94c80f6e49f0de1dab2cac0464f8b2f6cf0d2ac56362fc4f7fc` |
| 默认回归 JUnit XML | `dab4cc66da7d1879a815804321764c7284bef90e9caa613bcf11231671fd0031` |
| 本机回归记录 `regression.json` | `26a33a0574338a13550e7cdc4d69cd85ebd589cf4268f9bc2995615c375e910c` |
| 本机包成员记录 `packages.json` | `ae6a3732751d5fa4f32397fa44b0b7d33113a5285284ca372da0338f7989c053` |
| 本机安装结果 `install/outcomes.json` | `95b86e1af2b8f36dea6cbb7d437b4ed613d9518a26bb8f88d434d1e035e7f13b` |

<a id="regression"></a>

## 2　逐项回归

| 检查 | 结果 | 条件 |
| --- | --- | --- |
| AV02–AV07 六批 | 每批 106 项通过 | 旧清单分别拒绝改动，同步后恢复通过。各批测试名与 B2 一致 |
| 默认公开集 | 333 通过，7 跳过，7 未选 | 340 项逐名及状态、跳过理由都与 B2 相同。上述 106 项是其子集 |
| Dock V2 | 配置、编译、ELF 检查通过 | STM32CubeF1 1.8.7，STM32CubeCLT 1.18.0 的 Arm GCC。Flash 9,156 B，RAM 静态 1,648 B |
| Ruff | 通过 | 覆盖 src、tests、evals/contest/bench |

旧构建日志和旧 IOC 各 1 项，依赖私有固件压缩包 5 项，均因公开副本不含该材料而跳过。7 项 `cubemx_e2e` 按默认策略未选。未启用实车 E2E。

**保留的失败记录。** 初始离线依赖缓存缺件，使用本机已有缓存补齐。AV02 早期定向运行将临时目录置于项目内，子测试继承配置而使 3 项输出断言失败。另一个临时目录中有 2 项模拟工具失败，改用仓库外较短的目录后 106 项全过。测试源码和断言没有修改。

全量副本首次同步时 wheel 读取被拒。初次 CMake 配置和第一次默认回归也遇到 Windows 启动工具失败，后者为 331 通过、2 失败。追踪定位到 `arm-none-eabi-size` 与 `arm-none-eabi-readelf` 的 Windows 错误 623。相同临时输入、相同路径的构建审计正例在本机环境通过。用同一份公开源码、锁定依赖与完整默认用例再跑，含 `test_r1_b1_p0_02_03_04_adversarial` 及 `test_dock_v2_elf` 均通过。以上没有把重试计作新增覆盖。

复验时先按[实施计划](../../../docs/superpowers/plans/2026-12-29-schfirm-ap10-autonomous-verification-implementation-plan.md#checks)准备独立的公开源码副本和打包副本。使用 Python 3.12.15 和锁文件，uv 及其子进程均离线，禁下载解释器，关闭 pytest 缓存。只在测试副本构建 Dock V2，再运行 Ruff 和默认 pytest。通过后对照 JUnit 的完整名称、状态与跳过原因。打包副本不复用构建目录。

<a id="packages"></a>

## 3　安装包和仓库外安装

- 核心包 37 项，独立 Skill 包 18 项。两包都校验了外部摘要、路径安全、CRC、`SHA256SUMS`、许可及完整成员集合。16 个 Skill 文件逐字节相同，含 9 份参考页、3 个原有只读脚本。与 B2 相比只改动四篇方法和有关清单。
- wheel 原样保留，16 条 `RECORD` 的成员、摘要和尺寸均已核对，10 个 Python 模块与内置清单等同源文件。独立包不含 wheel。核对未混入 SDK、私有固件、练习、答案、日志、构建目录、缓存或本机用户路径。另在一个副本仅改变 `verification.md`，两种打包方式均准确指出文件并拒绝出包。
- 在仓库外解包，按核心包 `INSTALL.md` 新建环境并离线安装 wheel。核对命令路径、模块位置、版本、依赖、帮助和两种 doctor 模式。Dock 原生资料为 37 个器件、176 针、165 已连、11 明确空网。改名有板图、无板图和两种紧凑查询均通过。缺网络字段时命令退出 0、状态 `BLOCKED`，缺页时退出 1、状态 `FAIL`。
- 安装后的资源检查在示例上为零冲突。BOOT0 配置证据缺失，保留 `CONDITIONAL_PASS`。独立包另用不含 CLI 和第三方库的 `python -I -B -S` 运行环境检查、正常与冲突 IOC、配置差分、只读快照。冲突例报告 9 项并返回 1，其余返回 0。输入和解包成员内容均未变化。

## 4　从摘要反查三项结论

1. [已证失败](results.md#production)可从 B2 CH 的 `05a8f8bbed4e` 前缀追到[最终镜像](../fw10-application/blind-evidence.md#delivery)及默认门控轨迹。首拍后读计数 30,000 次仍无第二拍。注入后能跑不能抵消这个失败。
2. [证据不足](results.md#production)可从 B2 Arm 的 40,383 条重探指令回查代理假设。预算单位为周期，仍缺含等待和抢占的最坏整拍证据。
3. [终版覆盖](results.md#rework)可从 B2 的 C6 追到 ST 调用 998。GD、CH 的 883 和 885 绑定旧制品，后续独立补验另列。完整摘要与逐帧内容保留在本机证据中。
