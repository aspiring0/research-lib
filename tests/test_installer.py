"""Offline tests for the standalone scripts/install.py installer."""

import ast
from contextlib import nullcontext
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


def _non_root_ctx():
    if hasattr(os, "geteuid"):
        return patch.object(os, "geteuid", return_value=1000)
    return nullcontext()


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.installer = _load_installer()
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: maintenance._rmtree(tmp) if tmp.exists() else None)
        self.home = tmp.resolve()
        if os.name == "nt":
            self.root = self.home / "AppData/Local/researchlib"
            self.bin = self.root / "bin"
        else:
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

    @unittest.skipUnless(os.name == "posix", "sudo root guard is POSIX-only")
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
            _non_root_ctx(),
            patch.object(self.installer.shutil, "which", return_value=None),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.installer.install()
            msg = str(ctx.exception)
            self.assertIn("Git is required", msg)

    def test_missing_python311_and_uv_fails_fast_with_hint(self):
        with (
            _non_root_ctx(),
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
        bin_dir = self.installer._venv_bin_dir(release)
        venv_python = self.installer._venv_python(release)

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            if cmd[:3] == ["/usr/bin/python3", "-m", "venv"] and "--without-pip" not in cmd:
                # Simulate Debian/Ubuntu missing ensurepip creating partial bin dir then failing
                bin_dir.mkdir(exist_ok=True)
                (release / "partial_marker").touch()
                return subprocess.CompletedProcess(cmd, 1)
            if cmd[:4] == ["/usr/bin/python3", "-m", "venv", "--without-pip"]:
                # Partial files must have been cleaned before --without-pip
                self.assertFalse((release / "partial_marker").exists())
                self.assertTrue(src.is_dir())
                bin_dir.mkdir(exist_ok=True)
                venv_python.touch()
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
            [str(venv_python), "-m", "pip", "install", "--no-input", "-e", str(src)],
        )

    def test_uv_path_and_fallback_to_venv_on_uv_failure(self):
        release = self.home / "release-uv"
        release.mkdir(parents=True)
        calls = []
        bin_dir = self.installer._venv_bin_dir(release)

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
                bin_dir.mkdir(exist_ok=True)
                for p in (
                    self.installer._venv_python(release),
                    self.installer._venv_tool(release, "rlib"),
                    self.installer._venv_tool(release, "rlib-mcp"),
                ):
                    p.touch()
                    if os.name == "posix":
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

    def test_build_smoke_test_sets_utf8_env(self):
        release = self.home / "release-utf8"
        release.mkdir(parents=True)
        bin_dir = self.installer._venv_bin_dir(release)
        help_kwargs: list[dict] = []

        def fake_run(cmd, **kwargs):
            if cmd[0] == "git":
                (release / "src").mkdir(exist_ok=True)
            elif cmd[:3] == ["/usr/bin/python3", "-m", "venv"]:
                bin_dir.mkdir(exist_ok=True)
                for p in (
                    self.installer._venv_python(release),
                    self.installer._venv_tool(release, "rlib"),
                    self.installer._venv_tool(release, "rlib-mcp"),
                ):
                    p.touch()
                    if os.name == "posix":
                        p.chmod(p.stat().st_mode | stat.S_IXUSR)
                (release / "pyvenv.cfg").touch()
            elif len(cmd) == 2 and cmd[1] == "--help":
                help_kwargs.append(kwargs)
            return subprocess.CompletedProcess(cmd, 0)

        with (
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer.subprocess, "run", side_effect=fake_run),
        ):
            self.installer.build(release)

        self.assertEqual(len(help_kwargs), 1)
        env = help_kwargs[0].get("env") or {}
        self.assertEqual(env.get("PYTHONUTF8"), "1")
        self.assertEqual(env.get("PYTHONIOENCODING"), "utf-8")

    def test_failed_build_rolls_back_and_preserves_previous_release(self):
        self.root.mkdir(parents=True)
        self.bin.mkdir(parents=True)
        old = self.root / "release-old"
        if os.name == "nt":
            (old / "Scripts").mkdir(parents=True)
            (self.root / "current.txt").write_text(old.name + "\n", encoding="utf-8")
            for name in ("rlib", "rlib-mcp"):
                (self.bin / f"{name}.cmd").write_text(
                    self.installer._windows_shim_content(old.name, name),
                    encoding="utf-8",
                )
        else:
            (old / "bin").mkdir(parents=True)
            (self.root / "current").symlink_to(old)
            for name in ("rlib", "rlib-mcp"):
                (self.bin / name).symlink_to(self.root / "current/bin" / name)

        with (
            patch.object(self.installer, "ROOT", self.root),
            patch.object(self.installer, "BIN", self.bin),
            _non_root_ctx(),
            patch.object(self.installer.shutil, "which", return_value="/usr/bin/git"),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer, "build", side_effect=RuntimeError("boom")),
        ):
            with self.assertRaises(RuntimeError):
                self.installer.install()

        # Previous release and shims/symlinks stay intact; failed temp dir is gone
        if os.name == "nt":
            self.assertEqual((self.root / "current.txt").read_text(encoding="utf-8").strip(), old.name)
        else:
            self.assertEqual(Path(os.readlink(str(self.root / "current"))), old)
        releases = list(self.root.glob("release-*"))
        self.assertEqual(releases, [old])

    def test_layout_compatible_with_maintenance_check(self):
        self.root.mkdir(parents=True)
        self.bin.mkdir(parents=True)

        def fake_build(release):
            bin_dir = self.installer._venv_bin_dir(release)
            bin_dir.mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            for tool in ("rlib", "rlib-mcp"):
                p = self.installer._venv_tool(release, tool)
                p.touch()
                if os.name == "posix":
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
            _non_root_ctx(),
            patch.object(self.installer.shutil, "which", return_value="/usr/bin/git"),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("/usr/bin/python3", (3, 12))),
            patch.object(self.installer, "build", side_effect=fake_build),
            patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull}, clear=False),
        ):
            self.installer.install()

        if os.name == "nt":
            active = self.root / (self.root / "current.txt").read_text(encoding="utf-8").strip()
            for tool in ("rlib", "rlib-mcp"):
                shim = self.bin / f"{tool}.cmd"
                self.assertTrue(shim.is_file())
                self.assertIn(f"\\{active.name}\\Scripts\\{tool}.exe", shim.read_text(encoding="utf-8"))
        else:
            active = Path(os.readlink(str(self.root / "current")))
        maintenance._check_release(active)

    def test_windows_shim_install_rollback_and_safety_on_any_os(self):
        """Exercise the Windows shim/pointer installer path even on Linux/macOS CI."""
        win_root = self.home / "win_local" / "researchlib"
        win_bin = win_root / "bin"

        def fake_build(release):
            scripts = release / "Scripts"
            scripts.mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            (scripts / "rlib.exe").touch()
            (scripts / "rlib-mcp.exe").touch()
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
            patch.object(self.installer, "_is_windows", return_value=True),
            patch.object(maintenance, "_is_windows", return_value=True),
            patch.object(self.installer, "ROOT", win_root),
            patch.object(self.installer, "BIN", win_bin),
            _non_root_ctx(),
            patch.object(self.installer.shutil, "which", return_value="git"),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("python", (3, 12))),
            patch.object(self.installer, "build", side_effect=fake_build),
            patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull}, clear=False),
        ):
            self.installer.install()
            active_name = (win_root / "current.txt").read_text(encoding="utf-8").strip()
            active = win_root / active_name
            maintenance._check_release(active)
            self.assertIn(f"\\{active_name}\\Scripts\\rlib.exe", (win_bin / "rlib.cmd").read_text(encoding="utf-8"))

            # Refuses to overwrite an unrelated user .cmd file
            (win_bin / "rlib.cmd").write_text("@echo off\necho user tool\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as ctx:
                self.installer.install()
            self.assertIn("Refusing to overwrite", str(ctx.exception))

    def test_merge_windows_user_path_handles_empty_append_and_dedup(self):
        bin_dir = r"C:\Users\Guo\AppData\Local\researchlib\bin"
        self.assertEqual(self.installer._merge_windows_user_path("", bin_dir), (bin_dir, True))
        self.assertEqual(
            self.installer._merge_windows_user_path(r"C:\Tools;D:\Bin;", bin_dir),
            (rf"C:\Tools;D:\Bin;{bin_dir}", True),
        )
        # Case-insensitive and trailing-slash deduplication
        existing = r"C:\Tools;c:\users\guo\appdata\local\researchlib\bin\\"
        self.assertEqual(self.installer._merge_windows_user_path(existing, bin_dir), (existing, False))

    def test_ensure_windows_user_path_updates_registry_idempotently(self):
        bin_dir = Path(r"C:\Users\Guo\AppData\Local\researchlib\bin")
        reg_state = {"value": None, "type": None, "set_calls": []}

        class FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            KEY_READ = 1
            KEY_SET_VALUE = 2
            REG_SZ = 1
            REG_EXPAND_SZ = 2

            def OpenKey(self, root, subkey, reserved, access):
                return FakeKey()

            def QueryValueEx(self, key, name):
                if reg_state["value"] is None:
                    raise FileNotFoundError(name)
                return reg_state["value"], reg_state["type"]

            def SetValueEx(self, key, name, reserved, reg_type, value):
                reg_state["value"] = value
                reg_state["type"] = reg_type
                reg_state["set_calls"].append((name, reg_type, value))

        fake_winreg = FakeWinreg()
        with patch.dict(sys.modules, {"winreg": fake_winreg}):
            # Missing Path -> creates REG_EXPAND_SZ
            self.assertEqual(self.installer._ensure_windows_user_path(bin_dir), "added")
            self.assertEqual(reg_state["value"], str(bin_dir))
            self.assertEqual(reg_state["type"], FakeWinreg.REG_EXPAND_SZ)
            self.assertEqual(len(reg_state["set_calls"]), 1)

            # Second call -> already present, no duplicate write
            self.assertEqual(self.installer._ensure_windows_user_path(bin_dir), "present")
            self.assertEqual(len(reg_state["set_calls"]), 1)

            # Existing REG_SZ preserved when appending
            reg_state["value"] = r"C:\Python312\Scripts"
            reg_state["type"] = FakeWinreg.REG_SZ
            self.assertEqual(self.installer._ensure_windows_user_path(bin_dir), "added")
            self.assertEqual(reg_state["value"], rf"C:\Python312\Scripts;{bin_dir}")
            self.assertEqual(reg_state["type"], FakeWinreg.REG_SZ)

        # Registry OSError degrades gracefully to "failed"
        class FailingWinreg(FakeWinreg):
            def OpenKey(self, root, subkey, reserved, access):
                raise OSError("access denied")

        with patch.dict(sys.modules, {"winreg": FailingWinreg()}):
            self.assertEqual(self.installer._ensure_windows_user_path(bin_dir), "failed")

    def test_windows_install_auto_configures_path_and_falls_back_on_failure(self):
        win_root = self.home / "win_path_test" / "researchlib"
        win_bin = win_root / "bin"

        def fake_build(release):
            scripts = release / "Scripts"
            scripts.mkdir(parents=True)
            (release / "pyvenv.cfg").touch()
            (scripts / "rlib.exe").touch()
            (scripts / "rlib-mcp.exe").touch()

        buf_ok = io.StringIO()
        with (
            patch.object(self.installer, "_is_windows", return_value=True),
            patch.object(self.installer, "ROOT", win_root),
            patch.object(self.installer, "BIN", win_bin),
            _non_root_ctx(),
            patch.object(
                self.installer.shutil,
                "which",
                side_effect=lambda name: "git" if name == "git" else None,
            ),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("python", (3, 12))),
            patch.object(self.installer, "build", side_effect=fake_build),
            patch.object(self.installer, "_ensure_windows_user_path", return_value="added") as ensure_path,
            patch.object(sys, "stdout", buf_ok),
        ):
            self.installer.install()

        ensure_path.assert_called_once_with(win_bin)
        out_ok = buf_ok.getvalue()
        self.assertIn("Added", out_ok)
        self.assertIn("Windows User PATH", out_ok)
        self.assertIn("Open a new terminal", out_ok)
        self.assertIn("$env:Path", out_ok)

        buf_fail = io.StringIO()
        with (
            patch.object(self.installer, "_is_windows", return_value=True),
            patch.object(self.installer, "ROOT", win_root),
            patch.object(self.installer, "BIN", win_bin),
            _non_root_ctx(),
            patch.object(
                self.installer.shutil,
                "which",
                side_effect=lambda name: "git" if name == "git" else None,
            ),
            patch.object(self.installer, "_find_uv", return_value=None),
            patch.object(self.installer, "_find_python311", return_value=("python", (3, 12))),
            patch.object(self.installer, "build", side_effect=fake_build),
            patch.object(self.installer, "_ensure_windows_user_path", return_value="failed"),
            patch.object(sys, "stdout", buf_fail),
        ):
            self.installer.install()

        out_fail = buf_fail.getvalue()
        self.assertIn("SetEnvironmentVariable", out_fail)
