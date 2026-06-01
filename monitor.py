#!/usr/bin/env python3
"""
BTC Mempool Monitor – Database Storage Version
===============================================
Monitors Bitcoin mempool transactions and stores data in a database
for analysis and visualization.

Requirements:
    pip install -r requirements.txt
Usage:
    python monitor.py [--interval SECONDS] [--limit N]
"""

import os
import sys
import json
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

import requests
from database import get_session, Transaction, TransactionInput, TransactionOutput
from config import *

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("mempool")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
class RateLimiter:
    """Controla o intervalo entre chamadas à API."""
    def __init__(self, delay: float):
        self.delay = delay
        self.last_call = 0.0

    def wait(self):
        now = time.time()
        elapsed = now - self.last_call
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self.last_call = time.time()

rate_limiter = RateLimiter(REQUEST_DELAY)

def safe_request(url: str) -> Optional[dict]:
    """Faz uma requisição GET e retorna o JSON decodificado."""
    rate_limiter.wait()
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code == 429:
            log.warning("Rate limit atingido (%s). Aguardando 60s...", url)
            time.sleep(60)
            return safe_request(url)
        if resp.status_code != 200:
            log.error("HTTP %s para %s", resp.status_code, url)
            return None
        return resp.json()
    except requests.RequestException as e:
        log.error("Erro de rede: %s", e)
        return None
    except json.JSONDecodeError:
        log.error("Resposta não é JSON: %s", url)
        return None

def btc_to_satoshi(btc: float) -> int:
    """Converte BTC para satoshis."""
    return round(btc * 100_000_000)

def satoshi_to_btc(satoshi: int) -> float:
    """Converte satoshis para BTC."""
    return satoshi / 100_000_000

# ---------------------------------------------------------------------------
# Database Operations
# ---------------------------------------------------------------------------
def store_transaction(tx: dict):
    """Store transaction data in database."""
    session = get_session()
    try:
        # Check if transaction already exists
        existing = session.query(Transaction).filter(Transaction.txid == tx["txid"]).first()
        if existing:
            return existing

        # Calculate totals
        total_in = sum(inp.get("prevout", {}).get("value", 0) for inp in tx.get("vin", []))
        total_out = sum(out.get("value", 0) for out in tx.get("vout", []))

        # Create transaction record
        db_tx = Transaction(
            txid=tx["txid"],
            timestamp=datetime.now(timezone.utc),
            confirmed=tx.get("status", {}).get("confirmed", False),
            fee_sat=tx.get("fee", 0),
            size=tx.get("size", 0),
            weight=tx.get("weight", 0),
            total_input_sat=total_in,
            total_output_sat=total_out,
            block_height=tx.get("status", {}).get("block_height")
        )
        session.add(db_tx)
        session.flush()  # Get the ID

        # Store inputs
        for inp in tx.get("vin", []):
            prevout = inp.get("prevout", {})
            db_input = TransactionInput(
                transaction_id=db_tx.id,
                address=prevout.get("scriptpubkey_address"),
                value_sat=prevout.get("value", 0)
            )
            session.add(db_input)

        # Store outputs
        for out in tx.get("vout", []):
            db_output = TransactionOutput(
                transaction_id=db_tx.id,
                address=out.get("scriptpubkey_address"),
                value_sat=out.get("value", 0)
            )
            session.add(db_output)

        session.commit()
        return db_tx
    except Exception as e:
        session.rollback()
        log.error("Error storing transaction %s: %s", tx["txid"], e)
        return None
    finally:
        session.close()

# ---------------------------------------------------------------------------
# API Functions
# ---------------------------------------------------------------------------
def get_mempool_txids(limit: int = DEFAULT_LIMIT) -> List[str]:
    """Obtém os `limit` primeiros txids do mempool."""
    url = f"{API_BASE}/mempool/txids"
    data = safe_request(url)
    if data is None:
        return []
    return data[:limit]

def get_transaction(txid: str) -> Optional[dict]:
    """Obtém os detalhes de uma transação."""
    url = f"{API_BASE}/tx/{txid}"
    return safe_request(url)

# ---------------------------------------------------------------------------
# Main Processing
# ---------------------------------------------------------------------------
def process_cycle(limit: int):
    """Executa um ciclo completo de coleta e armazenamento."""
    txids = get_mempool_txids(limit)
    if not txids:
        log.warning("Nenhum txid retornado do mempool.")
        return

    log.info("Coletados %d txids do mempool.", len(txids))

    processed = 0
    for txid in txids:
        tx = get_transaction(txid)
        if tx is None:
            log.warning("Ignorando transação %s (sem dados).", txid)
            continue

        if store_transaction(tx):
            processed += 1

    log.info("Ciclo concluído: %d transações processadas.", processed)

# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Monitora o mempool BTC e armazena dados no banco."
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=CYCLE_DELAY,
        help=f"Intervalo em segundos entre ciclos (padrão: {CYCLE_DELAY})",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Número de transações do mempool por ciclo (padrão: {DEFAULT_LIMIT})",
    )
    args = parser.parse_args()

    # Ensure data directory exists
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    log.info("Intervalo: %d s | Limite: %d tx/ciclo", args.interval, args.limit)
    log.info("Pressione Ctrl+C para interromper.\n")

    try:
        while True:
            process_cycle(args.limit)
            log.info("Aguardando %d segundos para o próximo ciclo...\n", args.interval)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log.info("Monitoramento encerrado pelo usuário.")
        sys.exit(0)

if __name__ == "__main__":
    main()