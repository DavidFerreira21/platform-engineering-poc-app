"""Conexões externas configuradas exclusivamente pelo ambiente de execução."""

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic

import boto3
import psycopg
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from psycopg.rows import dict_row


class ConfigurationError(RuntimeError):
    pass


RDS_CA_CERT = Path(__file__).resolve().parent / "certs" / "us-east-1-bundle.pem"
_CREDENTIAL_TTL_SECONDS = 60
_credential_lock = Lock()
_cached_credentials: tuple[tuple[str, str], float, tuple[str, str]] | None = None


@dataclass(frozen=True)
class Settings:
    database_url: str | None = field(default=None, repr=False)
    bucket: str = ""
    region: str = "us-east-1"
    s3_endpoint_url: str | None = None
    database_host: str = ""
    database_port: int = 5432
    database_name: str = ""
    database_secret_arn: str = ""


def settings() -> Settings:
    common = {
        "bucket": os.getenv("S3_BUCKET", ""),
        "region": os.getenv("AWS_REGION", "us-east-1"),
        "s3_endpoint_url": os.getenv("S3_ENDPOINT_URL") or None,
    }
    if database_url := os.getenv("DATABASE_URL"):
        return Settings(database_url=database_url, **common)

    host = os.getenv("DATABASE_HOST")
    port_raw = os.getenv("DATABASE_PORT", "5432")
    name = os.getenv("DATABASE_NAME")
    secret = os.getenv("DATABASE_CREDENTIAL_SECRET_ARN")
    if not (host and name and secret):
        raise ConfigurationError("Configure DATABASE_URL ou os metadados do Aurora")
    if not (port_raw.isascii() and port_raw.isdecimal() and len(port_raw) <= 5):
        raise ConfigurationError("DATABASE_PORT inválida")
    port = int(port_raw)
    if not 1 <= port <= 65535:
        raise ConfigurationError("DATABASE_PORT inválida")
    if common["region"] != "us-east-1":
        raise ConfigurationError("Aurora da POC usa o certificado RDS da região us-east-1")
    return Settings(
        database_host=host,
        database_port=port,
        database_name=name,
        database_secret_arn=secret,
        **common,
    )


@lru_cache(maxsize=4)
def secrets_manager(region: str):
    return boto3.client(
        "secretsmanager",
        region_name=region,
        config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 1}),
    )


def database_credentials(config: Settings) -> tuple[str, str]:
    global _cached_credentials
    key = (config.region, config.database_secret_arn)
    with _credential_lock:
        if _cached_credentials:
            cached_key, expires, credentials = _cached_credentials
            if cached_key == key and monotonic() < expires:
                return credentials
        _cached_credentials = None
        try:
            response = secrets_manager(config.region).get_secret_value(SecretId=config.database_secret_arn)
            payload = json.loads(response["SecretString"])
            username, secret = payload["username"], payload["password"]
            if not isinstance(username, str) or not username or not isinstance(secret, str) or not secret:
                raise ValueError
        except (BotoCoreError, ClientError, KeyError, TypeError, ValueError):
            raise ConfigurationError("Não foi possível carregar a credencial do Aurora") from None
        _cached_credentials = (key, monotonic() + _CREDENTIAL_TTL_SECONDS, (username, secret))
        return username, secret


def database(config: Settings):
    if config.database_url:
        return psycopg.connect(config.database_url, row_factory=dict_row, connect_timeout=4)
    if not RDS_CA_CERT.is_file():
        raise ConfigurationError("Certificado regional do Aurora não encontrado")
    username, secret = database_credentials(config)
    try:
        return psycopg.connect(
            host=config.database_host,
            port=config.database_port,
            dbname=config.database_name,
            user=username,
            password=secret,
            sslmode="verify-full",
            sslrootcert=str(RDS_CA_CERT),
            row_factory=dict_row,
            connect_timeout=4,
        )
    except (psycopg.Error, ValueError):
        raise ConfigurationError("Não foi possível conectar ao Aurora") from None


@lru_cache(maxsize=4)
def s3(region: str, endpoint: str | None):
    options = {"s3": {"addressing_style": "path"}} if endpoint else {}
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=endpoint,
        config=Config(connect_timeout=3, read_timeout=5, retries={"max_attempts": 1}, **options),
    )


class InvoiceStorage:
    def __init__(self, config: Settings):
        if not config.bucket:
            raise ConfigurationError("S3_BUCKET não configurada")
        self.bucket = config.bucket
        self.client = s3(config.region, config.s3_endpoint_url)

    def check(self):
        self.client.head_bucket(Bucket=self.bucket)

    def put(self, key: str, body: bytes):
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=body,
            ContentType="application/pdf",
        )

    def get(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        stream = response["Body"]
        try:
            return stream.read()
        finally:
            stream.close()
