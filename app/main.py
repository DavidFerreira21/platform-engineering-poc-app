"""Cartões e Faturas: compras e fechamentos simulados para a POC."""

from pathlib import Path
from typing import Annotated

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, Form, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.domain import MERCHANTS, InvalidPurchase, brl, purchase_amount
from app.infrastructure import ConfigurationError, settings
from app.repository import CycleChanged, EmptyInvoice, NotFound, Repository

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Cartões e Faturas", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")
templates.env.filters["brl"] = brl


def get_repository() -> Repository:
    return Repository(settings())


Repo = Annotated[Repository, Depends(get_repository)]


def problem(request: Request, status: int, message: str):
    return templates.TemplateResponse(
        request=request, name="error.html", context={"message": message}, status_code=status
    )


@app.exception_handler(NotFound)
async def handle_not_found(request: Request, _error: NotFound):
    return problem(request, 404, "Cartão ou fatura não encontrado.")


async def handle_dependency_error(request: Request, _error: Exception):
    return problem(request, 503, "Serviço indisponível. Confira a configuração e tente novamente.")


for exception in (ConfigurationError, psycopg.Error, BotoCoreError, ClientError):
    app.add_exception_handler(exception, handle_dependency_error)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/ready", include_in_schema=False)
def ready():
    try:
        get_repository().check()
    except (ConfigurationError, psycopg.Error, BotoCoreError, ClientError):
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/", name="dashboard")
def dashboard(request: Request, repo: Repo, card: Annotated[str, Query(pattern=r"^[ab]$")] = "a"):
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={**repo.dashboard(card), "merchants": MERCHANTS},
    )


@app.post("/cards/{card_id}/purchases", name="buy")
def buy(
    request: Request,
    repo: Repo,
    card_id: str,
    cycle: Annotated[int, Form(ge=1)],
    merchant: Annotated[str, Form(max_length=32)],
    amount: Annotated[str, Form(max_length=16)],
):
    if merchant not in MERCHANTS:
        return problem(request, 400, "Selecione um estabelecimento de demonstração.")
    try:
        repo.buy(card_id, cycle, MERCHANTS[merchant], purchase_amount(amount))
    except InvalidPurchase as error:
        return problem(request, 400, str(error))
    except CycleChanged:
        return problem(request, 409, "O ciclo do cartão mudou. Volte e registre a compra no mês atual.")
    return RedirectResponse(f"/?card={card_id}", status_code=303)


@app.post("/cards/{card_id}/invoices", name="close_invoice")
def close_invoice(request: Request, repo: Repo, card_id: str, cycle: Annotated[int, Form(ge=1)]):
    try:
        closed_cycle = repo.close(card_id, cycle)
    except EmptyInvoice:
        return problem(request, 409, "Registre ao menos uma compra antes de fechar a fatura.")
    return RedirectResponse(request.url_for("invoice", card_id=card_id, cycle=closed_cycle), status_code=303)


@app.get("/cards/{card_id}/invoices/{cycle}", name="invoice")
def invoice(request: Request, repo: Repo, card_id: str, cycle: int):
    return templates.TemplateResponse(
        request=request, name="invoice.html", context=repo.invoice(card_id, cycle)
    )


@app.get("/cards/{card_id}/invoices/{cycle}/pdf", name="download_invoice")
def download_invoice(repo: Repo, card_id: str, cycle: int):
    content = repo.download(card_id, cycle)
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="fatura-ciclo-{cycle:02d}.pdf"',
            "Cache-Control": "no-store",
        },
    )
