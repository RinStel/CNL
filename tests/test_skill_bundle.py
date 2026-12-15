"""The skill bundle must match the repository sources and run on its own."""

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill" / "cnl-hardware-design"
sys.path.insert(0, str(ROOT / "tools"))

from sync_skill import stale_files  # noqa: E402


class SkillBundleTest(unittest.TestCase):
    def test_bundle_in_sync(self):
        self.assertEqual(stale_files(), [], "run: python tools/sync_skill.py")

    def test_frontmatter(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        match = re.match(r"---\n(.*?)\n---\n", text, re.S)
        assert match is not None, "SKILL.md must start with YAML frontmatter"
        fields = dict(line.split(": ", 1) for line in match.group(1).splitlines())
        self.assertEqual(fields["name"], SKILL.name)
        self.assertRegex(fields["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(fields["name"]), 64)
        self.assertLessEqual(len(fields["description"]), 1024)

    def test_relative_links_resolve(self):
        for md in SKILL.rglob("*.md"):
            for target in re.findall(r"\]\(([^)#]+)\)", md.read_text(encoding="utf-8")):
                if "://" not in target:
                    self.assertTrue((md.parent / target).exists(), f"{md.name} -> {target}")

    def test_copied_skill_runs_standalone(self):
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / SKILL.name
            shutil.copytree(SKILL, copy, ignore=shutil.ignore_patterns("__pycache__"))
            cli = [sys.executable, str(copy / "scripts" / "cnl.py")]
            demo = copy / "examples" / "smz_v5_modules_demo.cnl"
            tel = copy / "examples" / "sample_board.tel"
            check = subprocess.run(cli + ["check", str(demo)], cwd=tmp, capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            self.assertIn("Parts:", check.stdout)
            diff = subprocess.run(cli + ["diff", "--subset", str(demo), str(tel)], cwd=tmp, capture_output=True)
            self.assertEqual(diff.returncode, 0, diff.stdout)
            matched = subprocess.run(
                cli + ["diff", "--subset", str(demo), str(tel), "--match-refs", "--show-mapping",
                       "--map-ref", "Q3=Q3", "--map-ref", "Q4=Q4", "--map-ref", "Q5=Q5"],
                cwd=tmp, capture_output=True,
            )
            self.assertEqual(matched.returncode, 0, matched.stdout + matched.stderr)
            self.assertEqual(matched.stdout.count(b"[NET MAP]"), 41)


if __name__ == "__main__":
    unittest.main()
