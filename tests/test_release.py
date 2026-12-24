"""Small offline tests with synthetic inputs. Run from the repository root."""
import csv
import re
import subprocess
import sys
from unittest import mock
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts import make_profile, prepare, slim_mtp
from scripts import check_release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def assets(self):
        data = json.loads((prepare.ROOT / "configs/assets.example.json").read_bytes())
        self.assertEqual(data.keys(), make_profile.ASSETS.keys())
        folder = self.root / "local"
        folder.mkdir()
        for key, names in make_profile.ASSETS.items():
            for name in names or ("",):
                dest = folder / data[key] / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                if name.endswith("/"):
                    dest.mkdir()
                else:
                    dest.touch()
        path = folder / "assets.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_profiles(self):
        paths = make_profile.read_assets(self.assets())
        extra = {"STRATA_HC_PERSIST": "1", "STRATA_HCP_Q81": "1", "STRATA_P14_HCP_QFUSE": "1",
                 "STRATA_COMPLEMENT_PIN_GIB": "9", "STRATA_COMPLEMENT_HEAT_ORDER": "1"}
        baseline = json.loads((prepare.ROOT / "configs/p11.json").read_bytes())
        self.assertEqual(len(baseline["env"]), 67)
        for preset in ("p11", "p14-c0-e2b"):
            with self.subTest(preset=preset):
                p14 = preset != "p11"
                template = json.loads((prepare.ROOT / f"configs/{preset}.json").read_bytes())
                self.assertEqual(set(template), {"settings", "env"})
                self.assertEqual(template["env"], baseline["env"] | (extra if p14 else {}))
                self.assertEqual(template["settings"], baseline["settings"] |
                                 ({"resident_experts": True} if p14 else {}))
                cfg = make_profile.profile(paths, preset, 18087, self.root / "runtime.json")
                self.assertEqual(cfg["model_name"], "qwen4-rdna2-boost-" + preset)
                self.assertEqual(cfg["env"], dict(template["env"], HIP_PATH=str(paths["rocm"]),
                                                  ROCM_PATH=str(paths["rocm"])))
                self.assertFalse(cfg["vision"]["gpu"])
                self.assertEqual(set(cfg), {
                    "arch", "backend", "cwd", "exe", "tokenizer", "thinking", "effort",
                    "own_gguf_dir", "state_epoch", "mcp_servers", "args", "args_written",
                    "user_args", "env", "lib_dirs", "port", "model_name", "log", "shape_title",
                    "parallel", "lazy_load", "ui_vision_enabled", "ui_vision_chosen",
                    "ui_context_chosen", "mtp", "drafting", "qwen4_mtp_spec", "ui_vision_device",
                    "vision",
                })
                self.assertEqual(cfg["args"].count("--vision"), 1)
                self.assertNotIn("--vision", cfg["user_args"])
                self.assertEqual(cfg["args"], cfg["args_written"])
                for args in [cfg["args"], cfg["user_args"]]:
                    self.assertEqual(args.count("--resident-experts"), int(p14))
                    if p14:
                        self.assertEqual(args[-1], "--resident-experts")
                    for key, val in baseline["settings"].items():
                        flag = "--" + key.replace("_", "-")
                        self.assertEqual(args.count(flag), 1)
                        self.assertEqual(args[args.index(flag) + 1], str(val))
                for key, val in [("max-context", "217088"), ("expert-cache", "5791"),
                                 ("kv", "int8"), ("prefill", "16384"), ("spec", "4"),
                                 ("native", str(paths["trunk"])), ("mtp", str(paths["mtp"]))]:
                    self.assertEqual(cfg["args"][cfg["args"].index("--" + key) + 1], val)

    def test_default_and_no_overwrite(self):
        dest = self.root / "profile.json"
        cmd = [sys.executable, "-B", str(prepare.ROOT / "scripts/make_profile.py"),
               "--assets", str(self.assets()), "--output", str(dest)]
        subprocess.run(cmd, capture_output=True, check=True)
        cfg = json.loads(dest.read_bytes())
        self.assertEqual(cfg["port"], 18087)
        self.assertEqual(cfg["model_name"], "qwen4-rdna2-boost-p14-c0-e2b")
        self.assertIn("--resident-experts", cfg["args"])
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(json.loads(dest.read_bytes()), cfg)

    def test_control_reordering_and_drift(self):
        paths = make_profile.read_assets(self.assets())
        out = self.root / "profile.json"
        cfg = make_profile.profile(paths, "p14-c0-e2b", 18087, out)
        args = list(cfg["args"])
        args.remove("--vision")
        i = args.index("--spec-min-p")
        args = ["--vision"] + args[:i] + args[i+2:] + args[i:i+2]
        plan = dict(engine_argv=args, engine_exe=cfg["exe"],
                    effective=dict(host="127.0.0.1", port=18087, parallel=1))
        with mock.patch.object(make_profile.subprocess, "run") as run:
            run.return_value.stdout = json.dumps({"plan": plan})
            make_profile.verify_plan(paths["control"], out, cfg)
            for drift in (args[:-1] + ["0.4"], args + ["--vision"],
                          [x for x in args if x != "--resident-experts"]):
                run.return_value.stdout = json.dumps({"plan": dict(plan, engine_argv=drift)})
                with self.assertRaises(ValueError):
                    make_profile.verify_plan(paths["control"], out, cfg)

    def test_missing_asset(self):
        data = self.assets()
        make_profile.read_assets(data)["mmproj"].unlink()
        with self.assertRaises(FileNotFoundError):
            make_profile.read_assets(data)

    def test_unknown_mtp_layout(self):
        (self.root / "dense.txt").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            slim_mtp.make(self.root, self.root / "vocab", self.root / "slim")
        self.assertFalse((self.root / "slim").exists())

    def test_malicious_zip_entry(self):
        path = self.root / "archive.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("src/engine/CMakeLists.txt", b"")
            z.writestr("src/engine/../../outside", b"")
        with self.assertRaises(ValueError):
            prepare.from_archive(path, self.root / "extracted")
        self.assertFalse((self.root / "outside").exists())

    def test_wrong_upstream(self):
        (self.root / "engine").mkdir()
        with self.assertRaisesRegex(ValueError, "Wrong upstream"):
            prepare.prepare(self.root, self.root / "out")
        self.assertFalse((self.root / "out").exists())

    def test_changed_output_is_preserved(self):
        path = self.root / "existing" / "engine"
        path.mkdir(parents=True)
        (path / "custom").write_bytes(b"keep me")
        with self.assertRaisesRegex(ValueError, "Existing output"):
            prepare.prepare(self.root, path.parent)
        self.assertEqual((path / "custom").read_bytes(), b"keep me")

    def test_source_manifest(self):
        series = prepare.SERIES
        self.assertEqual(series["patches"], prepare.PATCHES)
        self.assertEqual(len(series["patches"]), 4)
        prepare.check_series()
        changed = set()
        for name, count in zip(series["patches"], [72, 2, 8, 15]):
            data = (prepare.ROOT / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), series["patch_sha256"][name])
            files = re.findall(r"^diff --git a/(\S+) b/\1$", data.decode(), re.M)
            self.assertEqual(len(files), count)
            changed.update(files)
        self.assertEqual(changed, set(series["after"]))
        self.assertEqual((len(series["before"]), len(changed)), (63, 82))
        self.assertTrue(series["before"].keys() < series["after"].keys())
        self.assertEqual({p for p in changed if p.startswith("terminal/")},
                         {"terminal/tools/hip/tune_hipblaslt.cpp", "terminal/tools/hip/tune_rocblas.cpp"})
        self.assertEqual(prepare.lf(b"abc\r\n"), b"abc\n")
        self.assertEqual(prepare.lf(b"\0\r\n"), b"\0\r\n")
        with mock.patch.dict(series, patches=series["patches"][::-1]):
            with self.assertRaises(ValueError):
                prepare.check_series()
        with mock.patch.dict(series["patch_sha256"], {prepare.PATCHES[0]: "0"*64}):
            with self.assertRaises(ValueError):
                prepare.check_series()

    def test_zip_ignores_helpers(self):
        path = self.root / "archive.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("engine/CMakeLists.txt", b"test")
            z.writestr("terminal/tools/hip/tune_rocblas.cpp", b"collision")
        dest = self.root / "extracted"
        prepare.from_archive(path, dest)
        self.assertTrue((dest / "engine/CMakeLists.txt").is_file())
        self.assertFalse((dest / "terminal").exists())

    def test_hip_tree_is_covered(self):
        path = self.root / "terminal/tools/hip"
        path.mkdir(parents=True)
        roots = ("engine", "terminal")
        digest = prepare.fingerprint(self.root, roots)
        (path / "unexpected.cpp").touch()
        self.assertNotEqual(digest, prepare.fingerprint(self.root, roots))

    def test_absolute_paths_and_https(self):
        paths = ["Q" + ":/example/temp", "E" + ":/example", "C" + r":\example",
                 "\\\\" + r"server\share"]
        paths.extend(f"/{folder}/example" for folder in ("home", "Users", "mnt"))
        for path in paths:
            with self.subTest(path=path):
                self.assertIn("absolute path", check_release.findings(path))
                with self.assertRaisesRegex(ValueError, "absolute path"):
                    check_release.validate_text(prepare.PATCHES[0], b"+" + path.encode())
        url = "https://github.com/Vop3p/dual-6900xt-flash-next-tuning"
        self.assertEqual(check_release.findings(url), [])
        check_release.validate_text("README.md", f"[Vop3p]({url})".encode())

    def test_private_patterns(self):
        for sample in ("n" + "@example.org", "gh" + "p_" + "a"*36,
                       "10." + "11.12.13", "172." + "31.0.1", "192." + "168.0.1",
                       "to" + "ken = " + "z"*22, "ke" + "y = '" + "z"*22 + "'",
                       "api_" + "key = " + "j"*16, "-----BEGIN " + "PRIVATE KEY-----"):
            self.assertTrue(check_release.findings(sample), sample)
            with self.assertRaises(ValueError):
                check_release.validate_text(prepare.PATCHES[0], b"+" + sample.encode())
        self.assertFalse(check_release.findings("STRATA_P10_MTP=1"))

    def test_text_and_links(self):
        for bad in (b"\0", b"\xff", b"\r\n", b"\xef\xbb\xbfabc", b"[broken](missing.md)",
                    b"x" * (256 * 1024 + 1)):
            with self.assertRaises(ValueError):
                check_release.validate_text("README.md", bad)
        for bad in (b"GIT binary patch\n", b"x" * (2 * 1024**2 + 1)):
            with self.assertRaises(ValueError):
                check_release.validate_text(prepare.PATCHES[0], bad)

    def test_benchmarks(self):
        check_release.benchmark()
        for name, check, fields in [
            (check_release.HISTORY, check_release.check_history, ["tg_ms", "read"]),
            (check_release.ABBA, check_release.check_abba,
             ["pp_ms", "tg_tok_s", "accepted", "ram_gib", "file_blobs", "runs"]),
        ]:
            with (prepare.ROOT / name).open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            for field in fields:
                changed = [dict(rows[0], **{field: "123456"})] + rows[1:]
                with self.assertRaises(ValueError, msg=field):
                    check(changed)
            with self.assertRaises(ValueError):
                check(rows[:-1])
