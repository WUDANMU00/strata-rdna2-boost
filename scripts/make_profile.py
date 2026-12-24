"""Create a private Strata Control profile. No model load or server start."""
import argparse
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ("p11", "p14-c0-e2b")
ASSETS = {
    "control": ("strata.py", "python/python.exe"),
    "rocm": ("bin/", "lib/llvm/bin/"),
    "pack": ("tokenizer/", "dense.bin", "index.txt", "native_experts.txt"),
    "mtp": ("dense.bin", "dense.txt", "experts.bin", "experts.txt", "multilingual.bin"),
    "engine": (), "trunk": (), "ple": (), "expert_profile": (), "vision_exe": (), "mmproj": (),
}


def read_assets(path):
    values = json.loads(path.read_text(encoding="utf-8-sig"))
    if set(values) != set(ASSETS):
        raise ValueError("Check asset keys against configs/assets.example.json")
    paths = {}
    for key, names in ASSETS.items():
        if not isinstance(values[key], str) or not values[key].strip():
            raise ValueError(f"Missing path for {key}")
        base = (path.parent / values[key]).resolve()
        for name in names or ("",):
            item = base / name
            ok = item.is_dir() if name.endswith("/") else item.is_file()
            if not ok:
                raise FileNotFoundError(f"{key} requires {item}")
        paths[key] = base
    return paths


def profile(paths, preset, port, output):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    if preset not in PRESETS:
        raise ValueError("Unknown preset")
    config = json.loads((ROOT / f"configs/{preset}.json").read_bytes())
    settings = config["settings"]
    pack, trunk, mtp = paths["pack"], paths["trunk"], paths["mtp"]
    rocm = paths["rocm"]
    base = ["--pack", str(pack), "--native", str(trunk), "--native-dense-gguf", str(trunk),
            "--ple-gguf", str(paths["ple"]), "--expert-profile", str(paths["expert_profile"])]
    args, user = base.copy(), []
    for name, value in settings.items():
        if name == "spec":
            user.extend(["--mtp", str(mtp)])
        flag = "--" + name.replace("_", "-")
        if isinstance(value, bool):
            if value:
                user.append(flag)
        else:
            user.extend([flag, str(value)])
        if name == "spec_min_p":
            user.extend(["--mtp-draft-vocab", str(mtp / "multilingual.bin")])
    pivot = user.index("--kv-resident") + 2
    args.extend(user[:pivot] + ["--vision"] + user[pivot:])
    env = dict(config["env"], HIP_PATH=str(rocm), ROCM_PATH=str(rocm))
    return {
        "arch": "qwen4exp_q4_lite", "backend": "hip", "cwd": str(paths["control"]),
        "exe": str(paths["engine"]), "tokenizer": str(pack / "tokenizer"),
        "thinking": "on", "effort": "high", "own_gguf_dir": str(trunk.parent),
        "state_epoch": 2, "mcp_servers": {}, "args": args, "args_written": args,
        "user_args": user, "env": env, "lib_dirs": [str(rocm / "bin"), str(rocm / "lib/llvm/bin")],
        "port": port, "model_name": "qwen4-rdna2-boost-" + preset, "log": str(output.with_suffix(".log")),
        "shape_title": "Abiray GSQ-RCO Q4_K_S " + preset, "parallel": 1, "lazy_load": True,
        "ui_vision_enabled": True, "ui_vision_chosen": True, "ui_context_chosen": True,
        "mtp": True, "drafting": "manual", "qwen4_mtp_spec": settings["spec"],
        "ui_vision_device": "cpu",
        "vision": {"exe": str(paths["vision_exe"]), "mmproj": str(paths["mmproj"]),
                   "model": str(trunk), "gpu": False, "max_tokens": 300, "threads": 8},
    }


def verify_plan(control, path, cfg):
    cmd = [str(control / "python/python.exe"), "-B", str(control / "strata.py"),
           "serve", "--config", str(path), "--parallel", "1", "--host", "127.0.0.1",
           "--port", str(cfg["port"]),
           "--plan", "--output", "human"]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONHOME="", PYTHONPATH="")
    result = subprocess.run(cmd, env=env, cwd=control, timeout=60, stdout=subprocess.PIPE, check=True)
    plan = json.loads(result.stdout)["plan"]

    # Control 0.1.92 moves vision and the draft threshold during planning.
    def core(argv):
        values = [v for v in argv if v != "--vision"]
        if values.count("--spec-min-p") != 1:
            raise ValueError("Expected exactly one draft threshold")
        i = values.index("--spec-min-p")
        if i + 1 == len(values):
            raise ValueError("Missing draft threshold")
        return values[i + 1], values[:i] + values[i + 2:]

    effective = plan["effective"]
    if (effective["host"], effective["port"], effective["parallel"]) != ("127.0.0.1", cfg["port"], 1):
        raise ValueError("Expected one local engine on the selected port")
    argv = plan["engine_argv"]
    if (plan["engine_exe"] != cfg["exe"] or argv.count("--vision") != 1
            or core(argv) != core(cfg["args"])):
        raise ValueError("Control's engine or arguments differ from the generated profile")
    print("Control plan verified. No engine started.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--assets", type=Path, required=True)
    cli.add_argument("--preset", choices=PRESETS, default="p14-c0-e2b")
    cli.add_argument("--port", type=int, default=18087)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--plan", action="store_true", help="Run the supplied Control installation in plan mode")
    args = cli.parse_args()
    paths = read_assets(args.assets)
    output = args.output.resolve()
    if output.suffix.lower() != ".json":
        cli.error("Use a .json filename under a private directory")
    cfg = profile(paths, args.preset, args.port, output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(cfg, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(f"Created private {args.preset} profile. Keep it out of source control.")
    if args.plan:
        verify_plan(paths["control"], output, cfg)


if __name__ == "__main__":
    main()
