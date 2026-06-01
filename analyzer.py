import pandas as pd
import numpy as np
from database import get_session, Transaction, Alert, TransactionInput, TransactionOutput
from config import OUTLIER_THRESHOLD
from datetime import datetime, timedelta

def detect_outliers_zscore(data, threshold=OUTLIER_THRESHOLD):
    """Detect outliers using z-score method."""
    mean = np.mean(data)
    std = np.std(data)
    z_scores = [(x - mean) / std for x in data]
    return [i for i, z in enumerate(z_scores) if abs(z) > threshold]

def detect_outliers_iqr(data):
    """Detect outliers using IQR method."""
    Q1 = np.percentile(data, 25)
    Q3 = np.percentile(data, 75)
    IQR = Q3 - Q1
    lower_bound = Q1 - 1.5 * IQR
    upper_bound = Q3 + 1.5 * IQR
    return [i for i, x in enumerate(data) if x < lower_bound or x > upper_bound]

def analyze_transactions(hours=24):
    """Analyze recent transactions and detect anomalies."""
    session = get_session()
    try:
        since = datetime.utcnow() - timedelta(hours=hours)
        txs = session.query(Transaction).filter(Transaction.timestamp >= since).all()

        if not txs:
            return {"message": "No transactions in the last period"}

        # Convert to DataFrame for analysis
        data = []
        for tx in txs:
            data.append({
                'txid': tx.txid,
                'fee_sat': tx.fee_sat or 0,
                'size': tx.size or 0,
                'total_input_sat': tx.total_input_sat or 0,
                'total_output_sat': tx.total_output_sat or 0,
                'timestamp': tx.timestamp
            })

        df = pd.DataFrame(data)

        # Detect outliers in fees
        fee_outliers = detect_outliers_zscore(df['fee_sat'].tolist())
        outlier_txids = df.iloc[fee_outliers]['txid'].tolist()

        # Create alerts for outliers
        for txid in outlier_txids:
            existing = session.query(Alert).filter(Alert.txid == txid, Alert.type == 'outlier').first()
            if not existing:
                alert = Alert(
                    type='outlier',
                    message=f"Transaction {txid} has outlier fee",
                    txid=txid
                )
                session.add(alert)
                print(f"🚨 ALERT: Outlier transaction detected - {txid}")

        # Large transactions (> 1 BTC)
        large_txs = df[df['total_output_sat'] > 100_000_000]['txid'].tolist()
        for txid in large_txs:
            existing = session.query(Alert).filter(Alert.txid == txid, Alert.type == 'large_transaction').first()
            if not existing:
                alert = Alert(
                    type='large_transaction',
                    message=f"Large transaction detected: {txid}",
                    txid=txid
                )
                session.add(alert)
                print(f"💰 ALERT: Large transaction detected - {txid} ({df[df['txid']==txid]['total_output_sat'].iloc[0]/100000000:.8f} BTC)")

        session.commit()

        return {
            "total_transactions": len(txs),
            "outlier_count": len(outlier_txids),
            "large_transaction_count": len(large_txs),
            "avg_fee": df['fee_sat'].mean(),
            "avg_size": df['size'].mean()
        }

    finally:
        session.close()

def get_transaction_stats():
    """Get overall statistics."""
    session = get_session()
    try:
        total_txs = session.query(Transaction).count()
        confirmed_txs = session.query(Transaction).filter(Transaction.confirmed == True).count()
        total_volume = session.query(Transaction).with_entities(
            Transaction.total_output_sat
        ).all()
        total_volume = sum([v[0] or 0 for v in total_volume])

        return {
            "total_transactions": total_txs,
            "confirmed_transactions": confirmed_txs,
            "total_volume_sat": total_volume,
            "total_volume_btc": total_volume / 100_000_000
        }
    finally:
        session.close()

def get_address_stats(address):
    """Get statistics for a specific address."""
    session = get_session()
    try:
        # Inputs (sent)
        sent = session.query(TransactionInput).filter(TransactionInput.address == address).all()
        total_sent = sum(inp.value_sat for inp in sent)

        # Outputs (received)
        received = session.query(TransactionOutput).filter(TransactionOutput.address == address).all()
        total_received = sum(out.value_sat for out in received)

        tx_count = len(set([inp.transaction.txid for inp in sent] + [out.transaction.txid for out in received]))

        return {
            "address": address,
            "total_sent_sat": total_sent,
            "total_received_sat": total_received,
            "balance_sat": total_received - total_sent,
            "transaction_count": tx_count
        }
    finally:
        session.close()