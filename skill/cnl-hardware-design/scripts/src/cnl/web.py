"""Self-contained interactive Web HTML visualizer for CNL circuits."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from typing import Any, Dict, List

from .erc import run_erc
from .model import Circuit, ref_prefix, ref_sort_key


def circuit_to_web_data(circuit: Circuit) -> Dict[str, Any]:
    errors, warnings = run_erc(circuit)

    # Map (ref, pin) -> net_name
    part_pins: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    nets_list: List[Dict[str, Any]] = []

    for net_name in sorted(circuit.nets.keys()):
        pins = sorted(circuit.nets[net_name], key=lambda x: (ref_sort_key(x[0]), x[1]))
        kind = circuit.net_kind(net_name)
        pin_objs = []
        for ref, pin in pins:
            pnums = circuit.resolve_pin_to_number(ref, pin)
            pnum_str = "/".join(pnums) if pnums != [pin] else ""
            part_pins[ref].append({"pin": pin, "num": pnum_str, "net": net_name, "kind": kind})
            part = circuit.parts.get(ref)
            pin_objs.append(
                {
                    "ref": ref,
                    "pin": pin,
                    "num": pnum_str,
                    "value": part.value if part else "",
                    "block": part.block if part else "",
                }
            )
        nets_list.append(
            {
                "name": net_name,
                "kind": kind,
                "pins": pin_objs,
                "degree": len(pin_objs),
            }
        )

    parts_list: List[Dict[str, Any]] = []
    for ref in sorted(circuit.parts.keys(), key=ref_sort_key):
        p = circuit.parts[ref]
        pins_for_ref = sorted(part_pins.get(ref, []), key=lambda x: x["pin"])
        parts_list.append(
            {
                "ref": ref,
                "prefix": ref_prefix(ref),
                "value": p.value,
                "footprint": p.footprint,
                "lcsc": p.lcsc,
                "note": p.note,
                "block": p.block or "Global",
                "templateInst": p.template_inst,
                "pins": pins_for_ref,
            }
        )

    blocks_list: List[Dict[str, Any]] = []
    seen_blocks = set()
    for bname, binfo in circuit.blocks.items():
        seen_blocks.add(bname)
        blocks_list.append(
            {
                "name": bname,
                "title": binfo.title,
                "notes": binfo.notes,
                "instances": binfo.instances,
            }
        )
    if any(p["block"] == "Global" for p in parts_list) and "Global" not in seen_blocks:
        blocks_list.insert(
            0, {"name": "Global", "title": "全局器件", "notes": [], "instances": []}
        )

    rails_list = [
        {"name": k, "attrs": v} for k, v in sorted(circuit.rails.items())
    ]

    return {
        "board": {
            "name": circuit.board_name,
            "desc": circuit.board_desc,
        },
        "rails": rails_list,
        "ports": sorted(circuit.ports),
        "blocks": blocks_list,
        "parts": parts_list,
        "nets": nets_list,
        "erc": {
            "errors": errors,
            "warnings": warnings,
        },
    }


def export_web_html(circuit: Circuit) -> str:
    data = circuit_to_web_data(circuit)
    json_str = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    title = f"{circuit.board_name} — CNL Circuit Viewer"
    return _HTML_TEMPLATE.replace("__DATA_JSON__", json_str).replace("__TITLE__", html.escape(title), 1)


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__</title>
<style>
:root{
 --bg:#f5f7fb;--panel:#fff;--text:#19283e;--text-dim:#61718a;--border:#dce3ee;
 --accent:#245de3;--accent-soft:#eaf1ff;--hover:#f2f6fc;--dot:#ced8e7;
 --rail:#c15c09;--gnd:#65758b;--signal:#087e7a;--port:#8548cf;--anon:#2865ce;
 --shadow:0 2px 5px #1e375810,0 1px 2px #1e375809;
}
[data-theme=dark]{
 color-scheme:dark;--bg:#101824;--panel:#192436;--text:#e2eafa;--text-dim:#a4b3cb;--border:#344459;
 --accent:#88b1ff;--accent-soft:#243c62;--hover:#202f44;--dot:#314055;
 --rail:#ffad5d;--gnd:#afbed1;--signal:#48d4c6;--port:#cd9eff;--anon:#82b5ff;
}
*{box-sizing:border-box}
body{margin:0;height:100vh;height:100dvh;display:flex;flex-direction:column;overflow:hidden;background:var(--bg);color:var(--text);font:14px/1.5 "Segoe UI","Microsoft YaHei",sans-serif}
button,input{font:inherit;color:inherit}
button{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:none;border:0;cursor:pointer;white-space:nowrap;padding:0}
button:hover,.list-item:hover,tr[data-net]:hover,tr[data-ref]:hover{background:var(--hover)}
:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.icon{width:18px;height:18px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
header,.tabs,.toolbar,.insp-head,.search,.controls,.legend,.logo,#statsBar,.tree-title{display:flex;align-items:center}
header,.tabs,.toolbar,.insp-head{background:var(--panel);border-bottom:1px solid var(--border);gap:16px;padding:0 24px;flex:none}
header{height:72px}
.logo{gap:9px;font:bold 21px "Segoe UI",sans-serif;letter-spacing:-.6px;border-right:1px solid var(--border);padding-right:20px}
.logo svg{width:34px;height:34px}
.brand{min-width:0;flex:1}
h1,h3{margin:0;font-size:16px}
h1,#boardDesc,.tree-label{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#boardDesc{font-size:12px;color:var(--text-dim);margin-top:2px}
.search,.btn,.controls{border:1px solid var(--border);border-radius:8px;background:var(--panel);height:36px}
.search{gap:8px;background:var(--bg);padding:0 10px;color:var(--text-dim);width:clamp(220px,22vw,350px)}
.search:focus-within{border-color:var(--accent)}
input[type=search]{outline:none;background:none;border:none;min-width:0;flex:1;font-size:13px;color:var(--text)}
.btn{padding:0 13px;font-size:13px}
#themeBtn,#closeInspBtn,#treeBtn{width:36px;padding:0}
.tabs{height:49px;gap:28px;overflow:auto}
.tab{height:100%;color:var(--text-dim);border-bottom:3px solid transparent;padding:3px 3px 0;font-weight:600}
.tab.active{color:var(--accent);border-color:currentColor}
#statsBar{margin-left:auto;gap:20px;color:var(--text-dim);font-size:13px;white-space:nowrap}
#statsBar b{color:var(--text);margin-left:4px}
.badge,.pill{padding:3px 9px;border-radius:6px;font-size:12px;font-weight:600}
.ok{color:var(--signal)}.warn{color:var(--rail)}.err{color:#e55455}
.badge,.erc-item,.pill{background:color-mix(in srgb,currentColor 9%,transparent)}
main,.view,.graph-wrap,.table-wrap,.workspace{position:relative;min-height:0;min-width:0;flex:1}
main,.workspace,.view.active,.canvas{display:flex}
.canvas{flex:1;min-width:0;flex-direction:column}.view{display:none;flex-direction:column}
.toolbar{min-height:56px;gap:10px;overflow:auto;padding:9px 20px}
.toolbar label{display:flex;align-items:center;gap:6px;font-size:13px;white-space:nowrap;cursor:pointer}
input[type=checkbox]{accent-color:var(--accent);width:15px;height:15px}
.btn.active,.tree.active{background:var(--accent-soft);color:var(--accent);font-weight:600}
#tree{width:224px;background:var(--panel);border-right:1px solid var(--border);padding:20px 12px;overflow:auto;flex:none;z-index:3}
.tree-title{font-size:13px;margin:0 10px 14px;color:var(--text-dim);font-weight:600;justify-content:space-between}
.tree{width:100%;padding:0 10px;height:38px;justify-content:flex-start;border-radius:7px;font-weight:600;text-align:left}
.tree small{margin-left:auto;font:12px Consolas,monospace;opacity:.8}
.tree.block{margin-top:14px}
.tree.child{font-weight:400;color:var(--text-dim);height:34px;padding-left:30px;font-size:13px;position:relative}
.child:before{content:"";position:absolute;left:17px;top:0;bottom:0;border-left:1px solid var(--border)}
.child.active{color:var(--accent)}
.child .icon{width:15px}
.graph-wrap{overflow:hidden;background:radial-gradient(var(--dot) .85px,transparent 1px) 0 0/18px 18px}
#schematic{display:block;width:100%;height:100%;touch-action:none;user-select:none;cursor:grab}
#schematic:active{cursor:grabbing}
.part-card,.wire,.pin-row,[data-net],[data-ref]{cursor:pointer}
.part-card>rect:first-of-type{filter:drop-shadow(0 2px 2px #2342730c)}
.part-card:hover>rect:first-of-type{stroke:var(--accent)}
.pin-row:hover .pin-bg{fill:var(--accent-soft)}
.wire,.clearance,.hit{fill:none}
.wire{stroke:currentColor;stroke-width:2.2}
.clearance{stroke:var(--bg);stroke-width:7}
.hit{stroke:transparent;stroke-width:16}
.route.hl .wire,.route.hot .wire{stroke-width:3.5}
.dim{opacity:.33}.route.dim{opacity:.14}
#viewport.tracing .route:not(.hot){opacity:.1}
.route.hot,.part-card:has(.hot){opacity:1}
.pin-row.hot .pin-bg,.pin-row.hl .pin-bg{fill:currentColor;fill-opacity:.13}
#back{color:var(--accent)}
#graphWrap{--n0:#2563ce;--n1:#0a8276;--n2:#9151c9;--n3:#b94f81;--n4:#407e29;--n5:#216997;--n6:#6757ce}
[data-theme=dark] #graphWrap{--n0:#79acf9;--n1:#45d5b9;--n2:#c49aff;--n3:#ff91bc;--n4:#a2db78;--n5:#59c6ef;--n6:#a7a3ff}
.hint{position:absolute;left:18px;bottom:18px;background:var(--panel);border:1px solid var(--border);border-radius:7px;padding:6px 10px;pointer-events:none;color:var(--text-dim);font-size:12px}
.controls{position:absolute;bottom:18px;right:20px;box-shadow:var(--shadow);height:40px;padding:3px}
.controls button{height:32px;width:34px;border-radius:5px}
#zoomLevel{font:13px Consolas,monospace;width:55px}
#resetViewBtn{border-left:1px solid var(--border);border-radius:0;width:40px}
.legend{gap:16px;margin-left:auto;white-space:nowrap;font-size:12px;color:var(--text-dim)}
.legend b{color:var(--accent);font-size:15px;margin-right:4px}
#scope{font-weight:600;white-space:nowrap}
#clearHlBtn{color:var(--accent)}
.table-wrap{overflow:auto;margin:18px 22px;border:1px solid var(--border);background:var(--panel);border-radius:10px}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}
td,th{padding:12px 16px;border-bottom:1px solid var(--border);line-height:1.7}
th{position:sticky;top:0;background:var(--hover);white-space:nowrap;color:var(--text-dim)}
.mono{font-family:Consolas,"Courier New",monospace}
a,.ref{color:var(--accent);text-decoration:none}
a:hover,.ref:hover{text-decoration:underline}
.pill{color:var(--signal);white-space:nowrap}.rail{color:var(--rail)}.port{color:var(--port)}.anon{color:var(--anon)}.gnd{color:var(--gnd)}
#reviewContent{background:none;border:none;border-radius:0;margin:0;padding:22px}
.card-box{margin:0 auto 16px;max-width:1080px;padding:20px;background:var(--panel);border:1px solid var(--border);border-radius:10px;overflow:auto}
.card-box h3{margin-bottom:14px}
.erc-item{padding:12px;border-radius:6px;margin:5px 0}
#inspector{width:min(330px,92%);background:var(--panel);border-left:1px solid var(--border);z-index:4;display:flex;flex-direction:column;overflow-wrap:anywhere}
.insp-head{padding:10px 16px;justify-content:space-between}
#locate{margin:14px 16px 0;color:var(--accent);flex:none}
.insp-body{padding:16px;overflow:auto}
.kv,.list-item{display:flex;justify-content:space-between;align-items:center;padding:9px 0;gap:12px;font-size:13px}
.k{color:var(--text-dim);flex:none}
.list-item{width:100%;border-bottom:1px solid var(--border);white-space:normal;text-align:left}
.list-item .pill{white-space:normal}
.empty{text-align:center;padding:48px;color:var(--text-dim)}
#graphEmpty{position:absolute;inset:35% 0 auto;pointer-events:none}
.hidden,[hidden],#treeBtn{display:none!important}
@media(max-width:1050px){
 #statsBar span{display:none}
 #inspector{position:absolute;inset:0 0 0 auto;box-shadow:-5px 0 24px #10275014}
 #tree{width:190px}
 .legend{gap:9px}
}
@media(max-width:850px){
 #tree{position:absolute;inset:0 auto 0 0;width:220px;box-shadow:var(--shadow);display:none}
 #tree.open,#treeBtn{display:flex!important}
 .tabs,header,.toolbar{gap:12px;padding-inline:12px}
 .legend,.hint{display:none}
 #scope{margin-right:auto}
 .logo{font-size:0;padding:0;border:0;gap:0}
 #boardDesc{display:none}
 .tab{font-size:13px;gap:5px}
 .table-wrap{margin:8px}
}
@media(max-width:600px){
 header{height:auto;flex-wrap:wrap;padding-block:10px;gap:8px}
 .search{order:5;width:100%;height:32px}
 .tabs{justify-content:space-between;gap:4px;height:43px}
 .tab .icon,#statsBar{display:none}
 .toolbar{min-height:48px;gap:6px;padding-block:6px}
 .toolbar label,#scope{font-size:12px}
 #scope{max-width:30vw;overflow:hidden;text-overflow:ellipsis}
 .controls{bottom:10px;right:10px}
 .btn{padding:0 8px}
}
</style>
</head>
<body>
<header>
  <div class="logo"><svg viewBox="0 0 36 36" aria-hidden="true"><rect width="36" height="36" rx="9" fill="#245de3"/><g fill="none" stroke="white" stroke-width="2.2"><path d="M10 11v14h7l8-8V9M10 18h7"/><circle cx="10" cy="9" r="2.4"/><circle cx="25" cy="8" r="2.4"/><circle cx="19" cy="18" r="2.4"/><circle cx="25" cy="26" r="2.4"/></g></svg>CNL</div>
  <div class="brand"><h1 id="boardName"></h1><div id="boardDesc"></div></div>
  <label class="search"><span data-icon="search"></span><input type="search" id="globalSearch" aria-label="搜索" placeholder="搜索位号、型号、网络…"/></label>
  <button class="btn" id="themeBtn" title="切换深浅主题" aria-label="切换深浅主题" data-icon="moon"></button>
</header>
<nav class="tabs">
  <button class="tab active" data-tab="graph" data-icon="graph">拓扑图</button>
  <button class="tab" data-tab="nets" data-icon="list">网络表</button>
  <button class="tab" data-tab="bom" data-icon="box">器件清单</button>
  <button class="tab" data-tab="review" data-icon="shield">设计审查</button>
  <div id="statsBar"></div>
</nav>
<main>
  <section id="view-graph" class="view active">
    <div class="workspace">
      <aside id="tree"><div class="tree-title">模块导航<span data-icon="layers"></span></div><div id="blocks"></div></aside>
      <div class="canvas">
        <div class="toolbar">
          <button id="treeBtn" class="btn" data-icon="layers" aria-label="模块导航"></button>
          <button id="back" hidden>← 返回</button>
          <span id="scope"></span>
          <button id="clearHlBtn" hidden>清除高亮</button>
          <div class="legend"><span><b>↗</b>还有其他连接</span><span>悬停追线 · 点击查看详情</span></div>
          <label><input type="checkbox" id="showRailWires"/>电源与地连线</label>
        </div>
        <div class="graph-wrap" id="graphWrap">
          <svg id="schematic" aria-label="电路拓扑图"><g id="viewport"></g></svg>
          <div id="graphEmpty" class="empty" hidden>没有匹配的器件</div>
          <div class="hint">滚轮浏览　Ctrl + 滚轮缩放　拖动平移</div>
          <div class="controls">
            <button id="zoomOutBtn" title="缩小" data-icon="minus"></button>
            <button id="zoomLevel" title="实际大小"></button>
            <button id="zoomInBtn" title="放大" data-icon="plus"></button>
            <button id="resetViewBtn" title="适应宽度并回到顶部" data-icon="fit"></button>
          </div>
        </div>
      </div>
    </div>
  </section>
  <!-- 2. Netlist View -->
  <section id="view-nets" class="view">
    <div class="toolbar">
      <button class="btn active" data-netkind="all">全部</button>
      <button class="btn" data-netkind="rail">电源/地</button>
      <button class="btn" data-netkind="signal">命名信号</button>
      <button class="btn" data-netkind="port">外部端口</button>
      <button class="btn" data-netkind="anon">内部匿名网</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>网络名</th><th>类型</th><th>引脚数</th><th>连接引脚</th></tr></thead>
        <tbody id="netsTbody"></tbody>
      </table>
    </div>
  </section>

  <!-- 3. BOM View -->
  <section id="view-bom" class="view">
    <div class="toolbar">
      <button class="btn active" id="bomGroupedBtn">按规格汇总</button>
      <button class="btn" id="bomFlatBtn">按位号核对</button>
    </div>
    <div class="table-wrap">
      <table>
        <thead id="bomThead"></thead>
        <tbody id="bomTbody"></tbody>
      </table>
    </div>
  </section>

  <!-- 4. ERC & Notes View -->
  <section id="view-review" class="view">
    <div class="table-wrap" id="reviewContent"></div>
  </section>

  <!-- Inspector -->
  <aside id="inspector" class="hidden">
    <div class="insp-head">
      <h3 id="inspTitle">详情</h3>
      <button class="btn" id="closeInspBtn" aria-label="关闭详情">✕</button>
    </div>
    <button class="btn" id="locate" data-icon="fit">在拓扑图中定位</button>
    <div class="insp-body" id="inspBody"></div>
  </aside>
</main>

<script>
const DATA = __DATA_JSON__;

const state = {
  tab: "graph",
  search: "",
  showRailWires: false,
  netKindFilter: "all",
  bomGrouped: true,
  hlNet: null,
  hlPart: null,
  tx: 24, ty: 24, scale: 1,
};

const partMap = Object.fromEntries(DATA.parts.map(p => [p.ref, p]));
const netMap = Object.fromEntries(DATA.nets.map(n => [n.name, n]));

function pillClass(netName, kind) {
  if (kind === "rail" && netName.toUpperCase().includes("GND")) return "gnd";
  return kind || "signal";
}
const $ = id => document.getElementById(id);
const paths = {
  graph:"M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
  list:"M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11",
  box:"M12 2 2 7v10l10 5 10-5V7zM2 7l10 5 10-5M12 12v10M7 4.5l10 5",
  shield:"M12 2 3 6v6q1 7 9 10 8-3 9-10V6zM8 12l3 3 5-6",
  layers:"M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  search:"M17 17l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0",
  moon:"M20.7 14a9 9 0 0 1-11-11A9.5 9.5 0 1 0 20.7 14z",
  sun:"M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
  plus:"M4 12h16M12 4v16",minus:"M4 12h16",fit:"M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  grid:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  folder:"M2 5h7l2 3h11v12H2z",chip:"M5 5h14v14H5zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"
};
function icon(key) {
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
}
document.querySelectorAll("[data-icon]").forEach(el=>el.insertAdjacentHTML("afterbegin",icon(el.dataset.icon)));
const kinds = {signal:"信号",port:"端口",anon:"匿名网",rail:"电源",gnd:"地"};
// Stable across filters and linked groups. Supply and ground keep their own colors.
const netColors=new Map();
let colorIndex=0;
for(const n of DATA.nets){
  netColors.set(n.name,n.kind==="rail" ? `var(--${pillClass(n.name,n.kind)})` :
    n.kind==="port" ? "var(--port)" : `var(--n${colorIndex++%7})`);
}
$("boardName").textContent=DATA.board.name || "未命名电路";
$("boardDesc").textContent=DATA.board.desc || "Circuit Netlist Language";
const errors=DATA.erc.errors.length, warnings=DATA.erc.warnings.length;
$("statsBar").innerHTML=`
  <span>器件 <b>${DATA.parts.length}</b></span><span>网络 <b>${DATA.nets.length}</b></span>
  <span>模块 <b>${DATA.blocks.length}</b></span><span>电源轨 <b>${DATA.rails.length}</b></span>
  <button class="badge ${errors?'err':warnings?'warn':'ok'}">${icon("shield")} ERC ${errors?errors+' 错误':warnings?warnings+' 警告':'通过'}</button>`;
$("statsBar").querySelector("button").onclick=()=>document.querySelector('[data-tab="review"]').click();

const scopes=[{label:"全部模块",parts:DATA.parts,type:"grid"}];
for(const block of DATA.blocks){
  const parts=DATA.parts.filter(p=>p.block===block.name);
  if(block.name==="Global" && DATA.blocks.length===1 && !block.instances.length){
    document.querySelector(".tree-title").firstChild.textContent="位号分类";
    scopes[0].label="全部器件";
    for(const prefix of new Set(parts.map(p=>p.prefix))){
      scopes.push({label:prefix || "其他",parts:parts.filter(p=>p.prefix===prefix),type:"chip"});
    }
    continue;
  }
  scopes.push({label:block.name, title:block.title,parts,type:"folder"});
  for(const instance of new Set(parts.map(p=>p.templateInst).filter(Boolean))){
    scopes.push({label:instance.split(":").pop(),title:instance,parts:parts.filter(p=>p.templateInst===instance),type:"chip"});
  }
}
let scope=scopes[0], trace=null, previousView=null;
scopes.forEach(item=>{
  const btn=document.createElement("button");
  btn.className="tree "+({folder:"block",chip:"child",grid:"active"}[item.type]);
  btn.title=item.title || item.label;
  btn.innerHTML=`${icon(item.type)}<span class="tree-label">${esc(item.label)}</span><small>${item.parts.length}</small>`;
  btn.onclick=()=>{
    trace=null;
    scope=item;
    document.querySelectorAll(".tree").forEach(b=>b.classList.toggle("active",b===btn));
    $("tree").classList.remove("open");
    clearSelection(); renderGraph(true);
  };
  $("blocks").append(btn);
});
$("treeBtn").onclick=()=>$("tree").classList.toggle("open");
$("themeBtn").onclick=()=>{
  const dark=document.documentElement.dataset.theme!=="dark";
  document.documentElement.dataset.theme=dark?"dark":"light";
  $("themeBtn").innerHTML=icon(dark?"sun":"moon");
};
document.querySelectorAll(".tab").forEach(el=>{
  el.onclick=()=>{
    state.tab=el.dataset.tab;
    if(state.tab!=="graph")$("globalSearch").value=state.search;
    document.querySelectorAll(".tab").forEach(t=>t.classList.toggle("active",t===el));
    document.querySelectorAll(".view").forEach(v=>v.classList.toggle("active",v.id==="view-"+state.tab));
    $("globalSearch").disabled=state.tab==="review";
    $("globalSearch").closest("label").hidden=state.tab==="review";
    renderCurrent();
  };
});
$("globalSearch").oninput=e=>{
  trace=null;
  state.search=e.target.value;
  clearSelection(); renderCurrent();
};
$("showRailWires").onchange=e=>{state.showRailWires=e.target.checked;renderGraph();};
function clearSelection(){
  state.hlNet=state.hlPart=null;
  closeInspector();
}
$("clearHlBtn").onclick=()=>{clearSelection();renderGraph();};
$("closeInspBtn").onclick=closeInspector;
document.addEventListener("click",e=>{
  if(e.target.closest("a"))return;
  const el=e.target.closest("[data-ref],[data-net]");
  if(!el)return;
  if(el.hasAttribute("data-ref"))inspectPart(el.dataset.ref);
  else inspectNet(el.dataset.net);
});
document.addEventListener("keydown",e=>{
  if(e.key==="Escape"){
    $("tree").classList.remove("open");
    if(trace && $("inspector").classList.contains("hidden") && state.tab==="graph")$("back").click();
    else {clearSelection(); if(state.tab==="graph")renderGraph();}
  }
});

const graphWrap=$("graphWrap");
let graphWidth=1, graphHeight=1, firstHeight=1, autoFit=true;
function applyTransform(){
  $("viewport").setAttribute("transform",`translate(${state.tx},${state.ty}) scale(${state.scale})`);
  $("zoomLevel").textContent=Math.round(state.scale*100)+"%";
}
function fit(){
  if(!graphWrap.clientWidth)return;
  autoFit=true;
  const fitWidth=graphWrap.clientWidth/graphWidth;
  const fitGroup=(graphWrap.clientHeight-50)/firstHeight;
  state.scale=Math.min(1.15,fitWidth,fitGroup>=.83?fitGroup:Infinity);
  state.tx=(graphWrap.clientWidth-graphWidth*state.scale)/2;
  state.ty=0;applyTransform();
}
new ResizeObserver(()=>{if(autoFit)fit();}).observe(graphWrap);
function zoom(scale,x=graphWrap.clientWidth/2,y=graphWrap.clientHeight/2){
  autoFit=false;
  const next=Math.max(.15,Math.min(4,scale));
  state.tx=x-(x-state.tx)*next/state.scale;
  state.ty=y-(y-state.ty)*next/state.scale;
  state.scale=next;applyTransform();
}
$("zoomInBtn").onclick=()=>zoom(state.scale*1.2);
$("zoomOutBtn").onclick=()=>zoom(state.scale/1.2);
$("zoomLevel").onclick=()=>zoom(1);
$("resetViewBtn").onclick=fit;
const canvas=$("schematic");
let drag=null;
canvas.onpointerdown=e=>{
  if(e.button===0)drag={x:e.clientX,y:e.clientY,tx:state.tx,ty:state.ty,id:e.pointerId};
};
canvas.onpointermove=e=>{
  if(!drag || drag.id!==e.pointerId)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved && Math.hypot(dx,dy)<5)return;
  drag.moved=true;canvas.setPointerCapture(e.pointerId);autoFit=false;
  state.tx=drag.tx+dx;state.ty=drag.ty+dy;applyTransform();
};
window.onpointerup=window.onpointercancel=()=>{drag=null;};
canvas.onwheel=e=>{
  e.preventDefault();
  if(!e.ctrlKey && !e.metaKey){
    autoFit=false;
    state.ty-=e.deltaY || e.deltaX;
    state.ty=Math.min(0,Math.max(Math.min(0,graphWrap.clientHeight-graphHeight*state.scale-65),state.ty));
    applyTransform();return;
  }
  const rect=canvas.getBoundingClientRect();
  zoom(state.scale*(e.deltaY<0?1.12:1/1.12),e.clientX-rect.left,e.clientY-rect.top);
};

// Inspector
function closeInspector() {
  document.getElementById("inspector").classList.add("hidden");
}
function inspectPart(ref) {
  const p = partMap[ref];
  if (!p) return;
  state.hlPart = ref;
  state.hlNet = null;
  document.getElementById("inspector").classList.remove("hidden");
  document.getElementById("inspTitle").textContent = `器件 ${p.ref}`;
  $("inspBody").scrollTop=0;
  $("locate").lastChild.textContent="在拓扑图中定位";
  $("locate").hidden=false;
  const lcscHtml=lcscLink(p.lcsc);
  document.getElementById("inspBody").innerHTML = `
    <div class="kv"><span class="k">值 / 型号</span><span class="mono">${esc(p.value || "-")}</span></div>
    <div class="kv"><span class="k">封装</span><span class="mono">${esc(p.footprint || "-")}</span></div>
    <div class="kv"><span class="k">立创编号</span><span class="mono">${lcscHtml}</span></div>
    <div class="kv"><span class="k">所属模块</span><span>${esc(p.block)}</span></div>
    ${p.templateInst ? `<div class="kv"><span class="k">模板实例</span><span class="mono">${esc(p.templateInst)}</span></div>` : ""}
    ${p.note ? `<div class="kv"><span class="k">备注</span><span>${esc(p.note)}</span></div>` : ""}
    <h4 style="margin:14px 0 8px 0;font-size:13px;">引脚连接 (${p.pins.length})</h4>
    ${p.pins.map(pin => `
      <button class="list-item" data-net="${esc(pin.net)}">
        <span class="mono"><b>.${esc(pin.pin)}</b>${pin.num ? ` <span style="color:var(--text-dim)">(#${esc(pin.num)})</span>` : ""}</span>
        <span class="pill ${pillClass(pin.net, pin.kind)}">${esc(pin.net)}</span>
      </button>
    `).join("")}
  `;
  if (state.tab === "graph") renderGraph();
}
function inspectNet(netName) {
  const n = netMap[netName];
  if (!n) return;
  $("inspBody").scrollTop=0;
  $("locate").lastChild.textContent="单独查看整条网络";
  $("locate").hidden=(state.tab==="graph" && trace===netName) || !n.pins.some(pin=>Object.hasOwn(partMap,pin.ref));
  state.hlNet = netName;
  state.hlPart = null;
  document.getElementById("inspector").classList.remove("hidden");
  document.getElementById("inspTitle").textContent = `网络 ${n.name}`;
  document.getElementById("inspBody").innerHTML = `
    <div class="kv"><span class="k">类型</span><span class="pill ${pillClass(n.name, n.kind)}">${kinds[pillClass(n.name,n.kind)]}</span></div>
    <div class="kv"><span class="k">连接引脚数</span><span>${n.degree}</span></div>
    <h4 style="margin:14px 0 8px 0;font-size:13px;">相连引脚</h4>
    ${n.pins.map(pin => `
      <button class="list-item" data-ref="${esc(pin.ref)}">
        <span class="mono"><b>${esc(pin.ref)}.${esc(pin.pin)}</b>${pin.num ? ` (#${esc(pin.num)})` : ""}</span>
        <span style="color:var(--text-dim);font-size:11px;">${esc(pin.value || "")}</span>
      </button>
    `).join("")}
  `;
  if (state.tab === "graph") renderGraph();
}
$("back").onclick=()=>{
  trace=null;
  clearSelection();
  if(previousView && !previousView.autoFit){
    autoFit=false;
    Object.assign(state,previousView.transform);
    renderGraph();
  }else renderGraph(true);
  previousView=null;
};
$("locate").onclick=()=>{
  const part=state.hlPart;
  if(!trace && state.hlNet){
    const {tx,ty,scale}=state;
    previousView={autoFit,transform:{tx,ty,scale}};
  }
  trace=state.hlNet;
  if(part){
    $("globalSearch").value=state.search="";
    scope=scopes[0];
    document.querySelectorAll(".tree").forEach((b,i)=>b.classList.toggle("active",i===0));
  }
  closeInspector();
  document.querySelector('[data-tab="graph"]').click();
  if(trace)return;
  const target=[...canvas.querySelectorAll(".part-card")].find(el=>el.dataset.ref===part);
  if(!target)return;
  const box=target.getBBox();
  autoFit=false;
  state.scale=Math.min(1.2,graphWrap.clientWidth/320);
  state.tx=graphWrap.clientWidth/2-(box.x+box.width/2)*state.scale;
  state.ty=graphWrap.clientHeight/2-(box.y+Math.min(box.height/2,90))*state.scale;
  applyTransform();
};

const symbols={
  R:"M1 12h4l2-5 4 10 4-10 3 10 2-5h3",
  C:"M2 12h7m0-7v14m6-14v14m0-7h7",
  D:"M2 12h5V6l10 6-10 6v-6m10-6v12m0-6h5",
  LED:"M1 14h5V8l9 6-9 6v-6m9-6v12m0-6h7M12 6l4-4m-3 0h3v3m1 4 4-4m-3 0h3v3",
  Q:"M2 12h5M7 6v12m4-13v14m0-11h7V2m-7 14h7v6m-4-9 3 3-3 3",
  K:"M2 16h4l11-9m1 9h4M8 6h4"
};
function short(value,limit){
  const chars=Array.from(value||"");
  return esc(chars.length>limit?chars.slice(0,limit-1).join("")+"…":value||"");
}
function lcscLink(code){
  return code?`<a href="https://so.szlcsc.com/global.html?k=${encodeURIComponent(code)}" target="_blank" rel="noopener">${esc(code)}</a>`:"-";
}

function matchesPart(p){
  return !state.search || [p.ref,p.value,p.footprint,p.lcsc,...p.pins.map(pin=>pin.net)]
    .some(v=>v && v.toLowerCase().includes(state.search.trim().toLowerCase()));
}
// Each group is a bipartite drawing. Order nearby nets by shared components,
// then place parts on either side of their average network position.
function orderParts(parts){
  const members=new Map();
  for(const p of parts){
    for(const pin of p.pins){
      if(pin.kind==="rail")continue;
      if(!members.has(pin.net))members.set(pin.net,new Set());
      members.get(pin.net).add(p);
    }
  }
  const neighbors=new Map();
  for(const [name,refs] of members){
    if(refs.size>1)neighbors.set(name,new Set());
  }
  for(const p of parts){
    const names=[...new Set(p.pins.map(pin=>pin.net).filter(n=>neighbors.has(n)))];
    for(let i=1;i<names.length;i++){
      neighbors.get(names[i-1]).add(names[i]);
      neighbors.get(names[i]).add(names[i-1]);
    }
  }
  const degree=n=>neighbors.get(n).size;
  const rank=new Map();
  const seeds=[...neighbors.keys()].sort((a,b)=>degree(a)-degree(b));
  for(const seed of seeds){
    const stack=[seed];
    while(stack.length){
      const n=stack.pop();
      if(rank.has(n))continue;
      rank.set(n,rank.size);
      stack.push(...[...neighbors.get(n)].filter(k=>!rank.has(k)).sort((a,b)=>degree(b)-degree(a)));
    }
  }
  return parts.map(p=>{
    const pins=[...p.pins].sort((a,b)=>(rank.get(a.net)??Infinity)-(rank.get(b.net)??Infinity));
    const ranks=pins.map(pin=>rank.get(pin.net)).filter(v=>v!==undefined);
    const pos=ranks.length?ranks.reduce((a,b)=>a+b,0)/ranks.length:Infinity;
    return {p,pins,pos};
  }).sort((a,b)=>a.pos-b.pos);
}

const CARD=252, HEAD=48, ROW=26, PAD=32;
// Edges within a bank cross exactly when their endpoint orders disagree.
function crossings(layout){
  let count=0;
  for(const side of [0,1]){
    const ys=layout.cards.filter(c=>c.side===side).flatMap(c=>c.points)
      .filter(pt=>pt.hub).map(pt=>pt.hub.y);
    for(let i=0;i<ys.length;i++)for(let j=0;j<i;j++)if(ys[j]>ys[i])count++;
  }
  return count;
}

function layoutGroup(parts,top,width){
  const items=orderParts(parts);
  let layout=place(items,top,width);
  if(trace || items.length>16 || layout.hubs.length>24)return layout;
  let best=crossings(layout);
  for(let gap=1;gap<=3 && best;gap++){
    for(let j=gap;j<items.length && best;j++){
      const i=j-gap;
      [items[i],items[j]]=[items[j],items[i]];
      const candidate=place(items,top,width);
      const score=crossings(candidate);
      if(score<best){layout=candidate;best=score;}
      else [items[i],items[j]]=[items[j],items[i]];
    }
  }
  return layout;
}

function place(items,top,width){
  const cards=[], nets=new Map(), bottom=[top,top];
  for(const {p,pins} of items){
    const side=width<700 || bottom[0]<=bottom[1]?0:1;
    const x=side?width-PAD-CARD:PAD, y=bottom[side];
    const h=HEAD+Math.max(1,pins.length)*ROW+6;
    const card={p,x,y,h,side,points:[]};
    cards.push(card);
    bottom[side]+=h+18;
    pins.forEach((pin,i)=>{
      const pt={pin,side,x:side?x:x+CARD,y:y+HEAD+i*ROW+ROW/2};
      card.points.push(pt);
      if(!nets.has(pin.net))nets.set(pin.net,[]);
      nets.get(pin.net).push(pt);
    });
  }

  const hubs=[];
  for(const [name,points] of nets){
    const n=netMap[name];
    if(n.kind==="rail" && !state.showRailWires && name!==trace)continue;
    // Long links continue by name. Trace mode includes every endpoint on one bus.
    points.sort((a,b)=>a.y-b.y);
    let run=[];
    function finish(){
      if(run.length<2 && !trace)return;
      const y=run.reduce((sum,pt)=>sum+pt.y,0)/run.length;
      const hub={name,points:run,y};
      for(const pt of run)pt.hub=hub;
      hubs.push(hub);
    }
    for(const point of points){
      if(!trace && items.length>12 && run.length && point.y-run[0].y>330){finish();run=[];}
      run.push(point);
    }
    finish();
  }
  hubs.sort((a,b)=>a.y-b.y);
  let floor=top-32;
  for(const hub of hubs){
    hub.y=Math.max(hub.y,floor+54);
    floor=hub.y;
  }
  // Reorder displayed pins within each card without changing the pin mapping.
  for(const card of cards){
    const slots=card.points.map(pt=>pt.y);
    card.points.sort((a,b)=>(a.hub?.y??Infinity)-(b.hub?.y??Infinity));
    card.points.forEach((pt,i)=>pt.y=slots[i]);
  }
  for(const hub of hubs)hub.points.sort((a,b)=>a.y-b.y);
  return {cards,hubs,end:Math.max(...bottom,floor+36)};
}

function drawHub(hub,cx,half,cls){
  const {name,points,y}=hub;
  const color=netColors.get(name);
  const remote=points.length<netMap[name].degree;

  let lines="",dots="";
  for(const side of [0,1]){
    const bank=points.filter(pt=>pt.side===side);
    const end=cx+(side?half:-half);
    bank.forEach((pt,i)=>{
      const dy=(i-(bank.length-1)/2)*Math.min(10,24/Math.max(1,bank.length-1));
      const ey=trace?pt.y:y+dy;
      const bend=(end-pt.x)*.52;
      const d=`M${pt.x} ${pt.y} C${pt.x+bend} ${pt.y} ${end-bend} ${ey} ${end} ${ey}`;
      lines+=`<path class="clearance" d="${d}"/><path class="wire" d="${d}"/><path class="hit" d="${d}"/>`;
      dots+=`<circle cx="${end}" cy="${ey}" r="3" fill="currentColor"/>`;
    });
    if(trace && bank.length){
      lines+=`<path class="wire" d="M${end} ${Math.min(bank[0].y,y)} V${Math.max(bank[bank.length-1].y,y)}"/>`;
    }
  }
  return `<g class="route ${cls}" data-net="${esc(name)}" color="${color}">
    <title>${esc(name)} · ${points.length} / ${netMap[name].degree} 个引脚</title>
    ${lines}
    <rect x="${cx-half}" y="${y-18}" width="${2*half}" height="36" rx="10" fill="var(--panel)" stroke="currentColor" stroke-width="1.5"/>
    <rect x="${cx-half}" y="${y-18}" width="${2*half}" height="36" rx="10" fill="currentColor" opacity=".09"/>
    <text x="${cx}" y="${y+5}" text-anchor="middle" font-size="14" font-weight="700" class="mono" fill="currentColor">${short(name,remote?15:17)}${remote?" ↗":""}</text>
    ${dots}</g>`;
}

function drawCard({p,x,y,h,side,points},cls,selected){
  const symbol=symbols[p.prefix] || paths.chip;
  const active=state.hlPart===p.ref;
  let svg=`<g class="part-card ${cls}" data-ref="${esc(p.ref)}">
    <title>${esc([p.ref,p.value,p.footprint].filter(Boolean).join(" · "))}</title>
    <rect x="${x}" y="${y}" width="${CARD}" height="${h}" rx="10" fill="var(--panel)" stroke="${active?"var(--accent)":"var(--border)"}" stroke-width="${active?2.5:1.4}"/>
    <rect x="${x+11}" y="${y+9}" width="30" height="30" rx="7" fill="var(--accent-soft)"/>
    <g transform="translate(${x+15} ${y+13}) scale(.92)" fill="none" stroke="var(--accent)" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"><path d="${symbol}"/></g>
    <text x="${x+50}" y="${y+21}" fill="var(--text)" font-size="16" font-weight="700" class="mono">${short(p.ref,8)}</text>
    <text x="${x+CARD-12}" y="${y+21}" fill="var(--text)" font-size="14" text-anchor="end" class="mono">${short(p.value,Math.min(16,21-Math.min(9,p.ref.length)))}</text>
    <text x="${x+50}" y="${y+37}" fill="var(--text-dim)" font-size="12" class="mono">${short(trace?(p.templateInst||p.block):p.footprint,25)}</text>
    <path d="M${x+1} ${y+46}h${CARD-2}" stroke="var(--border)"/>`;
  for(const pt of points){
    const {pin,y:py}=pt;
    const remote=!pt.hub && netMap[pin.net].degree>1 && (pin.kind!=="rail" || state.showRailWires);
    const label=short(pin.net,remote?15:17)+(remote?" ↗":"");
    svg+=`<g class="pin-row ${selected.has(pin.net)?"hl":""}" data-net="${esc(pin.net)}" color="${netColors.get(pin.net)}">
      <title>${esc(p.ref)}.${esc(pin.pin)} · ${esc(pin.net)}</title>
      <rect class="pin-bg" x="${x+3}" y="${py-12}" width="${CARD-6}" height="24" rx="4" fill="transparent"/>
      <text x="${side?x+CARD-14:x+14}" y="${py+5}" text-anchor="${side?"end":"start"}" fill="var(--text)" font-size="13" class="mono">${short(pin.pin,9)}</text>
      <text x="${side?x+14:x+CARD-14}" y="${py+5}" text-anchor="${side?"start":"end"}" fill="currentColor" font-size="13" class="mono">${label}</text>
      <circle cx="${pt.x}" cy="${py}" r="4" stroke="currentColor" stroke-width="1.7" fill="${pt.hub?"currentColor":"var(--panel)"}"/>
    </g>`;
  }
  return svg+"</g>";
}

function renderGraph(reset=false){
  const parts=trace ? DATA.parts.filter(p=>p.pins.some(pin=>pin.net===trace))
    .map(p=>({...p,pins:p.pins.filter(pin=>pin.net===trace)})) : scope.parts.filter(matchesPart);
  if(trace)$("globalSearch").value="";
  else if($("globalSearch").value!==state.search)$("globalSearch").value=state.search;
  $("scope").textContent=(trace || scope.label)+" · "+parts.length+" 个器件";
  $("back").hidden=!trace;
  $("graphEmpty").hidden=parts.length>0;
  $("clearHlBtn").hidden=!(state.hlNet || state.hlPart) || !!trace;
  $("showRailWires").parentElement.hidden=!!trace;
  const groups=new Map();
  for(const p of parts){
    const key=trace || (p.templateInst ? `${p.block} · ${p.templateInst}` : p.block);
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(p);
  }
  const order=new Map(DATA.blocks.map((b,i)=>[b.name,i]));
  const selected=new Set(), related=new Set();
  if(state.hlPart)related.add(state.hlPart);
  if(state.hlNet)selected.add(state.hlNet);
  else if(state.hlPart)for(const pin of partMap[state.hlPart].pins){
    if(pin.kind!=="rail" || state.showRailWires)selected.add(pin.net);
  }
  for(const n of selected)for(const pin of netMap[n].pins)related.add(pin.ref);
  const highlight=(state.hlPart || state.hlNet) && !trace;
  graphWidth=window.innerWidth<600?534:window.innerWidth<850?820:1000;
  let top=16,svg="";
  for(const [title,group] of [...groups].sort((a,b)=>order.get(a[1][0].block)-order.get(b[1][0].block))){
    const {cards,hubs,end}=layoutGroup(group,top+58,graphWidth);
    if(top===16)firstHeight=end+4;
    const half=hubs.reduce((w,h)=>Math.max(w,Math.min(91,Math.ceil(h.name.length*4.3)+24)),48);
    const center=graphWidth<700?graphWidth-PAD-half:graphWidth/2;
    svg+=`<rect x="12" y="${top}" width="${graphWidth-24}" height="${end-top+4}" rx="14" fill="var(--panel)" fill-opacity=".45" stroke="var(--border)"/>
      <g transform="translate(32 ${top+18}) scale(.85)" fill="none" stroke="var(--accent)" stroke-width="2"><path d="${paths.layers}"/></g>
      <text x="62" y="${top+34}" fill="var(--text)" font-size="17" font-weight="600">${short(title,graphWidth<700?26:54)}</text>
      <text x="${graphWidth-34}" y="${top+34}" fill="var(--text-dim)" text-anchor="end" font-size="14">${group.length} 个器件 · ${new Set(group.flatMap(p=>p.pins.map(pin=>pin.net))).size} 个网络</text>`;
    hubs.sort((a,b)=>Number(selected.has(a.name))-Number(selected.has(b.name)));
    for(const h of hubs)svg+=drawHub(h,center,half,selected.has(h.name)?"hl":highlight?"dim":"");
    for(const c of cards)svg+=drawCard(c,highlight && !related.has(c.p.ref)?"dim":"",selected);
    top=end+24;
  }
  if(!groups.size)firstHeight=1;
  graphHeight=top;
  const vp=$("viewport");
  vp.classList.remove("tracing");
  vp.innerHTML=svg;
  if(reset || autoFit)fit();else applyTransform();
}

$("viewport").onpointerover=e=>{
  if(e.pointerType==="touch" || drag)return;
  const net=e.target.closest("[data-net]")?.dataset.net;
  if(net===e.relatedTarget?.closest?.("[data-net]")?.dataset.net)return;
  for(const el of $("viewport").querySelectorAll("[data-net]"))el.classList.toggle("hot",el.dataset.net===net);
  $("viewport").classList.toggle("tracing",!!net);
};
$("viewport").onpointerleave=()=>{
  $("viewport").classList.remove("tracing");
  for(const el of $("viewport").querySelectorAll(".hot"))el.classList.remove("hot");
};

// Render Nets Table
document.querySelectorAll("[data-netkind]").forEach(btn => {
  btn.onclick = () => {
    state.netKindFilter = btn.dataset.netkind;
    document.querySelectorAll("[data-netkind]").forEach(b => b.classList.toggle("active", b === btn));
    renderNets();
  };
});
function renderNets() {
  const q = state.search.trim().toLowerCase();
  const rows = DATA.nets.filter(n => {
    if (state.netKindFilter !== "all" && n.kind !== state.netKindFilter) return false;
    if (!q) return true;
    return n.name.toLowerCase().includes(q) || n.pins.some(p => p.ref.toLowerCase().includes(q) || (p.value||"").toLowerCase().includes(q));
  });
  document.getElementById("netsTbody").innerHTML = rows.map(n => `
    <tr data-net="${esc(n.name)}" style="cursor:pointer;">
      <td class="mono"><b>${esc(n.name)}</b></td>
      <td><span class="pill ${pillClass(n.name, n.kind)}">${kinds[pillClass(n.name,n.kind)]}</span></td>
      <td>${n.degree}</td>
      <td class="mono">${n.pins.map(p => `${esc(p.ref)}.${esc(p.pin)}`).join(", ")}</td>
    </tr>
  `).join("") || emptyRow(4);
}

function emptyRow(cols){return `<tr><td class="empty" colspan="${cols}">没有匹配的结果</td></tr>`;}

// Render BOM Table
document.getElementById("bomGroupedBtn").onclick = () => {
  state.bomGrouped = true;
  document.getElementById("bomGroupedBtn").classList.add("active");
  document.getElementById("bomFlatBtn").classList.remove("active");
  renderBom();
};
document.getElementById("bomFlatBtn").onclick = () => {
  state.bomGrouped = false;
  document.getElementById("bomFlatBtn").classList.add("active");
  document.getElementById("bomGroupedBtn").classList.remove("active");
  renderBom();
};
function renderBom() {
  const filtered = DATA.parts.filter(matchesPart);
  if (state.bomGrouped) {
    document.getElementById("bomThead").innerHTML =
      `<tr><th>值 / 型号</th><th>封装</th><th>立创编号</th><th>数量</th><th>位号列表</th></tr>`;
    const grp = new Map();
    filtered.forEach(p => {
      const k = JSON.stringify([p.value,p.footprint,p.lcsc]);
      if (!grp.has(k)) grp.set(k, { value: p.value, fp: p.footprint, lcsc: p.lcsc, refs: [] });
      grp.get(k).refs.push(p.ref);
    });
    document.getElementById("bomTbody").innerHTML = [...grp.values()].map(g => `
      <tr>
        <td class="mono"><b>${esc(g.value || "-")}</b></td>
        <td class="mono">${esc(g.fp || "-")}</td>
        <td class="mono">${lcscLink(g.lcsc)}</td>
        <td><b>${g.refs.length}</b></td>
        <td class="mono">${g.refs.map(r => `<button class="ref" data-ref="${esc(r)}">${esc(r)}</button>`).join(", ")}</td>
      </tr>
    `).join("") || emptyRow(5);
  } else {
    document.getElementById("bomThead").innerHTML =
      `<tr><th>位号</th><th>值 / 型号</th><th>封装</th><th>立创编号</th><th>模块 / 实例</th><th>备注</th></tr>`;
    document.getElementById("bomTbody").innerHTML = filtered.map(p => `
      <tr data-ref="${esc(p.ref)}" style="cursor:pointer;">
        <td class="mono"><b>${esc(p.ref)}</b></td>
        <td class="mono">${esc(p.value || "-")}</td>
        <td class="mono">${esc(p.footprint || "-")}</td>
        <td class="mono">${lcscLink(p.lcsc)}</td>
        <td>${esc(p.block)}${p.templateInst ? ` <span style="color:var(--text-dim)">(${esc(p.templateInst)})</span>` : ""}</td>
        <td>${esc(p.note || "")}</td>
      </tr>
    `).join("") || emptyRow(6);
  }
}

// Render Review (ERC + Rails + Notes)
function renderReview() {
  const ercHtml = (DATA.erc.errors.length === 0 && DATA.erc.warnings.length === 0)
    ? `<div class="erc-item ok">✓ 未发现任何 ERC 错误或警告。</div>`
    : DATA.erc.errors.map(e => `<div class="erc-item err"><b>ERROR:</b> ${esc(e)}</div>`).join("") +
      DATA.erc.warnings.map(w => `<div class="erc-item warn"><b>WARN:</b> ${esc(w)}</div>`).join("");

  const railsHtml = DATA.rails.length
    ? `<table><thead><tr><th>电源轨</th><th>属性</th><th>连接引脚数</th></tr></thead><tbody>` +
      DATA.rails.map(r => {
        const attrs = Object.entries(r.attrs).map(([k, v]) => `${k}: ${v}`).join(", ") || "-";
        const deg = netMap[r.name] ? netMap[r.name].degree : 0;
        return `<tr><td class="mono"><b>${esc(r.name)}</b></td><td class="mono">${esc(attrs)}</td><td>${deg}</td></tr>`;
      }).join("") + `</tbody></table>`
    : `<span style="color:var(--text-dim)">未显式声明 rails</span>`;

  const notesHtml = DATA.blocks.filter(b => b.notes.length > 0).map(b => `
    <div style="margin-bottom:10px;">
      <b>${esc(b.name)}</b> ${b.title ? `<span style="color:var(--text-dim)">— ${esc(b.title)}</span>` : ""}
      <ul style="margin:6px 0 0 18px;padding:0;">
        ${b.notes.map(n => `<li style="margin:3px 0;">${esc(n)}</li>`).join("")}
      </ul>
    </div>
  `).join("") || `<span style="color:var(--text-dim)">暂无设计备注</span>`;

  document.getElementById("reviewContent").innerHTML = `
    <div class="card-box"><h3>ERC 检查结果</h3>${ercHtml}</div>
    <div class="card-box"><h3>电源轨 (Rails)</h3>${railsHtml}</div>
    <div class="card-box"><h3>模块设计备注 (Notes)</h3>${notesHtml}</div>
  `;
}

function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function renderCurrent() {
  if (state.tab === "graph") renderGraph(true);
  else if (state.tab === "nets") renderNets();
  else if (state.tab === "bom") renderBom();
  else if (state.tab === "review") renderReview();
}

window.addEventListener("resize",()=>{if(state.tab==="graph")renderGraph(true);});
renderCurrent();
</script>
</body>
</html>
"""
