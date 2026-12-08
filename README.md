# AgroLac ERP

ERP para laticínios de pequeno e médio porte, feito em Python, Streamlit e PostgreSQL.

## Estrutura do projeto

```
streamlit_app.py        entrada: tema, login, navegação por perfil
app/core/               banco (UnitOfWork), auth, erros, parâmetros, validação, formatação, rótulos pt-BR
app/schemas/            DTOs (pydantic)
app/repositories/       SQL
app/services/           regras de negócio
app/ui/                 design system (tema, componentes, tabelas)
app/pages/              telas
app/reports/            PDFs (comprovante, romaneio, etiqueta de lote, extrato do produtor)
database/migrations/    schema, views, índices, RLS
database/seeds/         parâmetros, plano financeiro, produtos/fichas técnicas, cadastros de demonstração
database/Dockerfile     imagem do banco local
docker-compose.yml      sobe o banco local
scripts/                migração e geração de histórico
tests/                  testes unitários e de integração
```

## Como rodar localmente

Requisitos: Python 3.12 ou superior e Docker.

### 1. Subir o banco

```bash
docker compose up -d --wait db
```

Na primeira subida, o container cria as tabelas, carrega os dados iniciais e cria um banco vazio `agrolac_test` para os testes. Os dados ficam guardados no volume `agrolac-pgdata`.

Conexão: `postgresql://postgres:agrolac@localhost:5433/agrolac`

| Ação | Comando |
|---|---|
| Parar (mantém os dados) | `docker compose stop` |
| Subir de novo | `docker compose up -d --wait db` |
| Apagar tudo e recriar do zero | `docker compose down -v && docker compose up -d --build --wait db` |
| Usar outra porta | `AGROLAC_DB_PORT=5434 docker compose up -d --wait db` |
| Sem os cadastros de demonstração | `AGROLAC_SKIP_DEMO=1 docker compose up -d --wait db` (na primeira subida) |

> Alterou algum arquivo em `database/migrations` ou `database/seeds`? Recrie o banco com `down -v` e `up --build`, porque a carga inicial só roda com o volume vazio.

### 2. Instalar as dependências

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

### 3. Configurar o acesso

```bash
cp -n .streamlit/secrets.toml.example .streamlit/secrets.toml
```

O arquivo já vem configurado para o banco local e com o login de desenvolvimento, que dispensa o Google. Troque o e-mail de exemplo pelo seu:

```toml
[dev]
login_email = "seu.email@gmail.com"
```

O primeiro e-mail que entrar no sistema vira **administrador**. Os outros usuários são liberados em **Administração → Usuários**.

### 4. Iniciar a aplicação

```bash
streamlit run streamlit_app.py
```

Abra http://localhost:8501.

### Testes

```bash
pytest -q
```

Para incluir o teste de integração, use o banco `agrolac_test`. Ele é **apagado e recriado** a cada execução, então nunca aponte para o banco principal:

```bash
DATABASE_URL="postgresql://postgres:agrolac@localhost:5433/agrolac_test" AGROLAC_TEST_RESET=1 pytest -q
```
