# Lessons Learned

> Only for pitfalls that cannot be enforced yet (≤ 80 lines).
> Revisit a lesson when the issue recurs. Replace it with a verified check when practical, keeping only uncovered risks.

### Public installer URL tracks GitHub `main` (2026-12-28)
- Symptom and cause — Testing `https://senmao.org/rlib.py` after editing `scripts/install.py` locally executes the old installer, because `senmao.org/rlib.py` fetches `scripts/install.py` from GitHub `main` rather than the local checkout. Offline tests cannot catch live remote bootstrap drift.
- Interim rule — Test local installer edits with `python3 scripts/install.py` first; push to `main` before verifying `https://senmao.org/rlib.py`.
- Target check — A post-push release smoke test against the public URL; blocked from `scripts/check` because local checks must stay offline and deterministic.
