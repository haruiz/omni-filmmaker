"""Run one HTTP exchange in a fresh process against the persistent ADK API."""

import json
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from google.adk.cli.fast_api import get_fast_api_app


def main() -> None:
    """Read one request from stdin and write its HTTP response as JSON to stdout."""
    request = json.load(sys.stdin)
    app = get_fast_api_app(
        agents_dir=str(Path(__file__).parent),
        session_service_uri=os.environ["FIXTURE_ADK_DATABASE_URL"],
        session_db_kwargs={
            "connect_args": {"options": os.environ["FIXTURE_DB_OPTIONS"]}
        },
        web=False,
        use_local_storage=False,
    )
    with TestClient(app) as client:
        response = client.request(
            request["method"], request["path"], json=request.get("body")
        )
        print(json.dumps({"status": response.status_code, "body": response.text}))


if __name__ == "__main__":
    main()
