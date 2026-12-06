"""Compatibility entry points. Legacy callbacks may navigate but cannot execute an order."""

from datetime import UTC, datetime, timedelta
from html import escape

from aiogram import Dispatcher, F, types
from aiogram.filters import Command

from app.config import settings
from app.database.crud.referral import get_referral_purchase_counts
from app.database.crud.tariff import get_tariff_by_id
from app.database.crud.user import get_user_by_telegram_id
from app.database.database import AsyncSessionLocal
from app.handlers.menu import build_main_menu_keyboard
from app.handlers.subscription.devices import get_current_devices_count
from app.localization.texts import get_texts
from app.services.blacklist_service import blacklist_service
from app.services.gift_purchase_service import is_gift_enabled
from app.services.rage_profile_link import held_profile_link
from app.services.referral_service import referral_payment_reward
from app.services.referral_withdrawal_service import referral_withdrawal_service
from app.services.user_cart_service import user_cart_service
from app.states import BalanceStates, PromoCodeStates
from app.utils.user_utils import get_effective_referral_commission_percent

from . import screens
from .brand import edit_screen, render
from .checkout import renewal
from .device_checkout import pay_for_devices
from .devices import device_screen
from .payment import latest_payment_action, payment_status
from .preferences import preferences
from .screens import Screen, back, button, money, stale, support


# Only the explicitly listed read-only destinations are translated. Historical IDs
# for invoices, redemptions, campaigns, payouts and profiles belong to the old DB.
LEGACY_ACTIONS = {
    'dashboard',
    'profile',
    'devices',
    'connect',
    'plans',
    'pay',
    'mockpay',
    'privacy',
    'phone',
    'regions',
    'support',
    'lte',
    'about',
    'menu',
    'cancel',
    'promo:cabinet',
    'subscription_connect',
    'menu_referrals',
    'menu_balance',
    'balance_topup',
}
PURCHASE_ENTRIES = {
    'menu_buy',
    'subscription_purchase',
    'subscription_upgrade',
    'subscription_extend',
    'simple_subscription_purchase',
    'simple_subscription_confirm_purchase',
    'simple_subscription_pay_with_balance',
}
PREFIXES = ('rage:', 'ob:', 'acct:', 'rn:', 'ref:', 'xpay:', 'xcheck', 'gift:recovery_', 'mk:', 'bp:')


async def referrals(user, db, bot):
    if not settings.is_referral_program_enabled() or not user.referral_code:
        return Screen('Реферальная программа сейчас недоступна.', [back()])
    invited, paid = await get_referral_purchase_counts(db, user.id)
    stats = await referral_withdrawal_service.get_referral_balance_stats(db, user.id)
    link = settings.get_bot_referral_link(user.referral_code, (await bot.get_me()).username)
    rows = []
    if settings.is_referral_withdrawal_enabled():
        rows.append([button('Вывести вознаграждения', 'referral_withdrawal')])
    rows.extend(
        [
            [types.InlineKeyboardButton(text='Пригласить друзей', switch_inline_query='invite')],
            [button('QR-код', 'referral_show_qr')],
            [button('Статистика и настройки', 'rage:ref_details')],
            [button('История операций', 'balance_history')],
            back(),
        ]
    )
    percent = get_effective_referral_commission_percent(user)
    terms = 'Условия начисления доступны в разделе «Статистика и настройки».'
    if not settings.is_referral_levels_scheme():
        terms = f'Базовая ставка: {percent}% после комиссии платёжного сервиса.'
        terms += f' Пример по этой ставке: с оплаты 1 200 ₽ — {money(referral_payment_reward(120000, percent))}.'
    text = (
        f'👥 <b>Реферальная программа</b>\n\n{terms}\n'
        f'Ссылка для приглашения:\n<code>{escape(link)}</code>\n\nПриглашено: {invited}\n'
        f'Оплатили подписку: {paid}\n'
        f'Доступно вознаграждений: {money(stats["available_referral"])}'
    )
    if settings.is_referral_withdrawal_enabled():
        text += '\nВывод доступен от ' + money(settings.REFERRAL_WITHDRAWAL_MIN_AMOUNT_KOPEKS)
    if stats['pending']:
        text += '\nОжидает вывода: ' + money(stats['pending'])
    return Screen(text, rows, 'rage-referral.png')


async def invite(query: types.InlineQuery):
    results = []
    if settings.is_referral_program_enabled() and query.query.strip().lower() in {'', 'invite'}:
        blocked, _ = await blacklist_service.is_user_blacklisted(query.from_user.id, query.from_user.username)
        if blocked:
            await query.answer([], is_personal=True, cache_time=0)
            return
        async with AsyncSessionLocal() as db:
            user = await get_user_by_telegram_id(db, query.from_user.id)
            if user and user.status == 'active' and user.referral_code:
                link = settings.get_bot_referral_link(user.referral_code, (await query.bot.get_me()).username)
                results.append(
                    types.InlineQueryResultArticle(
                        id='invite',
                        title='Приглашение в Rage VPN',
                        description='Друг перейдёт по вашей реферальной ссылке',
                        input_message_content=types.InputTextMessageContent(
                            message_text='Привет! Подключись к Rage VPN по моей ссылке:\n\n' + escape(link),
                            parse_mode='HTML',
                        ),
                        reply_markup=types.InlineKeyboardMarkup(
                            inline_keyboard=[[types.InlineKeyboardButton(text='🤝 Подключить VPN', url=link)]]
                        ),
                    )
                )
    await query.answer(results, is_personal=True, cache_time=0)


async def more(user, db):
    keyboard = await build_main_menu_keyboard(user, db, extra_features=True)
    primary = {
        'menu_balance',
        'balance_topup',
        'menu_trial',
        'menu_referrals',
        'menu_promocode',
        'subscription_connect',
        'back_to_menu',
    }
    primary.update(PURCHASE_ENTRIES)
    if not screens.renewable(user):
        primary.update({'return_to_saved_cart', 'subscription_resume_checkout'})
    link = screens.active_link(user.subscription)
    rows = [
        [b for b in row if b.callback_data not in primary and not b.web_app and not (link and b.url == link)]
        for row in keyboard.inline_keyboard
    ]
    if await is_gift_enabled(db) and not any(b.callback_data == 'subscription_gift' for row in rows for b in row):
        rows.append([button('Подарить подписку', 'subscription_gift')])
    latest = await latest_payment_action(db, user.id)
    if latest:
        rows.insert(0, [button('Проверить последний счёт', latest)])
    return Screen(
        '⚡ <b>Ещё</b>\n\nВыберите раздел.',
        [*filter(None, rows), [button('Уведомления', 'rage:notifications')], back()],
    )


async def navigate(callback, db_user, db, state):
    message = callback.message
    if (
        not db_user
        or not message
        or message.chat.type != 'private'
        or (
            callback.from_user.id != message.chat.id
            or callback.from_user.id != db_user.telegram_id
            or db_user.status != 'active'
        )
    ):
        await callback.answer('Откройте личный чат и выполните /start.', show_alert=True)
        return
    action = callback.data
    if await state.get_state() == PromoCodeStates.waiting_for_code.state:
        await state.clear()
    sub = db_user.subscription
    if action in {'menu', 'ob:home', 'cancel'}:
        await state.clear()
        screen = screens.home(db_user)
    elif action in {'dashboard', 'profile'}:
        await state.clear()
        invited, _ = await get_referral_purchase_counts(db, db_user.id)
        wallet = await referral_withdrawal_service.get_referral_balance_stats(db, db_user.id)
        count = await get_current_devices_count(db_user, sub) if sub else '—'
        screen = screens.cabinet(
            db_user, invited, wallet['available_referral'], count, profile_link=await held_profile_link(db, db_user)
        )
    elif action in {'about', 'ob:about', 'acct:about', 'lte', 'phone', 'privacy'}:
        screen = screens.about('dashboard' if action == 'acct:about' else 'ob:home')
        if action == 'phone':
            screen.text = 'Для подключения VPN номер телефона не требуется.'
        elif action == 'privacy':
            screen.text = 'Как обрабатываются данные аккаунта, описано в политике конфиденциальности.'
        if action != 'acct:about':
            screen.rows.insert(-1, [button('👤 Личный кабинет', 'dashboard')])
    elif action == 'support':
        screen = Screen('💬 Напишите нам в поддержку.', [[support()], back('ob:home')])
    elif action == 'regions':
        from app.handlers.subscription.devices import get_servers_display_names

        names = (
            await get_servers_display_names(sub.connected_squads, db_user.language) if sub else 'Подписка не выбрана.'
        )
        screen = Screen('🌍 <b>Серверы подписки</b>\n' + names, [back()])
    elif action == 'menu_balance':
        screen = Screen(
            '💳 <b>Вознаграждения</b>',
            [
                [button('Реферальная программа', 'acct:referral')],
                [button('История операций', 'balance_history')],
                back(),
            ],
        )
    elif action.startswith('rage:devicepay:'):
        screen = await pay_for_devices(action, db_user, db, state)
    elif action.startswith('topup_amount|'):
        cart = await user_cart_service.get_user_cart(db_user.id)
        if cart and cart.get('cart_mode') == 'add_devices':
            screen = Screen(
                'Откройте докупку устройств и подтвердите актуальное количество.',
                [[button('Докупить устройство', 'subscription_change_devices')], back('devices')],
            )
        elif cart:
            screen = await renewal('acct:renew', callback, db_user, db, state)
        else:
            screen = stale()
    elif action in PURCHASE_ENTRIES or action == 'balance_topup' or action.startswith('topup_'):
        screen = await renewal('acct:renew', callback, db_user, db, state)
    elif action == 'rage:more':
        screen = await more(db_user, db)
    elif action == 'rage:ref_details':
        from app.handlers.referral import show_referral_info

        await show_referral_info(callback, db_user, db)
        return
    elif action in {'acct:referral', 'menu_referrals', 'ref:cancel'}:
        await state.clear()
        screen = await referrals(db_user, db, callback.bot)
    elif action == 'ref:qr':
        from app.handlers.referral import show_referral_qr

        if settings.is_referral_program_enabled():
            await show_referral_qr(callback, db_user)
            return
        screen = stale()
    elif action in {'ref:payout', 'ref:withdraw'}:
        rows = [[button('Потратить на подписку', 'acct:renew')]] if screens.renewable(db_user) else []
        if settings.is_referral_withdrawal_enabled() and settings.is_referral_program_enabled():
            rows.append([button('Перейти к выводу', 'referral_withdrawal')])
        screen = Screen('Вознаграждения · выберите действие.', [*rows, back('acct:referral')])
    elif action in {'devices', 'acct:remove', 'acct:buy'} or action.startswith(('rage:hwid:', 'rage:forget:')):
        if action == 'devices':
            await state.clear()
        screen = await device_screen(action, db_user, state, db)
    elif action == 'rage:notifications' or action.startswith('rage:pref:'):
        screen = await preferences(action, db_user, db)
    elif action.startswith('rage:payment:'):
        await callback.answer('Проверяем статус заказа…')
        screen = await payment_status(action, db_user, db, check_with_provider=True, bot=callback.bot)
        await edit_screen(callback, screen.text, screen.markup, asset=screen.asset)
        return
    elif action.startswith('rage:cancel_cart:'):
        cart = await user_cart_service.get_user_cart(db_user.id)
        if (
            cart
            and cart.get('tariff_checkout_id') == action.removeprefix('rage:cancel_cart:')
            and (await user_cart_service.delete_processed_cart(db_user.id, cart))
        ):
            await state.clear()
            screen = Screen('Заказ отменён.', [back()])
        else:
            screen = stale()
    elif action == 'ob:trial':
        # The old message might be years old. Require a current trial offer.
        screen = screens.home(db_user)
    elif action in {'subscription_connect', 'connect', 'ob:devices'} or action.startswith(
        ('ob:apps:', 'ob:install:', 'ob:guide:', 'ob:done:', 'acct:add:')
    ):
        screen = screens.connection(
            'connect' if action.startswith('acct:add:') else action,
            sub,
            profile_link=await held_profile_link(db, db_user),
        )
    elif action in {'rn:noop', 'rn:d:+', 'rn:d:-'} or action.startswith('rn:p:'):
        # The previous form belongs to another checkout. Show the current catalogue and price.
        screen = await renewal('acct:renew', callback, db_user, db, state)
    elif action == 'acct:renew' or action.startswith(('rage:plan:', 'rage:quote:', 'rage:methods:', 'rage:order:')):
        screen = await renewal(action, callback, db_user, db, state)
        if screen is None:
            return
    elif action in {'pay', 'plans', 'mockpay', 'promo:cabinet', 'rage:quote_promo', 'rn:promo'}:
        origin = 'ob:home' if action in {'pay', 'plans', 'mockpay'} else 'dashboard'
        if action in {'rage:quote_promo', 'rn:promo'}:
            quote = (await state.get_data()).get('rage_quote') or {}
            origin = quote.get('selection', 'acct:renew')
        await state.clear()
        await state.set_state(PromoCodeStates.waiting_for_code)
        await state.update_data(
            rage_promo_origin=origin, rage_promo_until=(datetime.now(UTC) + timedelta(minutes=10)).timestamp()
        )
        screen = Screen(get_texts(db_user.language).PROMOCODE_ENTER, [back(origin)])
    elif action.startswith(('xcheck', 'rn:check', 'rn:cash', 'rn:wallet', 'rn:pay', 'xpay:')):
        screen = Screen(
            '⚠️ Это платёж из прежней версии. Если деньги списаны, обратитесь в поддержку для сверки.',
            [
                [button('История операций', 'balance_history')],
                [support()],
                back(),
            ],
        )
    else:
        screen = stale()
    await edit_screen(callback, screen.text, screen.markup, asset=screen.asset)
    await callback.answer()


async def command(message, db_user, state):
    if not db_user or message.chat.id != db_user.telegram_id or db_user.status != 'active':
        await message.answer('Чтобы открыть кабинет, выполните /start.')
        return
    await state.clear()
    name = message.text.split()[0].split('@')[0]
    screen = screens.about('ob:home') if name == '/help' else screens.home(db_user)
    await render(message.bot, message.chat.id, screen.text, screen.markup, asset=screen.asset)


async def leave_old_topup(message, db_user, state):
    await state.clear()
    if db_user and message.chat.id == db_user.telegram_id and db_user.status == 'active':
        screen = Screen(
            'Сумму рассчитает бот. Выберите срок подписки.', [[button('Открыть заказ', 'acct:renew')], back()]
        )
        await render(message.bot, message.chat.id, screen.text, screen.markup)


async def guard_native_purchase(handler, event, data):
    """Apply the account's purchase restriction also to previously displayed native checkout buttons."""
    user = data.get('db_user')
    callback = data['handler'].callback
    if callback.__module__ in {
        'app.handlers.subscription.tariff_purchase',
        'app.handlers.simple_subscription',
    } or callback.__name__ in {
        'activate_trial',
        'confirm_purchase',
        'confirm_extend_subscription',
        'execute_change_devices',
        'confirm_add_devices',
        'handle_change_devices',
        'confirm_change_devices',
        'return_to_saved_cart',
    }:
        if user and not screens.renewable(user):
            await event.answer('Покупка для этой подписки недоступна.', show_alert=True)
            return None
    # An already displayed balance confirmation may still have a valid native FSM.
    # Require fresh consent to the payment method for a regular Rage tariff.
    if (
        callback.__name__ in {'confirm_tariff_purchase', 'confirm_tariff_extend'}
        and not settings.is_multi_tariff_enabled()
    ):
        parts = (event.data or '').split(':')
        index = 1 if callback.__name__ == 'confirm_tariff_purchase' else 2
        if len(parts) > index and parts[index].isascii() and parts[index].isdigit() and len(parts[index]) <= 10:
            tariff = await get_tariff_by_id(data['db'], int(parts[index]))
            if tariff and not (
                tariff.is_daily or tariff.can_purchase_custom_days() or tariff.can_purchase_custom_traffic()
            ):
                await navigate(
                    event.model_copy(update={'data': f'rage:plan:{tariff.id}'}).as_(event.bot),
                    user,
                    data['db'],
                    data['state'],
                )
                return None
    return await handler(event, data)


def register_handlers(dp: Dispatcher):
    dp.callback_query.middleware(guard_native_purchase)
    dp.message.register(command, Command('menu', 'cancel', 'help'), F.chat.type == 'private')
    dp.callback_query.register(
        navigate, F.data.in_(LEGACY_ACTIONS | PURCHASE_ENTRIES) | F.data.startswith((*PREFIXES, 'topup_'))
    )
    dp.message.register(
        leave_old_topup, BalanceStates.waiting_for_amount, F.chat.type == 'private', F.text, ~F.text.startswith('/')
    )
    dp.inline_query.register(invite)
