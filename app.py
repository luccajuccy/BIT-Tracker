import json
from datetime import datetime

import plotly
import plotly.graph_objs as go
from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

import config
from database import AddressTransaction, Alert, AlertRule, TargetAddress, Transaction, get_session
from services import (
    ListeningManager,
    analyze_transactions,
    build_graph,
    dashboard_stats,
    refresh_target_address,
    sat_to_btc,
    transaction_dataframe,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = config.SECRET_KEY
listener = ListeningManager()


@app.template_filter("btc")
def btc_filter(value_sat):
    return f"{sat_to_btc(value_sat):.8f}"


@app.template_filter("datetime")
def datetime_filter(value):
    if not value:
        return "-"
    if isinstance(value, str):
        return value
    return value.strftime("%Y-%m-%d %H:%M:%S")


@app.route("/")
def dashboard():
    session = get_session()
    try:
        alerts = session.query(Alert).filter(Alert.triggered == False).order_by(Alert.timestamp.desc()).limit(8).all()
        targets = session.query(TargetAddress).filter(TargetAddress.enabled == True).order_by(TargetAddress.created_at.desc()).all()
        rules = session.query(AlertRule).order_by(AlertRule.created_at.desc()).all()
        recent_transactions = session.query(Transaction).order_by(Transaction.timestamp.desc()).limit(10).all()
        return render_template(
            "dashboard.html",
            stats=dashboard_stats(),
            alerts=alerts,
            targets=targets,
            rules=rules,
            recent_transactions=recent_transactions,
            listener_running=listener.is_running(),
        )
    finally:
        session.close()


@app.post("/targets")
def create_target():
    address = request.form.get("address", "").strip()
    label = request.form.get("label", "").strip() or None
    notes = request.form.get("notes", "").strip() or None
    if not address:
        return redirect(url_for("dashboard"))

    session = get_session()
    try:
        target = session.query(TargetAddress).filter(TargetAddress.address == address).first()
        if target is None:
            session.add(TargetAddress(address=address, label=label, notes=notes))
        else:
            target.label = label or target.label
            target.notes = notes or target.notes
            target.enabled = True
        session.commit()
    finally:
        session.close()
    return redirect(url_for("dashboard"))


@app.post("/targets/<address>/refresh")
def refresh_target(address):
    refresh_target_address(address)
    return redirect(url_for("address_detail", address=address))


@app.post("/targets/<address>/disable")
def disable_target(address):
    session = get_session()
    try:
        target = session.query(TargetAddress).filter(TargetAddress.address == address).first()
        if target:
            target.enabled = False
            session.commit()
    finally:
        session.close()
    return redirect(url_for("dashboard"))


@app.post("/alert-rules")
def create_alert_rule():
    name = request.form.get("name", "").strip()
    metric = request.form.get("metric", "fee_sat")
    operator = request.form.get("operator", ">=")
    threshold = float(request.form.get("threshold", "0") or 0)
    window_minutes = int(request.form.get("window_minutes", "60") or 60)
    if not name:
        name = f"{metric} {operator} {threshold}"

    session = get_session()
    try:
        session.add(
            AlertRule(
                name=name,
                metric=metric,
                operator=operator,
                threshold=threshold,
                window_minutes=window_minutes,
                enabled=True,
            )
        )
        session.commit()
    finally:
        session.close()
    return redirect(url_for("dashboard"))


@app.post("/alert-rules/<int:rule_id>/toggle")
def toggle_alert_rule(rule_id):
    session = get_session()
    try:
        rule = session.query(AlertRule).get(rule_id)
        if rule:
            rule.enabled = not rule.enabled
            session.commit()
    finally:
        session.close()
    return redirect(url_for("dashboard"))


@app.post("/listening/start")
def start_listening():
    interval = int(request.form.get("interval_seconds", config.CYCLE_DELAY) or config.CYCLE_DELAY)
    limit = int(request.form.get("limit_per_cycle", config.DEFAULT_LIMIT) or config.DEFAULT_LIMIT)
    listener.start(interval_seconds=max(interval, 5), limit_per_cycle=max(limit, 1))
    return redirect(url_for("dashboard"))


@app.post("/listening/stop")
def stop_listening():
    listener.stop()
    return redirect(url_for("dashboard"))


@app.post("/listening/cycle")
def run_listening_cycle():
    limit = int(request.form.get("limit_per_cycle", config.DEFAULT_LIMIT) or config.DEFAULT_LIMIT)
    listener.run_cycle(limit=max(limit, 1))
    return redirect(url_for("dashboard"))


@app.route("/transactions")
def transactions():
    page = max(int(request.args.get("page", 1)), 1)
    per_page = min(max(int(request.args.get("per_page", 50)), 10), 200)
    address_filter = request.args.get("address", "").strip()
    confirmed_filter = request.args.get("confirmed", "")

    session = get_session()
    try:
        query = session.query(Transaction).order_by(Transaction.timestamp.desc())
        if confirmed_filter in ("true", "false"):
            query = query.filter(Transaction.confirmed == (confirmed_filter == "true"))
        if address_filter:
            txids = [
                row.txid
                for row in session.query(AddressTransaction.txid)
                .filter(AddressTransaction.address == address_filter)
                .distinct()
                .all()
            ]
            query = query.filter(Transaction.txid.in_(txids or [""]))
        total = query.count()
        rows = query.offset((page - 1) * per_page).limit(per_page).all()
        return render_template(
            "transactions.html",
            transactions=rows,
            page=page,
            per_page=per_page,
            total=total,
            address_filter=address_filter,
            confirmed_filter=confirmed_filter,
        )
    finally:
        session.close()


@app.route("/tx/<txid>")
def transaction_detail(txid):
    session = get_session()
    try:
        tx = session.query(Transaction).filter(Transaction.txid == txid).first()
        if tx is None:
            abort(404)
        relations = (
            session.query(AddressTransaction)
            .filter(AddressTransaction.txid == txid)
            .order_by(AddressTransaction.direction.asc(), AddressTransaction.value_sat.desc())
            .all()
        )
        return render_template("transaction.html", tx=tx, relations=relations)
    finally:
        session.close()


@app.route("/address/<address>")
def address_detail(address):
    session = get_session()
    try:
        target = session.query(TargetAddress).filter(TargetAddress.address == address).first()
        rows = (
            session.query(AddressTransaction)
            .filter(AddressTransaction.address == address)
            .order_by(AddressTransaction.timestamp.desc())
            .limit(200)
            .all()
        )
        total_received = sum(row.value_sat for row in rows if row.direction == "received")
        total_sent = sum(row.value_sat for row in rows if row.direction == "sent")
        return render_template(
            "address.html",
            address=address,
            target=target,
            transactions=rows,
            stats={
                "transaction_count": len({row.txid for row in rows}),
                "total_received_sat": total_received,
                "total_sent_sat": total_sent,
                "balance_sat": total_received - total_sent,
            },
        )
    finally:
        session.close()


@app.route("/analytics")
def analytics():
    analysis = analyze_transactions(hours=int(request.args.get("hours", 24)))
    df = transaction_dataframe(hours=int(request.args.get("hours", 24)))
    charts = build_charts(df)
    return render_template("analytics.html", analysis=analysis, charts=charts)


@app.route("/graph")
def graph():
    focus = request.args.get("address", "").strip() or None
    return render_template("graph.html", focus_address=focus)


@app.route("/api/status")
def api_status():
    return jsonify({"stats": dashboard_stats(), "listener_running": listener.is_running()})


@app.route("/api/transactions")
def api_transactions():
    limit = min(int(request.args.get("limit", 100)), 1000)
    session = get_session()
    try:
        rows = session.query(Transaction).order_by(Transaction.timestamp.desc()).limit(limit).all()
        return jsonify(
            [
                {
                    "txid": row.txid,
                    "timestamp": row.timestamp.isoformat() if row.timestamp else None,
                    "confirmed": row.confirmed,
                    "fee_sat": row.fee_sat,
                    "size": row.size,
                    "weight": row.weight,
                    "total_input_sat": row.total_input_sat,
                    "total_output_sat": row.total_output_sat,
                    "source": row.source,
                }
                for row in rows
            ]
        )
    finally:
        session.close()


@app.route("/api/targets")
def api_targets():
    session = get_session()
    try:
        rows = session.query(TargetAddress).order_by(TargetAddress.created_at.desc()).all()
        return jsonify(
            [
                {
                    "address": row.address,
                    "label": row.label,
                    "asset": row.asset,
                    "enabled": row.enabled,
                    "last_checked_at": row.last_checked_at.isoformat() if row.last_checked_at else None,
                }
                for row in rows
            ]
        )
    finally:
        session.close()


@app.route("/api/alerts")
def api_alerts():
    session = get_session()
    try:
        rows = session.query(Alert).order_by(Alert.timestamp.desc()).limit(200).all()
        return jsonify(
            [
                {
                    "id": row.id,
                    "type": row.type,
                    "severity": row.severity,
                    "message": row.message,
                    "txid": row.txid,
                    "timestamp": row.timestamp.isoformat() if row.timestamp else None,
                    "triggered": row.triggered,
                }
                for row in rows
            ]
        )
    finally:
        session.close()


@app.route("/api/graph")
def api_graph():
    limit = min(int(request.args.get("limit", 200)), 1000)
    focus = request.args.get("address", "").strip() or None
    return jsonify(build_graph(limit=limit, focus_address=focus))


@app.route("/api/analytics")
def api_analytics():
    return jsonify(analyze_transactions(hours=int(request.args.get("hours", 24))))


def build_charts(df):
    if df.empty:
        return {"fee": None, "size": None, "volume": None}

    fee_fig = go.Figure()
    fee_fig.add_trace(go.Scatter(x=df["timestamp"], y=df["fee_sat"], mode="lines+markers", name="Fee"))
    fee_fig.update_layout(template="plotly_white", margin=dict(l=40, r=20, t=40, b=40), title="Fee Series")

    size_fig = go.Figure()
    size_fig.add_trace(go.Histogram(x=df["size"], name="Size"))
    size_fig.update_layout(template="plotly_white", margin=dict(l=40, r=20, t=40, b=40), title="Transaction Size Distribution")

    volume_fig = go.Figure()
    volume_fig.add_trace(go.Scatter(x=df["timestamp"], y=df["volume_btc"], mode="lines+markers", name="Volume"))
    volume_fig.update_layout(template="plotly_white", margin=dict(l=40, r=20, t=40, b=40), title="BTC Volume Series")

    encoder = plotly.utils.PlotlyJSONEncoder
    return {
        "fee": json.dumps(fee_fig, cls=encoder),
        "size": json.dumps(size_fig, cls=encoder),
        "volume": json.dumps(volume_fig, cls=encoder),
    }


if __name__ == "__main__":
    app.run(host=config.FLASK_HOST, port=config.FLASK_PORT, debug=True, use_reloader=False)
