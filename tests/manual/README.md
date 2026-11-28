# Manual / legacy verification scripts

These scripts are **not** part of the automated test suite (`pytest` ignores this folder).
Most of them call a running backend (`http://127.0.0.1:8000`), live external APIs, or
were written for the earlier 5-class soil model and the old weather/pH fallbacks, so their
expected values are historical. They are kept for reference and reproducibility of earlier
project phases.

- `legacy_backend_copies/` — copies that previously lived in `backend/` (some differed
  slightly from the `tests/` versions).

Run one from the project root, e.g. `python tests/manual/test_final_health.py`
(with the backend running).

The maintained automated tests are in `tests/test_*.py`; run them with `python -m pytest`.
