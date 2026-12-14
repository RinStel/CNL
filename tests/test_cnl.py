"""Regression tests for named bindings, physical connectivity and scoped context."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cnl.context import render_context
from cnl.erc import run_erc
from cnl.parser import CNLParser
from cnl.telesis import diff_circuits, export_tel, parse_tel
from cnl.web import circuit_to_web_data

DEMO = ROOT / "examples/smz_v5_modules_demo.cnl"
TEL = ROOT / "examples/sample_board.tel"
DUAL = """template Input(IN, OPTO, RETURN=GND):
  parts:
    Rin = 1k [R0603]
  net:
    输入: IN -> Rin -> OPTO.A~K -> RETURN
block Inputs:
  parts:
    U1 = DEMO
  unit U1.CH1: A=1 K=2
  unit U1.CH2: A=3 K=4
  use Input ch1:
    Rin=R1 OPTO=U1.CH1 IN=IN1
  use Input ch2:
    IN=IN2
    OPTO=U1.CH2 Rin=R2
"""


class Bindings(unittest.TestCase):
    def test_named_order_defaults_and_shared_package(self):
        c = CNLParser().parse_text(DUAL)
        self.assertEqual(run_erc(c)[0], [])
        self.assertEqual(set(c.parts), {"U1", "R1", "R2"})
        self.assertEqual(c.nets["GND"], {("U1", "2"), ("U1", "4")})
        self.assertIn({("U1", "1"), ("R1", "2")}, c.nets.values())
        self.assertIn({("U1", "3"), ("R2", "2")}, c.nets.values())
        self.assertEqual(c.nets["IN2"], {("R2", "1")})

    def test_bad_bindings(self):
        for old, new, reason in [
            ("Rin=R1", "", "missing"),
            ("Rin=R1", "Rin=R1 Foo=U1", "unknown"),
            ("Rin=R1", "Rin=R1 Rin=R3", "duplicate binding"),
            ("Rin=R2", "Rin=R1", "duplicate part"),
            ("OPTO=U1.CH1", "OPTO=U1.CH9", "unknown unit"),
            ("A=1 K=2", "A=1 B=2", "unknown pin"),
            ("A=1 K=2", "A=1 K=1", "duplicate physical pin"),
            ("use Input ch2:", "use Input ch1:", "duplicate instance"),
            ("use Input ch2:", "use Input(IN | Rin):", "expected use"),
        ]:
            with self.subTest(new=new):
                errors, _ = run_erc(CNLParser().parse_text(DUAL.replace(old, new)))
                self.assertIn(reason, " ".join(errors))

    def test_local_names_and_ambiguous_instance(self):
        c = CNLParser().parse_text("""template Filter(IN):
  parts:
    R = 10k
    C = 1n
  net:
    IN -> R -> @MID -> C -> GND
block Left:
  use Filter channel:
    IN=X R=R1 C=C1
block Right:
  use Filter channel:
    IN=Y R=R2 C=C2
""")
        self.assertEqual(run_erc(c)[0], [])
        self.assertEqual(c.nets["Left_channel_MID"], {("R1", "2"), ("C1", "1")})
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            render_context(c, instance="channel")
        self.assertNotIn("R2", render_context(c, instance="Left.channel"))

    def test_documented_multiset(self):
        c = CNLParser().parse_text("parts:\n  U1 = MCU\nblock IO:\n  net:\n    VCC -- U1.[1,3,7]")
        self.assertEqual(c.nets["VCC"], {("U1", n) for n in ("1", "3", "7")})


class Context(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = CNLParser().parse_file(DEMO)
        cls.tel = parse_tel(TEL)

    def test_independent_eda_and_web(self):
        self.assertEqual(run_erc(self.c), ([], []))
        self.assertEqual(diff_circuits(self.c, self.tel, subset=True)[0], [])
        data = circuit_to_web_data(self.c)
        self.assertEqual((len(data["parts"]), len(data["nets"])), (66, 41))
        self.assertEqual(sum(len(b["instances"]) for b in data["blocks"]), 8)
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "roundtrip.tel"
            target.write_text(export_tel(self.c), encoding="utf-8")
            self.assertEqual(diff_circuits(self.c, parse_tel(target))[0], [])

    def test_channel_boundaries(self):
        text = render_context(self.c, instance="di1")
        for pin in ["U1.7[CH1.A]", "U1.8[CH1.K]", "U1.10[CH1.C]", "U1.9[CH1.E]", "U6.2"]:
            self.assertIn(pin, text)
        self.assertNotIn("CH2.", text)
        self.assertNotIn("DI2_MCU", text)
        self.assertNotIn("OptoDIChannel", render_context(self.c, block="Relays"))

    def test_part_neighborhood_and_source(self):
        text = render_context(self.c, part="Q2")
        for item in ("K1_GATE -> R38 -> Q2.G", "Q2.D[3]", "K1.COIL_N[2]", "R35.1", "100kΩ"):
            self.assertIn(item, text)
        self.assertNotIn("Q3.", text)
        self.assertIn("other pins", text)
        raw = render_context(self.tel, part="Q2")
        self.assertIn("U5.36", raw)
        self.assertNotIn("INTENT", raw)
        self.assertNotIn("Q2.G", raw)

    def test_full_net_no_omissions(self):
        for name, pins in self.tel.nets.items():
            text = render_context(self.tel, net=name)
            row = text.split("NETS (resolved)\n")[1].strip()
            self.assertEqual(set(row.split(" -- ")[1].split(", ")), {f"{r}.{p}" for r, p in pins})

    def test_cli_utf8_and_errors(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "di1.txt"
            cmd = [sys.executable, str(ROOT / "cnl.py"), "context", str(DEMO), "-o", str(out)]
            subprocess.run(cmd + ["--instance", "di1"], check=True)
            before = out.read_text(encoding="utf-8")
            self.assertIn("光耦输入", before)
            for args in [["--net", "absent"], ["--part", "Q2", "--block", "Relays"]]:
                self.assertNotEqual(subprocess.run(cmd + args, capture_output=True).returncode, 0)
            self.assertEqual(out.read_text(encoding="utf-8"), before)
