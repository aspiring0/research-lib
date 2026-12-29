# Lessons Learned

> **Only for pitfalls that cannot be enforced by a type, lint rule, or test yet (≤ 80 lines).**
> Automate first, verify the check fails without the fix, and delete the entry once enforced.

### Public installer URL tracks GitHub `main` (2026-12-28)
- **Symptom**: Testing `https://senmao.org/rlib.py` after editing `scripts/install.py` locally executes the old installer behavior.
- **Cause**: `senmao.org/rlib.py` is a thin bootstrapper that fetches `scripts/install.py` directly from GitHub `main`, not from the local working tree.
- **Interim rule**: Test local changes via `python3 scripts/install.py` first; push installer changes to `main` before verifying the public `senmao.org/rlib.py` URL.
