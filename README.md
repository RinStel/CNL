# CNL — Circuit Netlist Language

CNL 用文本描述器件、引脚、供电和信号连接，便于人和 AI Agent 一起编写、审阅电路。工具链只依赖 Python 3 标准库，支持嘉立创 EDA 专业版导出的 Telesis 网表（`.tel`）。

## 按任务选择工具

| 任务 | 入口 | 结果 |
| --- | --- | --- |
| 编写多路电路 | [CNL 语法](docs/cnl-spec.md) | 用模板复用电路，按名称绑定器件，用 `unit` 指定共享 IC 的各路引脚 |
| 检查设计 | `check` | 解析错误、供电轨短接、单引脚网络和未连接器件 |
| 理解局部连接 | `context` | 按器件、网络、模块或通道展开，分开显示作者意图和实际连接 |
| 转换工程网表 | `from-tel`、`to-tel` | 在 CNL 与 Telesis 之间转换器件和网络 |
| 核对设计与工程 | `diff` | 整板或子集比对，支持网名变化、位号重编和等价器件组 |
| 交互审阅 | [Web 示例](examples/smz_v5_modules_demo.html) | 单文件离线拓扑图、网络表、BOM、ERC 和设计备注 |
| 配合 AI Agent 使用 | [自包含 Skill](skill/cnl-hardware-design/SKILL.md) | 内置 CLI、语言规范、操作指南和示例 |

v0.3 使用具名模板绑定，例如 `OPTO=U1.CH1`。旧版位置参数表已移除，完整写法见[板级示例](examples/smz_v5_modules_demo.cnl)。

## 快速开始

只需 Python 3，无需安装任何依赖。在仓库根目录下运行：

```bash
# 解析示例并运行 ERC
python cnl.py check examples/smz_v5_modules_demo.cnl

# 生成交互式 Web 可视化页面（用浏览器直接打开）
python cnl.py web examples/smz_v5_modules_demo.cnl -o examples/smz_v5_modules_demo.html

# 与嘉立创 EDA 专业版导出的 .tel 网表做拓扑 Diff
python cnl.py diff --subset examples/smz_v5_modules_demo.cnl examples/sample_board.tel
```

若系统中的 `python` 不是 Python 3，请改用 `python3`（Windows 上也可用 `py -3`）。

## 使用指南

### 1. 编写电路

下面是一个最小的双路输入电路，保存为 `demo.cnl`：

```text
board DualInput "双路输入拓扑示例"

rails:
  GND { gnd }
ports: IN1, IN2

template Input(IN, OPTO):
  parts:
    Rin = 1k [R0603]
  net:
    输入限流: IN -> Rin -> OPTO.A~K -> GND

block Inputs "双路输入":
  parts:
    U1 = DEMO_DUAL [DEMO4]
  unit U1.CH1: A=1 K=2
  unit U1.CH2: A=3 K=4
  use Input ch1:
    IN=IN1 OPTO=U1.CH1 Rin=R1
  use Input ch2:
    IN=IN2 OPTO=U1.CH2 Rin=R2
```

- `rails` 声明电源轨与参考地，`ports` 声明对外接口。
- `template` 描述一路通道，`use` 把它实例化并将器件角色（`Rin`）绑定到真实位号（`R1`、`R2`）。
- `unit` 把共享 IC 的引脚切成单元（`CH1`、`CH2`），各通道分别使用。

完整语法见 [语言规范](docs/cnl-spec.md)，更多写法见 [编写指南](skill/cnl-hardware-design/references/authoring.md)。

### 2. 检查设计

```bash
python cnl.py check demo.cnl
```

输出器件数、网络数、模块数和模板数，并逐条列出 ERC 错误（如电源轨短接、未声明器件）和警告（如单引脚网络、未连接器件）。上例应得到 3 个器件、5 条网络。存在错误时返回非零退出码，可直接用于 CI。

### 3. 按范围查询电路

```bash
python cnl.py context examples/smz_v5_modules_demo.cnl --part Q2
python cnl.py context examples/smz_v5_modules_demo.cnl --instance di1
python cnl.py context examples/smz_v5_modules_demo.cnl --block Relays -o relays.txt
python cnl.py context examples/sample_board.tel --net K1_GATE
```

`--part`、`--instance`、`--block`、`--net` 四选一，省略时输出整板。以查询 Q2 为例，可以同时看到设计者标注的连接链 `栅极驱动: K1_GATE -> R38 -> Q2.G`、R38 的规格与用途，以及解析后实际处于同一网络的引脚 `Q2.G[1], R38.2, R41.1`，其中方括号内的 1 是物理脚号。直接查询 TEL 时保留原始脚号，不推断引脚功能。

这种按需展开的文本很适合直接粘贴给 LLM，避免一次喂入整板网表。

### 4. 与嘉立创 EDA 网表互转和比对

```bash
# 从工程导入，保留原始设计文件
python cnl.py from-tel board.tel -o board-imported.cnl

# 从 CNL 导出
python cnl.py to-tel design.cnl -o design-exported.tel
```

**先选比对范围，再选位号规则。** 默认核对整板。只完成部分模块时加 `--subset`，此时模块外端点不参与最终核对。两种范围都允许网络改名。

| 位号情况 | 选项 |
| --- | --- |
| 位号由设计沿用，要检查指定器件的接线 | 默认按位号核对 |
| 可能重新编号，包括位号清单完全相同但器件互换 | `--match-refs` 按连接推断，同名位号没有优先权 |
| 已从原理图或重编号记录确认部分对应 | 用 `--map-ref Q2=Q102` 固定 CNL → TEL 配对，可重复指定 |
| 需要对照两边的网名 | `--show-mapping` 输出匹配成功的网络 |

以下命令使用仓库样本。第一条验证整板反编译的拓扑一致性。第二条只核对继电器与数字输入模块，明确指定三路已知对应，消除重复通道的歧义。

```bash
python cnl.py diff examples/smz_v5_decompiled.cnl examples/sample_board.tel --match-refs --show-mapping
python cnl.py diff examples/smz_v5_modules_demo.cnl examples/sample_board.tel --subset --match-refs --map-ref Q3=Q3 --map-ref Q4=Q4 --map-ref Q5=Q5
```

- `REF MAP` 给出位号变化，`NET MAP` 给出网络对应，方向均为 CNL → TEL。
- `REF GROUP` 表示可按组核对的器件，例如规格相同、端点完全相同的并联电容。单件身份仍未知。
- `REF AMBIGUOUS` 表示仍有多个候选。核实后用 `--map-ref` 补充对应关系，再执行比对。
- `PASS` 表示当前范围的拓扑匹配。器件值差异会单独警告，缺失数值会报告跳过数量。封装、极性和采购编号仍需核实。

比对只在 R、C、L、FB、F 类器件的 1、2 脚分别接入两个网络时忽略端子顺序。四脚滤波器等多端器件按脚号核对。详见[网表核对指南](skill/cnl-hardware-design/references/telesis.md)。

### 5. 生成并浏览拓扑图

```bash
python cnl.py web board.cnl -o board.html   # 也支持 .tel 输入
```

直接打开 [示例页面](examples/smz_v5_modules_demo.html) 即可离线查看。左侧可按模块、通道筛选；未划分模块的网表可按位号前缀筛选。

- 中间的彩色节点代表网络：连到同一节点的连线互通，线条交叉处不表示连接。器件和引脚按连接关系排列，实际引脚编号可在详情中核对。
- 电源和地的连线默认隐藏，但保留网络名。跨组、过长或超出筛选范围的连接以 `↗` 标记。悬停可追踪连线，点击引脚、连线或网络节点可查看详情。
- 在网络详情中选择“单独查看整条网络”，可跨模块查看所有相连引脚，点击“返回”恢复原视图。器件详情中的“在拓扑图中定位”会清除筛选并跳转到该器件。
- 滚轮上下浏览，按住 Ctrl 或 ⌘ 滚动可缩放，拖动画布可平移，按 Esc 清除高亮并关闭详情。

### 命令一览

| 命令 | 作用 |
| --- | --- |
| `check <file.cnl>` | 解析并执行 ERC |
| `context <file> [--part \| --instance \| --block \| --net <名称>] [-o out]` | 按范围展开电路为可读文本（支持 `.cnl` 与 `.tel`） |
| `diff [--subset] [--match-refs] [--map-ref A=B] [--show-mapping] <design.cnl> <board.tel>` | 拓扑等价比对 |
| `from-tel <board.tel> -o <out.cnl> [--pinmap <file>]` | 将 Telesis 网表反编译为 cnl |
| `to-tel <design.cnl> -o <out.tel>` | 导出 Telesis 网表 |
| `web <file> -o <out.html>` | 生成单文件交互式拓扑图（支持 `.cnl` 与 `.tel`） |

每个命令都可加 `--help` 查看完整参数。

## AI Agent 技能

[skill/cnl-hardware-design](skill/cnl-hardware-design/SKILL.md) 是一个遵循开放 [Agent Skills](https://agentskills.io) 格式的技能包（`SKILL.md` + YAML 头部的 `name`、`description`），用于让 AI Agent 编写和审阅 cnl 电路、执行 ERC、比对 Telesis 网表并生成拓扑图。

技能包是**自包含**的，复制到任何位置都能独立运行：

```text
cnl-hardware-design/
├── SKILL.md              # Agent 工作流与任务入口
├── references/           # 编写指南、网表核对指南、完整语言规范
├── scripts/              # 自带的 CLI（cnl.py 与 src/cnl/ 的副本）
├── examples/             # 完整示例与对应的 .tel 网表
└── agents/openai.yaml    # 可选：Codex 界面展示信息，其他 Agent 会忽略
```

### 安装

将整个 `cnl-hardware-design/` 目录复制到所用 Agent 的技能目录。目录名须与 `SKILL.md` 中的 `name` 保持一致。

| Agent | 项目级（随项目仓库共享） | 个人级（所有项目可用） | 手动调用 |
| --- | --- | --- | --- |
| Claude Code | `.claude/skills/` | `~/.claude/skills/` | `/cnl-hardware-design` |
| Google Antigravity | `.agents/skills/` | `~/.gemini/config/skills/` | `/cnl-hardware-design` |
| OpenAI Codex | `.agents/skills/` | `~/.codex/skills/` | `$cnl-hardware-design` |

以安装到 Claude Code 个人目录为例（其他 Agent 只需替换目标路径）：

```bash
# macOS / Linux / Git Bash
mkdir -p ~/.claude/skills
cp -r skill/cnl-hardware-design ~/.claude/skills/
```

```powershell
# Windows PowerShell
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse -Force skill\cnl-hardware-design "$HOME\.claude\skills\"
```

安装到项目级目录时，将目标换成该项目根目录下的 `.claude/skills/` 或 `.agents/skills/`，并把技能随项目一起提交，团队成员即可共享。

### 验证安装

1. 确认自带的 CLI 可以运行：

   ```bash
   python ~/.claude/skills/cnl-hardware-design/scripts/cnl.py check ~/.claude/skills/cnl-hardware-design/examples/smz_v5_modules_demo.cnl
   ```

2. 重新打开 Agent 会话（Antigravity CLI 可在当前会话中运行 `/skills reload`），输入 `/` 时应能在菜单中看到 `cnl-hardware-design`。

### 使用

Agent 会根据 `description` 自动判断何时启用技能；也可以在提示中点名，或用上表的命令手动调用。例如（Codex 将 `/` 换成 `$`）：

> 用 /cnl-hardware-design 检查 examples/smz_v5_modules_demo.cnl，与 examples/sample_board.tel 做子集比对，报告拓扑差异和跳过数值核对的器件数量，并生成离线拓扑图。

### 更新

拉取本仓库的新版本后，重新复制技能目录覆盖旧版本即可。

## 开发

```bash
python -m unittest discover -s tests   # 运行全部测试
python tools/sync_skill.py             # 同步技能包中的副本
```

技能包中的 `scripts/`、`examples/` 和 `references/spec.md` 是 `cnl.py`、`src/cnl/`、`examples/` 与 `docs/cnl-spec.md` 的副本。修改这些源文件后，须运行 `python tools/sync_skill.py` 同步；若忘记同步，`tests/test_skill_bundle.py` 会失败（也可用 `--check` 单独检查）。

## 目录结构

```text
cnl/
├── cnl.py                         # CLI 根入口
├── docs/
│   └── cnl-spec.md                # cnl v0.3 完整语言规范
├── src/cnl/                       # 核心 Python 包
│   ├── model.py                   # 数据模型与并查集
│   ├── parser.py                  # cnl v0.3 解析器
│   ├── context.py                 # 面向 Agent 的局部电路上下文
│   ├── erc.py                     # 电气规则检查（ERC）
│   ├── refmatch.py                # 位号推断与等价组识别
│   ├── telesis.py                 # 嘉立创 .tel 互转与拓扑 Diff
│   ├── web.py                     # 单文件交互式 Web 可视化生成器
│   └── cli.py                     # 命令行入口
├── skill/cnl-hardware-design/     # 自包含的 AI Agent 技能包（见上文）
├── tools/sync_skill.py            # 将 CLI、规范和示例同步到技能包
├── tests/                         # 单元测试
└── examples/                      # 实战示例（含 4 路继电器 + 4 路光耦 DI 共享 IC 复用）
```
