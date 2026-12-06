"""Pay the prorated device add-on from the device screen."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from secrets import token_hex

from app.config import settings
from app.database.crud.user import lock_user_for_pricing
from app.services.rage_device_order import RageDeviceOrder, conflicting_device_invoice, pay_device_rewards
from app.services.rage_device_terms import validate_device_terms
from app.services.rage_tariff_order import create_invoice, payment_options
from app.services.tariff_purchase_devices import prorated_device_price
from app.services.user_cart_service import user_cart_service
from app.utils.fsm_selection import mutate_fsm_if_current

from .brand import edit_screen
from .payment import payment_status, status_action
from .screens import Screen, back, button, expiry, money, stale, support


async def show_device_payment(callback, db, state, user, sub, tariff, target, price):
    token = token_hex(8)
    quote = RageDeviceOrder(
        token, user.id, sub.id, tariff.id, sub.remnawave_id, sub.device_limit, target, sub.end_date.isoformat(), price
    )
    if not quote.matches(user, sub):
        screen = stale()
    else:
        methods = await payment_options(db, user, price)
        await state.update_data(
            rage_device_quote={
                'terms': asdict(quote),
                'methods': list(methods),
                'expires': (datetime.now(UTC) + timedelta(hours=2)).timestamp(),
            }
        )
        text = (
            f'📱 <b>Докупка устройств</b>\n\nЛимит: {sub.device_limit} → {target}\n'
            f'Действует до {expiry(sub.end_date)}\nК оплате за дополнительные места: {money(price)}'
        )
        rows = [[button(label, f'rage:devicepay:{key}:{token}')] for key, label in methods.items()]
        if not rows:
            text += '\n\nДля этой суммы сейчас нет доступных способов оплаты.'
            rows.append([support()])
        screen = Screen(text, [*rows, back('devices')])
    await edit_screen(callback, screen.text, screen.markup)
    await callback.answer()


async def pay_for_devices(action, user, db, state):
    current_state = await state.get_state()
    data = await state.get_data()
    quote = data.get('rage_device_quote') or {}
    parts = action.split(':')
    if (
        len(parts) != 4
        or parts[2] not in quote.get('methods', [])
        or quote.get('expires', 0) <= datetime.now(UTC).timestamp()
    ):
        return stale()
    order = RageDeviceOrder(**quote['terms'])
    user = await lock_user_for_pricing(db, user.id)
    sub = user.subscription
    if order.token != parts[3] or not order.matches(user, sub):
        return stale()
    tariff = sub.tariff
    if not tariff or tariff.is_daily or settings.is_multi_tariff_enabled():
        return stale()
    try:
        await validate_device_terms(db, sub)
    except ValueError:
        return Screen(
            'Для докупки нужно сверить ранее оплаченные места. Обратитесь в поддержку.', [[support()], back('devices')]
        )
    maximum = tariff.max_device_limit or settings.MAX_DEVICES_LIMIT
    if (
        not tariff.device_price_kopeks
        or (maximum and order.device_limit > maximum)
        or prorated_device_price(user, sub, order.device_limit, tariff, tariff.device_price_kopeks)[0] != order.amount
        or parts[2] not in await payment_options(db, user, order.amount)
    ):
        return Screen('Условия докупки изменились. Выберите количество ещё раз.', [back('devices')])
    if not await mutate_fsm_if_current(state, current_state, data, updates={'rage_device_quote': None}):
        return stale()
    existing = await conflicting_device_invoice(db, order)
    if existing is not None:
        action = status_action(existing)
        # Release the buyer before status reconciliation takes the payment lock.
        await db.commit()
        screen = await payment_status(action, user, db)
        screen.text = 'У вас уже есть счёт на изменение подписки.\n\n' + screen.text
        return screen
    cart = await user_cart_service.get_user_cart(user.id)
    if cart and cart.get('cart_mode') == 'add_devices' and cart.get('subscription_id') == sub.id:
        if not await user_cart_service.delete_processed_cart(user.id, cart):
            return stale()
    if parts[2] in {'free', 'rewards'}:
        if await pay_device_rewards(db, user, order):
            return Screen(
                f'✅ Доступно устройств: {order.device_limit}. Списано вознаграждений: {money(order.amount)}.',
                [back('devices')],
            )
        return stale()
    payment = await create_invoice(db, order, user, parts[2])
    return await payment_status(status_action(payment), user, db)
