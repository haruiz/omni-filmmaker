"""Read verification links from the isolated test outbox; not imported by application code."""

import asyncio
import json
import os
import sys

from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def verification_link(email: str) -> str:
    """Return email's newest captured link from explicitly configured test database."""
    url = os.environ["TEST_DATABASE_URL"]
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            encrypted = await connection.scalar(
                text(
                    "SELECT o.encrypted_payload FROM mail_outbox o JOIN account_challenges c ON c.id=o.challenge_id JOIN users u ON u.id=c.user_id WHERE u.email_normalized=:email ORDER BY o.created_at DESC LIMIT 1"
                ),
                {"email": email},
            )
        payload = Fernet(os.environ["OUTBOX_ENCRYPTION_KEY"].encode()).decrypt(
            encrypted.encode()
        )
        return json.loads(payload)["url"]
    finally:
        await engine.dispose()


if __name__ == "__main__":
    print(asyncio.run(verification_link(sys.argv[1])))
