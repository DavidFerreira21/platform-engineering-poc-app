from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.domain import InvalidPurchase, brl, purchase_amount
from app.invoice_pdf import render_invoice
from app.main import app, get_repository
from app.repository import CycleChanged, EmptyInvoice, NotFound


@pytest.mark.parametrize(
    ("value", "expected"),
    [("30,10", "30.10"), ("20.50", "20.50"), (" 4 ", "4.00"), ("0,01", "0.01")],
)
def test_cents_are_kept_without_float(value, expected):
    assert purchase_amount(value) == Decimal(expected)


@pytest.mark.parametrize("value", ["0", "-1", "1,234", "1e3", "NaN", "1234567", "10.20.30"])
def test_bad_purchase_amounts_are_rejected(value):
    with pytest.raises(InvalidPurchase):
        purchase_amount(value)


def test_pdf_and_currency_format():
    assert brl(Decimal("1234.56")) == "R$ 1.234,56"
    pdf = render_invoice(
        {"label": "Cartão A"}, 1, [{"merchant": "Café Demo", "amount": Decimal("50.00")}], Decimal("50.00")
    )
    assert pdf.startswith(b"%PDF-")
    assert pdf.rstrip().endswith(b"%%EOF")


def test_liveness_needs_no_infrastructure(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("S3_BUCKET", raising=False)
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 503
    response = client.get("/")
    assert response.status_code == 503
    assert "DATABASE_URL" not in response.text


class FakeRepo:
    """Simula o contrato HTTP; não substitui a integração com PostgreSQL e S3."""

    def __init__(self):
        self.cards = {
            "a": {"id": "a", "label": "Cartão A", "current_cycle": 1},
            "b": {"id": "b", "label": "Cartão B", "current_cycle": 1},
        }
        self.purchases = {}
        self.closed = {}

    def dashboard(self, card_id):
        card = self.cards[card_id]
        purchases = self.purchases.get((card_id, card["current_cycle"]), [])
        return {
            "cards": list(self.cards.values()),
            "card": card,
            "total": sum((p["amount"] for p in purchases), Decimal("0.00")),
            "purchases": purchases,
            "invoices": [i for (c, _), i in self.closed.items() if c == card_id],
        }

    def buy(self, card_id, cycle, merchant, amount):
        if self.cards[card_id]["current_cycle"] != cycle:
            raise CycleChanged
        self.purchases.setdefault((card_id, cycle), []).append({"merchant": merchant, "amount": amount})

    def close(self, card_id, cycle):
        if (card_id, cycle) in self.closed:
            return cycle
        purchases = self.purchases.get((card_id, cycle), [])
        if not purchases:
            raise EmptyInvoice
        self.closed[(card_id, cycle)] = {
            "cycle": cycle,
            "total": sum((p["amount"] for p in purchases), Decimal("0.00")),
        }
        self.cards[card_id]["current_cycle"] += 1
        return cycle

    def invoice(self, card_id, cycle):
        if (card_id, cycle) not in self.closed:
            raise NotFound
        return {
            "card": self.cards[card_id],
            "invoice": self.closed[(card_id, cycle)],
            "purchases": self.purchases[(card_id, cycle)],
        }

    def download(self, card_id, cycle):
        data = self.invoice(card_id, cycle)
        return render_invoice(data["card"], cycle, data["purchases"], data["invoice"]["total"])


@pytest.fixture
def client():
    repo = FakeRepo()
    app.dependency_overrides[get_repository] = lambda: repo
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_ui_shows_closed_invoice_and_starts_next_cycle(client):
    for card, amount in [("a", "30"), ("a", "20"), ("b", "99")]:
        assert client.post(
            f"/cards/{card}/purchases",
            data={"merchant": "livraria", "cycle": 1, "amount": amount},
            follow_redirects=False,
        ).status_code == 303

    closed = client.post("/cards/a/invoices", data={"cycle": 1})
    assert closed.status_code == 200
    assert "R$ 50,00" in closed.text
    assert "R$ 99,00" not in closed.text
    assert "Baixar PDF" in closed.text

    pdf = client.get("/cards/a/invoices/1/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("attachment;")
    assert pdf.content.startswith(b"%PDF-")

    assert "Nenhuma compra neste ciclo." in client.get("/?card=a").text
    assert client.post(
        "/cards/a/purchases",
        data={"merchant": "mercado", "cycle": 2, "amount": "10"},
        follow_redirects=False,
    ).status_code == 303
    assert "R$ 10,00" in client.get("/?card=a").text
    assert "R$ 99,00" in client.get("/?card=b").text
    assert "R$ 50,00" in client.get("/cards/a/invoices/1").text
    assert "R$ 10,00" not in client.get("/cards/a/invoices/1").text


def test_http_rejects_empty_and_invalid_mutations(client):
    assert client.post("/cards/a/invoices", data={"cycle": 1}).status_code == 409
    assert client.post(
        "/cards/a/purchases", data={"merchant": "livraria", "cycle": 1, "amount": "-12"}
    ).status_code == 400
    assert client.post(
        "/cards/a/purchases", data={"merchant": "desconhecido", "cycle": 1, "amount": "12"}
    ).status_code == 400
    assert client.post(
        "/cards/a/purchases", data={"merchant": "livraria", "cycle": 2, "amount": "12"}
    ).status_code == 409
    assert client.get("/cards/a/invoices/1/pdf").status_code == 404
