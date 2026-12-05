"""Render a new checkout's local webhook state without polling or re-submitting a payment."""

from datetime import UTC, datetime

from aiogram.types import InlineKeyboardButton
from sqlalchemy import literal, select, union_all

from app.database.crud.freekassa import get_freekassa_payment_by_id
from app.database.crud.platega import get_platega_payment_by_id
from app.database.models import FreekassaPayment, PlategaPayment
from app.services.rage_tariff_order import ORDER_TYPE, is_direct_payment

from .screens import Screen, active_link, back, button, money, stale, support


def status_action(payment):
    prefix = 'rage:payment:pg:' if isinstance(payment, PlategaPayment) else 'rage:payment:'
    return prefix + str(payment.id)


async def latest_payment_action(db, user_id):
    fk = select(FreekassaPayment.id, FreekassaPayment.created_at, literal('').label('prefix')).where(
        FreekassaPayment.user_id == user_id, FreekassaPayment.status.in_(['pending', 'review', 'paid_waiting'])
    )
    pg = select(PlategaPayment.id, PlategaPayment.created_at, literal('pg:').label('prefix')).where(
        PlategaPayment.user_id == user_id,
        PlategaPayment.metadata_json['type'].as_string() == ORDER_TYPE,
        PlategaPayment.status.in_(['PENDING', 'INPROGRESS', 'review', 'paid_waiting']),
    )
    candidates = union_all(fk, pg).subquery()
    row = (
        await db.execute(select(candidates).order_by(candidates.c.created_at.desc(), candidates.c.id.desc()).limit(1))
    ).first()
    return f'rage:payment:{row.prefix}{row.id}' if row else None


async def payment_status(action, user, db):
    payment_id = action.removeprefix('rage:payment:')
    pg = payment_id.startswith('pg:')
    if pg:
        payment_id = payment_id.removeprefix('pg:')
    if not payment_id.isascii() or not payment_id.isdigit() or not 0 < int(payment_id) <= 2_147_483_647:
        return stale()
    get_payment = get_platega_payment_by_id if pg else get_freekassa_payment_by_id
    payment = await get_payment(db, int(payment_id))
    if not payment or payment.user_id != user.id or (pg and not is_direct_payment(payment)):
        return stale()
    provider = 'Platega' if pg else 'FreeKassa'
    success = (payment.status == 'CONFIRMED' and payment.is_paid) if pg else payment.is_success
    rows = []
    if payment.status == 'review':
        status = f'Заказ №{payment.id} требует сверки. Обратитесь в поддержку.'
    elif payment.status == 'paid_waiting':
        status = 'Оплата получена. Оформляем подписку.'
        rows.append([button('Проверить оплату', action)])
    elif success and is_direct_payment(payment) and getattr(user.subscription, 'pending_panel_expire_at', None):
        status = 'Оплата подтверждена. Ожидаем обновления доступа в VPN. Повторно оплачивать не нужно.'
        rows.append([button('Проверить оплату', action)])
    elif success:
        status = 'Оплата подтверждена. Состояние подписки можно посмотреть в кабинете.'
        if active_link(user.subscription):
            rows.append([button('Подключить устройство', 'connect')])
    elif payment.status.lower() in {'pending', 'inprogress'} and not payment.is_paid:
        if payment.expires_at and payment.expires_at <= datetime.now(UTC):
            status = 'Срок счёта истёк. Если деньги списаны, обратитесь в поддержку.'
        else:
            status = 'Ожидаем подтверждение платежа.'
            url = payment.redirect_url if pg else payment.payment_url
            if url and not user.restriction_topup:
                rows.append([InlineKeyboardButton(text='Открыть счёт', url=url)])
            elif not url:
                status = f'Ссылка на счёт №{payment.id} пока недоступна. Проверьте статус или обратитесь в поддержку.'
        rows.append([button('Проверить оплату', action)])
    else:
        status = 'Платёж не подтверждён. Если деньги списаны, обратитесь в поддержку.'
    rows.extend([[support()], back()])
    details = ''
    if is_direct_payment(payment):
        order = payment.metadata_json['order']
        details = (
            f'Заказ №{payment.id} · {int(order["period_days"])} дн. · устройств: {int(order["device_limit"]) or "∞"}\n'
        )
    return Screen(f'💳 <b>Оплата · {provider}</b>\n\n{details}Сумма: {money(payment.amount_kopeks)}\n{status}', rows)
