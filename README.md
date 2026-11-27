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

## No iPhone

O Lourenço é um app web instalável (PWA): abre em tela cheia, com ícone próprio, sem App Store.

1. Coloque o servidor na nuvem (abaixo) e abra o endereço dele no **Safari** do iPhone.
2. Entre com a sua senha.
3. Toque em **Compartilhar** (quadrado com seta) → **Adicionar à Tela de Início** → **Adicionar**.

Pronto: o ícone do Lourenço aparece na tela inicial. No iPhone há duas abas, **Conversa** e
**Painel**. O login dura 90 dias.

## Colocar na nuvem (Render)

O repositório já tem um `render.yaml`:

1. Crie uma conta em https://render.com e conecte seu GitHub.
2. **New → Blueprint** e escolha este repositório.
3. O Render vai pedir dois valores:
   - `LOURENCO_SENHA`: a senha para entrar no app (mínimo 8 caracteres; use uma forte).
   - `ANTHROPIC_API_KEY`: sua chave da API do Claude (https://console.anthropic.com).
4. Aguarde o deploy e abra o endereço `https://lourenco-xxxx.onrender.com` no iPhone.

O plano **Starter** é necessário porque o banco SQLite fica num disco persistente
(`/var/data`); no plano gratuito os dados seriam apagados a cada reinício.

Outras nuvens (Railway, Fly.io…): use o `Dockerfile`, monte um volume em `/data` e defina
`LOURENCO_SENHA`, `LOURENCO_SECRET` (um texto aleatório longo) e `ANTHROPIC_API_KEY`.

> Rode sempre com **um único worker** (`-w 1`): as conversas ficam na memória do processo.

## Rodar no computador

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
| `LOURENCO_SENHA`  | —                   | Senha de acesso (obrigatória na nuvem) |
| `LOURENCO_SECRET` | aleatório           | Chave das sessões (fixe na nuvem para o login sobreviver a reinícios) |
| `LOURENCO_PRODUCAO` | —                 | `1` exige senha/segredo e cookies só por HTTPS |

## Como funciona

- `lourenco/db.py` — banco SQLite local (transações, orçamentos, metas). Valores em centavos.
- `lourenco/tools.py` — as ferramentas que o Claude pode chamar (registrar, listar, editar,
  excluir transações; resumo; orçamentos; metas), com schemas `strict`.
- `lourenco/agent.py` — o loop do agente: manda a conversa para a API, executa as
  ferramentas pedidas e devolve a resposta final.
- `lourenco/app.py` — servidor Flask: login, API do chat e do painel.
- `lourenco/static/` — interface (pensada para iPhone), tela de login, manifesto e ícones.

Seus dados financeiros ficam no arquivo SQLite da sua máquina; só o texto da conversa e os
resultados das ferramentas vão para a API do Claude. O Lourenço não acessa bancos nem
movimenta dinheiro — ele registra e analisa o que você conta.

## Testes

```bash
pip install pytest
python -m pytest
```
