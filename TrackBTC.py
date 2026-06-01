#!/usr/bin/env python3
"""
BTC Mempool Monitor – Obsidian Markdown Generator
==================================================
Faz scraping da API pública do mempool.space para monitorar transações
Bitcoin em tempo real, gerando notas Markdown para cada transação e para
cada carteira (endereço), permitindo visualização de grafos no Obsidian.

Requisitos:
    pip install requests
Uso:
    python btc_mempool_monitor.py [--vault DIR] [--interval SEGUNDOS] [--limit N]
"""

import os
import sys
import json
import time
import hashlib
import logging
import argparse
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set

import requests

# ---------------------------------------------------------------------------
# Configurações
# ---------------------------------------------------------------------------
API_BASE = "https://mempool.space/api"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}
REQUEST_DELAY = 1.5          # segundos entre requisições individuais
CYCLE_DELAY = 0.5             # segundos entre ciclos de coleta
DEFAULT_LIMIT = 55           # quantas transações do mempool processar por ciclo
DEFAULT_VAULT = os.path.expanduser("~/btc-mempool-obsidian")

# Pastas dentro do vault
TX_DIR = "transacoes"
ADDR_DIR = "carteiras"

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

def sanitize_filename(name: str) -> str:
    """Remove caracteres inválidos para nomes de arquivo."""
    return "".join(c for c in name if c.isalnum() or c in ".-_")

def btc_to_satoshi(btc: float) -> int:
    """Converte BTC para satoshis (evita problemas de precisão)."""
    return round(btc * 100_000_000)

def satoshi_to_btc(satoshi: int) -> float:
    """Converte satoshis para BTC."""
    return satoshi / 100_000_000

# ---------------------------------------------------------------------------
# Lógica de Markdown
# ---------------------------------------------------------------------------
def generate_transaction_md(tx: dict) -> str:
    """Gera o conteúdo Markdown para uma transação."""
    txid = tx["txid"]
    fees = tx.get("fee", 0)
    size = tx.get("size", 0)
    weight = tx.get("weight", 0)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    confirmed = tx.get("status", {}).get("confirmed", False)

    # Valor total de entrada e saída (já vêm em satoshis)
    total_in = sum(inp.get("prevout", {}).get("value", 0) for inp in tx.get("vin", []))
    total_out = sum(out.get("value", 0) for out in tx.get("vout", []))

    # Coleta endereços únicos de entrada e saída
    inputs = []
    for inp in tx.get("vin", []):
        addr = inp.get("prevout", {}).get("scriptpubkey_address")
        if addr:
            inputs.append(addr)
    outputs = []
    for out in tx.get("vout", []):
        addr = out.get("scriptpubkey_address")
        if addr:
            outputs.append(addr)

    # Links para as notas das carteiras (formato Obsidian)
    input_links = "\n".join(
        f"- [[{ADDR_DIR}/{addr}]]" for addr in sorted(set(inputs))
    ) or "- Nenhuma"
    output_rows = []
    for out in tx.get("vout", []):
        addr = out.get("scriptpubkey_address")
        if addr:
            output_rows.append(f"- [[{ADDR_DIR}/{addr}]] ({out.get('value', 0)} sat)")
    output_links = "\n".join(output_rows) or "- Nenhuma"

    md = f"""---
txid: "{txid}"
timestamp: "{timestamp}"
confirmed: {str(confirmed).lower()}
fees_sat: {fees}
size: {size}
weight: {weight}
total_input_sat: {total_in}
total_output_sat: {total_out}
---

# Transação {txid[:8]}...{txid[-8:]}

| Campo | Valor |
|-------|-------|
| **Hash** | `{txid}` |
| **Data/Hora (UTC)** | {timestamp} |
| **Confirmada** | { "Sim" if confirmed else "Não (mempool)" } |
| **Taxa (sat)** | {fees} |
| **Tamanho** | {size} B |
| **Peso** | {weight} WU |
| **Total Entrada** | {satoshi_to_btc(total_in):.8f} BTC ({total_in} sat) |
| **Total Saída** | {satoshi_to_btc(total_out):.8f} BTC ({total_out} sat) |

## Entradas
{input_links}

## Saídas
{output_links}

---
*Nota gerada automaticamente pelo BTC Mempool Monitor*
"""
    return md

def generate_address_md(address: str, transactions: List[dict]) -> str:
    """Gera ou atualiza o conteúdo Markdown de uma carteira."""
    # Se já existir, o conteúdo anterior será carregado e mesclado.
    # Aqui geramos apenas a lista de transações conhecidas.
    tx_links = []
    for tx in transactions:
        txid = tx["txid"]
        # Determina o valor envolvido (enviado ou recebido)
        sent = sum(
            out.get("value", 0) for out in tx.get("vout", [])
            if out.get("scriptpubkey_address") != address
        )
        received = sum(
            out.get("value", 0) for out in tx.get("vout", [])
            if out.get("scriptpubkey_address") == address
        )
        direction = "🔴 Enviado" if sent > 0 else "🟢 Recebido"
        amount = received if received > 0 else sent
        tx_links.append(
            f"- [[{TX_DIR}/{txid}]] | {direction} | {satoshi_to_btc(amount):.8f} BTC"
        )

    md = f"""---
address: "{address}"
tags: [btc, address]
---

# Carteira {address[:8]}...{address[-8:]}

**Endereço:** `{address}`

## Transações conhecidas
{chr(10).join(tx_links) if tx_links else "- Nenhuma transação registrada ainda."}

---
*Nota gerada automaticamente pelo BTC Mempool Monitor*
"""
    return md

# ---------------------------------------------------------------------------
# Gerenciamento de arquivos
# ---------------------------------------------------------------------------
def update_note(base_dir: Path, subdir: str, filename: str, content: str):
    """Escreve (sobrescreve) uma nota Markdown."""
    dir_path = base_dir / subdir
    dir_path.mkdir(parents=True, exist_ok=True)
    filepath = dir_path / f"{filename}.md"
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    log.info("Nota atualizada: %s", filepath)

def append_to_address_md(base_dir: Path, address: str, tx_block: str):
    """Adiciona um bloco de transação ao final da nota da carteira."""
    dir_path = base_dir / ADDR_DIR
    dir_path.mkdir(parents=True, exist_ok=True)
    filepath = dir_path / f"{address}.md"
    if filepath.exists():
        with open(filepath, "a", encoding="utf-8") as f:
            f.write("\n" + tx_block)
    else:
        # Se não existir, cria com um cabeçalho mínimo
        new_content = generate_address_md(address, [])
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(new_content)
        # Depois anexa o bloco
        with open(filepath, "a", encoding="utf-8") as f:
            f.write("\n" + tx_block)

# ---------------------------------------------------------------------------
# Coleta de dados da API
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
# Processamento principal
# ---------------------------------------------------------------------------
def process_cycle(base_dir: Path, limit: int):
    """Executa um ciclo completo de coleta e geração de notas."""
    txids = get_mempool_txids(limit)
    if not txids:
        log.warning("Nenhum txid retornado do mempool. Possível erro ou mempool vazio.")
        return

    log.info("Coletados %d txids do mempool.", len(txids))

    for txid in txids:
        tx = get_transaction(txid)
        if tx is None:
            log.warning("Ignorando transação %s (sem dados).", txid)
            continue

        # 1. Cria/atualiza a nota da transação
        tx_content = generate_transaction_md(tx)
        update_note(base_dir, TX_DIR, txid, tx_content)

        # 2. Atualiza as notas das carteiras (endereços)
        addresses: Set[str] = set()
        for inp in tx.get("vin", []):
            addr = inp.get("prevout", {}).get("scriptpubkey_address")
            if addr:
                addresses.add(addr)
        for out in tx.get("vout", []):
            addr = out.get("scriptpubkey_address")
            if addr:
                addresses.add(addr)

        for addr in addresses:
            # Link para a transação (formato Obsidian)
            amount_str = ""
            # Tenta identificar o valor envolvido para essa carteira
            for out in tx.get("vout", []):
                if out.get("scriptpubkey_address") == addr:
                    amount_str = f" | {satoshi_to_btc(out['value']):.8f} BTC recebidos"
                    break
            else:
                # Se não está nas saídas, está nas entradas
                for inp in tx.get("vin", []):
                    if inp.get("prevout", {}).get("scriptpubkey_address") == addr:
                        amount_str = f" | {satoshi_to_btc(inp['prevout']['value']):.8f} BTC enviados"
                        break

            block = f"- [[{TX_DIR}/{txid}]]{amount_str}"
            append_to_address_md(base_dir, addr, block)

    log.info("Ciclo concluído: %d transações processadas.", len(txids))

# ---------------------------------------------------------------------------
# Ponto de entrada
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Monitora o mempool BTC e gera notas para o Obsidian."
    )
    parser.add_argument(
        "--vault",
        default=DEFAULT_VAULT,
        help=f"Diretório raiz do vault Obsidian (padrão: {DEFAULT_VAULT})",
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

    vault_path = Path(args.vault).expanduser().resolve()
    log.info("Vault Obsidian: %s", vault_path)
    log.info("Intervalo: %d s | Limite: %d tx/ciclo", args.interval, args.limit)
    log.info("Pressione Ctrl+C para interromper.\n")

    try:
        while True:
            process_cycle(vault_path, args.limit)
            log.info("Aguardando %d segundos para o próximo ciclo...\n", args.interval)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log.info("Monitoramento encerrado pelo usuário.")
        sys.exit(0)

if __name__ == "__main__":
    main()
