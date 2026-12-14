"""CNL v0.3 Parser (supports import, rails, ports, parts, pinmap, block, template/use, multi-unit IC pins)."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .model import Circuit, Connection, Part, TemplateDef, is_non_polar


def strip_comment(line: str) -> str:
    """Strip '#' comments while preserving quoted strings and #C12345 LCSC codes."""
    in_quote = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '"':
            in_quote = not in_quote
        elif ch == "#" and not in_quote:
            if re.match(r"^#C\d+\b", line[i:]):
                i += 1
                continue
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def expand_ref_spec(spec: str) -> List[str]:
    """Expand 'R1, R2', 'C1..C6', or 'K1_GATE..K4_GATE' into full identifier list."""
    refs: List[str] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if ".." in chunk:
            left, right = chunk.split("..", 1)
            m1 = re.match(r"^([A-Za-z0-9_+-]*?[A-Za-z_])(\d+)([A-Za-z_]*)$", left.strip())
            m2 = re.match(r"^([A-Za-z0-9_+-]*?[A-Za-z_])?(\d+)([A-Za-z_]*)$", right.strip())
            if m1 and m2:
                pfx1, s_num, sfx1 = m1.group(1), int(m1.group(2)), m1.group(3)
                pfx2, e_num, sfx2 = m2.group(1), int(m2.group(2)), m2.group(3)
                if (pfx2 and pfx2 != pfx1) or (sfx2 and sfx2 != sfx1):
                    raise ValueError(f"Mismatched range prefix/suffix: {chunk}")
                step = 1 if e_num >= s_num else -1
                for n in range(s_num, e_num + step, step):
                    refs.append(f"{pfx1}{n}{sfx1}")
                continue
        refs.append(chunk)
    return refs


def parse_part_line(line: str, block_name: str = "", template_inst: str = "") -> List[Part]:
    """Parse '<RefSpec> = <Value> [<Footprint>] [#LCSC] ["Note"]'."""
    if "=" not in line:
        raise ValueError(f"Invalid part line (missing '='): {line}")
    lhs, rhs = line.split("=", 1)
    refs = expand_ref_spec(lhs.strip())

    note = ""
    m_note = re.search(r'"([^"]*)"', rhs)
    if m_note:
        note = m_note.group(1)
        rhs = rhs[: m_note.start()] + rhs[m_note.end() :]

    lcsc = ""
    m_lcsc = re.search(r"#(C\d+)\b", rhs)
    if m_lcsc:
        lcsc = m_lcsc.group(1)
        rhs = rhs[: m_lcsc.start()] + rhs[m_lcsc.end() :]

    footprint = ""
    m_fp = re.search(r"\[([^\]]+)\]", rhs)
    if m_fp:
        footprint = m_fp.group(1).strip()
        rhs = rhs[: m_fp.start()] + rhs[m_fp.end() :]

    value = rhs.strip()
    return [
        Part(
            ref=r,
            value=value,
            footprint=footprint,
            lcsc=lcsc,
            note=note,
            block=block_name,
            template_inst=template_inst,
        )
        for r in refs
    ]


def parse_rail_line(line: str) -> Tuple[str, Dict[str, str]]:
    m = re.match(r"^([^\s{]+)(?:\s*\{([^}]*)\})?$", line.strip())
    if not m:
        raise ValueError(f"Invalid rail line: {line}")
    name = m.group(1)
    attrs: Dict[str, str] = {}
    if m.group(2):
        for kv in m.group(2).split(","):
            kv = kv.strip()
            if not kv:
                continue
            if ":" in kv:
                k, v = kv.split(":", 1)
                attrs[k.strip()] = v.strip()
            else:
                attrs[kv] = "true"
    return name, attrs


class CNLParser:
    def __init__(self) -> None:
        self.circuit = Circuit()
        self._visited: Set[Path] = set()
        self._tpl_notes_added: Set[Tuple[str, str]] = set()

    def parse_file(self, path: Path) -> Circuit:
        abs_path = path.resolve()
        if abs_path in self._visited:
            return self.circuit
        self._visited.add(abs_path)

        text = abs_path.read_text(encoding="utf-8")
        self._parse_lines(text.splitlines(), abs_path.parent, str(abs_path))
        self.circuit.finalize_nets()
        return self.circuit

    def parse_text(self, text: str, base_dir: Optional[Path] = None) -> Circuit:
        self._parse_lines(text.splitlines(), base_dir or Path.cwd(), "<string>")
        self.circuit.finalize_nets()
        return self.circuit

    def _parse_lines(self, raw_lines: List[str], base_dir: Path, source: str) -> None:
        lines: List[Tuple[int, str, int]] = []
        for idx, raw in enumerate(raw_lines, start=1):
            expanded = raw.replace("\t", "  ")
            cleaned = strip_comment(expanded)
            if not cleaned.strip():
                continue
            indent = len(cleaned) - len(cleaned.lstrip(" "))
            lines.append((indent, cleaned.strip(), idx))

        i = 0
        n = len(lines)
        while i < n:
            indent, text, lineno = lines[i]
            if indent != 0:
                self.circuit._parse_errors.append(
                    f"{source}:{lineno}: unexpected top-level indent: {text}"
                )
                i += 1
                continue

            if text.startswith("board "):
                m = re.match(r'^board\s+(\S+)(?:\s+"([^"]*)")?$', text)
                if m:
                    self.circuit.board_name = m.group(1)
                    if m.group(2):
                        self.circuit.board_desc = m.group(2)
                i += 1

            elif text.startswith("import "):
                m = re.match(r'^import\s+"([^"]+)"$', text)
                if not m:
                    self.circuit._parse_errors.append(
                        f"{source}:{lineno}: invalid import syntax: {text}"
                    )
                else:
                    imp_path = (base_dir / m.group(1)).resolve()
                    if not imp_path.exists():
                        self.circuit._parse_errors.append(
                            f"{source}:{lineno}: imported file not found: {imp_path}"
                        )
                    else:
                        self.parse_file(imp_path)
                i += 1

            elif text == "rails:":
                i += 1
                while i < n and lines[i][0] > indent:
                    try:
                        rname, rattrs = parse_rail_line(lines[i][1])
                        self.circuit.rails[rname] = rattrs
                    except ValueError as e:
                        self.circuit._parse_errors.append(f"{source}:{lines[i][2]}: {e}")
                    i += 1

            elif text.startswith("ports:"):
                inline = text[len("ports:") :].strip()
                if inline:
                    self._add_ports(inline, f"{source}:{lineno}")
                    i += 1
                else:
                    i += 1
                    while i < n and lines[i][0] > indent:
                        self._add_ports(lines[i][1], f"{source}:{lines[i][2]}")
                        i += 1

            elif text == "parts:":
                i += 1
                while i < n and lines[i][0] > indent:
                    try:
                        for p in parse_part_line(lines[i][1]):
                            self._add_part(p, f"{source}:{lines[i][2]}")
                    except ValueError as e:
                        self.circuit._parse_errors.append(f"{source}:{lines[i][2]}: {e}")
                    i += 1

            elif text.startswith("unit "):
                self._add_unit(text, f"{source}:{lineno}")
                i += 1

            elif text.startswith("pinmap "):
                m_bind = re.match(r"^pinmap\s+(.+?)\s*->\s*(\S+)$", text)
                if m_bind:
                    try:
                        refs = expand_ref_spec(m_bind.group(1))
                        pm_name = m_bind.group(2)
                        for r in refs:
                            self.circuit.part_pinmap[r] = pm_name
                    except ValueError as e:
                        self.circuit._parse_errors.append(f"{source}:{lineno}: {e}")
                    i += 1
                else:
                    m_def = re.match(r"^pinmap\s+(\S+)(?:\s*\(([^)]*)\))?\s*:$", text)
                    if not m_def:
                        self.circuit._parse_errors.append(
                            f"{source}:{lineno}: invalid pinmap header: {text}"
                        )
                        i += 1
                        continue
                    pm_name = m_def.group(1)
                    pm_dict = self.circuit.pinmaps.setdefault(pm_name, {})
                    i += 1
                    while i < n and lines[i][0] > indent:
                        for tok in lines[i][1].split():
                            if ":" in tok:
                                pnum, pname = tok.split(":", 1)
                                if "=" in pname:
                                    pname = pname.split("=")[-1]
                                pm_dict[pnum.strip()] = pname.strip()
                        i += 1

            elif text.startswith("template "):
                m_tpl = re.match(r"^template\s+(\w+)\s*\(([^)]*)\)\s*:$", text)
                if not m_tpl:
                    self.circuit._parse_errors.append(
                        f"{source}:{lineno}: invalid template header: {text}"
                    )
                    i += 1
                    continue
                tpl_name = m_tpl.group(1)
                params: List[str] = []
                defaults: Dict[str, str] = {}
                for raw_p in m_tpl.group(2).split(","):
                    raw_p = raw_p.strip()
                    if not raw_p:
                        continue
                    if "=" in raw_p:
                        k, v = raw_p.split("=", 1)
                        params.append(k.strip())
                        defaults[k.strip()] = v.strip()
                    else:
                        params.append(raw_p)
                if len(set(params)) != len(params) or tpl_name in self.circuit.templates:
                    self.circuit._parse_errors.append(f"{source}:{lineno}: duplicate template or parameter: {text}")
                tpl = TemplateDef(name=tpl_name, params=params, defaults=defaults)
                i += 1
                sub_section = ""
                while i < n and lines[i][0] > indent:
                    _, sub_text, _ = lines[i]
                    if sub_text in ("parts:", "net:", "note:"):
                        sub_section = sub_text[:-1]
                    else:
                        if sub_section == "parts":
                            tpl.parts_lines.append(sub_text)
                        elif sub_section == "net":
                            tpl.net_lines.append(sub_text)
                        elif sub_section == "note":
                            tpl.note_lines.append(sub_text.lstrip("- "))
                    i += 1
                self.circuit.templates[tpl_name] = tpl

            elif text.startswith("block "):
                m_blk = re.match(r'^block\s+(\S+)(?:\s+"([^"]*)")?\s*:$', text)
                if not m_blk:
                    self.circuit._parse_errors.append(
                        f"{source}:{lineno}: invalid block header: {text}"
                    )
                    i += 1
                    continue
                blk_name = m_blk.group(1)
                blk_title = m_blk.group(2) or ""
                blk_info = self.circuit.ensure_block(blk_name, blk_title)
                i += 1
                sub_section = ""
                section_indent = -1
                while i < n and lines[i][0] > indent:
                    sub_indent, sub_text, sub_lineno = lines[i]
                    if sub_text in ("parts:", "net:", "note:"):
                        sub_section = sub_text[:-1]
                        section_indent = sub_indent
                        i += 1
                    elif sub_text.startswith("ports:"):
                        inline = sub_text[len("ports:") :].strip()
                        if inline:
                            self._add_ports(inline, f"{source}:{sub_lineno}")
                        else:
                            sub_section = "ports"
                            section_indent = sub_indent
                        i += 1
                    elif sub_text.startswith("unit "):
                        self._add_unit(sub_text, f"{source}:{sub_lineno}")
                        i += 1
                    elif sub_text.startswith("use "):
                        i = self._parse_use(lines, i, blk_name, source)
                    elif sub_section == "ports" and sub_indent > section_indent:
                        self._add_ports(sub_text, f"{source}:{sub_lineno}")
                        i += 1
                    elif sub_section == "parts" and sub_indent > section_indent:
                        try:
                            for p in parse_part_line(sub_text, blk_name):
                                self._add_part(p, f"{source}:{sub_lineno}")
                        except ValueError as e:
                            self.circuit._parse_errors.append(f"{source}:{sub_lineno}: {e}")
                        i += 1
                    elif sub_section == "net" and sub_indent > section_indent:
                        self._parse_net_line(sub_text, f"{source}:{sub_lineno}", blk_name)
                        i += 1
                    elif sub_section == "note" and sub_indent > section_indent:
                        note_txt = sub_text.lstrip("- ")
                        self.circuit.notes[blk_name].append(note_txt)
                        blk_info.notes.append(note_txt)
                        i += 1
                    else:
                        self.circuit._parse_errors.append(
                            f"{source}:{sub_lineno}: unexpected line in block {blk_name}: {sub_text}"
                        )
                        i += 1
            else:
                self.circuit._parse_errors.append(
                    f"{source}:{lineno}: unknown top-level directive: {text}"
                )
                i += 1

    def _add_ports(self, spec: str, loc: str) -> None:
        try:
            for p in expand_ref_spec(spec):
                self.circuit.ports.add(p)
        except ValueError as e:
            self.circuit._parse_errors.append(f"{loc}: {e}")

    def _add_part(self, part: Part, loc: str) -> None:
        if part.ref in self.circuit.parts:
            self.circuit._parse_errors.append(f"{loc}: duplicate part {part.ref}")
            return
        self.circuit.parts[part.ref] = part

    @staticmethod
    def _bindings(text: str) -> Dict[str, str]:
        result = {}
        for token in text.split():
            match = re.fullmatch(r"(\w+)=([^=,|\s]+)", token)
            if not match:
                raise ValueError(f"expected name=value, got {token}")
            name, value = match.groups()
            if name in result:
                raise ValueError(f"duplicate binding {name}")
            result[name] = value
        return result

    def _add_unit(self, text: str, loc: str) -> None:
        try:
            match = re.fullmatch(r"unit\s+((\w+)\.\w+):\s*(.+)", text)
            if not match:
                raise ValueError("expected unit U1.CH1: A=1 K=2")
            name, ref, raw = match.groups()
            if ref not in self.circuit.parts or name in self.circuit.units:
                raise ValueError(f"undeclared parent or duplicate unit {name}")
            pins = self._bindings(raw)
            if not all(re.fullmatch(r"\w+", num) for num in pins.values()):
                raise ValueError(f"invalid physical pin in {text}")
            if len(set(pins.values())) != len(pins):
                raise ValueError(f"duplicate physical pin in {name}")
            self.circuit.units[name] = pins
        except ValueError as e:
            self.circuit._parse_errors.append(f"{loc}: {e}")

    def _parse_use(self, lines: List[Tuple[int, str, int]], i: int, block: str, source: str) -> int:
        indent, header, lineno = lines[i]
        loc = f"{source}:{lineno}"
        i += 1
        body = []
        while i < len(lines) and lines[i][0] > indent:
            body.append(lines[i][1])
            i += 1
        try:
            match = re.fullmatch(r"use\s+(\w+)\s+(\w+):", header)
            if not match:
                raise ValueError("expected use Template instance: with named bindings")
            name, inst = match.groups()
            if name not in self.circuit.templates:
                raise ValueError(f"unknown template {name}")
            tpl = self.circuit.templates[name]
            info = self.circuit.blocks[block]
            if any(key.split(":")[1] == inst for key in info.instances):
                raise ValueError(f"duplicate instance {block}.{inst}")
            parts = [p for line in tpl.parts_lines for p in parse_part_line(line)]
            roles = {p.ref for p in parts}
            if len(roles) != len(parts) or roles.intersection(tpl.params):
                raise ValueError(f"ambiguous part role in {name}")
            values = {**tpl.defaults, **self._bindings(" ".join(body))}
            expected = set(tpl.params) | roles
            missing, extra = expected - values.keys(), values.keys() - expected
            if missing or extra:
                raise ValueError(f"{name}.{inst}: missing {sorted(missing)}, unknown {sorted(extra)}")
            for role in roles:
                if not re.fullmatch(r"[A-Za-z_]\w*", values[role]):
                    raise ValueError(f"invalid part ref {role}={values[role]}")
            instance = f"{name}:{inst}"
            expanded = [self._rewrite_template_net(line, values, f"{block}_{inst}")
                        for line in tpl.net_lines]
            info.instances.append(instance)
            for part in parts:
                self._add_part(replace(part, ref=values[part.ref], role=part.ref,
                                       block=block, template_inst=instance), loc)
            for line in expanded:
                self._parse_net_line(line, loc, block, instance)
            if (block, name) not in self._tpl_notes_added:
                self._tpl_notes_added.add((block, name))
                for note in tpl.note_lines:
                    tagged = f"[{name}] {note}"
                    info.notes.append(tagged)
                    self.circuit.notes[block].append(tagged)
        except ValueError as e:
            self.circuit._parse_errors.append(f"{loc}: {e}")
        return i

    def _rewrite_template_net(self, line: str, values: Dict[str, str], prefix: str) -> str:
        # Substitute complete operands once, never pin names or intent labels.
        def expand(match: re.Match) -> str:
            token = match.group()
            if token.startswith("@"):
                return "@" + values.get(token[1:], f"{prefix}_{token[1:]}")
            base, dot, pins = token.partition(".")
            target = values.get(base, base)
            if not dot:
                if target in self.circuit.units:
                    raise ValueError(f"specify a pin for unit {target}")
                return target
            if "." not in target:
                return f"{target}.{pins}"
            if target not in self.circuit.units:
                raise ValueError(f"unknown unit {target}")
            unit = self.circuit.units[target]
            mapped = []
            for pin in pins.split("~"):
                if pin not in unit:
                    raise ValueError(f"unknown pin {target}.{pin}")
                mapped.append(unit[pin])
            return target.split(".")[0] + "." + "~".join(mapped)

        label, sep, body = line.partition(":")
        if not sep:
            body = label
        pattern = r"@?[\w+]+(?:\.[\w]+(?:~\w+)?)?"
        return (label + sep if sep else "") + re.sub(pattern, expand, body)

    def _parse_net_line(self, line: str, loc: str, block: str, instance: str = "") -> None:
        label, sep, body = line.partition(":")
        for stmt in (body if sep else line).split("|"):
            stmt = stmt.strip()
            if stmt:
                self._parse_single_net_stmt(stmt, loc, block, instance, label if sep else "")

    def _parse_single_net_stmt(self, stmt: str, loc: str, block: str, instance: str, label: str) -> None:
        parts = re.split(r"\s*(<->|->|<-|--)\s*", stmt)
        segments = [parts[k].strip() for k in range(0, len(parts), 2)]
        if len(segments) < 2 or not all(segments):
            self.circuit._parse_errors.append(f"{loc}: incomplete net statement: {stmt}")
            return

        parsed_segs: List[Tuple[List[str], List[str], bool]] = []
        for idx, seg in enumerate(segments):
            is_middle = 0 < idx < len(segments) - 1
            in_keys, out_keys, is_series = self._parse_segment(seg, is_middle, loc)
            parsed_segs.append((in_keys, out_keys, is_series))

        pins = set()
        for left, right, _ in parsed_segs:
            for key in left + right:
                if key.startswith("PIN:"):
                    ref, pin = key[4:].rsplit(".", 1)
                    pins.add((ref, pin))
        text = f"{label}: {' '.join(stmt.split())}" if label else ""
        self.circuit.connections.append(Connection(block, instance, text, pins))

        for idx in range(len(parsed_segs) - 1):
            left_out = parsed_segs[idx][1]
            right_in = parsed_segs[idx + 1][0]
            self.circuit.connect_items(left_out + right_in)

    def _parse_segment(
        self, seg: str, is_middle: bool, loc: str
    ) -> Tuple[List[str], List[str], bool]:
        m_at = re.match(r"^@([A-Za-z0-9_+-]+)(?:\(([^)]*)\))?$", seg)
        if m_at:
            net_name = m_at.group(1)
            keys = [self.circuit._node_key_net(net_name)]
            if m_at.group(2):
                for item in m_at.group(2).split(","):
                    item = item.strip()
                    if item:
                        keys.extend(self._atom_to_keys(item, loc))
            self.circuit.connect_items(keys)
            return keys, keys, False

        # Series across two explicit pins (e.g. multi-unit IC slice: U1.7~U1.8)
        m_pin_ser = re.match(
            r"^([A-Za-z0-9_.]+\.[^.~,\s]+)~([A-Za-z0-9_.]+\.[^.~,\s]+)$", seg
        )
        if m_pin_ser:
            k_in = self._atom_to_keys(m_pin_ser.group(1), loc)
            k_out = self._atom_to_keys(m_pin_ser.group(2), loc)
            return k_in, k_out, True

        # Polarized series device: LED1.A~K or D8.2~1
        m_ser = re.match(r"^([A-Za-z0-9_.]+)\.([^.~,\s]+)~([^.~,\s]+)$", seg)
        if m_ser:
            ref, pin_in, pin_out = m_ser.group(1), m_ser.group(2), m_ser.group(3)
            k_in = [self.circuit._node_key_pin(ref, pin_in)]
            k_out = [self.circuit._node_key_pin(ref, pin_out)]
            return k_in, k_out, True

        # Non-polar 2-pin series device in middle of chain
        if is_middle and "," not in seg and seg in self.circuit.parts:
            if not is_non_polar(seg):
                self.circuit._parse_errors.append(f"{loc}: specify explicit pins for {seg}")
                return [], [], False
            k_in = [self.circuit._node_key_pin(seg, "1")]
            k_out = [self.circuit._node_key_pin(seg, "2")]
            return k_in, k_out, True

        keys: List[str] = []
        for item in re.split(r",(?![^\[]*\])", seg):
            item = item.strip()
            if not item:
                continue
            keys.extend(self._atom_to_keys(item, loc))
        if len(keys) > 1:
            self.circuit.connect_items(keys)
        return keys, keys, False

    def _atom_to_keys(self, atom: str, loc: str) -> List[str]:
        m_multi = re.match(r"^([A-Za-z0-9_]+)\.\[([^\]]+)\]$", atom)
        if m_multi:
            ref = m_multi.group(1)
            return [
                self.circuit._node_key_pin(ref, p.strip())
                for p in m_multi.group(2).split(",")
                if p.strip()
            ]
        if "." in atom:
            ref, pin = atom.rsplit(".", 1)
            return [self.circuit._node_key_pin(ref, pin)]
        return [self.circuit._node_key_net(atom)]
