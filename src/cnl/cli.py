"""CLI entrypoint for CNL (Circuit Netlist Language)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from .context import render_context
from .erc import run_erc
from .parser import CNLParser
from .telesis import diff_circuits, export_cnl, export_tel, parse_tel
from .web import export_web_html


def cmd_check(args: argparse.Namespace) -> int:
    circuit = CNLParser().parse_file(Path(args.file))
    errors, warnings = run_erc(circuit)

    print(
        f"Board: {circuit.board_name} | Parts: {len(circuit.parts)} | "
        f"Nets: {len(circuit.nets)} | Blocks: {len(circuit.blocks)} | "
        f"Templates: {len(circuit.templates)}"
    )
    for w in warnings:
        print(f"  WARN:  {w}")
    for e in errors:
        print(f"  ERROR: {e}")

    if not errors and not warnings:
        print("  OK: No ERC issues found.")
    return 1 if errors else 0


def cmd_from_tel(args: argparse.Namespace) -> int:
    tel_path = Path(args.tel)
    tel_circuit = parse_tel(tel_path)
    pm_circuit = CNLParser().parse_file(Path(args.pinmap)) if args.pinmap else None

    cnl_text = export_cnl(tel_circuit, pm_circuit)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cnl_text, encoding="utf-8")
        raw_chars = len(tel_path.read_text(encoding="utf-8", errors="replace"))
        cnl_chars = len(cnl_text)
        ratio = (1.0 - cnl_chars / raw_chars) * 100 if raw_chars else 0.0
        print(
            f"Converted {tel_path.name} -> {out_path} "
            f"(Parts: {len(tel_circuit.parts)}, Nets: {len(tel_circuit.nets)}, "
            f"Size: {raw_chars} -> {cnl_chars} chars, {ratio:+.1f}%)"
        )
    else:
        sys.stdout.write(cnl_text)
    return 0


def cmd_to_tel(args: argparse.Namespace) -> int:
    cnl_path = Path(args.cnl)
    circuit = CNLParser().parse_file(cnl_path)
    errors, _ = run_erc(circuit)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    tel_text = export_tel(circuit)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(tel_text, encoding="utf-8")
        print(f"Exported {cnl_path.name} -> {out_path}")
    else:
        sys.stdout.write(tel_text)
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    design = CNLParser().parse_file(Path(args.cnl))
    if design._parse_errors:
        for e in design._parse_errors:
            print(f"PARSE ERROR: {e}", file=sys.stderr)
        return 1

    target = parse_tel(Path(args.tel))
    errors, warnings, info = diff_circuits(
        design, target, subset=args.subset, match_refs=args.match_refs,
        map_refs=tuple(args.map_ref), show_mapping=args.show_mapping,
    )

    for line in info:
        print(line)
    for w in warnings:
        print(f"  WARN:  {w}")
    for e in errors:
        print(f"  ERROR: {e}")

    if not errors:
        print("  PASS: Topology matches!")
    return 1 if errors else 0


def cmd_context(args: argparse.Namespace) -> int:
    path = Path(args.file)
    circuit = parse_tel(path) if path.suffix.lower() == ".tel" else CNLParser().parse_file(path)
    if circuit._parse_errors:
        for error in circuit._parse_errors:
            print(f"PARSE ERROR: {error}", file=sys.stderr)
        return 1
    try:
        text = render_context(circuit, part=args.part, net=args.net, block=args.block,
                              instance=args.instance)
    except ValueError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    in_path = Path(args.file)
    if in_path.suffix.lower() == ".tel":
        circuit = parse_tel(in_path)
    else:
        circuit = CNLParser().parse_file(in_path)
        if circuit._parse_errors:
            for e in circuit._parse_errors:
                print(f"PARSE ERROR: {e}", file=sys.stderr)
            return 1

    html = export_web_html(circuit)
    out_path = Path(args.out) if args.out else in_path.with_suffix(".html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(
        f"Generated Web viewer: {out_path} "
        f"(Parts: {len(circuit.parts)}, Nets: {len(circuit.nets)}, Blocks: {len(circuit.blocks)})"
    )
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cnl",
        description="CNL (Circuit Netlist Language) CLI — LLM-friendly circuit DSL, JLCEDA .tel diff & Web viewer",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    p_chk = sub.add_parser("check", help="Parse CNL file and run ERC checks")
    p_chk.add_argument("file", help="Path to .cnl file")
    p_chk.set_defaults(func=cmd_check)

    p_ft = sub.add_parser("from-tel", help="Decompile JLCEDA Telesis (.tel) to CNL")
    p_ft.add_argument("tel", help="Path to .tel netlist")
    p_ft.add_argument("-o", "--out", help="Output .cnl path (default: stdout)")
    p_ft.add_argument("--pinmap", help="Optional .cnl file containing pinmap definitions")
    p_ft.set_defaults(func=cmd_from_tel)

    p_tt = sub.add_parser("to-tel", help="Export CNL to Telesis (.tel) netlist")
    p_tt.add_argument("cnl", help="Path to .cnl file")
    p_tt.add_argument("-o", "--out", help="Output .tel path (default: stdout)")
    p_tt.set_defaults(func=cmd_to_tel)

    p_df = sub.add_parser("diff", help="Topology-aware diff between CNL design and .tel netlist")
    p_df.add_argument("cnl", help="Path to design .cnl file")
    p_df.add_argument("tel", help="Path to JLCEDA exported .tel file")
    p_df.add_argument(
        "--subset",
        action="store_true",
        help="Only verify parts and nets declared in the CNL file (ideal for per-module checks)",
    )
    p_df.add_argument("--match-refs", action="store_true",
                      help="Infer part identities from connectivity, even for identical reference lists")
    p_df.add_argument("--map-ref", action="append", default=[], metavar="CNL=TEL",
                      help="Bind a design reference to a TEL reference (repeatable)")
    p_df.add_argument("--show-mapping", action="store_true", help="Print matched network names")
    p_df.set_defaults(func=cmd_diff)

    ctx = sub.add_parser("context", help="Expand a CNL or TEL circuit into readable text")
    ctx.add_argument("file", help="Input .cnl or .tel")
    focus = ctx.add_mutually_exclusive_group()
    focus.add_argument("--part", help="Component reference, e.g. Q2")
    focus.add_argument("--net", help="Complete net by exact name")
    focus.add_argument("--block", help="CNL block name")
    focus.add_argument("--instance", help="Channel name, e.g. di1 or Digital_Inputs.di1")
    ctx.add_argument("-o", "--out", help="UTF-8 output file (default: stdout)")
    ctx.set_defaults(func=cmd_context)

    p_web = sub.add_parser("web", help="Generate self-contained interactive HTML viewer from .cnl or .tel")
    p_web.add_argument("file", help="Path to .cnl or .tel file")
    p_web.add_argument("-o", "--out", help="Output .html path (default: <input>.html)")
    p_web.set_defaults(func=cmd_web)

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
