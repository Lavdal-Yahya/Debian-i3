"""Exercise the opt-in TLP profile without using real sysfs, sudo or TLP."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("charge", Path(__file__).resolve().parents[1]
                                              / "tools/huawei-charge.py")
charge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(charge)


class TestCharge(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        charge.PROFILE = root / "90-magicbook-charge.conf"
        charge.WMI = root / "thresholds"
        charge.BATTERY = root
        self.hardware(40, 70)
        self.calls = []
        self.override = False
        self.ignore = False
        self.enterContext(patch.object(charge, "command", self.command))
        self.enterContext(patch.object(charge.time, "sleep"))
        self.enterContext(patch("builtins.print"))

    def hardware(self, a, b):
        charge.WMI.write_text(f"{a} {b}\n")
        for name, value in (("start", a), ("end", b)):
            (charge.BATTERY / f"charge_control_{name}_threshold").write_text(str(value))

    def command(self, *args):
        if args == ("/usr/bin/tlp-stat", "-c"):
            settings = dict(TLP_ENABLE=1, NATACPI_ENABLE=1)
            for line in charge.PROFILE.read_text().splitlines():
                if not line.startswith("#"):
                    key, value = line.split("=")
                    settings[key] = int(value)
            if self.override:
                settings["STOP_CHARGE_THRESH_BAT0"] = 75
            return "".join(f'file L0001: {k}="{v}"\n' for k, v in settings.items())
        self.assertEqual(args[:2], ("/usr/sbin/tlp", "setcharge"))
        self.assertEqual(args[-1], "BAT1")
        self.calls.append(args[2:-1])
        if self.calls[-1]:
            if self.calls[-1] == ("0", "100"):
                self.hardware(0, 0)
            else:
                self.hardware(*self.calls[-1])
        elif not self.ignore:
            self.hardware(40, 80)
        return ""

    def test_reset_apply_and_repeat(self):
        charge.apply()
        charge.apply()
        self.assertEqual(self.calls, [("0", "100"), ()])
        self.assertEqual(charge.values(), (40, 80))
        self.assertEqual(charge.PROFILE.stat().st_mode & 0o777, 0o644)

    def test_ignored_write(self):
        self.ignore = True
        with self.assertRaises(RuntimeError):
            charge.apply()
        self.assertEqual(charge.values(), (40, 70))
        self.assertFalse(charge.PROFILE.exists())

    def test_override(self):
        self.override = True
        with self.assertRaises(RuntimeError):
            charge.apply()
        self.assertFalse(charge.PROFILE.exists())
        self.assertFalse(self.calls)

    def test_redirect(self):
        charge.PROFILE.symlink_to(charge.WMI)
        with self.assertRaises(RuntimeError):
            charge.apply()
        self.assertFalse(self.calls)


if __name__ == "__main__":
    unittest.main()
