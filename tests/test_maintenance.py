"""Exercise installer ownership checks without touching real user files."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from researchlib import maintenance


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / ".local/share/researchlib"
        self.active = self.root / "release-current"
        self.bin = self.home / ".local/bin"
        self.config = self.home / ".config/researchlib"
        self.config.mkdir(parents=True)
        (self.config / ".env").touch()
        self.bin.mkdir(parents=True)
        for context in (patch.dict(os.environ, HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull),
                        patch.object(sys, "prefix", str(self.active))):
            context.start()
            self.addCleanup(context.stop)
        for release in (self.active, self.root / "release-old"):
            (release / "bin").mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            for tool in ("rlib", "rlib-mcp"):
                (release / "bin" / tool).touch()
            src = release / "src"
            subprocess.run(["git", "init", "-q", "-b", "main", src], check=True)
            git = ["git", "-C", src]
            subprocess.run([*git, "remote", "add", "origin",
                            "https://github.com/smtian/research-lib.git"], check=True)
            subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            "commit", "--allow-empty", "-qm", "test"], check=True)
            subprocess.run([*git, "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
        (self.root / "current").symlink_to(self.active)
        for name in ("rlib", "rlib-mcp"):
            (self.bin / name).symlink_to(self.root / "current/bin" / name)

    def test_remove_all_releases_keep_settings(self):
        maintenance.manage()
        self.assertFalse(self.root.exists())
        self.assertEqual(list(self.bin.iterdir()), [])
        self.assertTrue((self.config / ".env").exists())

    def test_purge_and_keep_unrelated_files(self):
        extra = self.root / "notes"
        extra.touch()
        maintenance.manage(purge=True)
        self.assertFalse(self.config.exists())
        self.assertTrue(extra.exists())

    def test_refuse_unrelated_link(self):
        link = self.bin / "rlib-mcp"
        link.unlink()
        link.symlink_to(self.config)
        with self.assertRaises(ValueError):
            maintenance.manage(purge=True)
        self.assertTrue(link.is_symlink())
        self.assertTrue(self.active.exists())
        self.assertTrue(self.config.exists())

    def test_dirty_old_release_blocks_deletion(self):
        extra = self.root / "release-old/src/notes"
        extra.touch()
        with self.assertRaises(ValueError):
            maintenance.manage()
        self.assertTrue(extra.exists())
        self.assertTrue((self.bin / "rlib").exists())

    def test_refuse_symlinked_config(self):
        moved = self.home / "private"
        self.config.rename(moved)
        self.config.symlink_to(moved)
        with self.assertRaises(ValueError):
            maintenance.manage(purge=True)
        self.assertTrue((moved / ".env").exists())
        self.assertTrue(self.active.exists())

    def test_update_runs_published_installer(self):
        with patch.object(maintenance, "_check_release"), patch.object(
            subprocess, "check_output", return_value=b"installer"
        ) as fetch, patch.object(subprocess, "run") as run:
            maintenance.manage(update=True)
        fetch.assert_called_once_with(["curl", "-fsSL", "https://senmao.org/rlib.py"])
        run.assert_called_once_with([sys.executable, "-I", "-"], input=b"installer", check=True)
