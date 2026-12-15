---
name: cnl-hardware-design
description: 使用 Circuit Netlist Language（CNL）编写或审阅 .cnl 电路、复用多通道模板、执行 ERC，在嘉立创 EDA 专业版 Telesis .tel 网表与 CNL 之间互转并核对拓扑，或生成离线交互式电路图。适用于明确涉及 CNL、cnl.py、.cnl 文件或 Telesis（.tel）网表的任务。Use for writing, reviewing or diffing CNL circuit netlists and JLCEDA/EasyEDA Pro Telesis netlists.
---

# CNL 电路设计与网表核对

开始前先确定输入文件和核对范围。保留现有设计的位号、网络名、引脚映射和模块边界。手写设计、EDA 导出网表和工具生成的派生文件要区分开，分别输出到不同路径。

## 技能内容

| 路径 | 用途 |
| --- | --- |
| `scripts/cnl.py` | 自带的命令行工具，仅依赖 Python 3 标准库 |
| [references/authoring.md](references/authoring.md) | 编写指南：最小示例、连接写法、模板与引脚映射 |
| [references/telesis.md](references/telesis.md) | Telesis 网表转换、比对与差异定位 |
| [references/spec.md](references/spec.md) | 完整语言规范与命令参考 |
| `examples/` | 4 路继电器 + 4 路共享光耦的完整示例及对应的 `.tel` 网表 |

## 运行命令

下文的 `scripts/cnl.py` 指本技能目录中的脚本。运行时用它的绝对路径，输入、输出文件则用用户工作区中的路径，不要把生成文件写进技能目录。

- `python` 指 Python 3。若该命令不存在或指向 Python 2，改用 `python3`（Windows 上也可用 `py -3`）。
- 先运行 `python scripts/cnl.py --help` 确认工具可用。若用户的工作区自带更新版本的 `cnl.py`，以工作区版本为准。
- 无法执行命令时仍可进行静态审阅，但要说明哪些结论尚未经过执行验证。

## 按任务选择操作

### 理解现有电路

优先用 `context` 按问题范围读取电路，每次只选一个范围，直接查询原始 `.cnl` 源文件或 TEL。

```bash
python scripts/cnl.py context board.cnl --instance di1
python scripts/cnl.py context board.cnl --block Relays
python scripts/cnl.py context board.tel --part Q2
python scripts/cnl.py context board.tel --net K1_GATE
```

- 从位号或通道入手。实例名有歧义时写全，如 `--instance Digital_Inputs.di1`。TEL 不含模板和模块信息，只能按位号或网络名查询。
- 用 `PARTS` 查看器件的值、角色、封装和备注，用 `INTENT` 阅读作者标注的连接链，用 `NETS` 核实同一网络的端点。注意链上串联器件的两端通常属于不同网络。对 TEL 保留原始物理脚号；缺少依据时不要推测设计意图。
- `Q2.G[1]` 表示语义脚 G 对应 1 脚，`U1.7[CH1.A]` 表示 7 脚属于单元 CH1 的 A 端。局部查询会折叠电源网络，需要核对全部端点时用 `--net`；网络名含 `$` 时，在 bash 或 PowerShell 中用单引号括起。
- 修改应落在板级源文件和模板上。用连接标签记录有依据的功能，例如 `栅极驱动: GATE -> Rg -> Q.G`。修改后复查目标通道和共享器件，再运行 ERC。

### 编写或修改 CNL 源文件

需要语法、通道复用或共享 IC 引脚的示例时，阅读 [编写指南](references/authoring.md)；完整语法见 [语言规范](references/spec.md)。

1. 根据接口、供电和参考地确定网络边界。依据器件资料或现有网表核实物理脚号。尚未确定的型号、阻值或脚号要标注“待确认”。
2. 编辑源文件。修改被导入的模块后，应检查实际实例化它的板级入口文件；只检查模板文件可能得到零器件、零网络的结果。
3. 运行 `python scripts/cnl.py check board.cnl`，核对器件数、网络数和模板展开后的通道数。逐条处理解析错误、未声明器件、电源轨短接，以及单引脚网络和未连接器件警告。只把真实的对外接口声明为 `ports`。
4. 按任务需要导出网表、做比对或生成 HTML。ERC 不检查额定值、电压兼容性、极性、隔离距离或 PCB 布局；审查这些问题时，列出相关位号、引脚、资料依据以及仍缺少的条件。

### 审阅、转换或比对 Telesis 网表

需要核对现有 EDA 设计时，阅读 [网表核对指南](references/telesis.md)。已有手写 CNL 源文件和目标 TEL 时直接比对，保持两份输入相互独立。若 EDA 可能重编位号，即使两份清单相同，也用 `diff --match-refs` 按连接核对。对称通道有歧义时，依据独立记录指定配对。只需要看图时直接使用 TEL。

### 生成或查看拓扑图

```bash
python scripts/cnl.py web board.cnl -o board-design.html
python scripts/cnl.py web board.tel -o board-eda.html
```

根据输入选择其中一条命令，并提供生成的单文件 HTML 路径。电路修改后需重新生成。生成成功只代表导出完成；报告交互验证结果时，要说明实际打开并检查了哪些场景。

- 从模块或通道进入，搜索位号、型号或网络名。没有模块划分的网表可按位号前缀筛选。
- 中间的节点代表网络。以网络名和引脚列表为准核实连接：颜色可能重复使用，线条交叉不代表相连，电源和地的连线默认隐藏。
- 遇到 `↗`、跨模块网络或筛选后端点不全时，打开网络详情并选择“单独查看整条网络”，对照全部相连引脚，尤其留意共享 IC 的其他通道。从网络表和器件清单也能进入详情。

## 交付结果

根据任务说明修改或审阅了哪些文件、实际运行了哪些命令，以及得出的结论。将 ERC、拓扑匹配、器件值核对和人工审查的结果分开陈述。发现问题时，列出具体的“位号.脚号”、期望连接、实际连接和修正建议。无法从网表判断的事项单独列出。
