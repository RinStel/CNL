#!/usr/bin/env python3
"""Copy the CLI, language spec and examples into the self-contained skill bundle.

The skill directory must work after being copied on its own into an agent's
skills folder, so it carries a copy of these files instead of symlinks.

    python tools/sync_skill.py          # refresh the bundled copies
    python tools/sync_skill.py --check  # exit 1 if any copy is stale or missing
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill" / "cnl-hardware-design"


def bundle_map() -> Dict[Path, Path]:
    """Return {source file: destination file} for everything the skill bundles."""
    files: Dict[Path, Path] = {
        ROOT / "cnl.py": SKILL / "scripts" / "cnl.py",
        ROOT / "docs" / "cnl-spec.md": SKILL / "references" / "spec.md",
        ROOT / "examples" / "smz_v5_modules_demo.cnl": SKILL / "examples" / "smz_v5_modules_demo.cnl",
        ROOT / "examples" / "sample_board.tel": SKILL / "examples" / "sample_board.tel",
    }
    for src in sorted((ROOT / "src" / "cnl").glob("*.py")):
        files[src] = SKILL / "scripts" / "src" / "cnl" / src.name
    for src in sorted((ROOT / "examples" / "modules").glob("*.cnl")):
        files[src] = SKILL / "examples" / "modules" / src.name
    return files


def managed_dirs() -> List[Path]:
    return [SKILL / "scripts" / "src" / "cnl", SKILL / "examples" / "modules"]


def stale_files() -> List[str]:
    """List bundled files that are missing, outdated or no longer in the source."""
    files = bundle_map()
    problems = [
        f"{dst.relative_to(ROOT)}: {'missing' if not dst.exists() else 'outdated'}"
        for src, dst in files.items()
        if not dst.exists() or dst.read_bytes() != src.read_bytes()
    ]
    expected = set(files.values())
    for folder in managed_dirs():
        if folder.exists():
            for extra in sorted(p for p in folder.iterdir() if p.is_file()):
                if extra not in expected:
                    problems.append(f"{extra.relative_to(ROOT)}: no longer in source")
    return problems


def sync() -> None:
    files = bundle_map()
    expected = set(files.values())
    for folder in managed_dirs():
        if folder.exists():
            for extra in folder.iterdir():
                if extra.is_file() and extra not in expected:
                    extra.unlink()
    for src, dst in files.items():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    print(f"Synced {len(files)} files into {SKILL.relative_to(ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync the self-contained skill bundle.")
    ap.add_argument("--check", action="store_true", help="only report stale copies")
    args = ap.parse_args()
    if args.check:
        problems = stale_files()
        for line in problems:
            print(line)
        if problems:
            print("Run: python tools/sync_skill.py", file=sys.stderr)
            return 1
        print("Skill bundle is up to date.")
        return 0
    sync()
    return 0


if __name__ == "__main__":
    sys.exit(main())
