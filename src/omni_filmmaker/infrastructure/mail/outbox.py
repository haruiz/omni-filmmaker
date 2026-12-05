"""Lease-based encrypted mail delivery; successful/expired payloads are erased."""

import asyncio
import json
from datetime import timedelta
from smtplib import SMTPException

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from omni_filmmaker.application.ports.resources import Clock, Mail
from omni_filmmaker.infrastructure.observability import operation_event
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.challenges import (
    ChallengeRecord,
    MailOutboxRecord,
)


async def deliver_one(engine: Engine, cipher: Fernet, mail: Mail, clock: Clock) -> bool:
    """Deliver at most one due item from engine with cipher/mail/clock; return whether work existed."""
    now = clock.now()
    async with transaction(engine) as db:
        row = (
            await db.scalars(
                select(MailOutboxRecord)
                .where(
                    MailOutboxRecord.state.in_(["pending", "sending"]),
                    MailOutboxRecord.next_attempt_at <= now,
                    MailOutboxRecord.lease_until.is_(None)
                    | (MailOutboxRecord.lease_until <= now),
                )
                .with_for_update(skip_locked=True)
                .limit(1)
            )
        ).first()
        if row is None:
            return False
        challenge = await db.get(ChallengeRecord, row.challenge_id)
        if (
            row.expires_at <= now
            or challenge is None
            or challenge.consumed_at is not None
            or (row.attempts >= 5)
        ):
            row.state = "failed"
            row.encrypted_payload = None
            row.lease_until = None
            db.add(row)
            return True
        row.state = "sending"
        row.attempts += 1
        row.lease_until = now + timedelta(minutes=2)
        identifier, lease, payload = (row.id, row.lease_until, row.encrypted_payload)
        db.add(row)
    success = False
    try:
        decoded = json.loads(cipher.decrypt((payload or "").encode()))
        await asyncio.to_thread(
            mail.send, decoded["destination"], decoded["subject"], decoded["url"]
        )
        success = True
    except (SMTPException, OSError, InvalidToken, ValueError, KeyError):
        success = False
    async with transaction(engine) as db:
        row = (
            await db.scalars(
                select(MailOutboxRecord)
                .where(MailOutboxRecord.id == identifier)
                .with_for_update()
            )
        ).one()
        if row.state != "sending" or row.lease_until != lease:
            return True
        row.lease_until = None
        if success:
            row.state = "sent"
            row.encrypted_payload = None
        elif row.attempts >= 5 or row.expires_at <= clock.now():
            row.state = "failed"
            row.encrypted_payload = None
        else:
            row.state = "pending"
            row.next_attempt_at = clock.now() + timedelta(
                seconds=min(30 * 2**row.attempts, 900)
            )
        db.add(row)
    operation_event("outbox", "succeeded" if success else "retry")
    return True
