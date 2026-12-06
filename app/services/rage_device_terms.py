"""Independent paid device terms on a Rage renewal. No ledger entry means base expiry."""

import asyncio
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, select, update

from app.config import settings
from app.database.models import ImportedDeviceSeat, Subscription, User
from app.services.panel_sync.expiry import approved_panel_end
from app.services.panel_sync.writer import enforce_registered_device_limit
from app.services.remnawave_service import RemnaWaveService
from app.utils.subscription_utils import imported_panel_write_blocked


logger = structlog.get_logger(__name__)
Seat = ImportedDeviceSeat


def seat_expiries(rows, old_limit, now):
    if any(row.state == 'review' for row in rows):
        raise ValueError('Device seats require reconciliation')
    if any(row.original_limit != old_limit for row in rows if row.state in ('term', 'trim')):
        raise ValueError('Independent device seats require limit reconciliation')
    expired_slots = sorted(row.slot for row in rows if row.state == 'expired')
    active = {}
    for row in rows:
        if row.state not in ('active', 'term'):
            continue
        slot = row.slot
        if row.state == 'active':
            # Legacy expiry lowered the limit without renumbering surviving slots.
            slot -= sum(expired < slot for expired in expired_slots)
        if slot in active or (slot > old_limit and row.expires_at > now):
            raise ValueError('Independent device seat differs from current limit')
        active[slot] = row.expires_at
    return active


async def validate_device_terms(db, sub):
    rows = (await db.scalars(select(Seat).where(Seat.subscription_id == sub.id))).all()
    seat_expiries(rows, sub.device_limit, datetime.now(UTC))


async def renew_device_terms(db, sub, old_limit, old_end, included, selected, days, now):
    """Call under the subscription lock after extending the base term."""
    rows = (await db.scalars(select(Seat).where(Seat.subscription_id == sub.id).with_for_update())).all()
    active = seat_expiries(rows, old_limit, now)
    end = sub.end_date
    extension = timedelta(days=days)
    if not rows and old_limit == selected and (selected <= included or max(now, old_end) + extension == end):
        return selected
    included = min(included, selected)
    terms = []
    for slot in range(included + 1, max(old_limit, selected) + 1):
        previous = active.get(slot, old_end if slot <= old_limit else now)
        if slot <= selected:
            previous = max(now, previous) + extension
        if previous > now:
            terms.append(previous)
    effective = included + len(terms)
    await db.execute(delete(Seat).where(Seat.subscription_id == sub.id))
    for slot, expiry in enumerate(terms, start=included + 1):
        if expiry != end:
            db.add(
                Seat(
                    subscription_id=sub.id,
                    slot=slot,
                    expires_at=expiry,
                    state='term',
                    original_limit=effective,
                    original_end=end,
                )
            )
    if effective < old_limit or any(row.state == 'trim' for row in rows):
        # A reactivated account may still have more registered HWIDs than its new paid cap.
        # Wait for the normal panel upsert to acknowledge that cap before touching registrations.
        db.add(
            Seat(
                subscription_id=sub.id, slot=0, expires_at=now, state='trim', original_limit=effective, original_end=end
            )
        )
    return effective


async def update_term_limit(db, sub, old_limit, new_limit):
    # A paid top-up covers the base term. Previously purchased shorter places
    # still expire independently, including after a later top-up.
    legacy = (
        await db.scalars(
            select(Seat)
            .where(Seat.subscription_id == sub.id, Seat.state.in_(('active', 'expired', 'review')))
            .with_for_update()
        )
    ).all()
    if legacy:
        now = datetime.now(UTC)
        expiries = seat_expiries(legacy, old_limit, now)
        await db.execute(delete(Seat).where(Seat.id.in_([row.id for row in legacy])))
        for slot, expiry in expiries.items():
            db.add(
                Seat(
                    subscription_id=sub.id,
                    slot=slot,
                    expires_at=expiry,
                    state='term',
                    original_limit=new_limit,
                    original_end=sub.end_date,
                )
            )
    await db.execute(
        update(Seat)
        .where(Seat.subscription_id == sub.id, Seat.state.in_(('term', 'trim')), Seat.original_limit == old_limit)
        .values(original_limit=new_limit)
    )


async def settle_device_terms(db, sid, now):
    uid = await db.scalar(select(Subscription.user_id).where(Subscription.id == sid))
    user = await db.scalar(select(User).where(User.id == uid).with_for_update())
    sub = await db.scalar(select(Subscription).where(Subscription.id == sid).with_for_update())
    rows = (
        await db.scalars(
            select(Seat)
            .where(Seat.subscription_id == sid, Seat.state.in_(('term', 'trim')))
            .order_by(Seat.slot)
            .with_for_update()
        )
    ).all()
    due = [row for row in rows if row.state == 'term' and row.expires_at <= now]
    if not sub or not user or (not due and not any(row.state == 'trim' for row in rows)):
        return
    if (
        user.status != 'active'
        or sub.actual_status not in {'active', 'trial'}
        or imported_panel_write_blocked(sub)
        or not sub.remnawave_id
        or sub.remnawave_id != user.remnawave_id
        or any(row.original_limit != sub.device_limit for row in rows)
    ):
        return
    limit = sub.device_limit - len(due)
    if limit < 1:
        raise ValueError('Invalid remaining device limit')
    async with RemnaWaveService().get_api_client() as api:
        owner = await api.get_user_by_id(sub.remnawave_id, enrich_happ_links=False)
        if not (
            owner
            and owner.id == sub.remnawave_id
            and owner.telegram_id == user.telegram_id
            and owner.short_uuid == sub.remnawave_short_uuid
            and owner.status.value == 'ACTIVE'
            and owner.expire_at
            in (
                approved_panel_end(sub.end_date, sub.imported_panel_identity),
                sub.end_date.replace(microsecond=sub.end_date.microsecond // 1000 * 1000),
            )
            and owner.hwid_device_limit in (sub.device_limit, limit)
        ):
            raise ValueError('Panel owner or device limit differs')
        if owner.hwid_device_limit != limit:
            owner = await api.update_user(owner.id, hwid_device_limit=limit)
            if (
                owner.id != sub.remnawave_id
                or owner.short_uuid != sub.remnawave_short_uuid
                or owner.hwid_device_limit != limit
            ):
                raise ValueError('Device limit was not acknowledged')
        await enforce_registered_device_limit(api, owner.id, limit)
    # Compact in slot order after expiry so the next renewal extends the right count.
    await db.execute(delete(Seat).where(Seat.subscription_id == sid, Seat.state.in_(('term', 'trim'))))
    for row in rows:
        if row.state == 'term' and row.expires_at > now:
            shift = sum(expired.slot < row.slot for expired in due)
            db.add(
                Seat(
                    subscription_id=sid,
                    slot=row.slot - shift,
                    expires_at=row.expires_at,
                    state='term',
                    original_limit=limit,
                    original_end=sub.end_date,
                )
            )
    sub.device_limit = limit
    await db.commit()


async def settle_due_device_terms(session_factory, after_id):
    """Rotate through small batches in the existing panel retry worker, including after restart."""
    if not settings.RAGE_CHAT_NAVIGATION or settings.REMNAWAVE_READ_ONLY:
        return after_id
    now = datetime.now(UTC)
    async with session_factory() as db:
        ids = (
            await db.scalars(
                select(Seat.subscription_id)
                .join(Subscription)
                .where(
                    Seat.state.in_(('term', 'trim')),
                    Seat.expires_at <= now,
                    Seat.subscription_id > after_id,
                    Subscription.end_date > now,
                    Subscription.status.in_(('active', 'trial')),
                )
                .distinct()
                .order_by(Seat.subscription_id)
                .limit(10)
            )
        ).all()
    deadline = asyncio.get_running_loop().time() + 15
    for sid in ids:
        if asyncio.get_running_loop().time() >= deadline:
            return after_id
        after_id = sid
        try:
            async with asyncio.timeout(5), session_factory() as db:
                await settle_device_terms(db, sid, now)
        except Exception as error:
            logger.warning('Rage device expiry pending', subscription_id=sid, error_type=type(error).__name__)
    return ids[-1] if ids else 0
