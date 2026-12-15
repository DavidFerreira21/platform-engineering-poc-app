"""Opt-in end-to-end smoke against the local PostgreSQL and S3 emulator."""

import os
from contextlib import closing
from uuid import uuid4

import boto3
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from app.init_db import main as init_db
from app.main import app

pytestmark = pytest.mark.skipif(
    os.getenv("LAB_INTEGRATION") != "1", reason="Requer as dependências do Docker Compose"
)


def test_card_cycle_with_postgresql_and_emulated_s3(monkeypatch):
    token = uuid4().hex
    dbname = f"cards_smoke_{token}"
    bucket = f"cards-smoke-{token}"
    dsn = "postgresql://cartoes@127.0.0.1:55432"
    endpoint = "http://127.0.0.1:55000"
    monkeypatch.setenv("PGPASSWORD", "cartoes-local")
    monkeypatch.setenv("DATABASE_URL", f"{dsn}/{dbname}")
    monkeypatch.setenv("S3_BUCKET", bucket)
    monkeypatch.setenv("S3_ENDPOINT_URL", endpoint)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "local")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "local")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_SECURITY_TOKEN", raising=False)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    storage = boto3.client("s3", endpoint_url=endpoint, region_name="us-east-1")

    with closing(psycopg.connect(f"{dsn}/postgres", autocommit=True, connect_timeout=5)) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        try:
            storage.create_bucket(Bucket=bucket)
            try:
                init_db()
                with TestClient(app, follow_redirects=False) as client:
                    assert client.get("/ready").status_code == 200
                    for card, amount in (("a", "30.00"), ("a", "20.00"), ("b", "99.00")):
                        response = client.post(
                            f"/cards/{card}/purchases",
                            data={"cycle": 1, "merchant": "cafe", "amount": amount},
                        )
                        assert response.status_code == 303, response.text
                    response = client.post("/cards/a/invoices", data={"cycle": 1})
                    assert response.status_code == 303, response.text
                    historical = client.get("/cards/a/invoices/1")
                    assert historical.status_code == 200
                    assert "50,00" in historical.text and "99,00" not in historical.text
                    download = client.get("/cards/a/invoices/1/pdf")
                    assert download.status_code == 200
                    assert download.content.startswith(b"%PDF-")
                    keys = storage.list_objects_v2(Bucket=bucket)["Contents"]
                    assert len(keys) == 1
                    with closing(storage.get_object(Bucket=bucket, Key=keys[0]["Key"])["Body"]) as pdf:
                        assert download.content == pdf.read()
                    response = client.post(
                        "/cards/a/purchases",
                        data={"cycle": 2, "merchant": "cafe", "amount": "10.00"},
                    )
                    assert response.status_code == 303, response.text
                    assert "10,00" in client.get("/?card=a").text
                    assert "50,00" in client.get("/cards/a/invoices/1").text
                    assert client.get("/cards/a/invoices/1/pdf").content == download.content
            finally:
                for item in storage.list_objects_v2(Bucket=bucket).get("Contents", []):
                    storage.delete_object(Bucket=bucket, Key=item["Key"])
                storage.delete_bucket(Bucket=bucket)
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(dbname)))
