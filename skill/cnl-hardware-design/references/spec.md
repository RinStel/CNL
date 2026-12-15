# cnl（Circuit Netlist Language）v0.3 语言规范

> cnl 是面向 LLM 优化的轻量级硬件电路标记语言：语义密度高、Token 消耗低，支持分模块与多路复用（含多单元共享 IC 的引脚切片），可与嘉立创 EDA 专业版 Telesis（`.tel`）网表双向转换并做拓扑 Diff，还内置自包含的交互式 Web 可视化工具。

---

## 1. 设计原则

1. **语义优先，去图形化**：只描述电源域、器件、功能模块、连接拓扑和设计约束，完全不含坐标、线框、UUID 等图形信息。
2. **位号显式，可双向校验**：不提供隐式自动生成器件的语法糖。每个物理器件都有明确的位号（或通过 `use` 具名绑定到真实位号），以便与 EDA 网表逐脚精确比对。
3. **语义引脚与物理脚号解耦**：有可靠映射时，优先写语义引脚名（如 `U5.PA9`、`Q2.G`、`LED1.A`），物理脚号交由 `pinmap` 或 `unit` 管理。
4. **分模块与多路复用**：用 `import` 拆分模块文件，用 `template` + `use` 批量实例化同构通道，并支持将多单元共享 IC 的引脚切片作为参数传入（如 4 通道光耦、4 通道缓冲器）。

---

## 2. 词法与顶层关键字

- 编码：UTF-8；以 **2 空格缩进** 划分代码块。
- 注释：从 `#` 到行尾为注释；器件行中形如 `#C12345` 的立创商城编号会被保留。
- 顶层关键字共 9 个：
  `board`、`import`、`rails`、`ports`、`parts`、`pinmap`、`template`、`unit`、`block`

---

## 3. 语法详述

### 3.1 板级声明与模块导入

```text
board S1_WorkstationControl_V6 "工位控制主控板"

import "modules/relay_ch.cnl"
import "modules/di_ch.cnl"
```

### 3.2 电源轨 `rails` 与外部端口 `ports`

```text
rails:
  +24V      { V: 24V,  I: 2A }
  +3V3_AUX  { V: 3.3V }
  GND       { gnd }

ports: K1_GATE..K4_GATE, DI1..DI4, DI1_MCU..DI4_MCU
```

- `rails:` 声明供电轨和参考地，供 LLM 审查电压域、ERC 检测短路，以及 Web 可视化按电源着色。
- `ports:` 声明模块的对外接口网络，可写在顶层或 `block:` 内。单独校验某个模块时，已声明为 `ports` 的单端网络不会触发悬空警告。

### 3.3 器件声明 `parts`

可逐个声明，也可用逗号列表或连续编号区间合并声明：

```text
parts:
  U1           = EL3H7-G-4CH [SO-16] #C12345 "4通道光耦"
  R1, R2       = 10k   [R0603]
  C1..C6       = 100nF [C0603]
```

格式：`<RefSpec> = <Value> [<Footprint>] [#LCSC] ["Note"]`

### 3.4 引脚映射 `pinmap`

```text
pinmap NMOS_SOT23:
  1:G  2:S  3:D

pinmap Q2..Q5 -> NMOS_SOT23
```

**内置默认规则：**
- 无极性两脚器件（`R`、`C`、`L`、`FB`、`F`）：默认引脚为 `1`、`2`，`diff` 时只对完整的 1、2 脚且两端分属不同网络的器件容忍互换。出现其他端子时按脚号核对。
- 有极性两脚器件（`D`、`LED`）：默认 `A=1`、`K=2`，可用 `pinmap` 覆盖。

### 3.5 功能模块 `block` 与连接 `net`

```text
block Power_3V3 "5V 转 3.3V":
  parts:
    U4 = SY8089 [SOT-23-5]
    L3 = 2.2uH  [IND-3225]
  net:
    # 1) 星型汇聚（多引脚可简写为 Ref.[P1,P2]）
    +3V3_MCU -> U5.[1,19,32,48,64]
    GND      -- U4.GND, C10.2, C12.2

    # 2) 链式串联（中间的无极性器件直接写位号；有极性器件写 Ref.In~Out）
    +3V3 -> R14 -> @NRST(U5.NRST) -> C25 -> GND
    U5.PC13 -> R15 -> LED1.A~K -> GND

    # 3) 成组总线（以 | 分隔）
    UART1: U5.PA9 -> H1.TX | U5.PA10 <- H1.RX
  note:
    - C12 紧靠 L3.1 放置
```

运算符：`->` 正向驱动，`<-` 反向驱动，`<->` 双向信号，`--` 无方向汇聚。

### 3.6 具名实例与共享封装

v0.3 用 `use 模板名 实例名:` 取代了位置参数表。以下双路示例可直接运行：

```cnl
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

- **模板定义**：模板须在使用前定义或导入。签名列出信号、引脚或单元参数，可带默认值，如 `template Relay(GATE, SUPPLY=24V_RELAY):`。模板 `parts:` 中的名称是器件角色，与参数名相互独立。
- **实例绑定**：`use` 写在 `block` 内。每项写作 `名称=值`，以空白分隔，可换行，顺序不限。所有无默认值的参数和所有器件角色都必须绑定；出现未知、重复或遗漏的绑定会报错。实例名在同一模块内唯一，器件位号在全板唯一。
- **共享单元**：`unit 位号.单元名: 端名=物理脚号 ...` 可写在顶层或模块内，其父器件必须已声明。单元作为参数传入模板后，`OPTO.A~K` 在 ch1 中展开为 `U1.1~2`，在 ch2 中展开为 `U1.3~4`。单元不计入 BOM 数量。各单元之间有意共用的电源脚和各自独占的信号脚需要分别核对。
- **网络作用域**：模板内的 `@节点名` 会自动加上模块和实例前缀；跨实例连接应通过绑定的网络参数实现。普通具名网络在全板范围内共享。
- **标签与备注**：`net:` 下可写 `标签: 连接表达式` 来记录作者意图；标签既不创建网络，也不改变连接。模板中的 `note:` 在每个模块内按模板只汇总一次。器件行的双引号备注可供查询，普通 `#` 注释会被丢弃。

完整的 4 路继电器与 4 路共享光耦示例见 [板级入口](../examples/smz_v5_modules_demo.cnl)、[继电器模板](../examples/modules/relay_ch.cnl) 和 [光耦模板](../examples/modules/di_ch.cnl)。

---

## 4. 命令行工具

### 4.1 命令一览

```bash
# 1. 解析并执行 ERC 检查
python cnl.py check board.cnl

# 2. 生成自包含的交互式 Web 可视化页面（支持 .cnl 或 .tel）
python cnl.py web board.cnl -o board.html

# 3. 将嘉立创 EDA 专业版导出的 Telesis（.tel）网表反编译为 cnl
python cnl.py from-tel board.tel -o board.cnl [--pinmap pinmaps.cnl]

# 4. 导出标准 Telesis（.tel）网表
python cnl.py to-tel board.cnl -o board.tel

# 5. 对设计稿与嘉立创 .tel 网表做拓扑 Diff（--subset 用于按模块校验）
python cnl.py diff design.cnl board.tel [--subset] [--match-refs] [--map-ref Q2=Q102] [--show-mapping]

# 6. 按范围读取电路（见 4.2）
python cnl.py context board.cnl [--part 位号 | --net 网络名 | --block 模块名 | --instance 实例名] [-o out.txt]
```

### 4.2 按问题范围读取电路 `context`

```bash
python cnl.py context examples/smz_v5_modules_demo.cnl --part Q2
python cnl.py context examples/smz_v5_modules_demo.cnl --instance Digital_Inputs.di1
python cnl.py context examples/smz_v5_modules_demo.cnl --block Relays -o relays.txt
python cnl.py context examples/sample_board.tel --net K1_GATE
```

不指定范围时输出整板。四种范围参数互斥，名称须精确匹配；实例名唯一时可省略模块前缀。TEL 输入保留原始位号、脚号和网络，不含 cnl 的模块与实例信息。

输出分为三部分：

- `PARTS`：按模块和实例列出涉及的器件及其角色、数值、封装与备注。
- `INTENT`：展开作者标注的连接链。一条链可以跨越多个网络，箭头仅表达作者意图。
- `NETS`：每行一个解析后的网络。例如 `Q2.G[1]` 表示语义脚 G 对应物理 1 脚，`U1.7[CH1.A]` 表示 7 脚对应单元 CH1 的 A 端。没有映射时保留原始名称。

查询细节：

- `--part` 还会顺带查询直接相邻的阻容、二极管等器件另一侧的网络，遇到电源或地即停止扩展。
- 按模块或实例查询时，保留跨越边界的信号端点。
- 局部查询中的 `(+N other pins)` 表示电源网络上省略的其他引脚；如需查看全部端点，请用 `--net`。

### 4.3 位号与网名核对 `diff`

默认按相同位号核对，网名可以不同。`--show-mapping` 输出匹配的网络名对照。单件位号变化时输出 `[REF MAP]`，方向为 CNL → TEL。所有映射仅参与本次比对。

- `--map-ref Q2=Q102` 显式指定一对器件，可重复使用。来源和目标各自唯一，不能混用不同端子比较规则。手工指定的配对仍须通过拓扑核对。
- `--match-refs` 只固定手工指定的配对。同名位号与其他候选接受相同检查，按位号前缀、物理脚号、相邻器件类型与已确认位号逐轮筛选。多个候选时参考器件值和封装。未接线器件、前缀变化时，需人工核实。此功能不保证找到所有可能的图同构映射。
- `--subset` 允许目标网络含模块外器件。推断阶段要求目标包含设计中的邻接关系，最后只比较映射位号内的端点。
- `REF GROUP` 表示两侧候选数量相同，且各自组内规格和实际端子连接一致。只核对组的拓扑，不推断单件身份。
- 出现 `[REF AMBIGUOUS]` 或未能完成位号对应时返回非零，暂不进行网络比对。指定已核实的位号后重新运行。对应完成后仍须通过原有物理网络比对。没有唯一物理身份依据的重复通道应结合原理图确认。

网络比对先保留所有端点完全一致的匹配，再为剩余网络查找可能的差异对象。相似网络仅用于诊断。器件数值差异以 `VALUE DIFF` 警告报告，区分 `1mΩ` 和 `1MΩ`。目标值为空、`TBD` 或 `{Value}` 时跳过数值核对。
