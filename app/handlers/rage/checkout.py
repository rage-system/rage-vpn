"""Fixed-price purchase and renewal form for the Rage Telegram storefront."""

import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from html import escape
from secrets import token_hex

from app.config import settings
from app.database.crud.subscription import should_carry_trial_remaining_days
from app.database.crud.tariff import get_tariffs_for_user
from app.database.crud.user import lock_user_for_pricing
from app.services.checkout_squad_validation import CheckoutSquadsUnavailableError, validate_checkout_squads
from app.services.cispay_recurrent_guard import has_conflicting_cispay
from app.services.rage_device_order import conflicting_device_invoice
from app.services.rage_device_terms import validate_device_terms
from app.services.rage_tariff_order import RageTariffOrder, create_invoice, fulfill, payment_options
from app.services.tariff_purchase_devices import DeviceSelectionError
from app.services.tariff_purchase_quote import PurchaseQuoteError, calculate_purchase_quote
from app.utils.fsm_selection import mutate_fsm_if_current
from app.utils.subscription_utils import resolve_tariff_purchase_device_limit

from .payment import payment_status, status_action
from .screens import Screen, back, button, expiry, money, renewable, stale, support


async def renewal(action, callback, user, db, state):
    order = action.startswith('rage:order:')
    choosing = action.startswith('rage:methods:')
    method = None
    if order or choosing:
        form_state = await state.get_state()
        form_data = await state.get_data()
        saved = form_data.get('rage_quote') or {}
        parts = action.split(':')
        if len(parts) != (4 if order else 3):
            return stale()
        token = parts[-1]
        method = parts[2] if order else None
        if token != saved.get('token') or saved.get('expires', 0) <= datetime.now(UTC).timestamp():
            return stale()
        action = saved['selection']
        user = await lock_user_for_pricing(db, user.id)
    if user.status != 'active' or not renewable(user):
        return Screen('Для этой подписки покупка недоступна.', [[support()], back()])
    sub = user.subscription
    tariffs = await get_tariffs_for_user(db, user.promo_group_id)
    if not tariffs:
        return Screen('Сейчас нет доступных тарифов.', [[support()], back()])
    if settings.is_multi_tariff_enabled():
        return Screen(
            'Выберите подписку или тариф.',
            [[button('Мои подписки', 'my_subscriptions')], [button('Тарифы', 'tariff_list')], back()],
        )
    if action == 'acct:renew':
        tariff = next((item for item in tariffs if sub and item.id == sub.tariff_id), None)
        if not tariff and len(tariffs) > 1:
            return Screen('Выберите тариф', [*[[button(t.name, f'rage:plan:{t.id}')] for t in tariffs], back()])
        tariff = tariff or tariffs[0]
        period = limit = None
    else:
        match = re.fullmatch(r'rage:(?:plan:(\d+)|quote:(\d+):(\d+):(\d+))', action)
        if not match:
            return stale()
        tariff_id = int(match[1] or match[2])
        tariff = next((t for t in tariffs if t.id == tariff_id), None)
        if not tariff:
            return stale()
        period = int(match[3]) if match[3] else None
        limit = int(match[4]) if match[4] else None
    if (
        tariff.is_daily
        or tariff.can_purchase_custom_traffic()
        or tariff.can_purchase_custom_days()
        or (sub and sub.tariff_id and sub.tariff_id != tariff.id)
    ):
        return Screen(
            'Параметры этого тарифа доступны в каталоге.', [[button('Открыть тарифы', 'tariff_list')], back()]
        )
    if sub and not sub.is_trial and sub.device_limit == 0 and tariff.device_limit:
        return Screen(
            'Для подписки с безлимитом устройств переход на ограниченный тариф требует сверки.', [[support()], back()]
        )
    periods = sorted(int(p) for p in (tariff.period_prices or {}))
    if not periods:
        return Screen('Для тарифа пока нет доступных периодов.', [[support()], back()])
    period = periods[0] if period is None else period
    try:
        # A callback also carries the count for a fixed tariff. Only a change needs validation.
        default = resolve_tariff_purchase_device_limit(tariff, sub)
        quote = await calculate_purchase_quote(
            tariff,
            user,
            sub,
            period_days=period,
            selected_device_limit=limit if limit != default else None,
            allow_renewal_selection=True,
        )
    except (DeviceSelectionError, PurchaseQuoteError):
        return stale()
    devices = quote.devices
    count = devices.effective_limit
    if period not in periods or (limit is not None and count != limit):
        return stale()
    pricing = quote.pricing
    selection = f'rage:quote:{tariff.id}:{period}:{count}'
    if not (order or choosing):
        token = token_hex(8)
    purchase = RageTariffOrder.from_quote(token, user, tariff, sub, period, quote)
    terms = [asdict(purchase), sub.end_date.isoformat() if sub and sub.end_date else None]
    if order or choosing:
        if terms != saved['terms']:
            return Screen(
                'Условия заказа изменились. Проверьте стоимость ещё раз.', [[button('Пересчитать', selection)], back()]
            )
        if sub:
            try:
                await validate_device_terms(db, sub)
            except ValueError:
                return Screen(
                    'Для оформления нужно сверить ранее оплаченные места. Обратитесь в поддержку.',
                    [[support()], back()],
                )
        options = await payment_options(db, user, pricing.final_total)
        if choosing:
            # Snapshot the displayed routes so an old key cannot select a newly enabled gateway.
            if not await mutate_fsm_if_current(
                state, form_state, form_data, updates={'rage_quote': {**saved, 'methods': list(options)}}
            ):
                return stale()
            rows = [[button(label, f'rage:order:{key}:{token}', style='success')] for key, label in options.items()]
            if not rows:
                rows.append([support()])
            rows.append(back(selection))
            title = 'Выберите способ оплаты' if pricing.final_total else 'Подтвердите активацию'
            detail = '' if options else '\n\nСейчас нет доступных способов оплаты.'
            return Screen(
                f'💳 <b>{title}</b>\n\n💎 {escape(tariff.name)} · {period} дн. · устройств: {count or "∞"}'
                f'\nИтого: {money(pricing.final_total)}{detail}',
                rows,
            )
        if method not in saved.get('methods', []) or method not in options:
            return Screen('Этот способ оплаты сейчас недоступен.', [[button('Вернуться к заказу', selection)], back()])
        if method not in {'free', 'rewards'}:
            if await has_conflicting_cispay(db, user_id=user.id, subscription_id=sub.id if sub else 0):
                return Screen('Для этой подписки уже оформлен автоплатёж.', [[support()], back()])
            try:
                await validate_checkout_squads(tariff.allowed_squads)
            except CheckoutSquadsUnavailableError as error:
                return Screen(error.message, [[support()], back()])
        if not await mutate_fsm_if_current(state, form_state, form_data, updates={'rage_quote': None}):
            return stale()
        if sub and (existing := await conflicting_device_invoice(db, purchase)) is not None:
            action = status_action(existing)
            await db.commit()
            screen = await payment_status(action, user, db)
            screen.text = 'У вас уже есть счёт на изменение подписки.\n\n' + screen.text
            return screen
        if method in {'free', 'rewards'}:
            if await fulfill(db, purchase, user):
                text = '✅ Подписка оформлена.'
                if purchase.amount:
                    text += f' Списано вознаграждений: {money(purchase.amount)}.'
                return Screen(text, [[button('👤 Личный кабинет', 'dashboard')]])
            return Screen(
                'Не удалось оформить подписку. Проверьте условия заказа.', [[button('Пересчитать', selection)], back()]
            )
        payment = await create_invoice(db, purchase, user, method)
        return await payment_status(status_action(payment), user, db)

    await state.update_data(
        restored_tariff_checkout=None,
        rage_quote=dict(
            token=token, selection=selection, terms=terms, expires=(datetime.now(UTC) + timedelta(hours=2)).timestamp()
        ),
    )
    now = datetime.now(UTC)
    until = max(now, sub.end_date) if sub and sub.end_date else now
    if sub and sub.is_trial and not should_carry_trial_remaining_days():
        until = now
    total = money(pricing.final_total)
    price = (
        f'<s>{money(pricing.original_total)}</s> {total}' if pricing.original_total != pricing.final_total else total
    )
    rows = [
        [
            button(
                ('✓ ' if p == period else '') + f'{p} дн.',
                f'rage:quote:{tariff.id}:{p}:{count}',
                style='primary' if p == period else None,
            )
            for p in periods[i : i + 3]
        ]
        for i in range(0, len(periods), 3)
    ]
    if devices.selectable:
        row = []
        if count > devices.min_limit:
            row.append(button('−', f'rage:quote:{tariff.id}:{period}:{count - 1}'))
        row.append(button(f'Устройства: {count}', 'noop'))
        if count < devices.max_limit:
            row.append(button('+', f'rage:quote:{tariff.id}:{period}:{count + 1}'))
        rows.append(row)
    seat_notice = ''
    if count > devices.included_limit:
        seat_notice = f'\nВключено: {devices.included_limit}. Дополнительных мест: {count - devices.included_limit} · {money(pricing.devices_price)} за период до применения промокода.'

    if sub and not sub.is_trial and sub.device_limit and count < sub.device_limit and sub.end_date > now:
        seat_notice += '\nРанее оплаченные места сохранятся до окончания их срока.'
    rows.append([button('🎟 Ввести промокод', 'rage:quote_promo')])
    label = 'Выбрать способ оплаты' if pricing.final_total else 'Перейти к активации'
    rows.extend([[button(label, f'rage:methods:{token}', style='success')], back()])
    return Screen(
        ('🔄 <b>Продлить подписку</b>' if sub else '🛒 <b>Купить подписку</b>')
        + f'\n\n💎 Тариф: {escape(tariff.name)}\nПериод: {period} дн.\nУстройства: {count or "∞"}\n'
        f'Цена: {price}\nСрок после оплаты: {expiry(until + timedelta(days=period))}{seat_notice}',
        rows,
        'rage-renew.png' if sub else None,
    )
