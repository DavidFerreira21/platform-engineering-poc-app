"""Cria o schema inicial. Execute explicitamente antes de usar a aplicação."""

from pathlib import Path

from app.infrastructure import database, settings


def main():
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with database(settings()) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(123681923)")
        connection.execute(schema)
    print("Schema pronto. Cartões fictícios A e B disponíveis.")


if __name__ == "__main__":
    main()
