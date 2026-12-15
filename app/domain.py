"""Regras de apresentação e validação, sem acesso a infraestrutura."""

import re
from decimal import Decimal

MERCHANTS = {
    "livraria": "Livraria Demo",
    "mercado": "Mercado Demo",
    "cafe": "Café Demo",
}
AMOUNT = re.compile(r"[0-9]{1,6}(?:[.,][0-9]{1,2})?")


class InvalidPurchase(ValueError):
    pass


def purchase_amount(value: str) -> Decimal:
    value = value.strip()
    if not AMOUNT.fullmatch(value):
        raise InvalidPurchase("Informe um valor positivo com até duas casas decimais.")
    amount = Decimal(value.replace(",", ".")).quantize(Decimal("0.01"))
    if amount <= 0:
        raise InvalidPurchase("O valor precisa ser maior que zero.")
    return amount


def brl(amount: Decimal) -> str:
    return f"R$ {amount:,.2f}".translate(str.maketrans(".,", ",."))
