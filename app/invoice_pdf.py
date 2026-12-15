"""PDF simples gerado apenas a partir dos dados da fatura simulada."""

from decimal import Decimal
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.domain import brl


def render_invoice(card: dict, cycle: int, purchases: list[dict], total: Decimal) -> bytes:
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    width, height = A4
    title = f"Fatura de teste • {card['label']} • Ciclo {cycle:02d}"
    document.setTitle(title)
    document.setAuthor("Cartões e Faturas")
    y = height - 54

    def header():
        document.setFont("Helvetica-Bold", 19)
        document.drawString(48, height - 54, title)
        document.setFont("Helvetica", 10)
        document.drawString(48, height - 76, "Banco fictício. Documento sem valor fiscal.")
        return height - 110

    y = header()
    for purchase in purchases:
        if y < 78:
            document.showPage()
            y = header()
        document.setFont("Helvetica", 12)
        document.drawString(48, y, purchase["merchant"])
        document.drawRightString(width - 48, y, brl(purchase["amount"]))
        y -= 22
    if y < 78:
        document.showPage()
        y = header()
    document.line(48, y, width - 48, y)
    document.setFont("Helvetica-Bold", 15)
    document.drawString(48, y - 28, "Total")
    document.drawRightString(width - 48, y - 28, brl(total))
    document.save()
    return output.getvalue()
