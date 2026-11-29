# 验证范围

## v0.11.0 English Edition (2026-11-30)

Current-version interactive acceptance passed on Windows / Maya 2024 / Python 3.10.8 /
Maya USD 0.22.0 / USD SDK 0.22.11. The additive test is
`tests/maya/test_interactive.py`; its local report is `.test-results/english2024/interactive.json`.

- Simple importer, options, file-picker titles, placeholders, status/error messages,
  Advanced Tools tabs and inspection were checked for English text.
- Standard Surface and preview Phong each imported two meshes, two materials and
  eight independent file nodes. sRGB/Raw, normal connections, Undo/Redo and four
  manual overrides passed. Missing textures/USDs were rejected with English messages.
- Existing nodes, selection, scene filename/modified flag and source USD contents
  were preserved. Test imports were undone and the English window was left open.
- English screenshots were regenerated from the actual Maya 2024 window.
- The working session retained the already-authorized v0.10.0 Undo plugin. Its command
  implementation is unchanged apart from the packaged version string; it was not
  unloaded while carrying Undo history. A fresh v0.11.0 plugin load was not tested.

The release builder validates this report against current runtime module hashes and
stores it as **interactive** evidence separately from standalone suites. The older
v0.10.0 Maya 2023/full-workflow reports are historical, not v0.11.0 acceptance.
Maya 2024 isolated recovery, save/reopen and the Unreal editor were not re-tested.
Maya's own dialogs, external report content and third-party errors keep their original language.

## v0.10.0 Maya 2024 适配（2026-11-30）

已修复仅允许 Maya 2023 的版本检查，允许 2023 / 2024 及其点更新，界面显示实际年份。
本机 Maya 2024 的运行时确认为 Python 3.10.8、Maya USD 0.22.0、USD SDK 0.22.11。

2026-11-30，在已打开的 Maya 2024 交互会话中通过以下测试：

- 简易窗口按钮导入两个合成网格，自动生成 Standard Surface 和 Phong 预览材质。
- 每个材质有 Base Color、Metallic、Roughness、Normal 四个独立 file 节点；
  图片存在、颜色空间为 sRGB / Raw，法线连接到 normalCamera。
- 两种材质均通过完整撤销／重做／再撤销，原有依赖节点集合保留。
- 外部古董相机资源：两个网格、两个材质、八个 file 节点、20,066 三角形；
  两种目标材质均成功，导入高度为 159.999996cm，对应样例约定的 160cm。
  这是样例的测试尺寸，不是对真实相机物理尺寸的测量。
- UI 手动指定四张贴图，仅作用于选择的材质；两台合成静态摄影机成功导入。
- 无效输入被拒绝，源 USD 内容哈希和原场景节点不变，未重置或保存工作场景。

本机详细报告为忽略目录 `.test-results/maya2024-live/interactive.json` 和 `assets.json`；
包含运行环境、断言结果及运行模块哈希。测试通过 Maya 命令输入栏执行，不依赖命令端口。
用户亲自允许首次加载撤销插件后测试继续；工具窗口已保持打开。

2024 独立测试在 `maya.standalone.initialize` 内、导入工具代码前发生访问冲突：
Windows 报告 `mayaLib0.dll`、退出码 `0xC0000005`。创建 Qt 应用和独立配置目录后
仍然如此；批处理入口也未成功。这与上述交互导入成功是分开的结果，
因此不把初始化问题写成插件转换失败，也不宣称 2024 全部功能通过。

2023 的独立 PBR 和完整工作流测试通过；最终打包以当前源码哈希匹配报告为准。
18 个纯 Python 测试通过。2024 的保存重开和独立兼容读取仍未验收。

## 本次仓库整理

v0.9.2 基于已在实际工作会话修复空网格导入的 v0.9.1 整理。
主要改变是统一格式、独立项目结构、可移植测试／打包、文档与合成示例入口。
运行时不要求连接 ChatGPT 或 MCP。

测试结果以实际生成的报告和 GitHub Actions 状态为准。CI 仅运行纯 Python
检查和打包，不拥有 Maya 或 Unreal，因此不会声称在云端执行过 DCC 验收。

2026-11-21，本次整理目录已经重新通过：15 个纯 Python 单元测试、Black 格式与
仓库可分享检查；独立 Maya 2023 的完整 PBR／缓存／位深／绑定测试，以及简易 UI、
四通道手动替换、Phong 数值、缺图修复、相机、兼容子进程、撤销重做和保存重开。
新的测试仅依赖本仓库合成资源，不需要下载模型或历史本机报告。

## 已有真实会话证据

v0.9.1 曾在原先报错的 Windows Maya 2023 会话验证：

- 正常检查能读到 Mesh，而原生导入只创建空层级；简单网格与茶碗同样受影响。
- 兼容读取后，Standard Surface 和 Phong 均导入古董相机的两个网格、两个材质、
  八个独立 file 节点。
- 测试高度约 160cm，四通道存在，撤销／重做通过，原有节点保留。

这些是已有版本的真实会话记录，不替代 v0.9.2 的重新验收。
测试当时未证明异常状态的最初触发原因，未作与 Unreal 的最终渲染等价比较。

## 仓库可复现的验收层级

| 检查 | 如何运行 | 能证明什么 |
| --- | --- | --- |
| 单元测试 | `python -m unittest discover -s tests/unit` | 数学、策略、清单与路径边界 |
| 格式／仓库检查 | Black 与 `scripts/check_repository.py` | 格式、语法、链接、可分享目录 |
| Maya 集成 | `scripts/run_maya_tests.py --mayapy ...` | 实际材质、几何、UI、回滚、Undo、独立读取 |
| 发布哈希 | `scripts/build_release.py --validation-dir ...` | 报告针对当前运行模块 |
| 解压运行 | 对最终 ZIP 的独立安装目录运行工作流测试 | 发布附件依赖闭合 |

生成的完整日志、临时 Maya 文件和本机路径保留在忽略目录。
发布 ZIP 仅包含过滤后的宿主环境、验收标志和相对文件哈希。

## 已知限制

完整独立套件验收为 Windows / Maya 2023 / Maya USD 0.16.0；Maya 2024 的交互验收
范围见本文开头，未验收的宿主版本和 Linux CI 不标记为 Maya 支持。
Unreal 导出器继承本机 UE 5.8.4 的 v0.5.0 验收，本次仅整理
格式和项目结构，未新增 UE 导出功能。

Phong 是预览近似。兼容读取会增加启动时间，可能展开实例。像素提取校验与
节点连接校验不保证任意生产材质、灯光、环境、色彩管理下的外观等价。
