"""Make a private slim draft pack from the supported native Qwen4 layout."""
import argparse
import hashlib
from pathlib import Path
import shutil
import struct
import tempfile

# Pin both index files. Never truncate an arbitrary pack based solely on size.
LAYOUT = {
    "dense.txt": "13d2acd3dc9d011eaf8dbca94b694e6e6935d214057cf917f250ab91b53c8859",
    "experts.txt": "a691c21d8f93d6a5474799799bcf17c1cfa7002dab09d00da1227d9b2cd9c8fc",
}
VOCAB = "b1e1d3a7a9e4bf862dcd5923ce661fb59bbd07907e594df5cf86a62ac235cb91"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def make(source, vocab, output):
    if output.exists():
        raise FileExistsError("Choose a new output directory")
    for name, expected in LAYOUT.items():
        if sha(source / name) != expected:
            raise ValueError(f"Unsupported draft index: {name}")
    lines = (source / "dense.txt").read_text(encoding="ascii").splitlines()
    # The pinned layout ends in separate q8_0 token and output tables.
    cut = int(lines[-2].split()[4])
    dense, experts = source / "dense.bin", source / "experts.bin"
    if dense.stat().st_size != cut + 2 * 540344320 or experts.stat().st_size != 256 * 3342336:
        raise ValueError("Unexpected draft pack size")
    if sha(vocab) != VOCAB:
        raise ValueError("Expected the multilingual draft vocabulary for this pack")
    raw = vocab.read_bytes()
    ids = {i for i, in struct.iter_unpack("<i", raw)}
    if len(ids) != 106299 or min(ids) < 0 or max(ids) >= 248320:
        raise ValueError("Invalid draft token IDs")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "pack"
        dest.mkdir()
        with dense.open("rb") as stream:
            blob = stream.read(cut)
        if len(blob) != cut:
            raise EOFError("Short dense read")
        (dest / "dense.bin").write_bytes(blob)
        (dest / "dense.txt").write_bytes(("\n".join(lines[:-2]) + "\n").encode("ascii"))
        for name in ("experts.txt", "experts.bin"):
            shutil.copyfile(source / name, dest / name)
            if sha(dest / name) != sha(source / name):
                raise IOError(f"Copy mismatch: {name}")
        (dest / "multilingual.bin").write_bytes(raw)
        dest.rename(output)
    print(f"Draft dense bytes: {dense.stat().st_size} -> {cut}. Kept {len(ids)} draft IDs.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--vocab", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    make(args.source, args.vocab, args.output)
