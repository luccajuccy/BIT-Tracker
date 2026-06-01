# Architecture

BIT Tracker is organized as a local-first monitoring system. The application separates user interface, ingestion, persistence, analytics, and note generation so the codebase remains maintainable as new assets are added.

## Logical Components

- `app.py`: Flask application factory surface, route handlers, rendered pages, forms, and JSON endpoints.
- `services.py`: business services for mempool ingestion, provider access, Obsidian Markdown generation, alert evaluation, analytics, and graph assembly.
- `database.py`: SQLAlchemy models and SQLite bootstrap.
- `templates/`: Jinja2 server-rendered pages.
- `static/`: local CSS and JavaScript, including the transaction relationship graph.
- `docs/`: operational and security documentation.

## Data Flow

```mermaid
sequenceDiagram
    participant Operator
    participant UI as Flask UI
    participant Listener as ListeningManager
    participant Provider as BitcoinMempoolProvider
    participant API as mempool.space
    participant DB as SQLite
    participant Vault as Obsidian Vault

    Operator->>UI: Start listening or refresh target
    UI->>Listener: Run cycle
    Listener->>Provider: Request txids / address txs
    Provider->>API: HTTPS GET
    API-->>Provider: Transaction JSON
    Provider-->>Listener: Normalized payload
    Listener->>DB: Store transaction and address relations
    Listener->>Vault: Write transaction and address Markdown
    Listener->>DB: Evaluate alert rules
    Operator->>UI: Open dashboard, analytics, graph
    UI->>DB: Query stored data
    DB-->>UI: Transactions, alerts, graph edges
```

## Relationship Model

Transactions are stored once in `transactions`. Inputs and outputs are kept as child records. `address_transactions` is optimized for address-centric exploration and graph rendering.

```mermaid
erDiagram
    TRANSACTIONS ||--o{ TRANSACTION_INPUTS : has
    TRANSACTIONS ||--o{ TRANSACTION_OUTPUTS : has
    TARGET_ADDRESSES ||--o{ ADDRESS_TRANSACTIONS : monitors
    ALERT_RULES ||--o{ ALERTS : triggers

    TRANSACTIONS {
        string txid
        datetime timestamp
        boolean confirmed
        integer fee_sat
        integer total_output_sat
        string source
    }

    ADDRESS_TRANSACTIONS {
        string address
        string txid
        string direction
        integer value_sat
        boolean confirmed
    }

    TARGET_ADDRESSES {
        string address
        string label
        string asset
        boolean enabled
    }

    ALERT_RULES {
        string name
        string metric
        string operator
        float threshold
    }
```

## Asset Extension Strategy

Bitcoin support is implemented by `BitcoinMempoolProvider`. To add another asset:

1. Create a provider with the same public methods: `mempool_txids`, `transaction`, and `address_transactions`.
2. Normalize provider responses into the transaction shape consumed by `store_transaction`.
3. Set `asset` consistently in target and address relation records.
4. Add asset-specific Markdown generation only when the standard transaction/address note model is insufficient.
5. Add dashboard filters once multiple assets are active.

## Scaling Strategy

- Local workstation: SQLite and in-process listener.
- Team demo or internal pilot: SQLite with scheduled manual cycles and a controlled vault path.
- Production-grade deployment: PostgreSQL, a dedicated ingestion worker, WSGI server, reverse proxy, structured logs, and retention policies.
