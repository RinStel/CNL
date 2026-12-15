"""Use the independent TEL fixture with both names and references changed."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl.model import Circuit, Part, normalize_value, ref_prefix
from cnl.parser import CNLParser
from cnl.telesis import diff_circuits, parse_tel


def renumber(refs):
    target = parse_tel(ROOT / "examples/sample_board.tel")
    mapping = {r: f"{ref_prefix(r)}{1000+i}" for i, r in enumerate(refs)}
    target.parts = {mapping.get(r, r): replace(p, ref=mapping.get(r, r))
                    for r, p in target.parts.items()}
    target.nets = {f"DEV_{i}": {(mapping.get(r, r), p) for r, p in pins}
                   for i, pins in enumerate(target.nets.values())}
    return target, mapping


class RefMatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = CNLParser().parse_file(ROOT / "examples/smz_v5_modules_demo.cnl")
        cls.board = CNLParser().parse_file(ROOT / "examples/smz_v5_decompiled.cnl")

    def test_renamed_parts_and_nets(self):
        target, mapping = renumber(["Q2", "R38", "R41", "U1", "K1"])
        for design, subset in [(self.module, True), (self.board, False)]:
            self.assertTrue(diff_circuits(design, target, subset)[0])
            anchors = ("Q3=Q3", "Q4=Q4", "Q5=Q5") if subset else ()
            errors, _, info = diff_circuits(design, target, subset, match_refs=True,
                                           show_mapping=True, map_refs=anchors)
            self.assertEqual(errors, [])
            for ref, dst in mapping.items():
                self.assertIn(f"[REF MAP] {ref} -> {dst}", info)
            self.assertEqual(sum(s.startswith("[NET MAP]") for s in info), len(design.nets))
        self.assertNotIn("Q2", target.parts)
        self.assertIn("Q2", self.module.parts)

    def test_parallel_parts_report_group_only(self):
        target, mapping = renumber(["C2", "C3"])
        errors, _, info = diff_circuits(self.board, target, match_refs=True)
        self.assertFalse(errors)
        self.assertTrue(any("[REF GROUP] {C2, C3}" in row for row in info))
        self.assertFalse(any("[REF MAP] C2 ->" in row for row in info))
        errors, _, _ = diff_circuits(self.board, target, match_refs=True,
                                     map_refs=(f"C2={mapping['C2']}",))
        self.assertFalse(errors)

    def test_entire_board_renumbered(self):
        target, mapping = renumber(self.board.parts)
        errors, _, info = diff_circuits(self.board, target, match_refs=True)
        self.assertFalse(errors)
        self.assertTrue(any("[REF GROUP]" in row for row in info))
        resolved = {s.split()[2]: s.split()[4] for s in info if s.startswith("[REF MAP]")}
        self.assertGreater(len(resolved), 180)
        self.assertTrue(all(mapping[r] == dst for r, dst in resolved.items()))
        manual = tuple(f"{r}={dst}" for r, dst in mapping.items() if r not in resolved)
        self.assertFalse(diff_circuits(self.board, target, match_refs=True, map_refs=manual)[0])

    def test_wrong_wire_fails_even_with_manual_binding(self):
        target, mapping = renumber(["Q2"])
        pin = (mapping["Q2"], "1")
        next(p for p in target.nets.values() if pin in p).remove(pin)
        next(p for p in target.nets.values() if (mapping["Q2"], "3") in p).add(pin)
        self.assertTrue(diff_circuits(self.module, target, True, match_refs=True)[0])
        errors, _, _ = diff_circuits(self.module, target, True, map_refs=("Q2=Q1000",))
        self.assertTrue(any("NET MISMATCH" in e for e in errors))

    def test_bad_override_and_value_warning(self):
        target, _ = renumber(["R38"])
        for pairs in [("R38=R1000", "R41=R1000"), ("R38=U1",), ("bad",), ("R38=R9999",)]:
            self.assertTrue(diff_circuits(self.module, target, True, map_refs=pairs)[0])
        target.parts["R1000"].value = "22k"
        errors, warnings, _ = diff_circuits(self.module, target, True, match_refs=True,
                                           map_refs=("Q2=Q2", "Q3=Q3", "Q4=Q4"))
        self.assertFalse(errors)
        self.assertTrue(any("R38 -> R1000" in w for w in warnings))

    def test_same_names_swapped_without_manual_anchors(self):
        target, _ = renumber([])
        swapped = {"Q2": "Q3", "Q3": "Q2", "R38": "R41", "R41": "R38"}
        target.parts = {swapped.get(r, r): replace(p, ref=swapped.get(r, r))
                        for r, p in target.parts.items()}
        target.nets = {n: {(swapped.get(r, r), p) for r, p in pins}
                       for n, pins in target.nets.items()}
        self.assertTrue(diff_circuits(self.board, target)[0])
        errors, _, info = diff_circuits(self.board, target, match_refs=True)
        self.assertFalse(errors)
        for r, dst in swapped.items():
            self.assertIn(f"[REF MAP] {r} -> {dst}", info)

    def test_same_names_do_not_break_symmetry(self):
        target, _ = renumber([])
        errors, _, info = diff_circuits(self.module, target, True, match_refs=True)
        self.assertTrue(any("[REF AMBIGUOUS] Q2 " in e for e in errors))
        self.assertFalse(any("[REF MAP] Q2 " in row for row in info))
        self.assertFalse(any("U6 " in e for e in errors))


class PhysicalComparison(unittest.TestCase):
    def test_four_pin_filter_must_keep_terminal_numbers(self):
        target, _ = renumber([])
        # L8 is a four-terminal filter in the actual board fixture.
        board = CNLParser().parse_file(ROOT / "examples/smz_v5_decompiled.cnl")
        first, second = [next(p for p in target.nets.values() if ("L8", n) in p)
                         for n in ("1", "2")]
        first.remove(("L8", "1"))
        first.add(("L8", "2"))
        second.remove(("L8", "2"))
        second.add(("L8", "1"))
        for auto in (False, True):
            errors, _, _ = diff_circuits(board, target, match_refs=auto)
            self.assertTrue(errors)

    def test_reserve_renamed_exact_match_before_scoring_changed_net(self):
        parts = {"R1": Part("R1"), "U1": Part("U1")}
        design = Circuit(parts=parts, nets={
            "A": {("R1", "1"), ("U1", "1")},
            "B": {("R1", "2"), ("U1", "2")},
        })
        target = Circuit(parts=parts, nets={
            "X": {("R1", "1"), ("U1", "2")},
            "Y": {("R1", "2"), ("U1", "3")},
        })
        errors, _, info = diff_circuits(design, target, show_mapping=True)
        self.assertEqual(len(errors), 1)
        self.assertIn("[NET MAP] B -> X", info)
        self.assertIn("CNL 'A' vs TEL 'Y'", errors[0])

    def test_missing_second_terminal_is_not_a_pin_swap(self):
        parts = {"R1": Part("R1"), "U1": Part("U1")}
        design = Circuit(parts=parts, nets={"GND": {("R1", "1"), ("R1", "2"), ("U1", "1")}})
        target = Circuit(parts=parts, nets={"GND": {("R1", "1"), ("U1", "1")}})
        errors, _, _ = diff_circuits(design, target)
        self.assertIn("missing pins: R1.2", errors[0])

    def test_milli_and_mega_are_distinct(self):
        self.assertEqual(normalize_value("1MΩ"), normalize_value("1 MOhm"))
        self.assertNotEqual(normalize_value("1M5"), normalize_value("1m5"))
        design = Circuit(parts={"R1": Part("R1", "1MΩ")})
        target = Circuit(parts={"R1": Part("R1", "1mΩ")})
        _, warnings, _ = diff_circuits(design, target)
        self.assertIn("[VALUE DIFF]", warnings[0])
