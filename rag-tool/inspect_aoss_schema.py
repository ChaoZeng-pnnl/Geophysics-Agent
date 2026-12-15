"""Pull index mappings and settings from AOSS (Amazon OpenSearch Serverless)."""

import json
import os
import sys

import boto3
from botocore.credentials import RefreshableCredentials
from dotenv import load_dotenv
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth

load_dotenv()

REGION = os.environ["AWS_REGION"]
ENDPOINT = os.environ["AOSS_ENDPOINT"].rstrip("/")
HOST = ENDPOINT.replace("https://", "")


def _auth() -> AWS4Auth:
    session = boto3.Session(
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        aws_session_token=os.environ.get("AWS_SESSION_TOKEN"),
        region_name=REGION,
    )
    creds = session.get_credentials().get_frozen_credentials()
    return AWS4Auth(
        creds.access_key,
        creds.secret_key,
        REGION,
        "aoss",
        session_token=creds.token,
    )


def _client() -> OpenSearch:
    return OpenSearch(
        hosts=[{"host": HOST, "port": 443}],
        http_auth=_auth(),
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=30,
    )


def main() -> None:
    client = _client()

    # List all indices
    indices = client.cat.indices(format="json", h="index,docs.count,store.size,health")
    index_names = [r["index"] for r in indices if not r["index"].startswith(".")]

    print(f"Found {len(index_names)} user index(es): {index_names}\n")

    schema: dict = {}

    for idx in index_names:
        mapping = client.indices.get_mapping(index=idx)
        settings = client.indices.get_settings(index=idx)
        schema[idx] = {
            "mappings": mapping.get(idx, {}).get("mappings", {}),
            "settings": settings.get(idx, {}).get("settings", {}),
        }
        print(f"=== {idx} ===")
        print(json.dumps(schema[idx]["mappings"], indent=2))
        print()

    out_path = "aoss_schema.json"
    with open(out_path, "w") as f:
        json.dump(schema, f, indent=2)
    print(f"Schema written to {out_path}")


if __name__ == "__main__":
    main()
