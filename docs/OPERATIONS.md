# Operations

## Arch Linux Start

```bash
sudo pacman -S python python-pip git
git clone git@github.com:luccajuccy/BIT-Tracker.git
cd BIT-Tracker
chmod +x start.sh
./start.sh
```

The application starts on `http://127.0.0.1:5000` by default.

## Alternate Port

```bash
BIT_TRACKER_PORT=5001 ./start.sh
```

## Manual Start

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py --host 127.0.0.1 --port 5000
```

## Listening Mode

The dashboard exposes three controls:

- `Start`: starts a local background listener in the Flask process.
- `Stop`: stops the current listener.
- `Run one cycle`: performs a single immediate collection batch.

Listening mode polls `mempool.space`, fetches transaction details, stores records in SQLite, writes Markdown notes, and evaluates alert rules.

## Data Retention

Local generated data is intentionally not committed:

- `data/*.db`
- `data/*.log`
- `vault/`
- `.env`
- `.venv/`

For a clean demo, remove local generated files and start again:

```bash
rm -rf data vault
./start.sh
```

## Screenshots for Presentation

Use the placeholders in `README.md`:

- Dashboard: `[Insira o print aqui]`
- Transaction Graph: `[Insira o print aqui]`
- Analytics: `[Insira o print aqui]`

## API Endpoints

The API is available for integrations but is not shown as a sidebar page:

- `GET /api/status`
- `GET /api/transactions?limit=100`
- `GET /api/targets`
- `GET /api/alerts`
- `GET /api/graph?limit=350&address=<address>`
- `GET /api/analytics?hours=24`

## Known Operational Limits

- The public mempool.space API may rate-limit aggressive polling.
- The in-process listener is suitable for local use and demos. For production, use a separate worker process.
- Full historical backfill for addresses is not implemented yet; target refresh uses the latest address transaction endpoint.
