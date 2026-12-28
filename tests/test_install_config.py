"""Check the installed layout from a directory outside the checkout."""

from contextlib import chdir
import os
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from researchlib import config


class InstalledDefaults(unittest.TestCase):
    def test_wheel_layout_and_user_override(self):
        root = Path(__file__).resolve().parents[1]
        manifest = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        files = manifest["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            for source, target in files.items():
                dest = base / target
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / source, dest)
            package = base / "researchlib"
            user = base / "user"
            user.mkdir()
            with (
                patch.object(config, "__file__", str(package / "config.py")),
                patch.dict(os.environ, {"RESEARCHLIB_CONFIG_DIR": str(user)}, clear=True),
                chdir(base),
            ):
                settings = config.load_settings()
                self.assertEqual(settings.config_path, package / "defaults/default.yaml")
                self.assertTrue(settings.tracking.venues_file.is_file())
                self.assertTrue(settings.tracking.watchlists_file.is_file())
                override = user / "venues.yml"
                override.write_text("venues: {}", encoding="utf-8")
                self.assertEqual(config.load_settings().tracking.venues_file, override)
