"""Servidor web do Lourenço: `python -m lourenco.app` e abra http://localhost:5000"""

from __future__ import annotations

import logging
import os
import secrets
import threading
from pathlib import Path

import anthropic
from flask import Flask, jsonify, request, send_from_directory, session

from .agent import Lourenco
from .db import Financas

BASE = Path(__file__).resolve().parent
DB_PATH = os.environ.get("LOURENCO_DB", str(BASE.parent / "lourenco.db"))

app = Flask(__name__, static_folder=str(BASE / "static"))
app.secret_key = os.environ.get("LOURENCO_SECRET") or secrets.token_hex(32)

financas = Financas(DB_PATH)
_conversas: dict[str, Lourenco] = {}
_locks: dict[str, threading.Lock] = {}
_global = threading.Lock()
_client: anthropic.Anthropic | None = None


def _conversa() -> tuple[Lourenco, threading.Lock]:
    global _client
    sid = session.setdefault("sid", secrets.token_hex(16))
    with _global:
        if sid not in _conversas:
            _client = _client or anthropic.Anthropic()
            _conversas[sid] = Lourenco(financas, _client)
            _locks[sid] = threading.Lock()
        return _conversas[sid], _locks[sid]


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/chat")
def chat():
    texto = (request.get_json(silent=True) or {}).get("mensagem", "").strip()
    if not texto:
        return jsonify(erro="Mensagem vazia."), 400
    try:
        agente, lock = _conversa()
        with lock:
            return jsonify(agente.conversar(texto))
    except anthropic.AuthenticationError:
        return jsonify(erro="Chave da API inválida. Configure ANTHROPIC_API_KEY."), 500
    except anthropic.RateLimitError:
        return jsonify(erro="Muitas requisições agora. Tente de novo em instantes."), 429
    except anthropic.APIConnectionError:
        return jsonify(erro="Sem conexão com a API do Claude."), 502
    except anthropic.APIStatusError as e:
        app.logger.error("Erro da API (%s): %s", e.status_code, e.message)
        return jsonify(erro=f"Erro da API do Claude ({e.status_code})."), 502
    except (anthropic.AnthropicError, TypeError) as e:  # TypeError: credenciais ausentes
        app.logger.exception("Erro do cliente: %s", e)
        return jsonify(erro="Não encontrei credenciais da API. Configure ANTHROPIC_API_KEY."), 500


@app.post("/api/nova-conversa")
def nova_conversa():
    sid = session.pop("sid", None)
    with _global:
        _conversas.pop(sid, None)
        _locks.pop(sid, None)
    return jsonify(ok=True)


@app.get("/api/painel")
def painel():
    return jsonify(
        resumo=financas.resumo_mes(),
        orcamentos=financas.status_orcamentos()["orcamentos"],
        metas=financas.listar_metas(),
        recentes=financas.listar_transacoes(limite=8),
    )


def main():
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("LOURENCO_HOST", "127.0.0.1")
    port = int(os.environ.get("LOURENCO_PORT", "5000"))
    print(f"Lourenço está no ar: http://{host}:{port}")
    app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
