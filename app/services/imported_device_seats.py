"""Expire migrated independent seats locally. Panel differences remain operator decisions."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import ImportedDeviceSeat, Subscription


async def settle_expired_seats(db: AsyncSession, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    candidates = await db.scalars(
        select(ImportedDeviceSeat.subscription_id)
        .where(ImportedDeviceSeat.state == 'active', ImportedDeviceSeat.expires_at <= now)
        .distinct()
        .order_by(ImportedDeviceSeat.subscription_id)
        .limit(100)
    )
    subscription_ids = candidates.all()
    if not subscription_ids:
        return
    for subscription_id in subscription_ids:
        sub = await db.scalar(
            select(Subscription)
            .where(Subscription.id == subscription_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if sub is None:
            continue
        slots = (
            await db.scalars(
                select(ImportedDeviceSeat)
                .where(ImportedDeviceSeat.subscription_id == sub.id)
                .order_by(ImportedDeviceSeat.slot)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).all()
        expired = [s for s in slots if s.state == 'active' and s.expires_at <= now]
        if not expired:
            continue
        expected = slots[0].original_limit - sum(s.state == 'expired' for s in slots)
        # A changed term or device selection may reflect a subsequent purchase. Preserve
        # its cap until the operator reconciles the order against the original slots.
        unmodified = sub.end_date == slots[0].original_end and sub.device_limit == expected
        if unmodified and expected - len(expired) >= 2:
            sub.device_limit -= len(expired)
            for slot in expired:
                slot.state = 'expired'
        else:
            for slot in expired:
                slot.state = 'review'
    await db.commit()
