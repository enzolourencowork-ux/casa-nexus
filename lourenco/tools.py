"""Ferramentas que o Lourenço pode usar, e o despachante que as executa."""

from __future__ import annotations

import json

from .db import Financas

STR_OPT = {"type": ["string", "null"]}
DATA_OPT = {"type": ["string", "null"], "description": "Data AAAA-MM-DD, ou null."}
MES_OPT = {"type": ["string", "null"], "description": "Mês AAAA-MM; null para o mês atual."}
TIPO = {"type": "string", "enum": ["receita", "despesa"]}


def _tool(name: str, description: str, props: dict) -> dict:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        },
    }


TOOLS = [
    _tool(
        "registrar_transacao",
        "Registra uma receita ou despesa. Use uma categoria curta em minúsculas "
        "(ex.: mercado, transporte, moradia, lazer, saude, salario). Para datas como "
        "'ontem' calcule a data a partir da data de hoje informada na conversa.",
        {
            "tipo": TIPO,
            "valor": {"type": "number", "description": "Valor positivo em reais."},
            "categoria": {"type": "string"},
            "descricao": {"type": "string"},
            "data": DATA_OPT | {"description": "Data AAAA-MM-DD; null para hoje."},
            "conta": STR_OPT | {"description": "Conta/carteira (ex.: nubank, dinheiro); null para 'principal'."},
        },
    ),
    _tool(
        "listar_transacoes",
        "Lista transações com filtros opcionais, das mais recentes para as mais antigas.",
        {
            "data_inicio": DATA_OPT,
            "data_fim": DATA_OPT,
            "categoria": STR_OPT,
            "tipo": STR_OPT | {"description": "receita ou despesa; null para ambos/sem mudança."},
            "busca": STR_OPT | {"description": "Texto a procurar na descrição."},
            "limite": {"type": ["integer", "null"], "description": "Máximo de itens (padrão 50)."},
        },
    ),
    _tool(
        "editar_transacao",
        "Altera campos de uma transação existente. Passe null nos campos que não mudam.",
        {
            "id": {"type": "integer"},
            "tipo": STR_OPT | {"description": "receita ou despesa; null para ambos/sem mudança."},
            "valor": {"type": ["number", "null"]},
            "categoria": STR_OPT,
            "descricao": STR_OPT,
            "data": DATA_OPT,
            "conta": STR_OPT,
        },
    ),
    _tool(
        "excluir_transacao",
        "Exclui uma transação pelo id. Só use quando o usuário pedir claramente.",
        {"id": {"type": "integer"}},
    ),
    _tool(
        "resumo_financeiro",
        "Resumo de um período: receitas, despesas, saldo, taxa de poupança, gastos por "
        "categoria e saldo atual de cada conta. Informe um mês OU um intervalo de datas.",
        {
            "mes": MES_OPT,
            "data_inicio": DATA_OPT,
            "data_fim": DATA_OPT,
        },
    ),
    _tool(
        "definir_orcamento",
        "Define (ou atualiza) o limite mensal de gastos de uma categoria. Valor 0 remove o orçamento.",
        {"categoria": {"type": "string"}, "limite_mensal": {"type": "number"}},
    ),
    _tool(
        "status_orcamentos",
        "Mostra quanto foi gasto de cada orçamento no mês e a situação (ok, atencao, estourado).",
        {"mes": MES_OPT},
    ),
    _tool(
        "criar_meta",
        "Cria uma meta de economia (ex.: reserva de emergência, viagem).",
        {
            "nome": {"type": "string"},
            "valor_alvo": {"type": "number"},
            "prazo": DATA_OPT,
            "ja_guardado": {"type": ["number", "null"], "description": "Quanto já está guardado; null para 0."},
        },
    ),
    _tool(
        "movimentar_meta",
        "Guarda (valor positivo) ou retira (valor negativo) dinheiro de uma meta.",
        {"id": {"type": "integer"}, "valor": {"type": "number"}},
    ),
    _tool("listar_metas", "Lista as metas com progresso e quanto guardar por mês.", {}),
    _tool(
        "excluir_meta",
        "Exclui uma meta pelo id. Só use quando o usuário pedir claramente.",
        {"id": {"type": "integer"}},
    ),
]


def executar(fin: Financas, nome: str, entrada: dict) -> str:
    """Executa uma ferramenta e devolve o resultado em JSON. Erros sobem como ValueError."""
    e = {k: v for k, v in entrada.items() if v is not None}
    if nome == "registrar_transacao":
        r = fin.registrar_transacao(**e)
    elif nome == "listar_transacoes":
        r = fin.listar_transacoes(**e)
    elif nome == "editar_transacao":
        r = fin.editar_transacao(e.pop("id"), **e)
    elif nome == "excluir_transacao":
        r = {"excluida": fin.excluir_transacao(e["id"])}
    elif nome == "resumo_financeiro":
        if e.get("data_inicio") and e.get("data_fim"):
            r = fin.resumo(e["data_inicio"], e["data_fim"])
        else:
            r = fin.resumo_mes(e.get("mes"))
    elif nome == "definir_orcamento":
        r = fin.definir_orcamento(**e)
    elif nome == "status_orcamentos":
        r = fin.status_orcamentos(e.get("mes"))
    elif nome == "criar_meta":
        r = fin.criar_meta(**e)
    elif nome == "movimentar_meta":
        r = fin.movimentar_meta(e["id"], e["valor"])
    elif nome == "listar_metas":
        r = fin.listar_metas()
    elif nome == "excluir_meta":
        r = {"excluida": fin.excluir_meta(e["id"])}
    else:
        raise ValueError(f"ferramenta desconhecida: {nome}")
    return json.dumps(r, ensure_ascii=False)
