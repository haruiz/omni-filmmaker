"""Supervised encrypted-mail delivery and five-minute abandoned-upload cleanup."""

import argparse
import asyncio
import logging
import time

from cryptography.fernet import Fernet
from sqlalchemy.exc import SQLAlchemyError

from omni_filmmaker.application.use_cases.cleanup_uploads import cleanup_one
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.mail.outbox import deliver_one
from omni_filmmaker.infrastructure.mail.smtp import SMTPMail
from omni_filmmaker.infrastructure.observability import maintenance_metrics
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)
from omni_filmmaker.infrastructure.settings import get_settings


async def run() -> None:
    """Run up to 100 deliveries per pass; --once performs one pass without sleeping."""
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    resources = Resources(get_settings())
    cipher = Fernet(
        resources.settings.outbox_encryption_key.get_secret_value().encode()
    )
    mail = SMTPMail(resources.settings)
    next_cleanup = 0.0
    try:
        while True:
            for _ in range(100):
                if not await deliver_one(
                    resources.engine, cipher, mail, resources.clock
                ):
                    break
            try:
                if time.monotonic() < next_cleanup:
                    await asyncio.sleep(5)
                    continue
                next_cleanup = time.monotonic() + 300
                for _ in range(100):
                    if not await cleanup_one(
                        ProjectRepository(resources.engine),
                        resources.storage,
                        resources.clock,
                    ):
                        break
            except (ApplicationError, SQLAlchemyError):
                logging.getLogger(__name__).error("cleanup_failed")
            try:
                await maintenance_metrics(resources.engine, resources.clock.now())
            except SQLAlchemyError:
                logging.getLogger(__name__).error("maintenance_metrics_unavailable")
            if args.once:
                break
            await asyncio.sleep(5)
    finally:
        await resources.close()


def main() -> None:
    """Run the maintenance worker in one process-owned event loop."""
    asyncio.run(run())


if __name__ == "__main__":
    main()
