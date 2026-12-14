# CNL — Circuit Netlist Language

CNL 是一种面向 LLM 协作设计的轻量级硬件电路标记语言（源文件扩展名 `.cnl`），并配套提供两项工具：与嘉立创 EDA 专业版 Telesis（`.tel`）网表的双向转换及拓扑 Diff，以及 Web 可视化器。仓库还附带一个可直接安装到 Claude Code、Google Antigravity、OpenAI Codex 等 AI Agent 的技能包。

## 核心特性

- **紧凑的设计源文件**：不含原理图坐标和图形信息；支持阻容区间合并声明（`C1..C6`）、链式串联（`+3V3 -> R14 -> @NRST -> C25 -> GND`）和通道模板复用（`template` / `use`）。
- **分模块与多路复用**：用 `import` 拆分功能模块；既支持独立通道复用，也支持**多单元共享 IC 的引脚切片复用**（如 4 通道光耦、4 通道缓冲器）。
- **与嘉立创 EDA 专业版双向互通**：直接解析和导出 Telesis（`.tel`）网表，并支持**拓扑等价比对**：不依赖 `$3N1` 等自动网络名，容忍 `R/C/L/FB/F` 等无极性器件的 1、2 脚互换，可用 `--subset` 按模块局部校验。
- **自包含 Web 可视化**：一条命令即可将 `.cnl` 或 `.tel` 转换为零依赖的单文件 HTML，内含交互式模块拓扑图（点击即可高亮整条连通网络）、网络表、采购/核对双视图 BOM，以及 ERC 与设计备注面板。
- **零外部依赖**：仅使用 Python 3 标准库，开箱即用。

v0.3 改用具名模板绑定，移除了旧版的位置参数表；共享 IC 按单元绑定，例如 `OPTO=U1.CH1`。详见 [语言规范](docs/cnl-spec.md) 和 [完整示例](examples/smz_v5_modules_demo.cnl)。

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
# 整板比对：多余或缺失的器件、网络都会报告
python cnl.py diff design.cnl board.tel

# 局部比对：只核对设计中出现的位号，适合逐个模块验证
python cnl.py diff --subset module.cnl board.tel

# 将 EDA 导出的 .tel 反编译为精简的 cnl 源文件，供 LLM 审查
python cnl.py from-tel board.tel -o board.cnl [--pinmap pinmaps.cnl]

# 将 cnl 设计导出为标准 Telesis 网表
python cnl.py to-tel design.cnl -o design.tel
```

比对按物理引脚集合匹配网络，允许网络改名。差异类型及排查方法见 [网表核对指南](skill/cnl-hardware-design/references/telesis.md)。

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
| `diff [--subset] <design.cnl> <board.tel>` | 拓扑等价比对 |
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
├── src/cnl/                  # 核心 Python 包
│   ├── model.py                   # 数据模型与并查集
│   ├── parser.py                  # cnl v0.3 解析器
│   ├── context.py                 # 面向 Agent 的局部电路上下文
│   ├── erc.py                     # 电气规则检查（ERC）
│   ├── telesis.py                 # 嘉立创 .tel 互转与拓扑 Diff
│   ├── web.py                     # 单文件交互式 Web 可视化生成器
│   └── cli.py                     # 命令行入口
├── skill/cnl-hardware-design/     # 自包含的 AI Agent 技能包（见上文）
├── tools/sync_skill.py            # 将 CLI、规范和示例同步到技能包
├── tests/                         # 单元测试
└── examples/                      # 实战示例（含 4 路继电器 + 4 路光耦 DI 共享 IC 复用）
```
