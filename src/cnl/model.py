"""Core data models for CNL (Circuit Netlist Language)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

NON_POLAR_PREFIXES = ("R", "C", "L", "FB", "F")
DEFAULT_PINMAPS: Dict[str, Dict[str, str]] = {
    "D": {"1": "A", "2": "K"},
    "LED": {"1": "A", "2": "K"},
}


def ref_prefix(ref: str) -> str:
    m = re.match(r"^([A-Za-z]+)", ref)
    return m.group(1).upper() if m else ""


def ref_sort_key(ref: str) -> Tuple[str, int, str]:
    m = re.match(r"^([A-Za-z_]+)(\d+)(.*)$", ref)
    if m:
        return (m.group(1), int(m.group(2)), m.group(3))
    return (ref, -1, "")


def is_non_polar(ref: str) -> bool:
    return ref_prefix(ref) in NON_POLAR_PREFIXES


def normalize_value(val: str) -> str:
    s = re.sub(r"\s+", "", val)
    s = re.sub(r"(?:Ω|ohms?)$", "", s, flags=re.I)
    # Preserve the multiplier in both 1M and 1M5 while folding model names.
    return re.sub(r"^(\d+(?:\.\d+)?)M(\d*)$", r"\1meg\2", s).lower()


@dataclass
class Part:
    ref: str
    value: str = ""
    footprint: str = ""
    lcsc: str = ""
    note: str = ""
    block: str = ""
    template_inst: str = ""
    role: str = ""


@dataclass
class BlockInfo:
    name: str
    title: str = ""
    notes: List[str] = field(default_factory=list)
    instances: List[str] = field(default_factory=list)


@dataclass
class TemplateDef:
    name: str
    params: List[str]
    defaults: Dict[str, str]
    parts_lines: List[str] = field(default_factory=list)
    net_lines: List[str] = field(default_factory=list)
    note_lines: List[str] = field(default_factory=list)


@dataclass
class Connection:
    block: str
    instance: str
    text: str
    pins: Set[Tuple[str, str]]


class UnionFind:
    """Disjoint-set structure for merging net nodes."""

    def __init__(self) -> None:
        self.parent: Dict[str, str] = {}

    def find(self, x: str) -> str:
        if x not in self.parent:
            self.parent[x] = x
            return x
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        curr = x
        while self.parent[curr] != root:
            nxt = self.parent[curr]
            self.parent[curr] = root
            curr = nxt
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class Circuit:
    board_name: str = "Untitled"
    board_desc: str = ""
    rails: Dict[str, Dict[str, str]] = field(default_factory=dict)
    ports: Set[str] = field(default_factory=set)
    parts: Dict[str, Part] = field(default_factory=dict)
    blocks: Dict[str, BlockInfo] = field(default_factory=dict)
    # pinmap_name -> {pin_num_str: pin_semantic_name}
    pinmaps: Dict[str, Dict[str, str]] = field(default_factory=dict)
    # ref -> pinmap_name
    part_pinmap: Dict[str, str] = field(default_factory=dict)
    templates: Dict[str, TemplateDef] = field(default_factory=dict)
    units: Dict[str, Dict[str, str]] = field(default_factory=dict)
    connections: List[Connection] = field(default_factory=list)
    # Final resolved nets: net_name -> set of (ref, pin)
    nets: Dict[str, Set[Tuple[str, str]]] = field(default_factory=dict)
    # Notes per block
    notes: Dict[str, List[str]] = field(default_factory=lambda: defaultdict(list))
    # Internal builder state
    _uf: UnionFind = field(default_factory=UnionFind, repr=False)
    _node_names: Dict[str, str] = field(default_factory=dict, repr=False)
    _pin_nodes: Set[Tuple[str, str]] = field(default_factory=set, repr=False)
    _anon_counter: int = field(default=0, repr=False)
    _parse_errors: List[str] = field(default_factory=list, repr=False)

    def ensure_block(self, name: str, title: str = "") -> BlockInfo:
        if name not in self.blocks:
            self.blocks[name] = BlockInfo(name=name, title=title)
        elif title and not self.blocks[name].title:
            self.blocks[name].title = title
        return self.blocks[name]

    def _new_anon_net(self, prefix: str = "N") -> str:
        self._anon_counter += 1
        return f"${prefix}{self._anon_counter}"

    def _node_key_net(self, net_name: str) -> str:
        key = f"NET:{net_name}"
        self._uf.find(key)
        self._node_names[key] = net_name
        return key

    def _node_key_pin(self, ref: str, pin: str) -> str:
        key = f"PIN:{ref}.{pin}"
        self._uf.find(key)
        self._pin_nodes.add((ref, pin))
        return key

    def connect_items(self, keys: List[str]) -> None:
        if len(keys) < 2:
            return
        first = keys[0]
        for k in keys[1:]:
            self._uf.union(first, k)

    def finalize_nets(self) -> None:
        """Collapse UnionFind groups into Circuit.nets with best name selection."""
        groups_pins: Dict[str, Set[Tuple[str, str]]] = defaultdict(set)
        groups_names: Dict[str, List[str]] = defaultdict(list)

        for ref, pin in self._pin_nodes:
            root = self._uf.find(f"PIN:{ref}.{pin}")
            groups_pins[root].add((ref, pin))

        for key, name in self._node_names.items():
            root = self._uf.find(key)
            groups_names[root].append(name)

        self.nets = {}
        used_names: Set[str] = set()
        anon_idx = 1

        all_roots = set(groups_pins.keys()) | set(groups_names.keys())
        for root in sorted(all_roots):
            pins = groups_pins.get(root, set())
            names = groups_names.get(root, [])
            if not pins:
                continue

            rail_hits = [n for n in names if n in self.rails or n.upper() == "GND"]
            explicit_hits = [n for n in names if not n.startswith("$")]
            if rail_hits:
                chosen = sorted(set(rail_hits))[0]
            elif explicit_hits:
                chosen = sorted(set(explicit_hits))[0]
            elif names:
                chosen = sorted(set(names))[0]
            else:
                while f"$N{anon_idx}" in used_names:
                    anon_idx += 1
                chosen = f"$N{anon_idx}"
                anon_idx += 1

            base = chosen
            suffix = 2
            while chosen in used_names:
                chosen = f"{base}_{suffix}"
                suffix += 1
            used_names.add(chosen)
            self.nets[chosen] = pins

    def net_kind(self, name: str) -> str:
        if name in self.rails or name.upper() in ("GND", "AGND", "DGND", "PGND"):
            return "rail"
        if name.startswith("+") or re.match(r"^\d+V\d*(_|$)", name, re.I):
            return "rail"
        if name in self.ports:
            return "port"
        if name.startswith("$"):
            return "anon"
        return "signal"

    def get_pinmap_for_ref(self, ref: str) -> Dict[str, str]:
        """Return {pin_num: semantic_name} for a given component ref."""
        if ref in self.part_pinmap:
            pm_name = self.part_pinmap[ref]
            if pm_name in self.pinmaps:
                return self.pinmaps[pm_name]
        if ref in self.pinmaps:
            return self.pinmaps[ref]
        part = self.parts.get(ref)
        if part and part.value in self.pinmaps:
            return self.pinmaps[part.value]
        if part and part.footprint in self.pinmaps:
            return self.pinmaps[part.footprint]
        pfx = ref_prefix(ref)
        if pfx in DEFAULT_PINMAPS:
            return DEFAULT_PINMAPS[pfx]
        return {}

    def resolve_pin_to_number(self, ref: str, pin: str) -> List[str]:
        """Convert semantic pin name (e.g. 'G', 'OUT') to physical pin number(s)."""
        pm = self.get_pinmap_for_ref(ref)
        if not pm:
            return [pin]
        if pin in pm:
            return [pin]
        matches = [num for num, name in pm.items() if name.upper() == pin.upper()]
        if matches:
            return matches
        return [pin]

    def resolve_pin_to_name(self, ref: str, pin_num: str) -> str:
        """Convert physical pin number to semantic pin name if available."""
        pm = self.get_pinmap_for_ref(ref)
        return pm.get(pin_num, pin_num)
