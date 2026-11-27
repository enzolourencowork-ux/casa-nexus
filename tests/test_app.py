import importlib

import pytest


def carregar(monkeypatch, tmp_path, **env):
    monkeypatch.setenv("LOURENCO_DB", str(tmp_path / "a.db"))
    for k in ("LOURENCO_SENHA", "LOURENCO_PRODUCAO", "LOURENCO_SECRET"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import lourenco.app as mod
    return importlib.reload(mod)


def test_sem_senha_local_abre_direto(monkeypatch, tmp_path):
    c = carregar(monkeypatch, tmp_path).app.test_client()
    assert c.get("/").status_code == 200
    assert c.get("/api/painel").json["login"] is False


def test_login(monkeypatch, tmp_path):
    c = carregar(monkeypatch, tmp_path, LOURENCO_SENHA="segredo123").app.test_client()
    assert c.get("/").headers["Location"].endswith("/entrar")
    assert c.get("/api/painel").status_code == 401
    assert c.get("/manifest.webmanifest").status_code == 200
    assert c.get("/static/icons/apple-touch-icon.png").status_code == 200
    assert c.post("/entrar", data={"senha": "errada"}).headers["Location"].endswith("erro=senha")
    assert c.post("/entrar", data={"senha": "segredo123"}).headers["Location"].endswith("/")
    assert c.get("/api/painel").json["login"] is True
    c.post("/sair")
    assert c.get("/api/painel").status_code == 401


def test_bloqueio_apos_tentativas(monkeypatch, tmp_path):
    c = carregar(monkeypatch, tmp_path, LOURENCO_SENHA="segredo123").app.test_client()
    for _ in range(5):
        c.post("/entrar", data={"senha": "x"})
    r = c.post("/entrar", data={"senha": "segredo123"})
    assert r.headers["Location"].endswith("erro=bloqueado")


def test_producao_exige_config(monkeypatch, tmp_path):
    with pytest.raises(RuntimeError):
        carregar(monkeypatch, tmp_path, LOURENCO_PRODUCAO="1", LOURENCO_SENHA="segredo123")
