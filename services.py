import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd
import requests

import config
from database import (
    AddressTransaction,
    Alert,
    AlertRule,
    ListeningState,
    TargetAddress,
    Transaction,
    TransactionInput,
    TransactionOutput,
    get_session,
)

log = logging.getLogger("bit_tracker")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def normalize_datetime(value) -> datetime:
    if value is None:
        return now_utc()
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def sat_to_btc(value_sat) -> float:
    return float(value_sat or 0) / 100_000_000


def safe_filename(name: str) -> str:
    return "".join(ch for ch in name if ch.isalnum() or ch in ".-_")


class BitcoinMempoolProvider:
    """Provider for mempool.space. Additional assets can use this interface."""

    asset = "BTC"

    def __init__(self, api_base: str = config.API_BASE, request_delay: float = config.REQUEST_DELAY):
        self.api_base = api_base.rstrip("/")
        self.request_delay = request_delay
        self._last_call = 0.0

    def _wait(self) -> None:
        elapsed = time.time() - self._last_call
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)
        self._last_call = time.time()

    def get_json(self, path: str):
        self._wait()
        url = f"{self.api_base}{path}"
        response = requests.get(url, headers=config.HEADERS, timeout=20)
        if response.status_code == 429:
            raise RuntimeError("mempool.space rate limit reached")
        response.raise_for_status()
        return response.json()

    def mempool_txids(self, limit: int) -> List[str]:
        data = self.get_json("/mempool/txids")
        return list(data[:limit])

    def transaction(self, txid: str) -> dict:
        return self.get_json(f"/tx/{txid}")

    def address_transactions(self, address: str) -> List[dict]:
        return self.get_json(f"/address/{address}/txs")


class MarkdownVault:
    def __init__(self, root=config.DEFAULT_VAULT):
        self.root = Path(root).expanduser()

    def ensure(self) -> None:
        for subdir in (config.TX_DIR, config.ADDR_DIR, config.CLUSTER_DIR):
            (self.root / subdir).mkdir(parents=True, exist_ok=True)

    def write_transaction(self, tx: dict) -> Path:
        self.ensure()
        txid = tx["txid"]
        inputs = extract_inputs(tx)
        outputs = extract_outputs(tx)
        total_in = sum(item["value_sat"] for item in inputs)
        total_out = sum(item["value_sat"] for item in outputs)
        timestamp = now_utc().strftime("%Y-%m-%d %H:%M:%S UTC")
        confirmed = bool(tx.get("status", {}).get("confirmed", False))

        input_lines = "\n".join(
            f"- [[{config.ADDR_DIR}/{item['address']}]] | {sat_to_btc(item['value_sat']):.8f} BTC"
            for item in inputs
            if item["address"]
        ) or "- None"
        output_lines = "\n".join(
            f"- [[{config.ADDR_DIR}/{item['address']}]] | {sat_to_btc(item['value_sat']):.8f} BTC"
            for item in outputs
            if item["address"]
        ) or "- None"

        content = f"""---
asset: BTC
txid: "{txid}"
timestamp: "{timestamp}"
confirmed: {str(confirmed).lower()}
fees_sat: {int(tx.get("fee", 0) or 0)}
size: {int(tx.get("size", 0) or 0)}
weight: {int(tx.get("weight", 0) or 0)}
total_input_sat: {total_in}
total_output_sat: {total_out}
---

# Bitcoin Transaction {txid[:12]}

| Field | Value |
|---|---:|
| Transaction ID | `{txid}` |
| Status | {"Confirmed" if confirmed else "Mempool"} |
| Fee | {int(tx.get("fee", 0) or 0)} sat |
| Size | {int(tx.get("size", 0) or 0)} bytes |
| Weight | {int(tx.get("weight", 0) or 0)} wu |
| Total Input | {sat_to_btc(total_in):.8f} BTC |
| Total Output | {sat_to_btc(total_out):.8f} BTC |

## Inputs
{input_lines}

## Outputs
{output_lines}

## External Reference
[Open on mempool.space](https://mempool.space/tx/{txid})
"""
        path = self.root / config.TX_DIR / f"{safe_filename(txid)}.md"
        path.write_text(content, encoding="utf-8")
        return path

    def append_address_relation(self, address: str, txid: str, direction: str, value_sat: int) -> Path:
        self.ensure()
        path = self.root / config.ADDR_DIR / f"{safe_filename(address)}.md"
        if not path.exists():
            path.write_text(
                f"""---
asset: BTC
address: "{address}"
tags: [bitcoin, address]
---

# Bitcoin Address {address[:12]}

`{address}`

## Known Transactions
""",
                encoding="utf-8",
            )
        line = f"- [[{config.TX_DIR}/{txid}]] | {direction} | {sat_to_btc(value_sat):.8f} BTC\n"
        current = path.read_text(encoding="utf-8")
        if txid not in current or f"| {direction} |" not in current:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        return path


def extract_inputs(tx: dict) -> List[dict]:
    inputs = []
    for item in tx.get("vin", []):
        previous = item.get("prevout") or {}
        inputs.append(
            {
                "address": previous.get("scriptpubkey_address"),
                "value_sat": int(previous.get("value", 0) or 0),
            }
        )
    return inputs


def extract_outputs(tx: dict) -> List[dict]:
    outputs = []
    for item in tx.get("vout", []):
        outputs.append(
            {
                "address": item.get("scriptpubkey_address"),
                "value_sat": int(item.get("value", 0) or 0),
            }
        )
    return outputs


def store_transaction(tx: dict, source: str = "mempool", vault=None) -> bool:
    vault = vault or MarkdownVault()
    inputs = extract_inputs(tx)
    outputs = extract_outputs(tx)
    total_in = sum(item["value_sat"] for item in inputs)
    total_out = sum(item["value_sat"] for item in outputs)
    confirmed = bool(tx.get("status", {}).get("confirmed", False))

    session = get_session()
    created = False
    try:
        record = session.query(Transaction).filter(Transaction.txid == tx["txid"]).first()
        if record is None:
            record = Transaction(
                txid=tx["txid"],
                timestamp=now_utc(),
                confirmed=confirmed,
                fee_sat=int(tx.get("fee", 0) or 0),
                size=int(tx.get("size", 0) or 0),
                weight=int(tx.get("weight", 0) or 0),
                total_input_sat=total_in,
                total_output_sat=total_out,
                block_height=tx.get("status", {}).get("block_height"),
                source=source,
                raw_json=json.dumps(tx),
            )
            session.add(record)
            session.flush()
            created = True
        else:
            record.confirmed = confirmed
            record.block_height = tx.get("status", {}).get("block_height")
            record.raw_json = json.dumps(tx)

        if created:
            for item in inputs:
                session.add(TransactionInput(transaction_id=record.id, address=item["address"], value_sat=item["value_sat"]))
            for item in outputs:
                session.add(TransactionOutput(transaction_id=record.id, address=item["address"], value_sat=item["value_sat"]))

        for item in inputs:
            if item["address"]:
                upsert_address_transaction(session, item["address"], tx["txid"], "sent", item["value_sat"], confirmed)
        for item in outputs:
            if item["address"]:
                upsert_address_transaction(session, item["address"], tx["txid"], "received", item["value_sat"], confirmed)

        session.commit()
    finally:
        session.close()

    vault.write_transaction(tx)
    for item in inputs:
        if item["address"]:
            vault.append_address_relation(item["address"], tx["txid"], "sent", item["value_sat"])
    for item in outputs:
        if item["address"]:
            vault.append_address_relation(item["address"], tx["txid"], "received", item["value_sat"])

    evaluate_alerts_for_transaction(tx)
    return created


def upsert_address_transaction(session, address: str, txid: str, direction: str, value_sat: int, confirmed: bool) -> None:
    row = (
        session.query(AddressTransaction)
        .filter(
            AddressTransaction.address == address,
            AddressTransaction.txid == txid,
            AddressTransaction.direction == direction,
        )
        .first()
    )
    if row is None:
        session.add(
            AddressTransaction(
                address=address,
                txid=txid,
                direction=direction,
                value_sat=value_sat,
                confirmed=confirmed,
                timestamp=now_utc(),
            )
        )
    else:
        row.value_sat = value_sat
        row.confirmed = confirmed


def compare_value(actual: float, operator: str, threshold: float) -> bool:
    if operator == ">":
        return actual > threshold
    if operator == "<":
        return actual < threshold
    if operator == "<=":
        return actual <= threshold
    if operator == "==":
        return actual == threshold
    return actual >= threshold


def evaluate_alerts_for_transaction(tx: dict) -> None:
    session = get_session()
    try:
        rules = session.query(AlertRule).filter(AlertRule.enabled == True).all()
        values = {
            "fee_sat": float(tx.get("fee", 0) or 0),
            "volume_btc": sat_to_btc(sum(item["value_sat"] for item in extract_outputs(tx))),
            "size_bytes": float(tx.get("size", 0) or 0),
        }
        for rule in rules:
            actual = values.get(rule.metric)
            if actual is None or not compare_value(actual, rule.operator, rule.threshold):
                continue
            existing = session.query(Alert).filter(Alert.rule_id == rule.id, Alert.txid == tx["txid"]).first()
            if existing:
                continue
            session.add(
                Alert(
                    type="rule",
                    rule_id=rule.id,
                    txid=tx["txid"],
                    severity="high",
                    message=f"{rule.name}: {rule.metric} {actual:.8f} {rule.operator} {rule.threshold}",
                )
            )
        session.commit()
    finally:
        session.close()


def refresh_target_address(address: str, provider=None) -> int:
    provider = provider or BitcoinMempoolProvider()
    transactions = provider.address_transactions(address)
    processed = 0
    for tx in transactions:
        store_transaction(tx, source="target")
        processed += 1
    session = get_session()
    try:
        target = session.query(TargetAddress).filter(TargetAddress.address == address).first()
        if target:
            target.last_checked_at = now_utc()
            session.commit()
    finally:
        session.close()
    return processed


def transaction_dataframe(hours=None) -> pd.DataFrame:
    session = get_session()
    try:
        query = session.query(Transaction)
        if hours:
            query = query.filter(Transaction.timestamp >= datetime.utcnow() - timedelta(hours=hours))
        rows = query.order_by(Transaction.timestamp.asc()).all()
        return pd.DataFrame(
            [
                {
                    "txid": row.txid,
                    "timestamp": normalize_datetime(row.timestamp),
                    "fee_sat": row.fee_sat or 0,
                    "size": row.size or 0,
                    "weight": row.weight or 0,
                    "total_output_sat": row.total_output_sat or 0,
                    "volume_btc": sat_to_btc(row.total_output_sat),
                    "confirmed": row.confirmed,
                }
                for row in rows
            ]
        )
    finally:
        session.close()


def analyze_transactions(hours: int = 24) -> dict:
    df = transaction_dataframe(hours=hours)
    if df.empty:
        return {
            "total_transactions": 0,
            "outlier_count": 0,
            "large_transaction_count": 0,
            "avg_fee": 0,
            "avg_size": 0,
            "high_value": [],
            "fee_outliers": [],
        }

    fee_std = df["fee_sat"].std(ddof=0)
    if fee_std and not np.isnan(fee_std):
        df["fee_zscore"] = (df["fee_sat"] - df["fee_sat"].mean()) / fee_std
        fee_outliers = df[df["fee_zscore"].abs() > config.OUTLIER_THRESHOLD]
    else:
        df["fee_zscore"] = 0
        fee_outliers = df.iloc[0:0]

    high_value = df[df["total_output_sat"] >= config.HIGH_VALUE_SAT].sort_values("total_output_sat", ascending=False)
    return {
        "total_transactions": int(len(df)),
        "outlier_count": int(len(fee_outliers)),
        "large_transaction_count": int(len(high_value)),
        "avg_fee": float(df["fee_sat"].mean()),
        "avg_size": float(df["size"].mean()),
        "high_value": high_value.head(10).to_dict(orient="records"),
        "fee_outliers": fee_outliers.head(10).to_dict(orient="records"),
    }


def dashboard_stats() -> dict:
    session = get_session()
    try:
        total = session.query(Transaction).count()
        confirmed = session.query(Transaction).filter(Transaction.confirmed == True).count()
        targets = session.query(TargetAddress).filter(TargetAddress.enabled == True).count()
        active_alerts = session.query(Alert).filter(Alert.triggered == False).count()
        volume = sum(row.total_output_sat or 0 for row in session.query(Transaction).all())
        state = session.query(ListeningState).filter(ListeningState.asset == "BTC").first()
        return {
            "total_transactions": total,
            "confirmed_transactions": confirmed,
            "target_count": targets,
            "active_alerts": active_alerts,
            "total_volume_sat": volume,
            "total_volume_btc": sat_to_btc(volume),
            "listening_enabled": bool(state.enabled) if state else False,
            "last_cycle_at": state.last_cycle_at if state else None,
            "last_error": state.last_error if state else None,
        }
    finally:
        session.close()


def build_graph(limit: int = 200, focus_address=None) -> dict:
    session = get_session()
    try:
        query = session.query(AddressTransaction).order_by(AddressTransaction.timestamp.desc()).limit(limit)
        if focus_address:
            query = query.filter(AddressTransaction.address == focus_address)
        rows = query.all()
        nodes = {}
        links = []
        for row in rows:
            tx_node = f"tx:{row.txid}"
            address_node = f"addr:{row.address}"
            nodes[tx_node] = {"id": tx_node, "label": row.txid[:10], "type": "transaction", "href": f"/tx/{row.txid}"}
            nodes[address_node] = {"id": address_node, "label": row.address[:12], "type": "address", "href": f"/address/{row.address}"}
            if row.direction == "sent":
                source, target = address_node, tx_node
            else:
                source, target = tx_node, address_node
            links.append({"source": source, "target": target, "value_sat": row.value_sat, "direction": row.direction})
        return {"nodes": list(nodes.values()), "links": links}
    finally:
        session.close()


class ListeningManager:
    def __init__(self):
        self._thread = None
        self._stop = threading.Event()
        self.provider = BitcoinMempoolProvider()

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, interval_seconds: int = config.CYCLE_DELAY, limit_per_cycle: int = config.DEFAULT_LIMIT) -> None:
        self._save_state(True, interval_seconds, limit_per_cycle)
        if self.is_running():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(interval_seconds, limit_per_cycle), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._save_state(False)
        self._stop.set()

    def run_cycle(self, limit: int = config.DEFAULT_LIMIT) -> int:
        txids = self.provider.mempool_txids(limit)
        processed = 0
        for txid in txids:
            tx = self.provider.transaction(txid)
            if store_transaction(tx, source="listening"):
                processed += 1
        self._mark_cycle(None)
        return processed

    def _run(self, interval_seconds: int, limit_per_cycle: int) -> None:
        while not self._stop.is_set():
            try:
                self.run_cycle(limit_per_cycle)
            except Exception as exc:
                log.exception("Listening cycle failed")
                self._mark_cycle(str(exc))
            self._stop.wait(interval_seconds)

    def _save_state(self, enabled: bool, interval_seconds=None, limit_per_cycle=None) -> None:
        session = get_session()
        try:
            state = session.query(ListeningState).filter(ListeningState.asset == "BTC").first()
            if state is None:
                state = ListeningState(asset="BTC")
                session.add(state)
            state.enabled = enabled
            if interval_seconds is not None:
                state.interval_seconds = interval_seconds
            if limit_per_cycle is not None:
                state.limit_per_cycle = limit_per_cycle
            session.commit()
        finally:
            session.close()

    def _mark_cycle(self, error) -> None:
        session = get_session()
        try:
            state = session.query(ListeningState).filter(ListeningState.asset == "BTC").first()
            if state is None:
                state = ListeningState(asset="BTC")
                session.add(state)
            state.last_cycle_at = datetime.utcnow()
            state.last_error = error
            session.commit()
        finally:
            session.close()


def parse_markdown_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    data = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip('"')
    return data


def load_vault_transactions(vault_root=config.DEFAULT_VAULT) -> list:
    tx_dir = Path(vault_root) / config.TX_DIR
    if not tx_dir.exists():
        return []
    rows = []
    for file_path in tx_dir.glob("*.md"):
        content = file_path.read_text(encoding="utf-8")
        metadata = parse_markdown_frontmatter(content)
        addresses = sorted(set(re.findall(r"\[\[addresses/([^\]]+)\]\]", content)))
        rows.append({"txid": metadata.get("txid", file_path.stem), "path": str(file_path), "addresses": addresses})
    return rows
