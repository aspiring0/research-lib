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
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: maintenance._rmtree(tmp) if tmp.exists() else None)
        self.home = tmp.resolve()
        self.is_windows = os.name == "nt"
        if self.is_windows:
            local_app_data = self.home / "AppData/Local"
            self.root = local_app_data / "researchlib"
            self.bin = self.root / "bin"
            env_patch = dict(
                HOME=str(self.home),
                USERPROFILE=str(self.home),
                LOCALAPPDATA=str(local_app_data),
                RESEARCHLIB_CONFIG_DIR=str(self.home / ".config/researchlib"),
                GIT_CONFIG_GLOBAL=os.devnull,
            )
        else:
            self.root = self.home / ".local/share/researchlib"
            self.bin = self.home / ".local/bin"
            env_patch = dict(HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull)

        self.active = self.root / "release-current"
        self.config = self.home / ".config/researchlib"
        self.config.mkdir(parents=True)
        (self.config / ".env").touch()
        self.bin.mkdir(parents=True)
        for context in (patch.dict(os.environ, env_patch),
                        patch.object(sys, "prefix", str(self.active))):
            context.start()
            self.addCleanup(context.stop)

        bin_subdir = "Scripts" if self.is_windows else "bin"
        ext = ".exe" if self.is_windows else ""
        for release in (self.active, self.root / "release-old"):
            (release / bin_subdir).mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            for tool in ("rlib", "rlib-mcp"):
                (release / bin_subdir / f"{tool}{ext}").touch()
            src = release / "src"
            subprocess.run(["git", "init", "-q", "-b", "main", str(src)], check=True)
            git = ["git", "-C", str(src)]
            subprocess.run([*git, "remote", "add", "origin",
                            "https://github.com/smtian/research-lib.git"], check=True)
            subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.org",
                            "commit", "--allow-empty", "-qm", "test"], check=True)
            subprocess.run([*git, "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)

        if self.is_windows:
            (self.root / "current.txt").write_text(self.active.name + "\n", encoding="utf-8")
            for name in ("rlib", "rlib-mcp"):
                (self.bin / f"{name}.cmd").write_text(
                    f'@echo off\r\n"%~dp0..\\{self.active.name}\\Scripts\\{name}.exe" %*\r\n',
                    encoding="utf-8",
                )
        else:
            (self.root / "current").symlink_to(self.active)
            for name in ("rlib", "rlib-mcp"):
                (self.bin / name).symlink_to(self.root / "current/bin" / name)

    def test_remove_all_releases_keep_settings(self):
        maintenance.manage()
        self.assertFalse(self.root.exists())
        if not self.is_windows:
            self.assertEqual(list(self.bin.iterdir()), [])
        self.assertTrue((self.config / ".env").exists())

    def test_purge_and_keep_unrelated_files(self):
        extra = self.root / "notes"
        extra.touch()
        maintenance.manage(purge=True)
        self.assertFalse(self.config.exists())
        self.assertTrue(extra.exists())

    def test_refuse_unrelated_link(self):
        if self.is_windows:
            shim = self.bin / "rlib-mcp.cmd"
            shim.write_text("@echo off\r\necho unrelated\r\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                maintenance.manage(purge=True)
            self.assertTrue(shim.is_file())
        else:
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
        expected_cmd = self.bin / ("rlib.cmd" if self.is_windows else "rlib")
        self.assertTrue(expected_cmd.exists())

    def test_refuse_symlinked_config(self):
        moved = self.home / "private"
        self.config.rename(moved)
        if self.is_windows:
            self.config.write_text("not a directory", encoding="utf-8")
        else:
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
