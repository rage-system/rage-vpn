import hashlib
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import and_, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database.models import PromoCode, PromoCodeType, PromoCodeUse, User
from app.utils.timezone import local_day_start


logger = structlog.get_logger(__name__)


def _code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _promocode_candidates(code: str, hashes: set[str], upper_hash: str):
    return select(PromoCode).where(
        (func.upper(PromoCode.code) == code.upper())
        | PromoCode.legacy_code_hash.in_(hashes)
        | (PromoCode.legacy_terms['uppercase_code_hash'].as_string() == upper_hash)
    )


def _legacy_code_hashes(code: str) -> set[str]:
    # Older imports can contain only the original, case-sensitive digest.
    return {_code_hash(value) for value in (code, code.upper(), code.lower(), code.capitalize())}


async def promocode_code_exists(db: AsyncSession, code: str, *, exclude_id: int | None = None) -> bool:
    code = code.strip()
    query = _promocode_candidates(code, _legacy_code_hashes(code), _code_hash(code.upper()))
    if exclude_id is not None:
        query = query.where(PromoCode.id != exclude_id)
    return bool(await db.scalar(select(query.exists())))


async def get_promocode_by_code(db: AsyncSession, code: str) -> PromoCode | None:
    code = code.strip()
    hashes = _legacy_code_hashes(code)
    upper_hash = _code_hash(code.upper())
    result = await db.scalars(
        _promocode_candidates(code, hashes, upper_hash).options(
            selectinload(PromoCode.uses), selectinload(PromoCode.promo_group)
        )
    )
    # Imported display names can be internal IDs or administrative labels.
    # Only a spelling verified against the original digest is redeemable.
    matches = [
        promo
        for promo in result
        if not promo.legacy_code_hash
        or promo.legacy_code_hash in hashes
        or (promo.legacy_terms or {}).get('uppercase_code_hash') == upper_hash
        or _code_hash(promo.code) == promo.legacy_code_hash
    ]
    if len(matches) == 1:
        return matches[0]
    # Historical campaigns can differ only in case and grant different rewards.
    exact_hash = _code_hash(code)
    exact = [
        promo
        for promo in matches
        if promo.legacy_code_hash == exact_hash or (not promo.legacy_code_hash and promo.code == code)
    ]
    return exact[0] if len(exact) == 1 else None


async def get_promocode_by_id(db: AsyncSession, promo_id: int) -> PromoCode | None:
    """
    Получает промокод по ID с eager loading всех связанных данных.
    Используется для избежания lazy loading в async контексте.
    """
    result = await db.execute(
        select(PromoCode)
        .options(
            selectinload(PromoCode.uses), selectinload(PromoCode.promo_group), selectinload(PromoCode.redemption_group)
        )
        .where(PromoCode.id == promo_id)
    )
    return result.scalar_one_or_none()


async def check_promocode_validity(db: AsyncSession, code: str) -> dict:
    """
    Проверяет существование и валидность промокода без активации.
    Возвращает словарь с информацией о промокоде.
    """
    promocode = await get_promocode_by_code(db, code)

    if not promocode:
        return {'valid': False, 'error': 'not_found', 'promocode': None}

    if not promocode.is_valid:
        if promocode.current_uses >= promocode.max_uses:
            return {'valid': False, 'error': 'used', 'promocode': None}
        return {'valid': False, 'error': 'expired', 'promocode': None}

    return {'valid': True, 'error': None, 'promocode': promocode}


async def create_promocode(
    db: AsyncSession,
    code: str,
    type: PromoCodeType,
    balance_bonus_kopeks: int = 0,
    subscription_days: int = 0,
    traffic_gb: int = 0,
    max_uses: int = 1,
    valid_until: datetime | None = None,
    created_by: int | None = None,
    promo_group_id: int | None = None,
) -> PromoCode:
    promocode = PromoCode(
        code=code.strip().upper(),
        type=type.value,
        balance_bonus_kopeks=balance_bonus_kopeks,
        subscription_days=subscription_days,
        traffic_gb=traffic_gb,
        max_uses=max_uses,
        valid_until=valid_until,
        created_by=created_by,
        promo_group_id=promo_group_id,
    )

    db.add(promocode)
    await db.commit()
    await db.refresh(promocode)

    if promo_group_id:
        logger.info('✅ Создан промокод: с промогруппой ID', code=code, promo_group_id=promo_group_id)
    else:
        logger.info('✅ Создан промокод', code=code)
    return promocode


async def check_user_promocode_usage(db: AsyncSession, user_id: int, promocode_id: int) -> bool:
    result = await db.execute(
        select(PromoCodeUse).where(and_(PromoCodeUse.user_id == user_id, PromoCodeUse.promocode_id == promocode_id))
    )
    return result.scalar_one_or_none() is not None


def used_code_in_group(user_id: int, group_id: int):
    return (
        select(PromoCodeUse.id)
        .join(PromoCode, PromoCode.id == PromoCodeUse.promocode_id)
        .where(PromoCodeUse.user_id == user_id, PromoCode.redemption_group_id == group_id)
        .exists()
    )


async def reserve_grouped_promocode_use(db: AsyncSession, promo: PromoCode, user_id: int) -> PromoCodeUse | None:
    """The activation service holds the user and code locks. SQLite also checks at insert time."""
    if db.get_bind().dialect.name == 'sqlite':
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert

    return await db.scalar(
        insert(PromoCodeUse)
        .from_select(
            ['promocode_id', 'user_id', 'used_at'],
            select(literal(promo.id), literal(user_id), literal(datetime.now(UTC))).where(
                ~used_code_in_group(user_id, promo.redemption_group_id)
            ),
        )
        .on_conflict_do_nothing(index_elements=['user_id', 'promocode_id'])
        .returning(PromoCodeUse)
    )


async def create_promocode_use(db: AsyncSession, promocode_id: int, user_id: int) -> PromoCodeUse | None:
    from sqlalchemy.exc import IntegrityError

    if db.get_bind().dialect.name == 'sqlite':
        from sqlalchemy.dialects.sqlite import insert

        # A SAVEPOINT before SQLite's first write can commit independently of
        # the session transaction. INSERT starts the real transaction, while
        # ON CONFLICT preserves duplicate handling without a nested commit.
        result = await db.execute(
            insert(PromoCodeUse)
            .values(promocode_id=promocode_id, user_id=user_id, used_at=datetime.now(UTC))
            .on_conflict_do_nothing(index_elements=['user_id', 'promocode_id'])
            .returning(PromoCodeUse)
        )
        return result.scalar_one_or_none()

    promocode_use = PromoCodeUse(promocode_id=promocode_id, user_id=user_id, used_at=datetime.now(UTC))

    try:
        async with db.begin_nested():
            db.add(promocode_use)
            await db.flush()
    except IntegrityError:
        logger.warning(
            '⚠️ Дублирующая запись использования промокода (race condition)',
            promocode_id=promocode_id,
            user_id=user_id,
        )
        return None

    logger.info('📝 Записано использование промокода пользователем', promocode_id=promocode_id, user_id=user_id)
    return promocode_use


async def get_promocode_use_by_user_and_code(db: AsyncSession, user_id: int, promocode_id: int) -> PromoCodeUse | None:
    result = await db.execute(
        select(PromoCodeUse).where(and_(PromoCodeUse.user_id == user_id, PromoCodeUse.promocode_id == promocode_id))
    )
    return result.scalar_one_or_none()


async def count_user_recent_activations(db: AsyncSession, user_id: int, hours: int = 24) -> int:
    """Подсчитывает количество активаций промокодов пользователем за последние N часов."""
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    result = await db.execute(
        select(func.count(PromoCodeUse.id)).where(and_(PromoCodeUse.user_id == user_id, PromoCodeUse.used_at >= cutoff))
    )
    return result.scalar() or 0


async def get_user_promocodes(db: AsyncSession, user_id: int) -> list[PromoCodeUse]:
    result = await db.execute(
        select(PromoCodeUse).where(PromoCodeUse.user_id == user_id).order_by(PromoCodeUse.used_at.desc())
    )
    return result.scalars().all()


async def get_promocodes_list(
    db: AsyncSession, offset: int = 0, limit: int = 50, is_active: bool | None = None
) -> list[PromoCode]:
    query = select(PromoCode).options(selectinload(PromoCode.uses), selectinload(PromoCode.promo_group))

    if is_active is not None:
        query = query.where(PromoCode.is_active == is_active)

    query = query.order_by(PromoCode.created_at.desc()).offset(offset).limit(limit)

    result = await db.execute(query)
    return result.scalars().all()


async def get_promocodes_count(db: AsyncSession, is_active: bool | None = None) -> int:
    query = select(func.count(PromoCode.id))

    if is_active is not None:
        query = query.where(PromoCode.is_active == is_active)

    result = await db.execute(query)
    return result.scalar()


async def update_promocode(db: AsyncSession, promocode: PromoCode, **kwargs) -> PromoCode:
    for field, value in kwargs.items():
        if hasattr(promocode, field):
            setattr(promocode, field, value)

    promocode.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(promocode)

    return promocode


async def delete_promocode(db: AsyncSession, promocode: PromoCode) -> bool:
    try:
        from sqlalchemy import delete as sql_delete

        await db.execute(sql_delete(PromoCodeUse).where(PromoCodeUse.promocode_id == promocode.id))

        await db.delete(promocode)
        await db.commit()

        logger.info('🗑️ Удален промокод', code=promocode.code)
        return True

    except Exception as e:
        logger.error('Ошибка удаления промокода', error=e)
        await db.rollback()
        return False


async def get_active_discount_promocode_for_user(
    db: AsyncSession, user_id: int
) -> tuple[PromoCode | None, PromoCodeUse | None]:
    """
    Находит активный промокод на скидку, который сейчас действует у пользователя.
    Ищет по source-полю пользователя (promocode:CODE или rage:ID).

    Returns:
        Кортеж (PromoCode, PromoCodeUse) или (None, None) если ничего не найдено.
    """
    from app.database.models import User as UserModel

    user_result = await db.execute(select(UserModel).where(UserModel.id == user_id))
    user = user_result.scalar_one_or_none()
    if not user:
        return None, None

    source = getattr(user, 'promo_offer_discount_source', None)
    if not source:
        return None, None
    kind, _, key = source.partition(':')
    if kind == 'rage' and key.isascii() and key.isdigit() and len(key) <= 10 and int(key) <= 2_147_483_647:
        promocode = await db.get(PromoCode, int(key))
    elif kind == 'promocode':
        promocode = await get_promocode_by_code(db, key)
    else:
        return None, None
    if not promocode:
        return None, None

    use = await get_promocode_use_by_user_and_code(db, user_id, promocode.id)
    return promocode, use


async def get_promocode_statistics(db: AsyncSession, promocode_id: int) -> dict:
    total_uses_result = await db.execute(
        select(func.count(PromoCodeUse.id)).where(PromoCodeUse.promocode_id == promocode_id)
    )
    total_uses = total_uses_result.scalar()

    today = local_day_start()
    today_uses_result = await db.execute(
        select(func.count(PromoCodeUse.id)).where(
            and_(PromoCodeUse.promocode_id == promocode_id, PromoCodeUse.used_at >= today)
        )
    )
    today_uses = today_uses_result.scalar()

    recent_uses_result = await db.execute(
        select(PromoCodeUse, User)
        .join(User, PromoCodeUse.user_id == User.id)
        .where(PromoCodeUse.promocode_id == promocode_id)
        .order_by(PromoCodeUse.used_at.desc())
        .limit(10)
    )
    recent_uses_data = recent_uses_result.all()

    recent_uses = []
    for use, user in recent_uses_data:
        use.user_username = user.username
        use.user_full_name = user.full_name
        use.user_telegram_id = user.telegram_id
        recent_uses.append(use)

    return {'total_uses': total_uses, 'today_uses': today_uses, 'recent_uses': recent_uses}
