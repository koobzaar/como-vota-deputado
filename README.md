<div align="center">

<h1>Astraea</h1>
<p>Transparência legislativa baseada em matemática, não em opinião.</p>

<p>
  <a href="#visão-geral">Visão Geral</a> •
  <a href="#como-funciona">Como Funciona</a> •
  <a href="#stack">Stack</a> •
  <a href="#rodando-localmente">Rodando Localmente</a> •
  <a href="#estrutura-do-projeto">Estrutura</a> •
  <a href="#api">API</a> •
  <a href="#contribuindo">Contribuindo</a> •
  <a href="#licença">Licença</a>
</p>

<p>
  <img src="https://img.shields.io/badge/licença-MIT-blue" alt="Licença MIT"/>
  <img src="https://img.shields.io/badge/python-3.12-blue" alt="Python 3.12"/>
  <img src="https://img.shields.io/badge/Next.js-16-black" alt="Next.js 16"/>
  <img src="https://img.shields.io/badge/dados-Câmara%20dos%20Deputados-green" alt="Dados abertos"/>
</p>

</div>

---

## Visão Geral

O Astraea é uma plataforma de transparência legislativa que permite ao cidadão brasileiro entender como seus representantes federais votam e calcular matematicamente o grau de alinhamento entre suas próprias opiniões e o histórico real de cada deputado.

A plataforma consome exclusivamente dados públicos da [API de Dados Abertos da Câmara dos Deputados](https://dadosabertos.camara.leg.br). Ela não produz opiniões editoriais, não classifica projetos de lei como bons ou ruins, e não ranqueia deputados em termos absolutos. É um espelho matemático: reflete o que aconteceu no plenário, exatamente como registrado no histórico parlamentar oficial.

O código é integralmente público e auditável. Qualquer pessoa pode verificar o algoritmo de similaridade, o schema do banco de dados e toda a lógica da API.

> [!IMPORTANT]
> O Astraea não resume, interpreta ou editorializa o conteúdo de proposições. A ementa exibida é sempre a oficial da Câmara, sem modificações. O link para a página oficial da Câmara está sempre disponível.

---

## Como Funciona

O coração do sistema é um motor de compatibilidade que compara as opiniões de um eleitor com o histórico real de votos dos deputados.

### O Algoritmo

O eleitor expressa preferências binárias (A Favor / Contra) sobre um subconjunto de proposições que passaram por votação nominal. O sistema registra quatro estados possíveis para cada voto de um deputado: **Sim**, **Não**, **Abstenção** e **Ausência**. Esses estados são tratados de forma distinta pela matemática — abstenção e ausência nunca são equiparadas.

Para cada par eleitor-deputado, o sistema calcula:

```
1. Função de concordância por votação
   Sim/Não alinhado    → 1.0  (concordância total)
   Sim/Não divergente  → 0.0  (divergência total)
   Abstenção           → 0.5  (ação parlamentar neutra)
   Ausência            → 0.5 × (1 - taxa_participação²)  (penalidade dinâmica MNAR)

2. Score bruto = média ponderada das concordâncias por proposição

3. Score final = suavização bayesiana do score bruto
   (puxa o score em direção à média global quando há poucos dados)

4. Indicador de confiança Wilson = LOW / MEDIUM / HIGH
   (calculado para exibição na UI, não usado no ranking)
```

A penalidade de ausência é dinâmica: quanto maior a taxa de participação geral em uma sessão, maior a penalidade aplicada ao deputado ausente naquela sessão específica. Isso corrige o viés estatístico de ausências estratégicas em votações polêmicas (dado MNAR — Missing Not At Random).

O ranqueamento usa o score suavizado bayesiano. O score Wilson é apenas metadata de confiança.

<details>
<summary>Documentação matemática completa</summary>

A documentação matemática detalhada está em [`docs/similarity.md`](docs/similarity.md), incluindo todas as fórmulas, justificativas para a rejeição de cosseno e distância euclidiana, e comparação com sistemas internacionais equivalentes (Wahl-O-Mat, euandi, smartvote, iSideWith).

</details>

---

## Stack

| Camada | Tecnologia |
|--------|-----------|
| Backend API | Python 3.12 + FastAPI |
| ORM | SQLAlchemy async |
| Migrations | Alembic |
| Banco de dados | PostgreSQL |
| Frontend | Next.js 16 + TypeScript + Tailwind CSS |
| Testes backend | pytest + pytest-asyncio |
| Testes E2E | Playwright |
| Containerização | Docker Compose |

---

## Rodando Localmente

### Pré-requisitos

- Docker com Compose plugin instalado
- Node.js 20+
- Python 3.12+

### 1. Clone e configure as variáveis de ambiente

```bash
git clone https://github.com/seu-usuario/astraea.git
cd astraea
cp .env.example .env
```

As variáveis obrigatórias estão documentadas em `.env.example`. Nenhuma credencial real é necessária para desenvolvimento local.

### 2. Suba o backend

```bash
docker compose up --build api postgres
```

O Compose vai:
- Iniciar o PostgreSQL
- Aguardar o banco estar saudável
- Rodar `alembic upgrade head` automaticamente
- Iniciar o Uvicorn na porta `8000`

Verifique:
```bash
curl http://localhost:8000/health
```

### 3. Popule o banco com dados de desenvolvimento

```bash
docker compose exec api astraea-dev-seed --reset
```

O seed é determinístico e cobre todos os estados necessários para os testes E2E: proposições, temas, sessões de votação, todos os estados de voto (Sim/Não/Abstenção/Ausência), deputados com e sem foto, votos de usuário, pesos de tema, estado vazio de analytics e ao menos uma justificativa de deputado verificado.
Ele usa um snapshot offline inspirado em dados oficiais da Camara para a parte legislativa e Faker para gerar um volume maior de usuarios, votos e pesos de tema reproduziveis.

> [!NOTE]
> O seed de desenvolvimento é independente do ETL da Câmara. Para ingerir dados reais, use o comando ETL descrito abaixo.

### 4. Inicie o frontend

```bash
cd frontend
npm install
npm run dev
```

O frontend estará disponível em `http://localhost:3000`.

A autenticação em desenvolvimento usa um bearer token mock. Qualquer string estável enviada como `Authorization: Bearer <string>` cria e autentica um usuário automaticamente. O token padrão do frontend em desenvolvimento é `dev-user-1`.

---

## ETL — Dados Reais da Câmara

Para ingerir dados reais da API de Dados Abertos da Câmara dos Deputados (desde 2019):

```bash
# Exemplo: ingerir o ano de 2023 com limite de proposições para teste
docker compose exec api astraea-etl --start-date 2023-01-01 --end-date 2023-12-31 --max-propositions 50

# Ingestão completa desde 2019 (pode demorar)
docker compose exec api astraea-etl --start-date 2019-01-01
```

O ETL é idempotente — pode ser reexecutado sem criar duplicatas.

---

## Estrutura do Projeto

```
astraea/
├── src/astraea/          # Backend Python
│   ├── api/v1/           # Rotas da API versionada
│   ├── camara/           # Cliente e normalizadores da API da Câmara
│   ├── db/               # Modelos ORM e enums
│   ├── etl/              # Pipeline de ingestão e CLI
│   └── similarity.py     # Motor matemático de similaridade
├── alembic/              # Migrations do banco de dados
├── tests/                # Suite de testes do backend
├── docs/                 # Documentação técnica
├── frontend/             # Aplicação Next.js
│   ├── app/              # App Router (páginas e layouts)
│   ├── components/       # Componentes reutilizáveis
│   ├── lib/              # API client, utilitários, tipos
│   └── e2e/              # Testes Playwright
├── docker-compose.yml
└── .env.example
```

---

## API

A API é REST, versionada, e retorna JSON. Prefixo: `/api/v1`.

### Endpoints públicos

| Método | Rota | Descrição |
|--------|------|-----------|
| `GET` | `/health` | Health check |
| `GET` | `/api/v1/propositions` | Listagem paginada de proposições com filtros |
| `GET` | `/api/v1/propositions/{id}` | Detalhe de proposição com sessões de votação |
| `GET` | `/api/v1/voting-sessions/{id}` | Sessão de votação com todos os votos |
| `GET` | `/api/v1/legislators` | Listagem paginada de deputados |
| `GET` | `/api/v1/legislators/{id}` | Perfil do deputado com histórico de votos |
| `GET` | `/api/v1/themes` | Temas temáticos ativos |
| `GET` | `/api/v1/themes/{slug}` | Detalhe de um tema |
| `GET` | `/api/v1/analytics/propositions/{id}/uf` | Preferências anônimas por UF (k≥30) |

### Endpoints autenticados

| Método | Rota | Descrição |
|--------|------|-----------|
| `GET` | `/api/v1/me` | Perfil do usuário autenticado |
| `PUT` | `/api/v1/me` | Define o estado (UF) do usuário |
| `PUT` | `/api/v1/me/votes/{proposition_id}` | Registra ou atualiza voto em uma proposição |
| `GET` | `/api/v1/me/votes` | Lista os votos do usuário |
| `GET` | `/api/v1/me/theme-weights` | Lista os pesos de tema do usuário |
| `PUT` | `/api/v1/me/theme-weights/{slug}` | Define peso para um tema |
| `GET` | `/api/v1/me/similarity` | Ranqueamento personalizado de deputados |

A documentação interativa completa está disponível em `http://localhost:8000/docs` com o backend rodando.

---

## Executando os Testes

### Backend

Para rodar os testes localmente, é necessário configurar o ambiente virtual Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Executar os testes
.venv/bin/pytest -q
.venv/bin/ruff check .
```

### Frontend

```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

### E2E (Playwright)

O backend deve estar rodando com o banco seedado antes de executar os testes E2E:

```bash
docker compose up --build api postgres
docker compose exec api astraea-dev-seed --reset

cd frontend
npx playwright install  # Instala os navegadores do Playwright
npm run test:e2e
```

---

## Contribuindo

Contribuições são bem-vindas. Antes de abrir um PR:

1. Garanta que `pytest -q` e `ruff check .` passam no backend.
2. Garanta que `typecheck`, `lint` e `build` passam no frontend.
3. Adicione testes para qualquer comportamento novo.
4. Não armazene credenciais ou valores reais de variáveis de ambiente no repositório.

Decisões de produto que alteram o escopo definido neste README ou em `docs/` requerem discussão em issue antes da implementação.

---

## Licença

MIT — veja [LICENSE](LICENSE).

---

<div align="center">
<sub>Os dados são públicos. O código é aberto. O algoritmo é auditável.</sub>
</div>
