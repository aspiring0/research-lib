"""Install ResearchLib from GitHub main in a per-user virtual environment."""

import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

REPO = "https://github.com/smtian/research-lib.git"
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
TOOLS = ("rlib", "rlib-mcp")
MIN_PYTHON = (3, 11)


def _is_windows():
    return os.name == "nt"


def _default_root():
    if _is_windows():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "researchlib"
    return Path.home() / ".local/share/researchlib"


def _default_bin():
    if _is_windows():
        return _default_root() / "bin"
    return Path.home() / ".local/bin"


ROOT = _default_root()
BIN = _default_bin()


def _venv_bin_dir(release):
    return release / ("Scripts" if _is_windows() else "bin")


def _venv_python(release):
    return _venv_bin_dir(release) / ("python.exe" if _is_windows() else "python")


def _venv_tool(release, name):
    return _venv_bin_dir(release) / (f"{name}.exe" if _is_windows() else name)


def _os_hint(tool):
    system = platform.system().lower()
    if system == "windows":
        if tool == "git":
            return "Install Git with: winget install Git.Git  (or https://git-scm.com/download/win)"
        return "Install Python 3.12 or uv with: winget install Python.Python.3.12  (or: winget install astral-sh.uv)"
    if system == "darwin":
        if tool == "git":
            return "Install Git with: xcode-select --install"
        return "Install Python 3.12 or uv with: brew install python@3.12  (or: brew install uv)"
    if shutil.which("apt-get") or shutil.which("apt"):
        if tool == "git":
            return "Install Git with: sudo apt update && sudo apt install -y git"
        return (
            "Install uv (recommended, no sudo needed): "
            "curl -LsSf https://astral.sh/uv/install.sh | sh\n"
            "Or install Python 3.11+ with apt / pyenv."
        )
    if shutil.which("dnf"):
        if tool == "git":
            return "Install Git with: sudo dnf install -y git"
        return "Install Python 3.12 or uv with: sudo dnf install -y python3.12"
    if tool == "git":
        return "Install Git using your system package manager, then re-run this installer."
    return (
        "Install Python 3.11+ or uv "
        "(https://docs.astral.sh/uv/getting-started/installation/), then re-run this installer."
    )


def _find_uv():
    uv_name = "uv.exe" if _is_windows() else "uv"
    candidates = [
        shutil.which("uv"),
        str(Path.home() / ".local/bin" / uv_name),
        str(Path.home() / ".cargo/bin" / uv_name),
    ]
    for path in candidates:
        if path and os.path.isfile(path) and (_is_windows() or os.access(path, os.X_OK)):
            return path
    return None


def _python_version(executable):
    try:
        out = subprocess.check_output(
            [executable, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        ).strip()
        major, minor = out.split()[:2]
        return (int(major), int(minor))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _find_python311():
    if sys.version_info >= MIN_PYTHON and sys.executable:
        return sys.executable, (sys.version_info[0], sys.version_info[1])

    names = ("python3.13", "python3.12", "python3.11", "python3", "python") if _is_windows() else (
        "python3.13", "python3.12", "python3.11", "python3"
    )
    extra_dirs = () if _is_windows() else (
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path.home() / ".pyenv/shims",
        Path.home() / ".local/bin",
    )
    seen = set()
    candidates = []
    for name in names:
        found = shutil.which(name)
        if found and found not in seen:
            seen.add(found)
            candidates.append(found)
    for directory in extra_dirs:
        for name in names:
            path = str(directory / name)
            if path not in seen and os.access(path, os.X_OK):
                seen.add(path)
                candidates.append(path)

    for candidate in candidates:
        version = _python_version(candidate)
        if version and version >= MIN_PYTHON:
            return candidate, version
    return None, None


def _rmtree(path):
    if not path.exists():
        return

    def _on_error(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_error)
    else:
        shutil.rmtree(path, onerror=_on_error)


def _clean_venv_files(release):
    """Remove partial virtualenv files in release while preserving src/."""
    for entry in release.iterdir():
        if entry.name == "src":
            continue
        if entry.is_dir() and not entry.is_symlink():
            _rmtree(entry)
        else:
            entry.unlink(missing_ok=True)


def _install_with_uv(uv, release, src):
    print(f"Creating environment with uv ({uv})...")
    subprocess.run(
        [uv, "venv", "--python", ">=3.11", str(release)],
        check=True,
    )
    subprocess.run(
        [uv, "pip", "install", "--python", str(_venv_python(release)), "-e", str(src)],
        check=True,
    )


def _host_pip_supports_target_python(py):
    try:
        out = subprocess.check_output(
            [py, "-m", "pip", "--version"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    # pip >= 22.3 supports `pip --python <path> install ...`
    parts = out.split()
    if len(parts) < 2:
        return False
    ver_parts = parts[1].split(".")
    try:
        return (int(ver_parts[0]), int(ver_parts[1])) >= (22, 3)
    except (ValueError, IndexError):
        return False


def _bootstrap_pip(venv_python, release):
    print("ensurepip unavailable; bootstrapping pip from PyPA...")
    script = release / ".get-pip.py"
    try:
        with urllib.request.urlopen(GET_PIP_URL, timeout=60) as response:
            script.write_bytes(response.read())
        subprocess.run([str(venv_python), str(script), "--no-input"], check=True)
    finally:
        script.unlink(missing_ok=True)


def _install_with_python(py, version, release, src):
    print(f"Creating environment with Python {version[0]}.{version[1]} ({py})...")
    venv_python = _venv_python(release)
    used_host_pip = False

    venv_attempt = subprocess.run([py, "-m", "venv", str(release)])
    if venv_attempt.returncode != 0:
        _clean_venv_files(release)
        no_pip = subprocess.run([py, "-m", "venv", "--without-pip", str(release)])
        if no_pip.returncode == 0:
            if _host_pip_supports_target_python(py):
                subprocess.run(
                    [py, "-m", "pip", "--python", str(venv_python), "install", "--no-input", "-e", str(src)],
                    check=True,
                )
                used_host_pip = True
            else:
                _bootstrap_pip(venv_python, release)
        else:
            _clean_venv_files(release)
            virtualenv_bin = shutil.which("virtualenv")
            if virtualenv_bin:
                subprocess.run([virtualenv_bin, "-p", py, str(release)], check=True)
            else:
                subprocess.run([py, "-m", "virtualenv", str(release)], check=True)

    if not used_host_pip:
        # Keep the checkout for the journal catalog and watchlist presets.
        subprocess.run(
            [str(venv_python), "-m", "pip", "install", "--no-input", "-e", str(src)],
            check=True,
        )


def _write_atomic_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n" if _is_windows() else "\n") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _windows_shim_content(release_name, tool):
    return f'@echo off\n"%~dp0..\\{release_name}\\Scripts\\{tool}.exe" %*\n'


def _is_managed_windows_shim(path, tool):
    if not path.is_file() or path.is_symlink():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    return f"\\Scripts\\{tool}.exe" in text


def _normalize_windows_path_entry(entry):
    return os.path.expandvars(entry.strip().strip('"')).rstrip("\\/").lower()


def _merge_windows_user_path(existing, bin_dir):
    """Return (new_path, changed) with bin_dir appended if not already present."""
    target = str(bin_dir)
    target_norm = _normalize_windows_path_entry(target)
    entries = [part.strip() for part in (existing or "").split(";") if part.strip()]
    for entry in entries:
        if _normalize_windows_path_entry(entry) == target_norm:
            return existing or "", False
    entries.append(target)
    return ";".join(entries), True


def _ensure_windows_user_path(bin_dir):
    """Ensure bin_dir is in HKCU\\Environment\\Path and broadcast WM_SETTINGCHANGE.

    Returns "added", "present", or "failed".
    """
    try:
        import winreg
    except ImportError:
        return "failed"

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            "Environment",
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as key:
            try:
                existing, reg_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                existing, reg_type = "", winreg.REG_EXPAND_SZ
            if reg_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                reg_type = winreg.REG_EXPAND_SZ
            new_path, changed = _merge_windows_user_path(existing, bin_dir)
            if not changed:
                return "present"
            winreg.SetValueEx(key, "Path", 0, reg_type, new_path)
    except OSError:
        return "failed"

    try:
        import ctypes

        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST,
            WM_SETTINGCHANGE,
            0,
            "Environment",
            SMTO_ABORTIFHUNG,
            5000,
            None,
        )
    except (AttributeError, OSError):
        pass
    return "added"


def build(release):
    src = release / "src"
    python = _venv_python(release)
    subprocess.run(["git", "clone", "--depth=1", "--branch=main", REPO, str(src)], check=True)

    installed = False
    uv = _find_uv()
    if uv:
        try:
            _install_with_uv(uv, release, src)
            installed = True
        except (OSError, subprocess.CalledProcessError) as err:
            print(f"uv installation failed ({err}); falling back to Python venv...")
            _clean_venv_files(release)

    if not installed:
        py, version = _find_python311()
        if not py:
            sys.exit(
                "ResearchLib requires Python 3.11+ (or uv), which was not found.\n"
                + _os_hint("python")
            )
        _install_with_python(py, version, release, src)

    subprocess.run([str(python), "-I", "-c", "import researchlib.mcp_server"], check=True)
    for tool in TOOLS:
        tool_path = _venv_tool(release, tool)
        if not tool_path.is_file() or (not _is_windows() and not os.access(tool_path, os.X_OK)):
            sys.exit(f"Missing executable: {tool}")
    smoke_env = dict(os.environ)
    smoke_env.setdefault("PYTHONUTF8", "1")
    smoke_env.setdefault("PYTHONIOENCODING", "utf-8")
    subprocess.run(
        [str(_venv_tool(release, "rlib")), "--help"],
        cwd=str(release),
        stdout=subprocess.DEVNULL,
        env=smoke_env,
        check=True,
    )


def _install_windows():
    current_file = ROOT / "current.txt"
    if ROOT.is_symlink() or (current_file.exists() and (current_file.is_symlink() or not current_file.is_file())):
        sys.exit(f"Unexpected installation path: {ROOT}")
    previous = None
    if current_file.is_file():
        prev_name = current_file.read_text(encoding="utf-8").strip()
        if prev_name:
            candidate = ROOT / prev_name
            if candidate.parent != ROOT or not candidate.name.startswith("release-"):
                sys.exit(f"Unrelated release pointer: {current_file}")
            previous = candidate

    shims = {tool: BIN / f"{tool}.cmd" for tool in TOOLS}
    for tool, shim in shims.items():
        if shim.exists() or shim.is_symlink():
            if not _is_managed_windows_shim(shim, tool):
                sys.exit(f"Refusing to overwrite {shim}")

    ROOT.mkdir(parents=True, exist_ok=True)
    BIN.mkdir(parents=True, exist_ok=True)
    release = Path(tempfile.mkdtemp(prefix="release-", dir=str(ROOT)))
    created = []
    try:
        build(release)
        for tool, shim in shims.items():
            existed = shim.exists()
            _write_atomic_text(shim, _windows_shim_content(release.name, tool))
            if not existed:
                created.append(shim)
        _write_atomic_text(current_file, release.name + "\n")
    except BaseException:
        for shim in created:
            shim.unlink(missing_ok=True)
        _rmtree(release)
        raise

    print(f"Installed {shims['rlib']} and {shims['rlib-mcp']}")
    path_status = _ensure_windows_user_path(BIN)
    found_rlib = shutil.which("rlib")
    on_current_path = bool(found_rlib and Path(found_rlib).resolve() == shims["rlib"].resolve())
    if path_status == "added":
        print(f"Added {BIN} to your Windows User PATH.")
    if not on_current_path:
        if path_status in ("added", "present"):
            if path_status == "present":
                print(f"{BIN} is in your Windows User PATH.")
            print("Open a new terminal to use 'rlib', or run in this PowerShell window:")
            print(f'  $env:Path = "{BIN};$env:Path"')
        else:
            print("Add to PATH (PowerShell, then open a new terminal):")
            print(
                f'  $p = [Environment]::GetEnvironmentVariable("Path", "User"); '
                f'[Environment]::SetEnvironmentVariable("Path", '
                f'$(if ($p) {{ "$p;{BIN}" }} else {{ "{BIN}" }}), "User")'
            )
    print("Next steps:")
    print("  1. Configure free API keys (recommended):   rlib setup")
    print("  2. Connect Claude / Codex / Antigravity:    rlib mcp install")
    print("  3. Verify setup or launch interactive CLI:  rlib doctor  |  rlib")
    if previous:
        print(f"After restarting MCP clients, you can remove the old environment: {previous}")


def _install_posix():
    current = ROOT / "current"
    if ROOT.is_symlink() or (current.exists() and not current.is_symlink()):
        sys.exit(f"Unexpected installation path: {ROOT}")
    previous = Path(os.readlink(str(current))) if current.is_symlink() else None
    if previous and (previous.parent != ROOT or not previous.name.startswith("release-")):
        sys.exit(f"Unrelated link: {current}")
    links = {BIN / name: current / "bin" / name for name in TOOLS}
    for link, target in links.items():
        if link.is_symlink() and Path(os.readlink(str(link))) == target:
            continue
        if link.exists() or link.is_symlink():
            sys.exit(f"Refusing to overwrite {link}")

    ROOT.mkdir(parents=True, exist_ok=True)
    BIN.mkdir(parents=True, exist_ok=True)
    release = Path(tempfile.mkdtemp(prefix="release-", dir=ROOT))
    created = []
    try:
        build(release)
        for link, target in links.items():
            if not link.is_symlink():
                link.symlink_to(target)
                created.append(link)
        pending = release / "activate-link"
        pending.symlink_to(release)
        pending.replace(current)
    except BaseException:
        for link in created:
            link.unlink(missing_ok=True)
        _rmtree(release)
        raise

    print(f"Installed {BIN / 'rlib'} and {BIN / 'rlib-mcp'}")
    if shutil.which("rlib") != str(BIN / "rlib"):
        print('Run: export PATH="$HOME/.local/bin:$PATH"')
    print("Next steps:")
    print("  1. Configure free API keys (recommended):   rlib setup")
    print("  2. Connect Claude / Codex / Antigravity:    rlib mcp install")
    print("  3. Verify setup or launch interactive CLI:  rlib doctor  |  rlib")
    if previous:
        print(f"After restarting MCP clients, you can remove the old environment: {previous}")


def install():
    if os.name not in ("posix", "nt"):
        sys.exit("ResearchLib installer currently supports Linux, macOS, and Windows.")
    if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("SUDO_USER") and not os.environ.get("RESEARCHLIB_ALLOW_ROOT"):
        sys.exit(
            "Do not run the ResearchLib installer with sudo.\n"
            "Run as your normal user: curl -fsSL https://senmao.org/rlib.py | python3 -"
        )
    if not shutil.which("git"):
        sys.exit("Git is required to install ResearchLib.\n" + _os_hint("git"))

    # Fail fast before cloning or creating directories if neither uv nor Python 3.11+ exists.
    if not _find_uv():
        py, _ = _find_python311()
        if not py:
            sys.exit(
                "ResearchLib requires Python 3.11+ (or uv), which was not found.\n"
                + _os_hint("python")
            )

    if _is_windows():
        _install_windows()
    else:
        _install_posix()


if __name__ == "__main__":
    try:
        install()
    except urllib.error.URLError as error:
        sys.exit(f"ResearchLib installation failed (network error): {error}")
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"ResearchLib installation failed: {error}")
