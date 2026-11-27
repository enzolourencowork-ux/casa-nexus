"""Armazenamento local (SQLite) das finanças do Lourenço.

Valores monetários são guardados em centavos (inteiros) para evitar
erros de arredondamento com float.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS transacoes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo        TEXT    NOT NULL CHECK (tipo IN ('receita', 'despesa')),
    valor_cent  INTEGER NOT NULL CHECK (valor_cent > 0),
    categoria   TEXT    NOT NULL,
    descricao   TEXT    NOT NULL DEFAULT '',
    data        TEXT    NOT NULL,          -- AAAA-MM-DD
    conta       TEXT    NOT NULL DEFAULT 'principal',
    criado_em   TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_transacoes_data ON transacoes (data);

CREATE TABLE IF NOT EXISTS orcamentos (
    categoria        TEXT PRIMARY KEY,
    limite_mensal_cent INTEGER NOT NULL CHECK (limite_mensal_cent > 0)
);

CREATE TABLE IF NOT EXISTS metas (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT    NOT NULL,
    alvo_cent     INTEGER NOT NULL CHECK (alvo_cent > 0),
    guardado_cent INTEGER NOT NULL DEFAULT 0,
    prazo         TEXT,                     -- AAAA-MM-DD ou NULL
    criado_em     TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""


def para_centavos(valor: float) -> int:
    return int(round(float(valor) * 100))


def para_reais(cent: int) -> float:
    return round(cent / 100, 2)


def _validar_data(texto: str) -> str:
    return date.fromisoformat(texto).isoformat()


def _intervalo_mes(mes: str) -> tuple[str, str]:
    """'2026-11' -> ('2026-11-01', '2026-11-30')."""
    ano, m = (int(x) for x in mes.split("-"))
    inicio = date(ano, m, 1)
    fim = date(ano + (m == 12), (m % 12) + 1, 1)
    return inicio.isoformat(), date.fromordinal(fim.toordinal() - 1).isoformat()


class Financas:
    def __init__(self, caminho: str | Path):
        self.caminho = str(caminho)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.caminho)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------ transações
    def registrar_transacao(self, tipo, valor, categoria, descricao="", data=None, conta=None) -> dict:
        if tipo not in ("receita", "despesa"):
            raise ValueError("tipo deve ser 'receita' ou 'despesa'")
        cent = para_centavos(valor)
        if cent <= 0:
            raise ValueError("valor deve ser maior que zero")
        data = _validar_data(data) if data else date.today().isoformat()
        categoria = categoria.strip().lower()
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO transacoes (tipo, valor_cent, categoria, descricao, data, conta) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tipo, cent, categoria, descricao or "", data, (conta or "principal").strip().lower()),
            )
            novo_id = cur.lastrowid
        return self.obter_transacao(novo_id)

    def obter_transacao(self, id_: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM transacoes WHERE id = ?", (id_,)).fetchone()
        return self._tx(row) if row else None

    def listar_transacoes(self, data_inicio=None, data_fim=None, categoria=None, tipo=None, busca=None, limite=50) -> list[dict]:
        sql, args = "SELECT * FROM transacoes WHERE 1=1", []
        if data_inicio:
            sql += " AND data >= ?"; args.append(_validar_data(data_inicio))
        if data_fim:
            sql += " AND data <= ?"; args.append(_validar_data(data_fim))
        if categoria:
            sql += " AND categoria = ?"; args.append(categoria.strip().lower())
        if tipo:
            sql += " AND tipo = ?"; args.append(tipo)
        if busca:
            sql += " AND descricao LIKE ?"; args.append(f"%{busca}%")
        sql += " ORDER BY data DESC, id DESC LIMIT ?"
        args.append(max(1, min(int(limite or 50), 500)))
        with self._conn() as c:
            return [self._tx(r) for r in c.execute(sql, args)]

    def editar_transacao(self, id_: int, **campos) -> dict:
        atual = self.obter_transacao(id_)
        if not atual:
            raise ValueError(f"transação {id_} não encontrada")
        sets, args = [], []
        for chave, valor in campos.items():
            if valor is None:
                continue
            if chave == "valor":
                cent = para_centavos(valor)
                if cent <= 0:
                    raise ValueError("valor deve ser maior que zero")
                sets.append("valor_cent = ?"); args.append(cent)
            elif chave == "data":
                sets.append("data = ?"); args.append(_validar_data(valor))
            elif chave == "tipo":
                if valor not in ("receita", "despesa"):
                    raise ValueError("tipo deve ser 'receita' ou 'despesa'")
                sets.append("tipo = ?"); args.append(valor)
            elif chave in ("categoria", "conta"):
                sets.append(f"{chave} = ?"); args.append(valor.strip().lower())
            elif chave == "descricao":
                sets.append("descricao = ?"); args.append(valor)
            else:
                raise ValueError(f"campo desconhecido: {chave}")
        if sets:
            with self._conn() as c:
                c.execute(f"UPDATE transacoes SET {', '.join(sets)} WHERE id = ?", (*args, id_))
        return self.obter_transacao(id_)

    def excluir_transacao(self, id_: int) -> dict:
        atual = self.obter_transacao(id_)
        if not atual:
            raise ValueError(f"transação {id_} não encontrada")
        with self._conn() as c:
            c.execute("DELETE FROM transacoes WHERE id = ?", (id_,))
        return atual

    # ------------------------------------------------------------- relatórios
    def resumo(self, data_inicio: str, data_fim: str) -> dict:
        di, df = _validar_data(data_inicio), _validar_data(data_fim)
        with self._conn() as c:
            totais = {r["tipo"]: r["t"] for r in c.execute(
                "SELECT tipo, SUM(valor_cent) t FROM transacoes WHERE data BETWEEN ? AND ? GROUP BY tipo", (di, df))}
            por_cat = c.execute(
                "SELECT categoria, SUM(valor_cent) t, COUNT(*) n FROM transacoes "
                "WHERE tipo = 'despesa' AND data BETWEEN ? AND ? GROUP BY categoria ORDER BY t DESC", (di, df)).fetchall()
            por_conta = c.execute(
                "SELECT conta, SUM(CASE WHEN tipo='receita' THEN valor_cent ELSE -valor_cent END) s "
                "FROM transacoes GROUP BY conta ORDER BY conta").fetchall()
        receitas, despesas = totais.get("receita", 0), totais.get("despesa", 0)
        return {
            "periodo": {"inicio": di, "fim": df},
            "receitas": para_reais(receitas),
            "despesas": para_reais(despesas),
            "saldo_periodo": para_reais(receitas - despesas),
            "taxa_poupanca_pct": round((receitas - despesas) / receitas * 100, 1) if receitas else None,
            "despesas_por_categoria": [
                {"categoria": r["categoria"], "total": para_reais(r["t"]), "qtd": r["n"],
                 "pct": round(r["t"] / despesas * 100, 1) if despesas else 0}
                for r in por_cat
            ],
            "saldo_atual_por_conta": [{"conta": r["conta"], "saldo": para_reais(r["s"])} for r in por_conta],
        }

    def resumo_mes(self, mes: str | None = None) -> dict:
        mes = mes or date.today().strftime("%Y-%m")
        return self.resumo(*_intervalo_mes(mes))

    # -------------------------------------------------------------- orçamentos
    def definir_orcamento(self, categoria: str, limite_mensal: float) -> dict:
        categoria = categoria.strip().lower()
        cent = para_centavos(limite_mensal)
        with self._conn() as c:
            if cent <= 0:
                c.execute("DELETE FROM orcamentos WHERE categoria = ?", (categoria,))
                return {"categoria": categoria, "removido": True}
            c.execute(
                "INSERT INTO orcamentos (categoria, limite_mensal_cent) VALUES (?, ?) "
                "ON CONFLICT(categoria) DO UPDATE SET limite_mensal_cent = excluded.limite_mensal_cent",
                (categoria, cent))
        return {"categoria": categoria, "limite_mensal": para_reais(cent)}

    def status_orcamentos(self, mes: str | None = None) -> dict:
        mes = mes or date.today().strftime("%Y-%m")
        di, df = _intervalo_mes(mes)
        with self._conn() as c:
            rows = c.execute(
                "SELECT o.categoria, o.limite_mensal_cent lim, "
                "COALESCE((SELECT SUM(valor_cent) FROM transacoes t WHERE t.categoria = o.categoria "
                "AND t.tipo = 'despesa' AND t.data BETWEEN ? AND ?), 0) gasto "
                "FROM orcamentos o ORDER BY o.categoria", (di, df)).fetchall()
        itens = []
        for r in rows:
            uso = r["gasto"] / r["lim"] * 100
            itens.append({
                "categoria": r["categoria"], "limite": para_reais(r["lim"]), "gasto": para_reais(r["gasto"]),
                "restante": para_reais(r["lim"] - r["gasto"]), "uso_pct": round(uso, 1),
                "situacao": "estourado" if uso > 100 else "atencao" if uso >= 80 else "ok",
            })
        return {"mes": mes, "orcamentos": itens}

    # ------------------------------------------------------------------- metas
    def criar_meta(self, nome: str, valor_alvo: float, prazo: str | None = None, ja_guardado: float = 0) -> dict:
        alvo = para_centavos(valor_alvo)
        if alvo <= 0:
            raise ValueError("valor_alvo deve ser maior que zero")
        with self._conn() as c:
            cur = c.execute("INSERT INTO metas (nome, alvo_cent, guardado_cent, prazo) VALUES (?, ?, ?, ?)",
                            (nome.strip(), alvo, max(0, para_centavos(ja_guardado or 0)),
                             _validar_data(prazo) if prazo else None))
            novo = cur.lastrowid
        return next(m for m in self.listar_metas() if m["id"] == novo)

    def movimentar_meta(self, id_: int, valor: float) -> dict:
        """Valor positivo guarda dinheiro na meta; negativo retira."""
        with self._conn() as c:
            row = c.execute("SELECT guardado_cent FROM metas WHERE id = ?", (id_,)).fetchone()
            if not row:
                raise ValueError(f"meta {id_} não encontrada")
            novo = row["guardado_cent"] + para_centavos(valor)
            if novo < 0:
                raise ValueError("a meta não tem saldo suficiente para essa retirada")
            c.execute("UPDATE metas SET guardado_cent = ? WHERE id = ?", (novo, id_))
        return next(m for m in self.listar_metas() if m["id"] == id_)

    def excluir_meta(self, id_: int) -> dict:
        meta = next((m for m in self.listar_metas() if m["id"] == id_), None)
        if not meta:
            raise ValueError(f"meta {id_} não encontrada")
        with self._conn() as c:
            c.execute("DELETE FROM metas WHERE id = ?", (id_,))
        return meta

    def listar_metas(self) -> list[dict]:
        hoje = date.today()
        with self._conn() as c:
            rows = c.execute("SELECT * FROM metas ORDER BY id").fetchall()
        metas = []
        for r in rows:
            falta = max(0, r["alvo_cent"] - r["guardado_cent"])
            meta = {
                "id": r["id"], "nome": r["nome"], "alvo": para_reais(r["alvo_cent"]),
                "guardado": para_reais(r["guardado_cent"]), "falta": para_reais(falta),
                "progresso_pct": round(r["guardado_cent"] / r["alvo_cent"] * 100, 1), "prazo": r["prazo"],
            }
            if r["prazo"] and falta:
                p = date.fromisoformat(r["prazo"])
                meses = (p.year - hoje.year) * 12 + (p.month - hoje.month)
                meta["meses_restantes"] = meses
                meta["guardar_por_mes"] = para_reais(falta // meses) if meses > 0 else para_reais(falta)
            metas.append(meta)
        return metas

    # ----------------------------------------------------------------- helpers
    @staticmethod
    def _tx(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "tipo": row["tipo"], "valor": para_reais(row["valor_cent"]),
            "categoria": row["categoria"], "descricao": row["descricao"], "data": row["data"], "conta": row["conta"],
        }
