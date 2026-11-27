# Lourenço — seu gerente financeiro pessoal

Lourenço é um agente de IA (Claude) que cuida do seu dinheiro. Você conversa com ele
no navegador, do jeito que falaria com um amigo:

- "gastei 87,50 no mercado" → registra a despesa
- "caiu meu salário de 5 mil" → registra a receita
- "quanto gastei com lazer em outubro?" → consulta os dados e responde
- "limite de R$ 800 por mês para mercado" → cria um orçamento e avisa quando passar de 80%
- "quero juntar 10 mil para viajar até dez/2027" → cria a meta e diz quanto guardar por mês

Ao lado do chat há um painel com o resumo do mês, gastos por categoria, orçamentos,
metas e as últimas transações.

## Como rodar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...   # sua chave da API do Claude
python -m lourenco.app
```

Abra http://127.0.0.1:5000.

## Configuração (variáveis de ambiente)

| Variável          | Padrão              | Para quê                              |
|-------------------|---------------------|---------------------------------------|
| `ANTHROPIC_API_KEY` | —                 | Chave da API do Claude                |
| `LOURENCO_DB`     | `./lourenco.db`     | Arquivo SQLite com seus dados         |
| `LOURENCO_MODEL`  | `claude-opus-5-5`   | Modelo do Claude                      |
| `LOURENCO_HOST` / `LOURENCO_PORT` | `127.0.0.1` / `5000` | Endereço do servidor |
| `LOURENCO_SECRET` | aleatório           | Chave das sessões do Flask            |

## Como funciona

- `lourenco/db.py` — banco SQLite local (transações, orçamentos, metas). Valores em centavos.
- `lourenco/tools.py` — as ferramentas que o Claude pode chamar (registrar, listar, editar,
  excluir transações; resumo; orçamentos; metas), com schemas `strict`.
- `lourenco/agent.py` — o loop do agente: manda a conversa para a API, executa as
  ferramentas pedidas e devolve a resposta final.
- `lourenco/app.py` + `lourenco/static/index.html` — servidor Flask e a interface de chat.

Seus dados financeiros ficam no arquivo SQLite da sua máquina; só o texto da conversa e os
resultados das ferramentas vão para a API do Claude. O Lourenço não acessa bancos nem
movimenta dinheiro — ele registra e analisa o que você conta.

## Testes

```bash
pip install pytest
python -m pytest
```
