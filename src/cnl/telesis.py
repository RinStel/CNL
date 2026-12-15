"""JLCEDA Pro Telesis (.tel) reader, writer, CNL decompiler, and topology-aware diff."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .refmatch import resolve_refs
from .model import (
    Circuit,
    Part,
    is_non_polar,
    normalize_value,
    ref_sort_key,
)


def _unquote_tel(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1]
    return s


def _quote_tel(s: str) -> str:
    if re.match(r"^[A-Za-z0-9_]+$", s):
        return s
    return f"'{s}'"


def parse_tel(path: Path) -> Circuit:
    """Parse JLCEDA Pro Telesis (.tel) netlist into a Circuit object."""
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    circuit = Circuit(board_name=path.stem)

    section = ""
    buf = ""

    def flush_record(sec: str, record: str) -> None:
        record = record.strip()
        if not record:
            return
        if sec == "PACKAGES":
            if ";" not in record:
                return
            meta_str, refs_str = record.split(";", 1)
            meta_fields = [f.strip() for f in meta_str.split("!")]
            footprint = _unquote_tel(meta_fields[0]) if len(meta_fields) > 0 else ""
            value = _unquote_tel(meta_fields[2]) if len(meta_fields) > 2 else ""
            for ref in refs_str.split():
                ref = ref.strip()
                if ref:
                    circuit.parts[ref] = Part(ref=ref, value=value, footprint=footprint)
        elif sec == "NETS":
            if ";" not in record:
                return
            net_str, pins_str = record.split(";", 1)
            net_name = _unquote_tel(net_str)
            pin_set: Set[Tuple[str, str]] = circuit.nets.setdefault(net_name, set())
            for tok in pins_str.split():
                tok = tok.strip()
                if "." in tok:
                    ref, pin = tok.rsplit(".", 1)
                    pin_set.add((ref, pin))

    for raw in raw_lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("$"):
            if buf:
                flush_record(section, buf)
                buf = ""
            tag = line.split()[0].upper()
            if tag == "$PACKAGES":
                section = "PACKAGES"
            elif tag == "$NETS":
                section = "NETS"
            elif tag in ("$A_PROPERTIES", "$SCHEDULE", "$END"):
                section = tag[1:]
            else:
                section = ""
            continue

        if section not in ("PACKAGES", "NETS"):
            continue

        if line.endswith(","):
            buf += " " + line[:-1].strip()
        else:
            buf += " " + line
            flush_record(section, buf)
            buf = ""

    if buf:
        flush_record(section, buf)

    return circuit


def _collapse_refs(refs: List[str]) -> str:
    """Collapse sorted refs like C26..C33 into compact CNL notation."""
    ordered = sorted(refs, key=ref_sort_key)
    groups: List[str] = []
    i = 0
    while i < len(ordered):
        m = re.match(r"^([A-Za-z_]+)(\d+)$", ordered[i])
        if not m:
            groups.append(ordered[i])
            i += 1
            continue
        pfx, start_num = m.group(1), int(m.group(2))
        end_num = start_num
        j = i + 1
        while j < len(ordered):
            mj = re.match(r"^([A-Za-z_]+)(\d+)$", ordered[j])
            if mj and mj.group(1) == pfx and int(mj.group(2)) == end_num + 1:
                end_num += 1
                j += 1
            else:
                break
        if end_num - start_num >= 2:
            groups.append(f"{pfx}{start_num}..{pfx}{end_num}")
        elif end_num == start_num + 1:
            groups.append(f"{pfx}{start_num}")
            groups.append(f"{pfx}{end_num}")
        else:
            groups.append(ordered[i])
        i = j
    return ", ".join(groups)


def export_cnl(circuit: Circuit, pinmap_circuit: Optional[Circuit] = None) -> str:
    """Decompile a Circuit (e.g. from .tel) into compact, readable CNL text."""
    lines: List[str] = []
    lines.append(f"board {circuit.board_name}")
    lines.append("")

    rails: List[str] = []
    named_nets: List[str] = []
    anon_nets: List[str] = []
    for net_name in sorted(circuit.nets.keys()):
        if (
            net_name.upper() in ("GND", "AGND", "DGND", "PGND")
            or net_name.startswith("+")
            or re.match(r"^\d+V\d*(_|$)", net_name, re.I)
        ):
            rails.append(net_name)
        elif net_name.startswith("$"):
            anon_nets.append(net_name)
        else:
            named_nets.append(net_name)

    if rails:
        lines.append("rails:")
        for r in rails:
            if "GND" in r.upper():
                lines.append(f"  {r} {{ gnd }}")
            else:
                lines.append(f"  {r}")
        lines.append("")

    grouped_parts: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for ref, p in circuit.parts.items():
        val = p.value if p.value and p.value != "{Value}" else "TBD"
        grouped_parts[(val, p.footprint)].append(ref)

    lines.append("parts:")
    part_entries: List[Tuple[Tuple[str, int, str], str]] = []
    for (val, fp), refs in grouped_parts.items():
        first_key = min(ref_sort_key(r) for r in refs)
        ref_str = _collapse_refs(refs)
        fp_part = f" [{fp}]" if fp else ""
        part_entries.append((first_key, f"  {ref_str} = {val}{fp_part}"))
    for _, entry in sorted(part_entries, key=lambda x: x[0]):
        lines.append(entry)
    lines.append("")

    def fmt_pin(ref: str, pin: str) -> str:
        if pinmap_circuit:
            pin = pinmap_circuit.resolve_pin_to_name(ref, pin)
        return f"{ref}.{pin}"

    def emit_net_block(title: str, net_list: List[str], op: str = "--") -> None:
        if not net_list:
            return
        lines.append(f"block {title}:")
        lines.append("  net:")
        for net_name in net_list:
            pins = sorted(circuit.nets[net_name], key=lambda x: (ref_sort_key(x[0]), x[1]))
            pin_list = ", ".join(fmt_pin(r, p) for r, p in pins)
            lines.append(f"    {net_name} {op} {pin_list}")
        lines.append("")

    emit_net_block("Power_Rails", rails, "--")
    emit_net_block("Named_Signals", named_nets, "--")
    emit_net_block("Internal_Nets", anon_nets, "--")

    return "\n".join(lines).rstrip() + "\n"


def export_tel(circuit: Circuit) -> str:
    """Export a CNL Circuit to Telesis (.tel) format."""
    lines: List[str] = ["$PACKAGES"]
    grouped: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for ref, p in circuit.parts.items():
        fp = p.footprint or "UNKNOWN"
        val = p.value or "{Value}"
        grouped[(fp, val)].append(ref)

    for (fp, val), refs in sorted(grouped.items()):
        ref_list = " ".join(sorted(refs, key=ref_sort_key))
        lines.append(f"{fp} ! {fp} ! {_quote_tel(val)} ; {ref_list}")

    lines.append("$A_PROPERTIES")
    lines.append("$NETS")
    for net_name in sorted(circuit.nets.keys()):
        phys_pins: List[str] = []
        for ref, pin in sorted(circuit.nets[net_name], key=lambda x: (ref_sort_key(x[0]), x[1])):
            for pnum in circuit.resolve_pin_to_number(ref, pin):
                phys_pins.append(f"{ref}.{pnum}")
        lines.append(f"{_quote_tel(net_name)} ; {' '.join(sorted(set(phys_pins)))}")

    lines.append("$SCHEDULE")
    lines.append("$END")
    return "\n".join(lines) + "\n"


def _expand_to_physical_nets(circuit: Circuit) -> Dict[str, Set[Tuple[str, str]]]:
    phys: Dict[str, Set[Tuple[str, str]]] = {}
    for net_name, pins in circuit.nets.items():
        pset: Set[Tuple[str, str]] = set()
        for ref, pin in pins:
            for pnum in circuit.resolve_pin_to_number(ref, pin):
                pset.add((ref, pnum))
        phys[net_name] = pset
    return phys


def _comparison_nets(circuit: Circuit) -> Dict[str, Set[Tuple[str, str]]]:
    """Ignore terminal order only for actual 1/2 pairs on distinct networks."""
    nets = _expand_to_physical_nets(circuit)
    terminals = defaultdict(list)
    for name, pins in nets.items():
        for ref, pin in pins:
            if is_non_polar(ref):
                terminals[ref].append((name, pin))
    swappable = {ref for ref, ends in terminals.items()
                 if len(ends) == 2 and ends[0][0] != ends[1][0]
                 and {ends[0][1], ends[1][1]} == {"1", "2"}}
    return {name: {(ref, "*" if ref in swappable else pin) for ref, pin in pins}
            for name, pins in nets.items()}


def _net_signature(pins: Set[Tuple[str, str]]) -> Tuple[frozenset, frozenset]:
    anchors = frozenset((r, p) for r, p in pins if p != "*")
    np_refs = frozenset(r for r, p in pins if p == "*")
    return anchors, np_refs


def _exact_matches(design, target):
    """Reserve every exact match before pairing remaining nets for diagnostics."""
    buckets = defaultdict(list)
    matches = {}
    for name in sorted(target, reverse=True):
        if design.get(name) == target[name]:
            matches[name] = name
        else:
            buckets[target[name]].append(name)
    for name in sorted(design):
        if name not in matches and buckets[design[name]]:
            matches[name] = buckets[design[name]].pop()
    return matches


def diff_circuits(
    design: Circuit, target: Circuit, subset: bool = False, *,
    match_refs: bool = False, map_refs: Tuple[str, ...] = (), show_mapping: bool = False
) -> Tuple[List[str], List[str], List[str]]:
    """
    Compare CNL design against JLCEDA .tel target.
    Returns (errors, warnings, info).
    """
    errors: List[str] = []
    warnings: List[str] = []
    info: List[str] = []

    d_nets = _comparison_nets(design)
    t_nets_full = _comparison_nets(target)
    try:
        mapping, choices, groups = resolve_refs(design, target, d_nets, t_nets_full, subset, match_refs, map_refs)
    except ValueError as exc:
        return [str(exc)], [], []

    grouped = {}
    for sources, targets in groups:
        label = f"{{{', '.join(sources)}}} <-> {{{', '.join(targets)}}}"
        info.append(f"[REF GROUP] {label} (interchangeable, individual identities unknown)")
        grouped.update((ref, label) for ref in sources)
    mapped = set(mapping.values())
    for ref in sorted(mapping, key=ref_sort_key):
        if ref not in grouped and ref != mapping[ref]:
            info.append(f"[REF MAP] {ref} -> {mapping[ref]}")
    for r in sorted(design.parts.keys() - mapping.keys(), key=ref_sort_key):
        options = choices.get(r)
        if options:
            errors.append(f"[REF AMBIGUOUS] {r} candidates: {', '.join(options)} (use --map-ref)")
        else:
            reason = "no compatible TEL candidate" if match_refs else "not found in target .tel"
            errors.append(f"[PART MISSING] {r} ({design.parts[r].value}) {reason}")
    if not subset:
        pending = {dst for options in choices.values() for dst in options}
        for r in sorted(target.parts.keys() - mapped - pending, key=ref_sort_key):
            errors.append(f"[PART EXTRA] {r} ({target.parts[r].value}) unmatched in .tel")
    if errors and (match_refs or map_refs):
        info.insert(0, f"Resolved {len(mapping)}/{len(design.parts)} parts. Network comparison pending.")
        return errors, warnings, info

    placeholder_count = 0
    for r in sorted(mapping, key=ref_sort_key):
        dp, tp = design.parts[r], target.parts[mapping[r]]
        if tp.value in ("{Value}", "", "TBD"):
            placeholder_count += 1
        elif dp.value and normalize_value(dp.value) != normalize_value(tp.value):
            label = r if r == mapping[r] else f"{r} -> {mapping[r]}"
            warning = f"[VALUE DIFF]   {grouped.get(r, label)}: CNL='{dp.value}' vs TEL='{tp.value}'"
            if warning not in warnings:
                warnings.append(warning)

    if placeholder_count:
        info.append(
            f"Note: {placeholder_count} TEL part(s) lack a concrete value (value check skipped)."
        )

    # Expand semantic pins before translating references so design pinmaps still apply.
    d_nets = {name: {(mapping.get(r, r), p) for r, p in pins} for name, pins in d_nets.items()}
    t_nets: Dict[str, Set[Tuple[str, str]]] = {}
    for tname, tpins in t_nets_full.items():
        if subset:
            proj = {(r, p) for r, p in tpins if r in mapped}
            if proj:
                t_nets[tname] = proj
        else:
            t_nets[tname] = tpins

    d_sigs = {name: _net_signature(pins) for name, pins in d_nets.items()}
    t_sigs = {name: _net_signature(pins) for name, pins in t_nets.items()}
    exact = _exact_matches(d_sigs, t_sigs)
    matched_target_nets = set(exact.values())
    if show_mapping:
        info.extend(f"[NET MAP] {name} -> {exact[name]}" for name in sorted(exact))

    for dname in sorted(d_nets.keys() - exact.keys()):
        dpins = d_nets[dname]
        d_anc, d_np = d_sigs[dname]
        best_tn: Optional[str] = None
        best_score = 0
        for tn, (t_anc, t_np) in t_sigs.items():
            if tn in matched_target_nets:
                continue
            score = len(d_anc & t_anc) * 2 + len(d_np & t_np)
            if score > best_score:
                best_score = score
                best_tn = tn

        if best_tn is not None and best_score > 0:
            matched_target_nets.add(best_tn)
            t_anc, t_np = t_sigs[best_tn]
            miss_anc = sorted(d_anc - t_anc)
            extra_anc = sorted(t_anc - d_anc)
            miss_np = sorted(d_np - t_np, key=ref_sort_key)
            extra_np = sorted(t_np - d_np, key=ref_sort_key)
            detail_parts = []
            if miss_anc:
                detail_parts.append(
                    "missing pins: " + ", ".join(f"{r}.{p}" for r, p in miss_anc)
                )
            if extra_anc:
                detail_parts.append(
                    "extra pins: " + ", ".join(f"{r}.{p}" for r, p in extra_anc)
                )
            if miss_np:
                detail_parts.append("missing two-terminal parts: " + ", ".join(miss_np))
            if extra_np:
                detail_parts.append("extra two-terminal parts: " + ", ".join(extra_np))
            errors.append(
                f"[NET MISMATCH] CNL '{dname}' vs TEL '{best_tn}' -> {'; '.join(detail_parts)}"
            )
        else:
            pin_desc = ", ".join(f"{r}.{p}" for r, p in sorted(dpins))
            errors.append(f"[NET MISSING]  CNL '{dname}' ({pin_desc}) has no matching net in .tel")

    if not subset:
        for tn in sorted(set(t_nets.keys()) - matched_target_nets):
            pin_desc = ", ".join(f"{r}.{p}" for r, p in sorted(t_nets[tn]))
            errors.append(f"[NET EXTRA]    TEL '{tn}' ({pin_desc}) not matched in CNL")

    info.insert(
        0,
        f"Matched {len(exact)}/{len(d_nets)} net(s) topologically"
        + (" (subset mode)." if subset else "."),
    )
    return errors, warnings, info
