"""Conexões externas configuradas exclusivamente pelo ambiente de execução."""

import os
from dataclasses import dataclass
from functools import lru_cache

import boto3
import psycopg
from botocore.config import Config
from psycopg.rows import dict_row


class ConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str
    bucket: str = ""
    region: str = "us-east-1"
    s3_endpoint_url: str | None = None


def settings() -> Settings:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ConfigurationError("DATABASE_URL não configurada")
    return Settings(
        database_url=database_url,
        bucket=os.getenv("S3_BUCKET", ""),
        region=os.getenv("AWS_REGION", "us-east-1"),
        s3_endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
    )


def database(config: Settings):
    return psycopg.connect(config.database_url, row_factory=dict_row, connect_timeout=4)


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
