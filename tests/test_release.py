"""Small offline tests with synthetic inputs. Run from the repository root."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts import make_profile, prepare, slim_mtp
from scripts.check_release import findings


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
        for mode, flag in [("fence", "3"), ("join", "1")]:
            cfg = make_profile.profile(paths, mode, 18087, self.root / "runtime.json")
            self.assertEqual(cfg["env"]["STRATA_P10_ISOLATE"], flag)
            self.assertEqual(cfg["env"]["STRATA_P10_MTP"], "1")
            self.assertFalse(cfg["vision"]["gpu"])
            self.assertNotIn("before_load", cfg)
            self.assertEqual(cfg["args"].count("--vision"), 1)
            self.assertNotIn("--vision", cfg["user_args"])
            self.assertEqual(cfg["args"], cfg["args_written"])
            a = cfg["args"]
            for key, val in [("max-context", "217088"), ("expert-cache", "4480"),
                             ("kv", "k8v4"), ("prefill", "6144"), ("spec", "4"),
                             ("native", str(paths["trunk"])), ("native-dense-gguf", str(paths["trunk"]))]:
                self.assertEqual(a[a.index("--" + key) + 1], val)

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
        for name in prepare.SERIES["helpers"]:
            path = self.root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.touch()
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
        self.assertEqual(len(series["patches"]), 8)
        added = set(series["after"]) - set(series["before"])
        self.assertEqual(len(added), 3)
        for name in added:
            content = prepare.lf((prepare.ROOT / "src" / name).read_bytes())
            self.assertEqual(hashlib.sha256(content).hexdigest(), series["after"][name])
        self.assertEqual(prepare.lf(b"abc\r\n"), b"abc\n")
        self.assertEqual(prepare.lf(b"\0\r\n"), b"\0\r\n")

    def test_private_patterns(self):
        for sample in ("Q" + ":/example/temp", "n" + "@example.org", "gh" + "p_" + "a"*36,
                       "10." + "11.12.13", "api_" + "key = " + "j"*16):
            self.assertTrue(findings(sample))
        self.assertFalse(findings("STRATA_P10_MTP=1"))
