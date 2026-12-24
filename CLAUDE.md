# GridDispatch

Home Assistant custom integration that shares PV surplus between loads.

- `core/` is pure Python without Home Assistant imports. `engine.py` decides, `plan.py`
  schedules runtimes, `prices.py` reads price forecasts.
- `load.py` links one load to its device, `hub.py` runs the cycle every 10 seconds.
- One config entry for the house, one subentry per load, limit and battery.
- Every decision carries a `Reason`. A new one needs texts in `strings.json`,
  `translations/*.json` and `frontend/i18n.js`; tests check that they match.
- Shadow mode is the default and never calls a service.
- Keep it generic: no entity names, prices or habits of a particular house.
- Code, comments and commits in English, README in German, UI in both.
- The panel is plain ES modules without a build step and uses theme variables only.
- Checks: `ruff check .`, `ruff format --check .`, `pytest`, `node --test tests/js/*.test.mjs`.
- A push to main with a new version in `manifest.json` creates a release; add it to
  `CHANGELOG.md` first.
