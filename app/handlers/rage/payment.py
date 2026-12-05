"""Render a new checkout's local webhook state without polling or re-submitting a payment."""

from datetime import UTC, datetime

from aiogram.types import InlineKeyboardButton

from app.database.crud.freekassa import get_freekassa_payment_by_id
from app.services.rage_tariff_order import is_direct_payment

from .screens import Screen, active_link, back, button, money, stale, support


async def payment_status(action, user, db):
    payment_id = action.removeprefix('rage:payment:')
    if not payment_id.isascii() or not payment_id.isdigit() or not 0 < int(payment_id) <= 2_147_483_647:
        return stale()
    payment = await get_freekassa_payment_by_id(db, int(payment_id))
    if not payment or payment.user_id != user.id:
        return stale()
    rows = []
    if payment.status == 'review':
        status = f'Оплата получена. Заказ №{payment.id} требует сверки. Обратитесь в поддержку.'
    elif payment.status == 'paid_waiting':
        status = 'Оплата получена. Оформляем подписку.'
        rows.append([button('Проверить оплату', action)])
    elif payment.is_success:
        status = 'Оплата подтверждена. Состояние подписки можно посмотреть в кабинете.'
        if active_link(user.subscription):
            rows.append([button('Подключить устройство', 'connect')])
    elif payment.status == 'pending' and not payment.is_paid:
        if payment.expires_at and payment.expires_at <= datetime.now(UTC):
            status = 'Срок счёта истёк. Если деньги списаны, обратитесь в поддержку.'
        else:
            status = 'Ожидаем подтверждение платежа.'
            if payment.payment_url and not user.restriction_topup:
                rows.append([InlineKeyboardButton(text='Открыть счёт', url=payment.payment_url)])
            elif not payment.payment_url:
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
    return Screen(f'💳 <b>Оплата · FreeKassa</b>\n\n{details}Сумма: {money(payment.amount_kopeks)}\n{status}', rows)
