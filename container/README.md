# Imagem da aplicação

A partir da raiz do repositório, gere a imagem da aplicação e rode o teste de saúde:

```bash
docker buildx build --load --platform linux/amd64 --file container/Dockerfile --tag cards-local:dev .
docker run --rm -d --name cards-smoke -p 127.0.0.1:8080:8080 cards-local:dev
curl --fail --retry 5 --retry-connrefused http://127.0.0.1:8080/health
docker stop cards-smoke
```

O contexto do build é a raiz (o filtro `.dockerignore` fica nela). A imagem usa Python slim, roda sem root e inclui apenas as dependências de runtime e o código da aplicação. `/health` testa se o processo responde, sem banco e sem S3. O teste de integração do CI cobre esses dois serviços em ambiente descartável.
