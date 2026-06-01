# BIT Tracker

BIT Tracker is a local Bitcoin transaction intelligence platform built with Python, Flask, SQLite, Plotly, and an Obsidian-compatible Markdown vault. It monitors mempool activity, tracks selected Bitcoin addresses, evaluates alert triggers, and exposes visual analytics for operational investigation.

The project is designed for local research, technical demonstrations, and extensible blockchain monitoring workflows.

## Screenshots

### Dashboard

[Insira o print aqui]

### Transaction Graph

[Insira o print aqui]

### Analytics

[Insira o print aqui]

## Core Features

- Real-time style listening mode using the public `mempool.space` API.
- Target address tracking for sent and received Bitcoin transactions.
- Configurable alert triggers for transaction fee, volume, and size thresholds.
- SQLite persistence through SQLAlchemy.
- Obsidian-compatible Markdown vault with transaction and address backlinks.
- Interactive Plotly dashboards for fees, sizes, and transaction volume.
- Interactive frontend graph for address and transaction relationships.
- Statistical analysis for fee outliers and high-value transactions.
- JSON endpoints for controlled external consumption.
- Provider-oriented service layer to simplify future support for additional assets.

## Architecture Flow

```mermaid
flowchart TD
    User["Analyst / Operator"] --> Web["Flask + Jinja2 Web UI"]
    Web --> Targets["Target Address Management"]
    Web --> Rules["Alert Trigger Configuration"]
    Web --> Graph["Relationship Graph View"]
    Web --> Analytics["Plotly Analytics Dashboard"]

    Listener["Listening Mode"] --> Provider["BitcoinMempoolProvider"]
    Provider --> Mempool["mempool.space Public API"]
    Mempool --> Provider
    Provider --> Store["Transaction Normalization"]

    Targets --> Provider
    Store --> SQLite["SQLite / SQLAlchemy"]
    Store --> Vault["Obsidian Markdown Vault"]
    Store --> Alerts["Alert Evaluation"]

    SQLite --> Web
    SQLite --> Analytics
    SQLite --> Graph
    SQLite --> API["JSON API Endpoints"]
    Vault --> Obsidian["Obsidian Graph / Notes"]
```

## Project Structure

```text
BIT Tracker/
  app.py                  Flask routes, pages, and API endpoints
  services.py             Provider, ingestion, vault, graph, and analytics services
  database.py             SQLAlchemy models and database bootstrap
  config.py               Safe local defaults and environment overrides
  run.py                  Cross-platform Flask runner
  start.sh                Arch Linux bootstrap and start script
  requirements.txt        Python dependencies
  static/                 CSS and vanilla JavaScript assets
  templates/              Jinja2 frontend templates
  docs/                   Professional documentation
  data/                   Local SQLite database, ignored by Git
  vault/                  Generated Obsidian notes, ignored by Git
```

## Quick Start on Arch Linux

```bash
git clone git@github.com:luccajuccy/BIT-Tracker.git
cd BIT-Tracker
chmod +x start.sh
./start.sh
```

Open `http://127.0.0.1:5000`.

If port `5000` is already in use:

```bash
BIT_TRACKER_PORT=5001 ./start.sh
```

## Manual Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py --host 127.0.0.1 --port 5000
```

## Configuration

The application works with safe local defaults. Optional environment variables:

| Variable | Purpose | Default |
|---|---|---|
| `BIT_TRACKER_HOST` | Local Flask host | `127.0.0.1` |
| `BIT_TRACKER_PORT` | Local Flask port | `5000` |
| `BIT_TRACKER_API_BASE` | Bitcoin provider API base | `https://mempool.space/api` |
| `BIT_TRACKER_VAULT` | Obsidian vault path | `./vault` |
| `BIT_TRACKER_REQUEST_DELAY` | Delay between provider calls | `1.2` |
| `BIT_TRACKER_DEFAULT_LIMIT` | Transactions per listening cycle | `25` |
| `BIT_TRACKER_HIGH_VALUE_SAT` | High-value threshold in satoshis | `100000000` |
| `SECRET_KEY` | Flask signing key | local development fallback |

Do not commit `.env`, local databases, generated vault notes, private keys, API tokens, or production secrets.

## API Endpoints

The sidebar intentionally focuses on user-facing pages. External consumers can use:

- `GET /api/status`
- `GET /api/transactions?limit=100`
- `GET /api/targets`
- `GET /api/alerts`
- `GET /api/graph?limit=350&address=<address>`
- `GET /api/analytics?hours=24`

## Security and Privacy

- The default host is `127.0.0.1`, keeping the service local.
- Generated data is ignored by Git through `.gitignore`.
- No credentials, private keys, wallet seed phrases, `.env` files, SQLite databases, or vault outputs should be committed.
- Public mempool data is treated as untrusted input and rendered through Jinja escaping.
- For production use, run behind a hardened WSGI server, move ingestion to a worker process, and migrate persistence to PostgreSQL.

## Documentation

- `docs/ARCHITECTURE.md`: system architecture and extension strategy.
- `docs/OPERATIONS.md`: local operation, environment variables, and maintenance notes.
- `docs/SECURITY.md`: safe upload and operational security checklist.
- `docs/TEST_REPORT.md`: validation commands, results, and known limitations.
