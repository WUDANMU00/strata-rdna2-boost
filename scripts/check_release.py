"""Check the public file list, privacy patterns, local links and benchmark totals."""
import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    ".gitattributes", ".gitignore", "LICENSE", "VERSION", "README.md", "README.zh-CN.md",
    "NOTICE.md", "CHANGELOG.md", "docs/benchmarks.md", "docs/patches.md",
    "benchmarks/windows-gfx1030.csv", "configs/assets.example.json", "configs/p10.json",
    "patches/series.json", "scripts/build.ps1", "scripts/check_release.py",
    "scripts/prepare.py", "scripts/make_profile.py", "scripts/slim_mtp.py",
    "tests/test_guard.cpp", "tests/test_release.py",
    "src/engine/include/p10_guard.hpp", "src/engine/include/strata/core/route_refill.hpp",
    "src/engine/src/core/p10_draft.inc",
}
RULES = {
    "absolute path": r"(?<![\w])(?:[A-Za-z]:[\\/]|/(?:home|Users|mnt)/)|\\\\[A-Za-z0-9_.-]+\\",
    "email": r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b",
    "private network": r"(?<![\w.])(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))(?:\.\d{1,3}){2,3}(?![\w.])",
    "token": r"\b(?:gh[pousr]_|github_pat_|hf_|sk-|AKIA)[a-zA-Z0-9_-]{16,}",
    "key": r"-----BEGIN [\w ]*PRIVATE KEY-----",
    "credential": r"""(?i)\b(?:api[_-]?key|password|authorization|secret|access_token)["']?\s*[:=]\s*["']?[\w./+=-]{6,}""",
}


def findings(text):
    return [key for key, rule in RULES.items() if re.search(rule, text)]


def inventory(archive=False):
    if not archive and (ROOT / ".git").exists():
        data = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others",
                                        "--exclude-standard"], cwd=ROOT)
        return set(data.decode("utf-8").split("\0")) - {""}
    paths = set()
    for item in ROOT.iterdir():
        if not archive and item.name in {"out", "local"}:
            continue
        for path in ([item] if item.is_file() else item.rglob("*")):
            if path.is_file() or path.is_symlink():
                paths.add(path.relative_to(ROOT).as_posix())
    return paths


def benchmark():
    with (ROOT / "benchmarks/windows-gfx1030.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 36:
        raise ValueError("Expected 36 historical rows")
    expected = {(n, c) for n in ("1", "2") for c in ("chat", "code", "prose", "zh", "talk", "rail")}
    for label, target in [("P9", 123.89), ("P10-Fence", 120.35), ("P10-Join", 123.80)]:
        subset = [r for r in rows if r["engine"] == label]
        if {(r["round"], r["case"]) for r in subset} != expected:
            raise ValueError("Invalid case set")
        total = sum(int(r["generated"]) for r in subset)
        elapsed = sum(float(r["tg_ms"]) for r in subset)
        if total != 7680 or round(total * 1000 / elapsed, 2) != target:
            raise ValueError(f"Benchmark total changed for {label}")
        print(f"{label}: {total * 1000 / elapsed:.2f} tok/s")


def main():
    series = json.loads((ROOT / "patches/series.json").read_bytes())
    expected = EXPECTED | set(series["patches"])
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", action="store_true", help="Inspect every file in a fresh source ZIP extraction")
    actual = inventory(cli.parse_args().archive)
    if (len(expected) != 32 or actual != expected
            or any(not re.fullmatch(r"patches/\d{2}-[a-z0-9-]+\.patch", s) for s in series["patches"])):
        raise SystemExit(f"Review file list: {sorted(actual ^ expected)}")
    bad = False
    for name in sorted(expected):
        path = ROOT / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 256 * 1024:
            raise SystemExit(f"Invalid release file: {name}")
        text = path.read_text(encoding="utf-8")
        if "\0" in text:
            raise SystemExit(f"Binary data in {name}")
        for n, line in enumerate(text.splitlines(), 1):
            for rule in findings(line):
                print(f"{name}:{n} review possible {rule}", file=sys.stderr)
                bad = True
        if name.endswith(".md"):
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if not link.startswith(("https://", "#")):
                    dest = (path.parent / link.split("#")[0]).resolve().relative_to(ROOT)
                    if dest.as_posix() not in expected:
                        raise SystemExit(f"Broken document link in {name}: {link}")
    if bad:
        raise SystemExit(1)
    benchmark()
    print(f"PASS: {len(expected)} public text files. Review diffs manually before publishing.")


if __name__ == "__main__":
    main()
