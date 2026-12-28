"""Manage only installations created by the ResearchLib website installer."""

from pathlib import Path
import shutil
import subprocess
import sys


def _check_release(release: Path) -> None:
    src = release / "src"
    if (release.is_symlink() or not release.name.startswith("release-")
            or src.is_symlink() or not (src / ".git").is_dir()
            or not (release / "pyvenv.cfg").is_file()
            or not (release / "bin/rlib").is_file()
            or not (release / "bin/rlib-mcp").is_file()):
        raise ValueError(f"Unrecognized installation at {release}")

    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", src, *args], text=True).strip()

    if (git("config", "--get", "remote.origin.url") != "https://github.com/smtian/research-lib.git"
            or git("rev-parse", "HEAD") != git("rev-parse", "origin/main")
            or git("status", "--porcelain")
            or git("for-each-ref", "--format=%(refname)", "refs/heads", "refs/stash") != "refs/heads/main"
            or (src / ".env").exists()):
        raise ValueError(f"Unexpected checkout or local changes at {src}. Preserve your files first.")


def manage(*, update: bool = False, purge: bool = False) -> None:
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
        shutil.rmtree(path)
    for link in links:
        link.unlink()
    current.unlink()
    shutil.rmtree(active)
    if not any(root.iterdir()):
        root.rmdir()
    if purge and config.exists():
        shutil.rmtree(config)
