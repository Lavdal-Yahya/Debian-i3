#!/usr/bin/python3
"""Source export tests also run from an unpacked tarball without Git."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", ROOT / "tools/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class SourceReleaseTests(unittest.TestCase):
    def test_source_closure(self):
        for name in release.REQUIRED | set((ROOT / "lib/desktop-files").read_text().splitlines()):
            self.assertTrue((ROOT / name).is_file(), name)
            release.validate_path(name)
        for path in [*ROOT.glob("*.sh"), *(ROOT / "scripts").iterdir()]:
            if path.is_file() and not path.name.endswith(".bak"):
                self.assertTrue(path.stat().st_mode & 0o100, path)

    def test_exclusions(self):
        for name in ("snapshots/i3/config", "local-backups/foo", "packages/apt-manual.txt",
                     "rust/files/target/debug/foo", "rust/.env", "scripts/key.pem",
                     "configs/a.bak", "lib/__pycache__/scan.pyc", "tests/../../other",
                     "/etc/hostname", "tests/fixture\nname", "rust/.git/config", "logs.txt"):
            with self.subTest(path=name), self.assertRaises(ValueError):
                release.validate_path(name)

    def test_reject_links_and_incomplete_tree(self):
        for row in (b"120000 blob abc\tconfigs/link\0", b"160000 commit abc\trust/sub\0",
                    b"100644 blob abc\tREADME.md\0"):
            with patch.object(release, "git", return_value=row), self.assertRaises(ValueError):
                release.snapshot("test")

    def test_scan_export_beyond_desktop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rust").mkdir()
            sample = root / "rust" / "dummy.rs"
            sample.write_text("-----BEGIN " + "PRIVATE KEY-----")
            with self.assertRaisesRegex(ValueError, "possible secret"):
                release.validate_export(root, {"rust/dummy.rs"})
            sample.write_text("fn main() {}")
            release.validate_export(root, {"rust/dummy.rs"})
            with self.assertRaisesRegex(ValueError, "differ"):
                release.validate_export(root, set())

    def test_brand_assets(self):
        for name, digest in release.BINARY_INPUTS.items():
            data = (ROOT/name).read_bytes()
            self.assertEqual(release.hashlib.sha256(data).hexdigest(), digest)
            with patch.object(release, "git", side_effect=[b"10", data+b"x"]):
                with self.assertRaisesRegex(ValueError, "Changed artwork or font"):
                    release.make_archive("abc", {name: ("100644", "abc")})

    def test_binary_refused(self):
        with patch.object(release, "git", side_effect=[b"10", b"x\0y"]):
            with self.assertRaisesRegex(ValueError, "Binary file"):
                release.make_archive("abc", {"scripts/foo": ("100755", "abc")})


if __name__ == "__main__":
    unittest.main()
