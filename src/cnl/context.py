"""Scoped, read-only descriptions of the resolved circuit for people and agents."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

from .model import Circuit, is_non_polar, ref_prefix, ref_sort_key


def _channel(c: Circuit, instance: str):
    matches = []
    for b in c.blocks.values():
        for key in b.instances:
            name = key.partition(":")[2]
            if instance in (name, f"{b.name}.{name}"):
                matches.append((b.name, key))
    if not matches:
        raise ValueError(f"unknown instance {instance}")
    if len(matches) > 1:
        raise ValueError(f"ambiguous instance {instance}, specify Block.{instance}")
    return matches[0]


def _neighborhood(c: Circuit, part: str):
    """Follow one adjacent two-terminal part, without walking through a rail."""
    counts = Counter(r for pins in c.nets.values() for r, _ in pins)
    nearby = {part}
    for name, pins in c.nets.items():
        if c.net_kind(name) == "rail" or not any(ref == part for ref, _ in pins):
            continue
        for ref, _ in pins:
            if counts[ref] == 2 and (is_non_polar(ref) or ref_prefix(ref) in ("D", "LED")):
                nearby.add(ref)
    return nearby


def render_context(c: Circuit, *, part: Optional[str] = None, net: Optional[str] = None,
                   block: Optional[str] = None, instance: Optional[str] = None) -> str:
    """Keep signal boundaries visible while limiting global supply fan-out."""
    channel = None
    if instance:
        block, channel = _channel(c, instance)
    if block and block not in c.blocks:
        raise ValueError(f"unknown block {block}")
    if part and part not in c.parts:
        raise ValueError(f"unknown part {part}")
    if net and net not in c.nets:
        raise ValueError(f"unknown net {net}")

    scope = part or net or (f"{block} / {channel}" if channel else block)
    lines = [f"BOARD {c.board_name} | {len(c.parts)} parts, {len(c.nets)} nets"]
    if c.board_desc:
        lines.append(c.board_desc)
    if scope:
        lines.append(f"FOCUS {scope}")

    # Block statements may touch a shared package declared outside the instance.
    statements = [s for s in c.connections if (not block or s.block == block)
                  and (not channel or s.instance == channel)]
    used = {pin for s in statements for pin in s.pins} if block else set()
    if part:
        local = _neighborhood(c, part)
    elif net:
        local = {ref for ref, _ in c.nets[net]}
    else:
        local = {p.ref for p in c.parts.values() if (not block or p.block == block)
                 and (not channel or p.template_inst == channel)}

    visible = {}
    for name, pins in c.nets.items():
        if net and net != name:
            continue
        nearby = {p for p in pins if p[0] in local or p in used}
        if (part or block) and not nearby:
            continue
        visible[name] = nearby if (part or block) and c.net_kind(name) == "rail" else pins

    intent = []
    refs = local | {r for pins in visible.values() for r, _ in pins}
    for stmt in statements:
        if not stmt.text:
            continue
        if part and not any(r == part for r, _ in stmt.pins):
            continue
        if net and not stmt.pins.intersection(c.nets[net]):
            continue
        refs.update(r for r, _ in stmt.pins)
        prefix = "" if channel or part else (stmt.instance or stmt.block) + " | "
        intent.append("  " + prefix + stmt.text)

    groups = defaultdict(list)
    for ref in sorted(refs, key=lambda r: (r != part, ref_sort_key(r))):
        p = c.parts.get(ref)
        if not p:
            groups["UNDECLARED"].append(ref)
            continue
        group = " / ".join(filter(None, [p.block, p.template_inst])) or "Global"
        role = f" ({p.role})" if p.role else ""
        fields = [ref + role, p.value, f"[{p.footprint}]" if p.footprint else "",
                  f"#{p.lcsc}" if p.lcsc else "", p.note]
        groups[group].append(" ".join(filter(None, fields)))
    for group, parts in groups.items():
        lines.append(f"\nPARTS {group}")
        lines.extend("  " + row for row in parts)

    if intent:
        lines.extend(["\nINTENT (source)", *intent])

    if part:
        # Include the supply pins of parts already shown, e.g. both ends of a clamp.
        for name in visible:
            if c.net_kind(name) == "rail":
                visible[name] = {p for p in c.nets[name] if p[0] in refs}

    aliases = defaultdict(list)
    for key, mapping in c.units.items():
        ref, unit = key.split(".")
        for label, number in mapping.items():
            aliases[ref, number].append(f"{unit}.{label}")

    def endpoint(ref: str, pin: str) -> str:
        nums = c.resolve_pin_to_number(ref, pin)
        if nums != [pin]:
            return f"{ref}.{pin}[{'/'.join(nums)}]"
        labels = aliases[ref, pin]
        if labels:
            return f"{ref}.{pin}[{'/'.join(labels)}]"
        return f"{ref}.{pin}"

    lines.append("\nNETS (resolved)")
    for name, pins in sorted(visible.items(), key=lambda item: (
            bool(part) and not any(r == part for r, _ in item[1]), item[0])):
        kind = c.net_kind(name)
        tag = f" [{kind}]" if kind in ("rail", "port") else ""
        attrs = " ".join(f"{k}={v}" for k, v in c.rails.get(name, {}).items())
        if attrs:
            tag += " " + attrs
        ordered = sorted(pins, key=lambda p: (p[0] != part, ref_sort_key(p[0]), ref_sort_key(p[1])))
        ends = ", ".join(endpoint(*p) for p in ordered)
        omitted = len(c.nets[name]) - len(pins)
        tail = f" (+{omitted} other pins)" if omitted else ""
        lines.append(f"  {name}{tag} -- {ends}{tail}")
    if not part and not net:
        for b in c.blocks.values():
            if not block or block == b.name:
                lines.extend(f"NOTE {b.name} | {note}" for note in b.notes)
    return "\n".join(lines) + "\n"
