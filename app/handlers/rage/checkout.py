"""Read-only renewal form. Bedolaga owns the checkout, cart and payment confirmation."""

import re
from datetime import UTC, datetime, timedelta
from html import escape
from secrets import token_hex

from app.config import settings
from app.database.crud.subscription import should_carry_trial_remaining_days
from app.database.crud.tariff import get_tariffs_for_user
from app.handlers.subscription.tariff_purchase import select_tariff_period
from app.services.tariff_purchase_devices import DeviceSelectionError, resolve_purchase_device_selection
from app.services.tariff_purchase_quote import PurchaseQuoteError, calculate_purchase_quote
from app.utils.fsm_selection import mutate_fsm_if_current

from .screens import Screen, back, button, expiry, money, renewable, stale, support


async def renewal(action, callback, user, db, state):
    if not renewable(user):
        return Screen('Для этой подписки покупка недоступна.', [[support()], back()])
    sub = user.subscription
    tariffs = await get_tariffs_for_user(db, user.promo_group_id)
    if not tariffs:
        return Screen('Сейчас нет доступных тарифов.', [[support()], back()])
    if settings.is_multi_tariff_enabled():
        return Screen(
            'Выберите подписку или тариф.',
            [[button('Мои подписки', 'my_subscriptions')], [button('Тарифы', 'menu_buy')], back()],
        )
    order = action.startswith('rage:order:')
    if order:
        form_state = await state.get_state()
        form_data = await state.get_data()
        saved = form_data.get('rage_quote') or {}
        if action != 'rage:order:' + saved.get('token', '') or saved.get('expires', 0) <= datetime.now(UTC).timestamp():
            return stale()
        action = saved['selection']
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
        return Screen('Параметры этого тарифа доступны в каталоге.', [[button('Открыть тарифы', 'menu_buy')], back()])
    periods = sorted(int(p) for p in (tariff.period_prices or {}))
    if not periods:
        return Screen('Для тарифа пока нет доступных периодов.', [[support()], back()])
    period = periods[0] if period is None else period
    try:
        # A paid renewal preserves paid seats. Zero is also the unlimited device limit.
        selected = limit if sub is None or sub.is_trial else None
        if not resolve_purchase_device_selection(tariff, sub, None).selectable:
            selected = None
        quote = await calculate_purchase_quote(tariff, user, sub, period_days=period, selected_device_limit=selected)
    except (DeviceSelectionError, PurchaseQuoteError):
        return stale()
    devices = quote.devices
    count = devices.effective_limit
    if period not in periods or (limit is not None and count != limit):
        return stale()
    pricing = quote.pricing
    selection = f'rage:quote:{tariff.id}:{period}:{count}'
    terms = [sub.id if sub else None, sub.end_date.isoformat() if sub and sub.end_date else None, pricing.final_total]
    if order:
        if terms != saved['terms']:
            return Screen(
                'Условия заказа изменились. Проверьте стоимость ещё раз.', [[button('Пересчитать', selection)], back()]
            )
        if not await mutate_fsm_if_current(
            state,
            form_state,
            form_data,
            updates={
                'rage_quote': None,
                'tariff_device_selection': {'tariff_id': tariff.id, 'limit': count} if devices.selectable else None,
            },
        ):
            return stale()
        await select_tariff_period(
            callback.model_copy(update={'data': f'tariff_period:{tariff.id}:{period}'}).as_(callback.bot),
            user,
            db,
            state,
        )
        return None

    token = token_hex(8)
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
        row.append(button(str(count), 'noop'))
        if count < devices.max_limit:
            row.append(button('+', f'rage:quote:{tariff.id}:{period}:{count + 1}'))
        rows.append(row)
    rows.append([button('🎟 Ввести промокод', 'rage:quote_promo')])
    label = 'Оплатить с баланса' if user.balance_kopeks >= pricing.final_total else 'Перейти к оплате'
    rows.extend(
        [[button(label if pricing.final_total else 'Активировать', 'rage:order:' + token, style='success')], back()]
    )
    return Screen(
        ('🔄 <b>Продлить подписку</b>' if sub else '🛒 <b>Купить подписку</b>')
        + f'\n\n💎 Тариф: {escape(tariff.name)}\nПериод: {period} дн.\nУстройства: {count or "∞"}\n'
        f'Цена: {price}\nСрок после оплаты: {expiry(until + timedelta(days=period))}\nБаланс: {money(user.balance_kopeks)}',
        rows,
        'rage-renew.png' if sub else None,
    )
