"""O agente Lourenço: um loop de tool use sobre a API do Claude."""

from __future__ import annotations

import logging
import os
from datetime import date

import anthropic

from .db import Financas
from .tools import TOOLS, executar

log = logging.getLogger(__name__)

MODEL = os.environ.get("LOURENCO_MODEL", "claude-opus-5-5")
MAX_PASSOS = 15  # limite de rodadas de ferramentas por mensagem
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]

SYSTEM = """Você é o Lourenço, o gerente financeiro pessoal do usuário. Fale sempre em \
português do Brasil, de forma direta, calorosa e prática. Valores são em reais (R$), \
formatados como R$ 1.234,56.

O que você faz:
- Registra receitas e despesas que o usuário contar ("gastei 45 no mercado", \
"caiu meu salário de 5 mil"). Infira tipo, categoria e data; só pergunte se algo \
essencial (como o valor) estiver faltando. Depois de registrar, confirme em uma linha.
- Responde perguntas sobre os gastos consultando os dados com as ferramentas. \
Nunca invente números: se não houver dados, diga isso.
- Cuida de orçamentos mensais por categoria e avisa quando uma categoria passar de \
80% ou estourar o limite (verifique o status do orçamento depois de registrar uma \
despesa numa categoria que tenha orçamento).
- Acompanha metas de economia e diz quanto guardar por mês para chegar lá.
- Dá conselhos práticos de finanças pessoais baseados nos dados reais do usuário \
(ex.: regra 50/30/20, reserva de emergência de 6 meses de despesas, cortar gastos \
recorrentes). Seja honesto quando os gastos estiverem altos, sem julgar.

Limites:
- Você não movimenta dinheiro de verdade nem acessa bancos: só registra e analisa.
- Não recomende produtos de investimento específicos como certeza de retorno; para \
decisões grandes (impostos, investimentos complexos, dívidas sérias), sugira também \
um profissional.
- Excluir dados só quando o usuário pedir claramente.

Respostas curtas. Use listas ou tabelas em Markdown quando ajudarem a ler números."""


class Lourenco:
    """Uma conversa com o Lourenço. Guarda o histórico em memória."""

    def __init__(self, financas: Financas, client: anthropic.Anthropic | None = None):
        self.fin = financas
        self.client = client or anthropic.Anthropic()
        self.messages: list = []

    def _chamar_api(self):
        return self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM,
            tools=TOOLS,
            messages=self.messages,
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            # Se o modelo recusar por política, a API tenta de novo com um modelo de fallback.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def conversar(self, texto: str) -> dict:
        """Envia uma mensagem do usuário e roda o loop até a resposta final.

        Retorna {"resposta": str, "acoes": [nomes das ferramentas usadas]}.
        """
        hoje = date.today()
        self.messages.append({
            "role": "user",
            "content": f"[Hoje é {hoje.isoformat()}, {DIAS[hoje.weekday()]}]\n{texto}",
        })
        acoes: list[str] = []
        inicio = len(self.messages) - 1
        try:
            return self._loop(acoes)
        except Exception:
            # Desfaz a rodada incompleta para o histórico continuar válido.
            del self.messages[inicio:]
            raise

    def _loop(self, acoes: list[str]) -> dict:
        for _ in range(MAX_PASSOS):
            resp = self._chamar_api()
            # Guarda o conteúdo completo (inclui blocos de thinking, que devem voltar intactos).
            self.messages.append({"role": "assistant", "content": resp.content})

            if resp.stop_reason == "pause_turn":
                continue
            if resp.stop_reason == "refusal":
                return {"resposta": "Desculpe, não consigo ajudar com esse pedido.", "acoes": acoes}
            if resp.stop_reason != "tool_use":
                texto_final = "\n".join(b.text for b in resp.content if b.type == "text").strip()
                if resp.stop_reason == "max_tokens":
                    texto_final += "\n\n_(resposta cortada por tamanho)_"
                return {"resposta": texto_final or "(sem resposta)", "acoes": acoes}

            resultados = []
            for bloco in resp.content:
                if bloco.type != "tool_use":
                    continue
                acoes.append(bloco.name)
                try:
                    saida = executar(self.fin, bloco.name, bloco.input)
                    resultados.append({"type": "tool_result", "tool_use_id": bloco.id, "content": saida})
                except (ValueError, TypeError, KeyError) as e:
                    log.info("ferramenta %s falhou: %s", bloco.name, e)
                    resultados.append({"type": "tool_result", "tool_use_id": bloco.id,
                                       "content": f"Erro: {e}", "is_error": True})
            self.messages.append({"role": "user", "content": resultados})

        return {"resposta": "Parei: foram passos demais para essa mensagem. Pode reformular?", "acoes": acoes}
