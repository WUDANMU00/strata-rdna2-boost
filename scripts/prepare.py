"""Reconstruct the pinned engine offline from an upstream checkout or source ZIP."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SERIES = json.loads((ROOT / "patches/series.json").read_bytes())


def lf(data):
    return data if b"\0" in data else data.replace(b"\r\n", b"\n")


def fingerprint(tree):
    """Digest of file names + per-file digests, tolerant of text checkout EOL."""
    result = hashlib.sha256()
    for path in sorted(tree.rglob("*"), key=lambda f: f.relative_to(tree).as_posix()):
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
            if item.is_dir() or not (item.filename.startswith(prefix + "engine/") or
                    item.filename in {prefix + f for f in SERIES["helpers"]}):
                continue
            name = item.filename[len(prefix):]
            parts = PurePosixPath(name).parts
            size += item.file_size
            if (".." in parts or "\\" in name or ":" in name or size > 128 * 1024**2
                    or (item.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError(f"Rejected upstream entry: {name}")
            out = dest.joinpath(*parts)
            if not out.resolve().is_relative_to(dest.resolve()):
                raise ValueError("Archive path leaves destination")
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as reader, out.open("xb") as writer:
                shutil.copyfileobj(reader, writer)


def prepare(upstream, destination):
    dest = destination.resolve()
    if dest.exists():
        if fingerprint(dest / "engine") != SERIES["result_tree"]:
            raise ValueError("Existing output changed. Use a new work directory.")
        check_files(dest, "helpers")
        print("Verified the previously prepared P10 source tree.")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="prep-") as tmp:
        tree = Path(tmp) / "source"
        tree.mkdir()
        if upstream.is_dir():
            if dest.is_relative_to((upstream / "engine").resolve()):
                raise ValueError("Choose an output directory outside the upstream engine.")
            shutil.copytree(upstream / "engine", tree / "engine", symlinks=True)
            for name in SERIES["helpers"]:
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(upstream / name, tree / name)
        else:
            from_archive(upstream, tree)
        if fingerprint(tree / "engine") != SERIES["upstream_tree"]:
            raise ValueError("Wrong upstream engine. Required revision: " + SERIES["revision"])
        check_files(tree, "helpers")
        check_files(tree, "before")
        for name in SERIES["before"]:
            f = tree / name
            f.write_bytes(lf(f.read_bytes()))
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(tree.parent)
        for patch in SERIES["patches"]:
            print("Applying", patch, flush=True)
            subprocess.run(["git", "-c", "core.autocrlf=false", "apply", "--no-index",
                            "--whitespace=nowarn", "-"], cwd=tree, env=env, check=True,
                           input=lf((ROOT / patch).read_bytes()))
        for name in SERIES["after"].keys() - SERIES["before"].keys():
            target = tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(lf((ROOT / "src" / name).read_bytes()))
        check_files(tree, "after")
        if fingerprint(tree / "engine") != SERIES["result_tree"]:
            raise ValueError("Patched engine digest mismatch")
        shutil.copyfile(ROOT / "LICENSE", tree / "LICENSE")
        tree.rename(dest)
    print("Verified all patched files and the complete engine tree.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--upstream", type=Path, required=True)
    cli.add_argument("--destination", type=Path, required=True)
    args = cli.parse_args()
    prepare(args.upstream.resolve(strict=True), args.destination)
