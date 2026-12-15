import json
from unittest.mock import Mock

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import infrastructure as infra
from app.main import app


@pytest.fixture
def aurora(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_HOST", "faturas.cluster-abc.us-east-1.rds.amazonaws.com")
    monkeypatch.setenv("DATABASE_PORT", "5432")
    monkeypatch.setenv("DATABASE_NAME", "cartoes")
    monkeypatch.setenv(
        "DATABASE_CREDENTIAL_SECRET_ARN",
        "arn:aws:secretsmanager:us-east-1:123456789012:secret:rds!cluster-faturas",
    )
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setattr(infra, "_cached_credentials", None)
    client = Mock()
    client.get_secret_value.return_value = {
        "SecretString": json.dumps({"username": "lab-user", "password": "lab password$\\!"}),
    }
    monkeypatch.setattr(infra, "secrets_manager", Mock(return_value=client))
    return client


def test_database_url_has_precedence_over_aurora(monkeypatch, aurora):
    monkeypatch.setenv("DATABASE_URL", "postgresql://local:local-pass@db/cartoes")
    monkeypatch.setenv("DATABASE_PORT", "bad-port")
    connect = Mock()
    monkeypatch.setattr(infra.psycopg, "connect", connect)
    config = infra.settings()
    infra.database(config)
    assert connect.call_args.args == ("postgresql://local:local-pass@db/cartoes",)
    assert "local-pass" not in repr(config)
    aurora.get_secret_value.assert_not_called()


def test_aurora_uses_verified_tls_and_refreshes_secret(monkeypatch, aurora):
    clock = Mock(return_value=10)
    monkeypatch.setattr(infra, "monotonic", clock)
    connect = Mock()
    monkeypatch.setattr(infra.psycopg, "connect", connect)
    config = infra.settings()
    infra.database(config)
    infra.database(config)
    aurora.get_secret_value.assert_called_once_with(SecretId=config.database_secret_arn)
    assert connect.call_args.kwargs == {
        "host": config.database_host,
        "port": 5432,
        "dbname": "cartoes",
        "user": "lab-user",
        "password": "lab password$\\!",
        "sslmode": "verify-full",
        "sslrootcert": str(infra.RDS_CA_CERT),
        "row_factory": infra.dict_row,
        "connect_timeout": 4,
    }
    assert infra.RDS_CA_CERT.is_absolute()
    assert infra.RDS_CA_CERT.read_text().count("-----BEGIN CERTIFICATE-----") >= 1
    clock.return_value = 72
    infra.database(config)
    assert aurora.get_secret_value.call_count == 2


def test_malformed_secret_and_database_error_never_expose_value(monkeypatch, aurora):
    fake_sensitive = "looks-like-a-password"
    aurora.get_secret_value.return_value = {"SecretString": fake_sensitive}
    with pytest.raises(infra.ConfigurationError) as error:
        infra.database(infra.settings())
    assert fake_sensitive not in str(error.value)
    assert error.value.__suppress_context__
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert fake_sensitive not in ready.text

    aurora.get_secret_value.return_value = {
        "SecretString": json.dumps({"username": "lab", "password": fake_sensitive}),
    }
    monkeypatch.setattr(infra.psycopg, "connect", Mock(side_effect=psycopg.OperationalError(fake_sensitive)))
    with pytest.raises(infra.ConfigurationError) as connection_error:
        infra.database(infra.settings())
    assert fake_sensitive not in str(connection_error.value)
    assert connection_error.value.__suppress_context__
