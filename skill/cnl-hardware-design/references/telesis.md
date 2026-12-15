# Telesis 网表核对指南

## 选择输入与输出

```bash
python scripts/cnl.py from-tel board.tel -o board-imported.cnl
python scripts/cnl.py from-tel board.tel --pinmap pinmaps.cnl -o board-named.cnl
python scripts/cnl.py to-tel design.cnl -o design-exported.tel
```

只有在反编译结果需要语义脚名时才使用第二条命令，且映射文件中应能按目标位号找到对应定义。反编译结果不会自动携带完整的映射定义，重新导出前须恢复相应映射。建议同时保留数字脚号版本，便于定位差异。注意：网表无法还原原设计的模板组织、备注和布局。

转换后检查器件数、网络数，以及代表性器件的脚号和连接。用同一份 TEL 反编译后再与其比对，只能验证转换的一致性；设计验收应使用独立的设计源文件与实际的 EDA 导出文件。

## 选择比较范围

```bash
python scripts/cnl.py diff design.cnl board.tel
python scripts/cnl.py diff --subset module.cnl board.tel
```

- **整板比对**用第一条命令。多余的器件和未匹配的目标网络同样会报错。
- **局部比对**用第二条命令，输入应为已完成实例化的模块入口文件。比较前，工具只保留 TEL 中与设计器件对应的引脚，因此模块外器件误接到该网络的情况可能被忽略。检查对外接口时，应另外查看原始 TEL 中的完整网络。
- 工具按物理引脚集合匹配网络，允许网络改名。对于 R、C、L、FB、F 前缀的器件，只有端子恰为 1 和 2 且接到不同网络时允许互换。多端器件保留物理脚号，极性电容仍需单独核查方向。封装和采购编号也需单独核对。

## 位号重编

即使位号清单相同，只要可能重排，也要保留原来的整板或子集范围，加 `--match-refs --show-mapping`。按 CNL → TEL 方向阅读 `REF MAP` 和 `NET MAP`，使用目标位号查询 TEL 上下文。

```bash
python scripts/cnl.py diff design.cnl board.tel --match-refs --show-mapping
python scripts/cnl.py diff module.cnl board.tel --subset --match-refs --map-ref Q2=Q102
```

自动模式仅固定手工指定的配对。同名位号不作为身份依据。自动识别按相同前缀和连接筛选，再参考器件值、封装。遇到 `REF AMBIGUOUS`，列出候选并核查独立依据，例如连接器脚号、通道定义或 EDA 重编号记录。不要靠排列顺序指定并联电容或对称通道。位号未解决时网络比较尚未执行。即使映射完成，仍需核实数值警告和真实接线。

`REF GROUP` 表示两侧候选数量相同，且各自组内规格和实际端子连接一致。只核对组的拓扑，不推断单件身份。

## 定位差异

1. 先处理 `PART MISSING` 和 `PART EXTRA`，检查位号是否被重新编号、模板绑定是否正确，以及比较范围是否合适。
2. 对于 `NET MISSING`、`NET MISMATCH` 和 `NET EXTRA`，从已知的物理引脚出发，查出两份网络的全部端点。先排除语义映射问题，再判断属于漏接、多接、错接还是网络合并。工具提示的相似网络仅作参考线索。
3. `VALUE DIFF` 属于警告，可能与 PASS 同时出现。目标值为 `{Value}`、空值或 `TBD` 时，跳过该器件的数值比较。报告中应写明匹配的网络数、比较范围、数值差异和跳过的器件数。
4. `check` 和 `diff` 遇到错误时返回非零退出码；只有警告时仍可能返回零。修改后用相同范围重新运行原命令，并保留仍未解决的差异记录。
