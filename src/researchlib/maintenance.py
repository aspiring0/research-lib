"""Manage only installations created by the ResearchLib website installer."""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


def _is_windows() -> bool:
    return os.name == "nt"


def _rmtree(path: Path) -> None:
    def _on_error(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_error)
    else:
        shutil.rmtree(path, onerror=_on_error)


def _check_release(release: Path) -> None:
    src = release / "src"
    bin_dir = "Scripts" if _is_windows() else "bin"
    ext = ".exe" if _is_windows() else ""
    if (release.is_symlink() or not release.name.startswith("release-")
            or src.is_symlink() or not (src / ".git").is_dir()
            or not (release / "pyvenv.cfg").is_file()
            or not (release / bin_dir / f"rlib{ext}").is_file()
            or not (release / bin_dir / f"rlib-mcp{ext}").is_file()):
        raise ValueError(f"Unrecognized installation at {release}")

    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", src, *args], text=True).strip()

    if (git("config", "--get", "remote.origin.url") != "https://github.com/smtian/research-lib.git"
            or git("rev-parse", "HEAD") != git("rev-parse", "origin/main")
            or git("status", "--porcelain")
            or git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/stash") != "refs/heads/main"
            or (src / ".env").exists()):
        raise ValueError(f"Unexpected checkout or local changes at {src}. Preserve your files first.")


def _manage_windows(*, update: bool, purge: bool) -> None:
    home = Path.home()
    base = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
    root = base / "researchlib"
    current_file = root / "current.txt"
    if root.is_symlink() or current_file.is_symlink() or not current_file.is_file():
        raise ValueError("Only installations from senmao.org/rlib.py are supported.")
    active_name = current_file.read_text(encoding="utf-8").strip()
    active = root / active_name
    if not active_name or active.parent != root or not active.name.startswith("release-"):
        raise ValueError("Only installations from senmao.org/rlib.py are supported.")
    if Path(sys.prefix).resolve() != active.resolve():
        raise ValueError("Run the active rlib command.")
    bin_dir = root / "bin"
    shims = [bin_dir / f"{name}.cmd" for name in ("rlib", "rlib-mcp")]
    for name, shim in zip(("rlib", "rlib-mcp"), shims):
        if not shim.is_file() or shim.is_symlink():
            raise ValueError(f"Unrelated or missing command at {shim}")
        if f"\\{active.name}\\Scripts\\{name}.exe" not in shim.read_text(encoding="utf-8"):
            raise ValueError(f"Unrelated or missing command at {shim}")
    _check_release(active)
    if update:
        installer = subprocess.check_output(["curl", "-fsSL", "https://senmao.org/rlib.py"])
        subprocess.run([sys.executable, "-I", "-"], input=installer, check=True)
        return

    config = Path(os.getenv("RESEARCHLIB_CONFIG_DIR", str(home / ".config" / "researchlib"))).expanduser()
    if purge and (config.is_symlink() or (config.exists() and not config.is_dir())):
        raise ValueError(f"Refusing to remove {config}")
    previous = [path for path in root.glob("release-*") if path != active]
    for path in previous:
        _check_release(path)
    for path in previous:
        _rmtree(path)
    for shim in shims:
        shim.unlink()
    if bin_dir.is_dir() and not any(bin_dir.iterdir()):
        bin_dir.rmdir()
    current_file.unlink()
    _rmtree(active)
    if not any(root.iterdir()):
        root.rmdir()
    if purge and config.exists():
        _rmtree(config)


def manage(*, update: bool = False, purge: bool = False) -> None:
    if _is_windows():
        _manage_windows(update=update, purge=purge)
        return

    home = Path.home()
    root = home / ".local/share/researchlib"
    current = root / "current"
    if root.is_symlink() or not current.is_symlink() or current.readlink().parent != root:
        raise ValueError("Only installations from senmao.org/rlib.py are supported.")
    active = current.readlink()
    if Path(sys.prefix).resolve() != active.resolve():
        raise ValueError("Run the active ~/.local/bin/rlib command.")
    links = [home / ".local/bin" / name for name in ("rlib", "rlib-mcp")]
    for link in links:
        if not link.is_symlink() or link.readlink() != current / "bin" / link.name:
            raise ValueError(f"Unrelated or missing command at {link}")
    _check_release(active)
    if update:
        # Older checkouts predate scripts/install.py. Use the published installer.
        installer = subprocess.check_output(["curl", "-fsSL", "https://senmao.org/rlib.py"])
        subprocess.run([sys.executable, "-I", "-"], input=installer, check=True)
        return

    config = home / ".config/researchlib"
    if purge and (config.is_symlink() or (config.exists() and not config.is_dir())):
        raise ValueError(f"Refusing to remove {config}")
    previous = [path for path in root.glob("release-*") if path != active]
    for path in previous:
        _check_release(path)
    for path in previous:
        _rmtree(path)
    for link in links:
        link.unlink()
    current.unlink()
    _rmtree(active)
    if not any(root.iterdir()):
        root.rmdir()
    if purge and config.exists():
        _rmtree(config)
