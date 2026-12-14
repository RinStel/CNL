# cnl v0.3 编写指南

源文件使用 UTF-8 编码、两空格缩进。下面的示例可保存为 `demo.cnl` 直接运行。其中 U1 是演示用的双路器件，其脚号仅用于说明共享引脚如何传参。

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

运行 `python scripts/cnl.py check demo.cnl`，预期结果为 3 个器件、5 条网络。检查 R1 与 U1.1、R2 与 U1.3 分别相连，且 U1.2 和 U1.4 共地。

## 连接表达

- 物理器件在 `parts:` 中声明，相同规格可合并，如 `C1..C4 = 100nF [C0603]`。封装后可附立创编号和带引号的备注；普通注释用 `#`。
- `--` 表示同网连接，用逗号列出分支。`->`、`<-`、`<->` 用于表达设计意图；核对信号方向时还需查阅器件定义。
- 链中间的普通两端无极性器件可以只写位号，如 `+3V3 -> R1 -> @NRST(U1.NRST) -> C1 -> GND`。有极性器件需显式写出进、出脚，如 `+3V3 -> R2 -> LED1.A~K -> GND`。即使工具把某个位号归为无极性，也要核实其实际极性。
- 模板中的 `OPTO.A~K` 会按绑定的单元展开为两个物理脚。共享封装只在外层声明一次，并核对每路独占的引脚和允许共用的电源脚。

## 模板与引脚映射

- 当重复通道适合复用时，将其抽取为 `template`。例如可把示例模板移到同级的 `modules/input.cnl`，再在板级入口中、首次使用该模板之前写 `import "modules/input.cnl"`。实例化时使用 `use 模板名 实例名:` 加具名绑定，各项之间用空格或换行分隔，等号两侧不加空格。
- 每个器件角色必须绑定到唯一的物理位号；参数可在模板签名中指定默认值。用 `python scripts/cnl.py context demo.cnl --instance ch1` 检查展开结果。独立通道和共享 IC 的完整实例见本技能的 [examples/smz_v5_modules_demo.cnl](../examples/smz_v5_modules_demo.cnl) 与 [examples/modules/](../examples/modules/)。
- 下例将语义引脚名映射到物理脚号。实际脚序须按所选型号和封装核实。

```cnl
pinmap DEMO_FET:
  1:G  2:S  3:D
pinmap Q2..Q5 -> DEMO_FET
```

映射的查找顺序依次为：显式绑定、与位号同名的映射、器件值、封装、位号前缀默认值。D 和 LED 默认 `1:A 2:K`。同一语义名可能展开为多个物理脚。找不到映射时工具会原样保留名称，因此导出前应检查 TEL 的 `$NETS` 段中是否还残留未解析的语义脚名。
