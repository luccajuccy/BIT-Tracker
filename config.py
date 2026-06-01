from pathlib import Path
import os

# Asset/API configuration. New assets can be added by implementing a provider
# with the same methods as BitcoinMempoolProvider.
DEFAULT_ASSET = "BTC"
API_BASE = os.getenv("BIT_TRACKER_API_BASE", "https://mempool.space/api")
HEADERS = {
    "User-Agent": os.getenv("BIT_TRACKER_USER_AGENT", "BIT-Tracker/1.0")
}
REQUEST_DELAY = float(os.getenv("BIT_TRACKER_REQUEST_DELAY", "1.2"))
CYCLE_DELAY = int(os.getenv("BIT_TRACKER_CYCLE_DELAY", "30"))
DEFAULT_LIMIT = int(os.getenv("BIT_TRACKER_DEFAULT_LIMIT", "25"))

# Database
DATABASE_PATH = Path(__file__).parent / "data" / "transactions.db"

# Flask
FLASK_HOST = os.getenv("BIT_TRACKER_HOST", "127.0.0.1")
FLASK_PORT = int(os.getenv("BIT_TRACKER_PORT", "5000"))
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-in-production")

# Obsidian-compatible vault
DEFAULT_VAULT = Path(os.getenv("BIT_TRACKER_VAULT", str(Path(__file__).parent / "vault"))).expanduser()
TX_DIR = "transactions"
ADDR_DIR = "addresses"
CLUSTER_DIR = "clusters"

# Analysis
OUTLIER_THRESHOLD = float(os.getenv("BIT_TRACKER_OUTLIER_ZSCORE", "3"))
HIGH_VALUE_SAT = int(os.getenv("BIT_TRACKER_HIGH_VALUE_SAT", "100000000"))
