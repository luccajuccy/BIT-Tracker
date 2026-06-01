# Security Checklist

## Repository Safety

Before pushing to GitHub, confirm that these files are not staged:

- `.env` or `.env.*`
- SQLite databases
- generated Obsidian vault notes
- wallet files
- seed phrases
- private keys
- API tokens
- local logs
- virtual environments

The repository `.gitignore` blocks the expected generated artifacts:

- `.venv/`
- `.env`
- `.env.*`
- `data/*.db`
- `data/*.log`
- `vault/`
- `*.sqlite`
- `*.sqlite3`

## Runtime Defaults

- The Flask host defaults to `127.0.0.1`.
- The API provider uses public mempool data only.
- The application does not require wallet private keys.
- The Obsidian vault contains generated public-chain analysis data and should still be reviewed before sharing.

## Production Hardening

For production or shared internal deployment:

1. Set a strong `SECRET_KEY` through the runtime environment.
2. Run behind a WSGI server such as Gunicorn or uWSGI.
3. Place a reverse proxy with TLS in front of the app.
4. Move ingestion to a worker process.
5. Replace SQLite with PostgreSQL.
6. Add authentication and role-based authorization.
7. Add structured logging with log redaction.
8. Define retention rules for collected transaction data.
