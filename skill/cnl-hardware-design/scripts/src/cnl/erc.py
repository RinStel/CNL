"""Electrical Rule Checks (ERC) for CNL circuits."""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Set, Tuple

from .model import Circuit, ref_sort_key


def run_erc(circuit: Circuit) -> Tuple[List[str], List[str]]:
    """Run electrical rule checks. Returns (errors, warnings)."""
    errors: List[str] = list(circuit._parse_errors)
    warnings: List[str] = []

    referenced_parts: Set[str] = set()
    for net_name, pins in sorted(circuit.nets.items()):
        if len(pins) < 2 and net_name not in circuit.ports:
            pin_str = ", ".join(f"{r}.{p}" for r, p in sorted(pins))
            warnings.append(f"Single-pin (floating) net '{net_name}': {pin_str}")
        for ref, _ in pins:
            referenced_parts.add(ref)
            if ref not in circuit.parts:
                errors.append(f"Undeclared part '{ref}' referenced in net '{net_name}'")

    for ref in sorted(circuit.parts.keys(), key=ref_sort_key):
        if ref not in referenced_parts:
            warnings.append(
                f"Declared part '{ref}' ({circuit.parts[ref].value}) has no connections"
            )

    rail_names = set(circuit.rails.keys()) | {"GND"}
    root_rails: Dict[str, Set[str]] = defaultdict(set)
    for key, name in circuit._node_names.items():
        if name in rail_names:
            root = circuit._uf.find(key)
            root_rails[root].add(name)
    for _, rset in root_rails.items():
        if len(rset) > 1:
            errors.append(f"Shorted power rails: {', '.join(sorted(rset))}")

    return errors, warnings
