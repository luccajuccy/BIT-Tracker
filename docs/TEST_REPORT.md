# Test Report

## Scope

The validation target is the local Flask application, database model creation, route registration, and Python syntax/import integrity.

## Commands

```powershell
python -m compileall .
python -c "from app import app; print(app.url_map)"
```

## Results

- `python -m compileall .`: passed.
- Flask import and route registration: passed with 21 registered routes.
- Flask test client:
  - `GET /`: 200
  - `GET /transactions`: 200
  - `GET /analytics`: 200
  - `GET /graph`: 200
  - `GET /api/status`: 200
  - `GET /api/graph`: valid JSON with `nodes` and `links`.
- Real mempool ingestion smoke test:
  - Command: `from services import ListeningManager; ListeningManager().run_cycle(1)`
  - Result: 1 transaction collected from mempool.space.
  - SQLite state after test: 1 transaction and 2 address relations.
  - Vault state after test: transaction and address Markdown notes generated under `vault/`.

## Identified Issues

- The previous application imported `TransasBTC`, but the repository only had `TrackBTC.py`. The new implementation removes that broken import path.
- Some legacy console strings had corrupted character encoding. New code and documentation use ASCII for maintainability.
- Listening through a public API cannot guarantee every mempool transaction globally unless the polling capacity exceeds mempool arrival rate. The current implementation captures every transaction returned by each configured polling cycle.
- The default `python` in this terminal is Python 3.6.8, while the project target is Python 3.10+. The code was kept compatible enough for local syntax validation, but the recommended runtime remains Python 3.10+.
- Port `5000` was already occupied by another process returning 404 for `/api/status`. The app was validated with Flask's test client and can be run manually on another port with `python run.py --port 5001`.
