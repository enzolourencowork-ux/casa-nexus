"""Servidor web do Lourenço.

Local:     python -m lourenco.app   (abre em http://127.0.0.1:5000)
Produção:  gunicorn -w 1 --threads 8 -t 300 lourenco.app:app
           (um único worker: as conversas ficam na memória do processo)
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets
import threading
import time
from datetime import timedelta
from pathlib import Path

import anthropic
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix

from .agent import Lourenco
from .db import Financas

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
DB_PATH = os.environ.get("LOURENCO_DB", str(BASE.parent / "lourenco.db"))
SENHA = os.environ.get("LOURENCO_SENHA", "")
PRODUCAO = os.environ.get("LOURENCO_PRODUCAO") == "1"

if PRODUCAO and (not SENHA or not os.environ.get("LOURENCO_SECRET")):
    raise RuntimeError("Em produção defina LOURENCO_SENHA e LOURENCO_SECRET.")
if PRODUCAO and len(SENHA) < 8:
    raise RuntimeError("LOURENCO_SENHA precisa ter pelo menos 8 caracteres.")

app = Flask(__name__, static_folder=str(STATIC), static_url_path="/static")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)  # atrás do proxy HTTPS da nuvem
app.secret_key = os.environ.get("LOURENCO_SECRET") or secrets.token_hex(32)
app.config.update(
    PERMANENT_SESSION_LIFETIME=timedelta(days=90),  # não pedir senha toda hora no iPhone
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=PRODUCAO or os.environ.get("LOURENCO_HTTPS") == "1",
)

Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
financas = Financas(DB_PATH)
_conversas: dict[str, Lourenco] = {}
_locks: dict[str, threading.Lock] = {}
_global = threading.Lock()
_client: anthropic.Anthropic | None = None

# ------------------------------------------------------------------ login
_falhas: dict[str, list[float]] = {}
MAX_FALHAS, JANELA = 5, 15 * 60


def _bloqueado(ip: str) -> bool:
    agora = time.time()
    _falhas[ip] = [t for t in _falhas.get(ip, []) if agora - t < JANELA]
    return len(_falhas[ip]) >= MAX_FALHAS


def _logado() -> bool:
    return not SENHA or session.get("auth") is True


PUBLICAS = {"/entrar", "/manifest.webmanifest", "/saude"}


@app.before_request
def exigir_login():
    if request.path in PUBLICAS or request.path.startswith("/static/") or _logado():
        return None
    if request.path.startswith("/api/"):
        return jsonify(erro="Sessão expirada. Entre de novo.", login=True), 401
    return redirect("/entrar")


@app.after_request
def cabecalhos(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if request.path.startswith("/api/") or request.path in ("/", "/entrar"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/entrar")
def pagina_login():
    if _logado():
        return redirect("/")
    return send_from_directory(STATIC, "entrar.html")


@app.post("/entrar")
def entrar():
    ip = request.remote_addr or "?"
    if _bloqueado(ip):
        return redirect("/entrar?erro=bloqueado")
    senha = request.form.get("senha", "")
    if SENHA and hmac.compare_digest(senha.encode(), SENHA.encode()):
        _falhas.pop(ip, None)
        session.clear()
        session.permanent = True
        session["auth"] = True
        return redirect("/")
    _falhas.setdefault(ip, []).append(time.time())
    return redirect("/entrar?erro=senha")


@app.post("/sair")
def sair():
    _encerrar_conversa()
    session.clear()
    return redirect("/entrar" if SENHA else "/")


# ------------------------------------------------------------------ páginas
@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return send_from_directory(STATIC, "manifest.webmanifest", mimetype="application/manifest+json")


@app.get("/saude")
def saude():
    return jsonify(ok=True)


# ---------------------------------------------------------------------- API
def _conversa() -> tuple[Lourenco, threading.Lock]:
    global _client
    sid = session.setdefault("sid", secrets.token_hex(16))
    with _global:
        if sid not in _conversas:
            _client = _client or anthropic.Anthropic()
            _conversas[sid] = Lourenco(financas, _client)
            _locks[sid] = threading.Lock()
        return _conversas[sid], _locks[sid]


def _encerrar_conversa():
    sid = session.pop("sid", None)
    with _global:
        _conversas.pop(sid, None)
        _locks.pop(sid, None)


@app.post("/api/chat")
def chat():
    texto = (request.get_json(silent=True) or {}).get("mensagem", "").strip()
    if not texto:
        return jsonify(erro="Mensagem vazia."), 400
    if len(texto) > 4000:
        return jsonify(erro="Mensagem longa demais."), 400
    try:
        agente, lock = _conversa()
        if not lock.acquire(timeout=1):
            return jsonify(erro="Ainda estou respondendo a mensagem anterior."), 409
        try:
            return jsonify(agente.conversar(texto))
        finally:
            lock.release()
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
    _encerrar_conversa()
    return jsonify(ok=True)


@app.get("/api/painel")
def painel():
    return jsonify(
        resumo=financas.resumo_mes(),
        orcamentos=financas.status_orcamentos()["orcamentos"],
        metas=financas.listar_metas(),
        recentes=financas.listar_transacoes(limite=8),
        login=bool(SENHA),
    )


def main():
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("LOURENCO_HOST", "127.0.0.1")
    port = int(os.environ.get("LOURENCO_PORT", "5000"))
    if host not in ("127.0.0.1", "localhost") and not SENHA:
        raise SystemExit("Para abrir o Lourenço na rede, defina LOURENCO_SENHA.")
    print(f"Lourenço está no ar: http://{host}:{port}")
    app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
