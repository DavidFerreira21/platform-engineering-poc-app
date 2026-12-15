# Cartões e Faturas

Aplicação de teste do banco digital fictício da [Platform Engineering POC](https://github.com/DavidFerreira21/platform-engineering-poc). Um único serviço FastAPI renderiza HTML com Jinja2. O PostgreSQL mantém compras e fechamentos; o bucket privado guarda o PDF de cada fatura. A aplicação não pede número de cartão, validade ou CVV, não processa pagamentos e não deve receber dados reais.

Este repositório é da aplicação: código, testes, imagem e **CI**. O **CD** e o provisionamento de Aurora, S3 e acessos ficam para a POC central. Não há implantação automática em cluster ou na AWS.

## Estrutura do repositório

| Pasta ou arquivo | Responsabilidade |
| :--- | :--- |
| [`app/`](app/) | FastAPI, telas Jinja2, regras de compra/fatura e integração com PostgreSQL e S3. |
| [`container/`](container/) | Dockerfile e instruções para construir a imagem. A raiz é o contexto; `.dockerignore` exclui arquivos que o build não precisa. |
| [`.github/workflows/`](.github/workflows/ci.yml) | CI: valida, testa, constrói e publica a mesma imagem no GHCR. |
| [`tests/`](tests/) | Testes da aplicação e do fluxo com PostgreSQL e S3 simulado. |
| [`compose.yaml`](compose.yaml) e [`.env.example`](.env.example) | Dependências e variáveis do ambiente local; não definem a implantação no cluster. |

Para um futuro Golden Path, o ponto de partida é **receita da imagem + CI + contrato de saúde**, não a lógica de Cartões e Faturas. O template ainda não foi publicado.

## Rodar localmente

Use Python 3.12, Docker Compose e um terminal Bash. O Compose inicia PostgreSQL real e Moto (S3 simulado), ambos expostos só em loopback. Nenhum passo precisa de uma conta AWS.

```bash
docker compose up -d --wait
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
set -a
source .env.example
set +a
python -m app.init_db
```

Crie o bucket **no emulador local** explicitando endpoint e credenciais fictícias:

```bash
python - <<'PY'
import boto3

s3 = boto3.client(
    "s3", endpoint_url="http://127.0.0.1:55000", region_name="us-east-1",
    aws_access_key_id="local", aws_secret_access_key="local",
)
from botocore.exceptions import ClientError
try:
    s3.create_bucket(Bucket="faturas-local")
except ClientError as exc:
    if exc.response["Error"]["Code"] not in {"BucketAlreadyOwnedByYou"}:
        raise
PY
uvicorn app.main:app --port 8080
```

Abra [http://127.0.0.1:8080](http://127.0.0.1:8080). Faça R$ 30 e R$ 20 no cartão A e R$ 99 no B. Feche a fatura do A: ela mostra R$ 50 e o PDF pode ser baixado. Uma nova compra do A entra no próximo mês simulado, sem alterar o fechamento anterior. `/health` é a checagem do processo; `/ready` confirma as dependências.

`docker compose down` para as dependências. O volume do PostgreSQL persiste; o armazenamento simulado do Moto é descartável. Para recomeçar a demo local **apagando os dados fictícios**, use `docker compose down -v`.

## Configuração da imagem em execução

| Variável | Uso |
| :--- | :--- |
| `DATABASE_URL` | DSN PostgreSQL. A conexão local tem prioridade quando esta variável é definida. |
| `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_NAME` | Metadados do Aurora via GitOps Bridge; porta padrão 5432. |
| `DATABASE_CREDENTIAL_SECRET_ARN` | Referência ao segredo de login do Aurora no Secrets Manager. Não contém a senha. |
| `S3_BUCKET` | Bucket existente, privado, para os PDFs da aplicação. |
| `AWS_REGION` | Região AWS usada pelo cliente S3; padrão `us-east-1`. |
| `S3_ENDPOINT_URL` | Opcional, para o S3 simulado. Deixe ausente ao usar S3 na AWS. |

Sem `DATABASE_URL`, o app usa EKS Pod Identity pela cadeia padrão de credenciais do SDK para carregar usuário e senha do Secrets Manager (cache de 60 segundos em memória) e conectar ao Aurora com hostname e certificado verificados (`sslmode=verify-full`). O [bundle oficial de CAs RDS de us-east-1](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html) acompanha a imagem; a POC não coloca usuário ou senha nos Secrets do Kubernetes. O runtime também usa essa cadeia para acessar o S3. A identidade futura precisa consultar o bucket para o `/ready` e gravar/ler objetos de fatura sem tornar o bucket público. Não há credenciais AWS nem DSN de produção embutidos na imagem. O procedimento futuro de CD deverá fornecer a identidade da workload, injetar configurações e segredos separadamente e executar a inicialização do schema antes de liberar o tráfego. Esta POC local não implementa autenticação e não deve ser exposta publicamente.

## Build e CI

O [workflow de CI](.github/workflows/ci.yml) instala as dependências, executa lint, testes e verificações de segurança, e faz build da imagem. Um push na `main` que muda código de `app/`, a receita de `container/`, `requirements.txt` ou `.dockerignore` publica a imagem no GHCR após os testes e o smoke test. PRs validam, mas não publicam; mudanças apenas em Markdown não geram imagem.

- **Uma única tag por versão:** `01`, `02`, `03`, … em `ghcr.io/davidferreira21/platform-engineering-poc-app`. A tag móvel `latest` aponta para a maior versão numérica publicada. Não há tag por SHA; a revisão Git está nos metadados OCI e o resumo do CI mostra o digest.
- **Sequência:** o contador avança com os merges da `main` que alteram arquivos de build; Markdown, PRs e reexecuções não avançam. Se um único push transportar vários commits da `main`, só o checkout final é construído e os números intermediários podem não ser publicados. Reexecutar o mesmo commit não sobrescreve a versão.
- **Deploy separado:** o CI não atualiza a POC central nem implanta a imagem. Use a referência por digest quando chegar a hora do CD.

A [receita da imagem](container/Dockerfile) usa uma base Python slim e executa como usuário sem privilégios. [Google Cloud Buildpacks](https://docs.cloud.google.com/docs/buildpacks/python) são uma alternativa declarativa; aqui o Dockerfile deixa a base, as dependências e o comando de execução fáceis de inspecionar.
