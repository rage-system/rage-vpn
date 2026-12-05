"""Show the checkout status and reconcile a personal invoice on an explicit check."""

from datetime import UTC, datetime

import structlog
from aiogram.types import InlineKeyboardButton
from sqlalchemy import literal, select, union_all

from app.database.crud.freekassa import get_freekassa_payment_by_id
from app.database.crud.platega import get_platega_payment_by_id
from app.database.models import FreekassaPayment, PlategaPayment
from app.services.rage_tariff_order import ORDER_TYPE, finish_provider_payment, is_direct_payment

from .brand import render
from .screens import Screen, active_link, back, button, money, stale, support


logger = structlog.get_logger(__name__)


def status_action(payment):
    prefix = 'rage:payment:pg:' if isinstance(payment, PlategaPayment) else 'rage:payment:'
    return prefix + str(payment.id)


async def send_order_confirmation(bot, chat_id, action, order, *, review):
    if review:
        message = f'Оплата {money(order.amount)} получена. Заказ требует сверки. Повторно оплачивать не нужно.'
        rows = [[support()]]
    elif order.kind == 'add_devices':
        message = f'✅ Оплата {money(order.amount)} подтверждена. Лимит устройств увеличен с {order.old_limit} до {order.device_limit}.'
        rows = [[button('📱 Устройства', 'devices')]]
    else:
        message = f'✅ Получена оплата {money(order.amount)} за подписку на {order.period_days} дн.'
        rows = [[button('👤 Личный кабинет', 'dashboard')]]
    rows.append([button('Статус заказа', action)])
    await render(bot, chat_id, message, Screen(message, rows).markup)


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


async def payment_status(action, user, db, *, check_with_provider=False, bot=None):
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
    feedback = None
    hide_invoice = False
    if (
        check_with_provider
        and pg
        and payment.platega_transaction_id
        and not payment.is_paid
        and payment.status in {'PENDING', 'INPROGRESS', 'EXPIRED', 'CANCELED', 'FAILED'}
    ):
        from app.services.payment_service import PaymentService

        result = await PaymentService(bot).get_platega_payment_status(db, payment.id)
        await db.refresh(payment)
        await db.refresh(user, ['subscriptions'])
        hide_invoice = not result or not result.get('accepted')
        if not result or not result.get('remote'):
            feedback = 'Platega пока не ответила. Если деньги списаны, повторно оплачивать не нужно.'
        elif not result.get('accepted'):
            feedback = (
                'Данные Platega расходятся с заказом. Требуется сверка в поддержке. Повторно оплачивать не нужно.'
            )
        else:
            feedback = 'Статус проверен в Platega. Ожидаем подтверждения платежа.'
    if (
        payment.status == 'paid_waiting'
        and payment.is_paid
        and is_direct_payment(payment)
        and (check_with_provider or payment.metadata_json['order'].get('kind') == 'add_devices')
    ):
        # Resume fulfillment of an already authenticated payment under its existing receipt lock.
        try:
            await finish_provider_payment(db, payment, None)
        except Exception as error:
            logger.warning(
                'Rage order reconciliation deferred', payment_id=int(payment_id), error_type=type(error).__name__
            )
            await db.rollback()
        await db.refresh(payment)
        await db.refresh(user)
        await db.refresh(user, ['subscriptions'])
    provider = 'Platega' if pg else 'FreeKassa'
    success = (payment.status == 'CONFIRMED' and payment.is_paid) if pg else payment.is_success
    rows = []
    if payment.status == 'review':
        status = f'Заказ №{payment.id} требует сверки. Обратитесь в поддержку. Повторно оплачивать не нужно.'
        if pg and (payment.callback_payload or {}).get('review_reason') == 'amount_mismatch':
            status = 'Platega подтвердила платёж, но сумма отличается от цены заказа. Обратитесь в поддержку. Повторно оплачивать не нужно.'
    elif pg and payment.status == 'CREATE_NOT_SENT' and not payment.is_paid:
        status = 'Не удалось соединиться с Platega для создания счёта. Можно выбрать способ оплаты ещё раз.'
        order = payment.metadata_json['order']
        target = (
            'subscription_change_devices'
            if order.get('kind') == 'add_devices'
            else f'rage:quote:{order["tariff_id"]}:{order["period_days"]}:{order["device_limit"]}'
        )
        rows.append([button('Вернуться к заказу', target)])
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
        if hide_invoice:
            status = feedback
        elif payment.expires_at and payment.expires_at <= datetime.now(UTC):
            status = 'Срок счёта истёк. Если деньги списаны, обратитесь в поддержку.'
        else:
            status = feedback or 'Ожидаем подтверждение платежа.'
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
        if order.get('kind') == 'add_devices':
            details = f'Докупка устройств · лимит {int(order["old_limit"])} → {int(order["device_limit"])}\n'
            if payment.status == 'paid_waiting':
                status = 'Оплата получена. Ожидаем подтверждения лимита устройств.'
            elif success:
                status = 'Оплата подтверждена. Лимит устройств увеличен.'
        else:
            details = f'Заказ №{payment.id} · {int(order["period_days"])} дн. · устройств: {int(order["device_limit"]) or "∞"}\n'
    return Screen(f'💳 <b>Оплата · {provider}</b>\n\n{details}Сумма: {money(payment.amount_kopeks)}\n{status}', rows)
