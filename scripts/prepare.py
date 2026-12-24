"""Reconstruct the pinned engine offline from an upstream checkout or source ZIP."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SERIES = json.loads((ROOT / "patches/series.json").read_bytes())


def lf(data):
    return data if b"\0" in data else data.replace(b"\r\n", b"\n")


def fingerprint(tree, roots=None):
    """Digest of file names + per-file digests, tolerant of text checkout EOL."""
    result = hashlib.sha256()
    paths = tree.rglob("*") if roots is None else (
        path for name in roots for path in (tree / name, *(tree / name).rglob("*"))
    )
    for path in sorted(paths, key=lambda f: f.relative_to(tree).as_posix()):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Unexpected link: {path}")
        if path.is_file():
            result.update(path.relative_to(tree).as_posix().encode("utf-8") + b"\0")
            result.update(hashlib.sha256(lf(path.read_bytes())).digest())
    return result.hexdigest()


def check_files(tree, stage):
    for name, expected in SERIES[stage].items():
        data = lf((tree / name).read_bytes())
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"{stage} checksum mismatch: {name}")


def from_archive(path, dest):
    with zipfile.ZipFile(path) as z:
        roots = [n[:-len("engine/CMakeLists.txt")] for n in z.namelist()
                 if n == "engine/CMakeLists.txt" or (n.endswith("/engine/CMakeLists.txt") and n.count("/") == 2)]
        if len(roots) != 1:
            raise ValueError("Expected one Strata source root containing engine/CMakeLists.txt")
        prefix, size = roots[0], 0
        for item in z.infolist():
            parts = item.filename.rstrip("/").split("/")
            if ("\\" in item.filename or ":" in item.filename
                    or any(not part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                           for part in parts)
                    or (item.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError(f"Rejected upstream entry: {item.filename}")
            if item.is_dir() or not item.filename.startswith(prefix + "engine/"):
                continue
            size += item.file_size
            if size > 128 * 1024**2:
                raise ValueError("Upstream engine exceeds extraction limit")
            out = dest / item.filename[len(prefix):]
            if not out.resolve().is_relative_to(dest.resolve()):
                raise ValueError("Archive path leaves destination")
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as reader, out.open("xb") as writer:
                shutil.copyfileobj(reader, writer)


PATCHES = [
    "patches/11-vop3p-0018-v0240.patch",
    "patches/12-hip-tune-tools.patch",
    "patches/13-carry-p8-p9-p10.patch",
    "patches/14-p14w2-c0-e2b.patch",
]
LICENSES = ("LICENSE", "licenses/Vop3p-LICENSE-MIT.txt")


def check_series():
    if SERIES["patches"] != PATCHES or set(SERIES["patch_sha256"]) != set(PATCHES):
        raise ValueError("Unexpected patch set or order")
    check_files(ROOT, "patch_sha256")


def verify_output(tree):
    if fingerprint(tree / "engine") != SERIES["result_engine"]:
        raise ValueError("Existing output or patched engine changed. Use a new directory.")
    check_files(tree, "after")
    if fingerprint(tree, ("engine", "terminal")) != SERIES["result_tree"]:
        raise ValueError("Complete result tree mismatch")
    for name in LICENSES:
        if (tree / name).read_bytes() != (ROOT / name).read_bytes():
            raise ValueError(f"License mismatch: {name}")
    print("Verified engine", SERIES["result_engine"])
    print("Verified engine and HIP tools", SERIES["result_tree"])


def prepare(upstream, destination):
    check_series()
    dest = destination.resolve()
    if dest.exists():
        verify_output(dest)
        return
    if upstream.is_dir() and dest.is_relative_to((upstream / "engine").resolve()):
        raise ValueError("Choose an output directory outside the upstream engine.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="prep-") as tmp:
        tree = Path(tmp) / "source"
        tree.mkdir()
        if upstream.is_dir():
            shutil.copytree(upstream / "engine", tree / "engine", symlinks=True)
        else:
            from_archive(upstream, tree)
        if fingerprint(tree / "engine") != SERIES["upstream_tree"]:
            raise ValueError("Wrong upstream engine. Required revision: " + SERIES["revision"])
        print("Verified upstream", SERIES["upstream_tree"])
        check_files(tree, "before")
        for name in SERIES["before"]:
            f = tree / name
            f.write_bytes(lf(f.read_bytes()))
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(tree.parent)
        for patch in PATCHES:
            print("Applying", patch, flush=True)
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index",
                            "--whitespace=nowarn", "-"], cwd=tree, env=env, check=True,
                           input=lf((ROOT / patch).read_bytes()))
        for name in LICENSES:
            (tree / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(ROOT / name, tree / name)
        verify_output(tree)
        tree.rename(dest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--upstream", type=Path, required=True)
    cli.add_argument("--destination", type=Path, required=True)
    args = cli.parse_args()
    prepare(args.upstream.resolve(strict=True), args.destination)
