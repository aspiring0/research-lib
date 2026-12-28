"""Offline tests for the standalone scripts/install.py installer."""

import ast
import importlib.util
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from researchlib import maintenance

INSTALLER_PATH = Path(__file__).resolve().parents[1] / "scripts/install.py"


def _load_installer():
    spec = importlib.util.spec_from_file_location("researchlib_installer", INSTALLER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.installer = _load_installer()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / ".local/share/researchlib"
        self.bin = self.home / ".local/bin"

    def test_installer_python38_syntax_and_stdlib_only(self):
        source = INSTALLER_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(INSTALLER_PATH))
        stdlib = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], stdlib)
            elif isinstance(node, ast.ImportFrom):
                self.assertIsNotNone(node.module)
                self.assertIn(node.module.split(".")[0], stdlib)
            # Ensure no Python 3.10+ match statements
            self.assertNotEqual(type(node).__name__, "Match")
            # Ensure Path.readlink (3.9+) is not used; os.readlink is fine
            if isinstance(node, ast.Attribute) and node.attr == "readlink":
                self.assertIsInstance(node.value, ast.Name)
                self.assertEqual(node.value.id, "os")

    def test_rejects_sudo_root(self):
        with (
            patch.object(os, "geteuid", return_value=0),
            patch.dict(os.environ, {"SUDO_USER": "alice"}, clear=False),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.installer.install()
            self.assertIn("sudo", str(ctx.exception).lower())

    def test_missing_git_gives_actionable_hint(self):
        with (
            patch.object(os, "geteuid", return_value=1000),
            patch.object(self.installer.shutil, "which", return_value=None),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.installer.install()
            msg = str(ctx.exception)
            self.assertIn("Git is required", msg)

    def test_missing_python311_and_uv_fails_fast_with_hint(self):
        with (
            patch.object(os, "geteuid", return_value=1000),
            patch.object(self.installer.shutil, "which", side_effect=lambda name: "/usr/bin/git" if name == "git" else None),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=(None, None)),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.installer.install()
            self.assertIn("Python 3.11+", str(ctx.exception))

    def test_python_lt_311_discovers_python312(self):
        with (
            patch.object(self.installer.sys, "version_info", (3, 10, 12)),
            patch.object(
                self.installer.shutil,
                "which",
                side_effect=lambda name: "/opt/bin/python3.12" if name == "python3.12" else None,
            ),
            patch.object(self.installer, "_python_version", return_value=(3, 12)),
        ):
            py, ver = self.installer._find_python311()
            self.assertEqual(py, "/opt/bin/python3.12")
            self.assertEqual(ver, (3, 12))

    def test_missing_ensurepip_falls_back_to_without_pip_and_get_pip(self):
        release = self.home / "release-test"
        src = release / "src"
        src.mkdir(parents=True)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            if cmd[:3] == ["/usr/bin/python3", "-m", "venv"] and "--without-pip" not in cmd:
                # Simulate Debian/Ubuntu missing ensurepip creating partial bin dir then failing
                (release / "bin").mkdir(exist_ok=True)
                (release / "partial_marker").touch()
                return subprocess.CompletedProcess(cmd, 1)
            if cmd[:4] == ["/usr/bin/python3", "-m", "venv", "--without-pip"]:
                # Partial files must have been cleaned before --without-pip
                self.assertFalse((release / "partial_marker").exists())
                self.assertTrue(src.is_dir())
                (release / "bin").mkdir(exist_ok=True)
                (release / "bin/python").touch()
                (release / "pyvenv.cfg").touch()
                return subprocess.CompletedProcess(cmd, 0)
            if len(cmd) >= 2 and cmd[1].endswith(".get-pip.py"):
                self.assertTrue(Path(cmd[1]).is_file())
                return subprocess.CompletedProcess(cmd, 0)
            return subprocess.CompletedProcess(cmd, 0)

        fake_resp = MagicMock()
        fake_resp.__enter__.return_value = io.BytesIO(b"# fake get-pip.py\n")
        fake_resp.__exit__.return_value = False

        with (
            patch.object(self.installer.subprocess, "run", side_effect=fake_run),
            patch.object(self.installer, "_host_pip_supports_target_python", return_value=False),
            patch.object(self.installer.urllib.request, "urlopen", return_value=fake_resp) as urlopen,
        ):
            self.installer._install_with_python("/usr/bin/python3", (3, 12), release, src)

        urlopen.assert_called_once()
        # Temporary .get-pip.py must be cleaned up
        self.assertFalse((release / ".get-pip.py").exists())
        # Final pip install -e src ran inside the venv
        self.assertEqual(
            calls[-1],
            [str(release / "bin/python"), "-m", "pip", "install", "--no-input", "-e", str(src)],
        )

    def test_uv_path_and_fallback_to_venv_on_uv_failure(self):
        release = self.home / "release-uv"
        release.mkdir(parents=True)
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            if cmd[0] == "git":
                (release / "src").mkdir(exist_ok=True)
                return subprocess.CompletedProcess(cmd, 0)
            if cmd[0] == "/usr/local/bin/uv":
                (release / "uv_partial").touch()
                raise subprocess.CalledProcessError(1, cmd)
            if cmd[:3] == ["/usr/bin/python3", "-m", "venv"]:
                self.assertFalse((release / "uv_partial").exists())
                (release / "bin").mkdir(exist_ok=True)
                for name in ("python", "rlib", "rlib-mcp"):
                    p = release / "bin" / name
                    p.touch()
                    p.chmod(p.stat().st_mode | stat.S_IXUSR)
                (release / "pyvenv.cfg").touch()
                return subprocess.CompletedProcess(cmd, 0)
            return subprocess.CompletedProcess(cmd, 0)

        with (
            patch.object(self.installer, "_find_uv", return_value="/usr/local/bin/uv"),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer.subprocess, "run", side_effect=fake_run),
        ):
            self.installer.build(release)

        self.assertTrue(any(c[0] == "/usr/local/bin/uv" for c in calls))
        self.assertTrue(any(c[:3] == ["/usr/bin/python3", "-m", "venv"] for c in calls))

    def test_failed_build_rolls_back_and_preserves_previous_release(self):
        self.root.mkdir(parents=True)
        self.bin.mkdir(parents=True)
        old = self.root / "release-old"
        (old / "bin").mkdir(parents=True)
        (self.root / "current").symlink_to(old)
        for name in ("rlib", "rlib-mcp"):
            (self.bin / name).symlink_to(self.root / "current/bin" / name)

        with (
            patch.object(self.installer, "ROOT", self.root),
            patch.object(self.installer, "BIN", self.bin),
            patch.object(os, "geteuid", return_value=1000),
            patch.object(self.installer.shutil, "which", return_value="/usr/bin/git"),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer, "build", side_effect=RuntimeError("boom")),
        ):
            with self.assertRaises(RuntimeError):
                self.installer.install()

        # Previous release and symlinks stay intact; failed temp dir is gone
        self.assertEqual(Path(os.readlink(str(self.root / "current"))), old)
        releases = list(self.root.glob("release-*"))
        self.assertEqual(releases, [old])

    def test_layout_compatible_with_maintenance_check(self):
        self.root.mkdir(parents=True)
        self.bin.mkdir(parents=True)

        def fake_build(release):
            (release / "bin").mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            for tool in ("rlib", "rlib-mcp"):
                p = release / "bin" / tool
                p.touch()
                p.chmod(p.stat().st_mode | stat.S_IXUSR)
            src = release / "src"
            subprocess.run(["git", "init", "-q", "-b", "main", str(src)], check=True)
            git = ["git", "-C", str(src)]
            subprocess.run([*git, "remote", "add", "origin", self.installer.REPO], check=True)
            subprocess.run(
                [*git, "-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "--allow-empty", "-qm", "init"],
                check=True,
            )
            subprocess.run([*git, "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)

        with (
            patch.object(self.installer, "ROOT", self.root),
            patch.object(self.installer, "BIN", self.bin),
            patch.object(os, "geteuid", return_value=1000),
            patch.object(self.installer.shutil, "which", return_value="/usr/bin/git"),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer, "build", side_effect=fake_build),
            patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull}, clear=False),
        ):
            self.installer.install()

        active = Path(os.readlink(str(self.root / "current")))
        maintenance._check_release(active)
