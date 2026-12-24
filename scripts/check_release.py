"""Validate the source inventory, privacy rules, links, patch chain and measurements."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from . import prepare
else:
    import prepare

ROOT = prepare.ROOT
HISTORY = "benchmarks/windows-gfx1030.csv"
ABBA = "benchmarks/windows-gfx1030-p14-c0e2b.csv"
EXPECTED = {
    ".gitattributes", ".gitignore", "LICENSE", "VERSION", "README.md", "README.zh-CN.md",
    "NOTICE.md", "CHANGELOG.md", "docs/benchmarks.md", "docs/patches.md",
    HISTORY, ABBA, "configs/assets.example.json", "configs/p11.json", "configs/p14-c0-e2b.json",
    "licenses/Vop3p-LICENSE-MIT.txt", "patches/series.json", *prepare.PATCHES,
    "scripts/build.ps1", "scripts/check_release.py", "scripts/prepare.py",
    "scripts/make_profile.py", "scripts/slim_mtp.py", "tests/test_guard.cpp", "tests/test_release.py",
}
PINS = {
    HISTORY: "9d9924d9e60563a2da9c82d21998860386f76af79cba05249ee3d20962456df0",
    ABBA: "3685e326529ab79cdd07df32e087555620375a867f4a35352ec1df1d102a7a84",
    "patches/series.json": "8e89d9f3a767c6284ee0d22f4047055e7e2c996a4259c0baf324a253df06c9d0",
    "licenses/Vop3p-LICENSE-MIT.txt": "4dcb095e85ad070d7557e85594d8873f3af64c6001f6d752bd948b2a0068023e",
    "configs/p11.json": "8f9780346d46ae7bf0e00caac6c9090824216ff265110e04149b1269db2d72fd",
    "configs/p14-c0-e2b.json": "341aafaba80f3f0ae2421cf355478909352b2e0889a45989d7fdae0a6dfd43ba",
}
RULES = {
    "absolute path": r"(?<![\w])(?:[A-Za-z]:[\\/]|/(?:home|Users|mnt)/)|\\\\[A-Za-z0-9_.-]+\\",
    "email": r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b",
    "private network": r"(?<![\w.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|169\.254)(?:\.\d{1,3}){2}(?![\w.])",
    "token": r"\b(?:gh[pousr]_|github_pat_|hf_|sk-|AKIA|xox[baprs]-)[a-zA-Z0-9_-]{16,}",
    "key": r"-----BEGIN [\w ]*PRIVATE KEY-----",
    "credential": r"""(?i)\b(?:api[_-]?key|password|authorization|secret|access_token|auth_token|client_secret|passwd|credentials?)["']?\s*[:=]\s*["']?[\w./+=-]{6,}""",
    "token assignment": r"""(?i)\btoken["']?\s*[:=]\s*["']?[\w./+=-]{8,}""",
    "quoted key": r"""(?i)\bkey["']?\s*[:=]\s*["'][\w./+=-]{8,}""",
    "bearer": r"(?i)\bbearer\s+[\w./+=-]{8,}",
}
PATTERNS = {name: re.compile(rule) for name, rule in RULES.items()}


def findings(text):
    return [name for name, pattern in PATTERNS.items() if pattern.search(text)]


def inventory(archive=False):
    # Inspect the working files directly, including ignored artifacts and unstaged deletions.
    paths = set()
    for item in ROOT.iterdir():
        if item.name == ".git" or (not archive and item.name in {"out", "local"}):
            continue
        for path in (item, *item.rglob("*")):
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise ValueError(f"Unexpected link: {path}")
            if path.is_file():
                paths.add(path.relative_to(ROOT).as_posix())
    return paths


def validate_text(name, data):
    limit = 2 * 1024**2 if name in prepare.PATCHES else 256 * 1024
    if len(data) > limit or data.startswith(b"\xef\xbb\xbf") or b"\0" in data or b"\r" in data:
        raise ValueError(f"Check size, BOM, NUL or line endings in {name}")
    text = data.decode("utf-8")
    if name.endswith(".patch") and re.search(r"^(GIT binary patch|Binary files )", text, re.M):
        raise ValueError(f"Binary patch in {name}")
    errors = [f"{name}:{n} review possible {rule}"
              for n, line in enumerate(text.splitlines(), 1) for rule in findings(line)]
    if errors:
        raise ValueError("\n".join(errors))
    if name.endswith(".md"):
        for link in re.findall(r"\]\(([^)]+)\)", text):
            if link.startswith(("https://", "#")):
                continue
            dest = (ROOT / name).parent / link.partition("#")[0]
            if dest.resolve().relative_to(ROOT).as_posix() not in EXPECTED or not dest.is_file():
                raise ValueError(f"Broken document link in {name}: {link}")


def check_history(rows):
    cases = {(n, c) for n in ("1", "2") for c in ("chat", "code", "prose", "zh", "talk", "rail")}
    if len(rows) != 36:
        raise ValueError("Expected 36 historical rows")
    for label, pp, tg in [("P9", 1466.13, 123.89), ("P10-Fence", 1477.00, 120.35),
                          ("P10-Join", 1478.91, 123.80)]:
        subset = [r for r in rows if r["engine"] == label]
        if {(r["round"], r["case"]) for r in subset} != cases:
            raise ValueError("Invalid historical case set")
        total = sum(int(r["generated"]) for r in subset)
        decode = total * 1000 / sum(float(r["tg_ms"]) for r in subset)
        prefill = sum(int(r["read"]) for r in subset) * 1000 / sum(float(r["pp_ms"]) for r in subset)
        if (total, round(prefill, 2), round(decode, 2)) != (7680, pp, tg):
            raise ValueError(f"Historical totals changed for {label}")
        print(f"{label}: prefill {prefill:.2f}, decode {decode:.2f} tok/s")


def check_abba(rows):
    cases = {"repeat5", "code", "synth4096", "zh", "long", "synth32768", "high", "synth65536"}
    targets = {
        "base": (86435, 41863, 3514, 5121, 2927.03, 140.65, 68.62, 2.39, 2.11),
        "c0-only": (86517, 40066, 3595, 5216, 2924.26, 146.96, 68.92, 2.41, 2.03),
        "c0-e2b": (88163, 41130, 3628, 5201, 2869.66, 143.16, 69.76, 7.21, 6.83),
    }
    if len(rows) != 24:
        raise ValueError("Expected 24 two-run case summaries")
    for arm, expected in targets.items():
        subset = [r for r in rows if r["arm"] == arm]
        if {r["case"] for r in subset} != cases or len(subset) != 8:
            raise ValueError(f"Invalid cases for {arm}")
        counts = ("prompt_tokens", "generated_tokens", "pp_ms", "tg_ms", "accepted", "offered")
        for r in subset:
            p, g, pt, gt, a, n = (int(r[k]) for k in counts)
            if (r["runs"] != "2" or min(p, g, pt, gt, n) <= 0 or not 0 <= a <= min(n, g)
                    or float(r["file_mb"]) != 0 or int(r["file_blobs"]) != 0):
                raise ValueError(f"Invalid counts or SSD fallback in {arm}")
            for k, value in [("pp_tok_s", p * 1000 / pt), ("tg_tok_s", g * 1000 / gt),
                             ("acc_pct", a * 100 / n)]:
                if not math.isclose(float(r[k]), value, rel_tol=1e-12):
                    raise ValueError(f"Inconsistent {k} for {arm}")
        p, g, pt, gt, a, n = (sum(int(r[k]) for r in subset) for k in counts)
        ram, last = (float(subset[0][k]) for k in ("ram_gib", "last_ram_gib"))
        if any((float(r["ram_gib"]), float(r["last_ram_gib"])) != (ram, last) for r in subset):
            raise ValueError(f"Inconsistent per-arm memory for {arm}")
        pp, tg, acc = p * 1000 / pt, g * 1000 / gt, a * 100 / n
        actual = (pt, gt, a, n, *(round(x, 2) for x in (pp, tg, acc, ram, last)))
        if (p, g) != (252998, 5888) or actual != expected:
            raise ValueError(f"ABBA totals changed for {arm}")
        if arm == "base":
            baseline = pp, tg, acc, ram
        if arm == "c0-e2b":
            bp, bt, ba, br = baseline
            delta = ((pp / bp - 1) * 100, (tg / bt - 1) * 100, acc - ba, ram - br)
            if tuple(round(x, 2) for x in delta) != (-1.96, 1.78, 1.14, 4.81):
                raise ValueError("ABBA deltas changed")
        print(f"{arm}: prefill {pp:.2f}, decode {tg:.2f} tok/s, acceptance {acc:.2f}%, RAM {ram:.2f} GiB")


def benchmark():
    for name, check in [(HISTORY, check_history), (ABBA, check_abba)]:
        check(list(csv.DictReader(io.StringIO((ROOT / name).read_text(encoding="utf-8")))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", help="Include private local and out directories")
    actual = inventory(parser.parse_args().archive)
    if actual != EXPECTED:
        raise SystemExit(f"Review file list: {sorted(actual ^ EXPECTED)}")
    errors = []
    for name in sorted(EXPECTED):
        data = (ROOT / name).read_bytes()
        try:
            validate_text(name, data)
        except ValueError as exc:
            errors.append(str(exc))
        if name in PINS and hashlib.sha256(data).hexdigest() != PINS[name]:
            errors.append(f"Checksum mismatch: {name}")
        if name.endswith(".json"):
            json.loads(data)
    if errors:
        sys.exit("\n".join(errors))
    if (ROOT / "VERSION").read_bytes() != b"0.2.0\n":
        sys.exit("Wrong release version")
    prepare.check_series()
    benchmark()
    print(f"PASS: {len(EXPECTED)} public UTF-8 LF files, 4 patches, 36 historical and 24 ABBA rows.")


if __name__ == "__main__":
    main()
