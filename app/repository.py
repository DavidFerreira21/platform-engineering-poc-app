"""Persistência e transações do simulador. Todas as queries usam parâmetros."""

from decimal import Decimal
from uuid import uuid4

from app.infrastructure import InvoiceStorage, Settings, database
from app.invoice_pdf import render_invoice


class NotFound(Exception):
    pass


class EmptyInvoice(Exception):
    pass


class CycleChanged(Exception):
    pass


class Repository:
    def __init__(self, config: Settings):
        self.config = config

    def check(self):
        with database(self.config) as connection:
            connection.execute("SELECT id FROM cards LIMIT 1")
        InvoiceStorage(self.config).check()

    @staticmethod
    def _locked_card(connection, card_id: str):
        card = connection.execute(
            "SELECT id, label, current_cycle FROM cards WHERE id = %s FOR UPDATE",
            (card_id,),
        ).fetchone()
        if not card:
            raise NotFound
        return card

    @staticmethod
    def _purchases(connection, card_id: str, cycle: int):
        return connection.execute(
            """SELECT merchant, amount, created_at FROM purchases
               WHERE card_id = %s AND cycle = %s ORDER BY id""",
            (card_id, cycle),
        ).fetchall()

    @staticmethod
    def _invoice(connection, card_id: str, cycle: int):
        invoice = connection.execute(
            """SELECT cycle, total, closed_at, object_key FROM invoices
               WHERE card_id = %s AND cycle = %s""",
            (card_id, cycle),
        ).fetchone()
        if not invoice:
            raise NotFound
        return invoice

    def dashboard(self, card_id: str):
        with database(self.config) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            cards = connection.execute("SELECT id, label, current_cycle FROM cards ORDER BY id").fetchall()
            card = next((item for item in cards if item["id"] == card_id), None)
            if not card:
                raise NotFound
            purchases = self._purchases(connection, card_id, card["current_cycle"])
            invoices = connection.execute(
                """SELECT cycle, total, closed_at FROM invoices
                   WHERE card_id = %s ORDER BY cycle DESC""",
                (card_id,),
            ).fetchall()
            return {
                "cards": cards,
                "card": card,
                "purchases": purchases,
                "invoices": invoices,
                "total": sum((p["amount"] for p in purchases), Decimal("0.00")),
            }

    def buy(self, card_id: str, expected_cycle: int, merchant: str, amount: Decimal):
        with database(self.config) as connection:
            card = self._locked_card(connection, card_id)
            if card["current_cycle"] != expected_cycle:
                raise CycleChanged
            connection.execute(
                """INSERT INTO purchases (card_id, cycle, merchant, amount)
                   VALUES (%s, %s, %s, %s)""",
                (card_id, expected_cycle, merchant, amount),
            )

    def close(self, card_id: str, expected_cycle: int) -> int:
        with database(self.config) as connection:
            card = self._locked_card(connection, card_id)
            if card["current_cycle"] != expected_cycle:
                # Reenviar o fechamento de um ciclo já encerrado não fecha o próximo.
                return self._invoice(connection, card_id, expected_cycle)["cycle"]
            purchases = self._purchases(connection, card_id, expected_cycle)
            if not purchases:
                raise EmptyInvoice
            total = sum((p["amount"] for p in purchases), Decimal("0.00"))
            key = f"invoices/{card_id}/{expected_cycle}/{uuid4()}.pdf"
            content = render_invoice(card, expected_cycle, purchases, total)

            # Sem PDF, não avança o ciclo. A chave única evita sobrescrever uma
            # fatura publicada em caso de falha posterior ao upload.
            InvoiceStorage(self.config).put(key, content)
            connection.execute(
                """INSERT INTO invoices (card_id, cycle, total, object_key)
                   VALUES (%s, %s, %s, %s)""",
                (card_id, expected_cycle, total, key),
            )
            connection.execute(
                "UPDATE cards SET current_cycle = current_cycle + 1 WHERE id = %s",
                (card_id,),
            )
            return expected_cycle

    def invoice(self, card_id: str, cycle: int):
        with database(self.config) as connection:
            invoice = self._invoice(connection, card_id, cycle)
            card = connection.execute("SELECT id, label FROM cards WHERE id = %s", (card_id,)).fetchone()
            purchases = self._purchases(connection, card_id, cycle)
            return {"invoice": invoice, "card": card, "purchases": purchases}

    def download(self, card_id: str, cycle: int):
        with database(self.config) as connection:
            key = self._invoice(connection, card_id, cycle)["object_key"]
        return InvoiceStorage(self.config).get(key)
