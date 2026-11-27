import json
from datetime import date
from types import SimpleNamespace as NS

import pytest

from lourenco.agent import Lourenco
from lourenco.db import Financas
from lourenco.tools import TOOLS, executar


@pytest.fixture
def fin(tmp_path):
    return Financas(tmp_path / "t.db")


def test_transacoes_e_resumo(fin):
    fin.registrar_transacao("receita", 5000, "Salario", "salário", "2026-11-05")
    fin.registrar_transacao("despesa", 87.5, "mercado", "pão de açúcar", "2026-11-10", "nubank")
    fin.registrar_transacao("despesa", 0.1 + 0.2, "mercado", "bala", "2026-11-11")
    fin.registrar_transacao("despesa", 100, "lazer", "fora do mês", "2026-10-30")
    r = fin.resumo_mes("2026-11")
    assert r["receitas"] == 5000 and r["despesas"] == 87.8
    assert r["saldo_periodo"] == 4912.2
    assert r["despesas_por_categoria"][0]["categoria"] == "mercado"
    contas = {c["conta"]: c["saldo"] for c in r["saldo_atual_por_conta"]}
    assert contas == {"principal": 4899.7, "nubank": -87.5}


def test_validacoes(fin):
    with pytest.raises(ValueError):
        fin.registrar_transacao("despesa", 0, "x")
    with pytest.raises(ValueError):
        fin.registrar_transacao("gasto", 10, "x")
    with pytest.raises(ValueError):
        fin.registrar_transacao("despesa", 10, "x", data="31/12/2026")
    with pytest.raises(ValueError):
        fin.excluir_transacao(999)


def test_editar_e_excluir(fin):
    t = fin.registrar_transacao("despesa", 10, "mercado")
    t2 = fin.editar_transacao(t["id"], valor=12.34, categoria="Padaria", descricao=None)
    assert t2["valor"] == 12.34 and t2["categoria"] == "padaria"
    fin.excluir_transacao(t["id"])
    assert fin.listar_transacoes() == []


def test_orcamento(fin):
    mes = date.today().strftime("%Y-%m")
    fin.definir_orcamento("Mercado", 100)
    fin.registrar_transacao("despesa", 85, "mercado")
    s = fin.status_orcamentos(mes)["orcamentos"][0]
    assert s["situacao"] == "atencao" and s["restante"] == 15
    fin.registrar_transacao("despesa", 20, "mercado")
    assert fin.status_orcamentos(mes)["orcamentos"][0]["situacao"] == "estourado"
    fin.definir_orcamento("mercado", 0)
    assert fin.status_orcamentos(mes)["orcamentos"] == []


def test_metas(fin):
    m = fin.criar_meta("Viagem", 1000, None, 100)
    assert m["progresso_pct"] == 10
    m = fin.movimentar_meta(m["id"], 400)
    assert m["guardado"] == 500
    with pytest.raises(ValueError):
        fin.movimentar_meta(m["id"], -600)


def test_schemas_strict():
    for t in TOOLS:
        s = t["input_schema"]
        assert t["strict"] and s["additionalProperties"] is False
        assert set(s["required"]) == set(s["properties"])


def test_executar_ignora_nulls(fin):
    out = json.loads(executar(fin, "registrar_transacao", {
        "tipo": "despesa", "valor": 45, "categoria": "transporte", "descricao": "uber",
        "data": None, "conta": None}))
    assert out["data"] == date.today().isoformat() and out["conta"] == "principal"
    assert json.loads(executar(fin, "resumo_financeiro", {"mes": None, "data_inicio": None, "data_fim": None}))["despesas"] == 45


class FakeClient:
    """Imita client.beta.messages.create devolvendo respostas pré-definidas."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.chamadas.append(kw)
        return self.respostas.pop(0)


def test_loop_do_agente(fin):
    uso = NS(type="tool_use", id="tu_1", name="registrar_transacao", input={
        "tipo": "despesa", "valor": 87.5, "categoria": "mercado", "descricao": "mercado",
        "data": None, "conta": None})
    ruim = NS(type="tool_use", id="tu_2", name="excluir_transacao", input={"id": 999})
    client = FakeClient([
        NS(stop_reason="tool_use", content=[uso, ruim]),
        NS(stop_reason="end_turn", content=[NS(type="text", text="Anotado: R$ 87,50 em mercado.")]),
    ])
    ag = Lourenco(fin, client)
    r = ag.conversar("gastei 87,50 no mercado")
    assert r["resposta"].startswith("Anotado") and r["acoes"] == ["registrar_transacao", "excluir_transacao"]
    assert fin.listar_transacoes()[0]["valor"] == 87.5
    resultados = ag.messages[2]["content"]
    assert len(resultados) == 2 and resultados[1]["is_error"] is True
    kw = client.chamadas[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert "thinking" not in kw


def test_erro_da_api_desfaz_historico(fin):
    class Quebra(FakeClient):
        def _create(self, **kw):
            raise RuntimeError("falhou")
    ag = Lourenco(fin, Quebra([]))
    with pytest.raises(RuntimeError):
        ag.conversar("oi")
    assert ag.messages == []
