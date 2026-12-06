"""Offline transcript tests with real keyboards, ORM properties, dispatcher filters and FSM."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import unquote, urlsplit

import pytest
from aiogram import Dispatcher
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery

from app.config import Settings, settings
from app.database.models import Subscription, Tariff, User
from app.handlers import menu, promocode
from app.handlers.rage import checkout, devices, navigation, screens
from app.keyboards.inline import get_main_menu_keyboard_async
from app.states import PromoCodeStates, ReferralWithdrawalStates


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
    monkeypatch.setattr(settings, 'SUPPORT_USERNAME', '@ragevpnsupport')
    monkeypatch.setattr(settings, 'MULTI_TARIFF_ENABLED', False)


@pytest.fixture
def state():
    return FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))


def account(status=None, *, trial_used=False, balance=0):
    tariff = Tariff(
        id=1,
        name='Rage <VPN>',
        period_prices={'30': 24900, '90': 67500, '180': 127500},
        device_limit=2,
        max_device_limit=10,
        device_price_kopeks=12000,
        traffic_limit_gb=0,
    )
    user = User(
        id=10,
        telegram_id=101,
        language='ru',
        status='active',
        auth_type='telegram',
        first_name='<Test>',
        imported_trial_used=trial_used,
        balance_kopeks=balance,
        referral_code='synthetic-invite',
    )
    if status:
        user.subscriptions = [
            Subscription(
                id=5,
                user_id=10,
                tariff_id=1,
                tariff=tariff,
                status=status,
                is_trial=status == 'trial',
                device_limit=3,
                end_date=datetime.now(UTC) + timedelta(days=5),
                remnawave_short_uuid='synthetic-key',
                remnawave_id=17,
                imported_panel_identity={
                    'delivery': True,
                    'sync': True,
                    'review_expiry': False,
                    'short_uuid': 'synthetic-key',
                },
            )
        ]
    return user, tariff


def actions(screen):
    return [[b.callback_data or b.url or (b.copy_text and b.copy_text.text) for b in row] for row in screen.rows]


def tap(action, owner=101):
    return CallbackQuery.model_validate(
        dict(
            id='synthetic',
            data=action,
            chat_instance='test',
            from_user={'id': owner, 'is_bot': False, 'first_name': 'Test'},
            message={'message_id': 9, 'date': 1700000000, 'chat': {'id': 101, 'type': 'private'}, 'text': 'test'},
        )
    )


@pytest.mark.parametrize(
    ('status', 'trial_used', 'first'),
    [
        (None, False, 'trial_activate'),
        (None, True, 'acct:renew'),
        ('active', False, 'dashboard'),
        ('trial', True, 'dashboard'),
        ('expired', True, 'acct:renew'),
        ('disabled', True, 'dashboard'),
        ('limited', True, 'acct:renew'),
    ],
)
async def test_home_through_start_and_back(status, trial_used, first):
    user, _ = account(status, trial_used=trial_used)
    screen = screens.home(user)
    assert actions(screen)[0][0] == first
    assert (
        (await get_main_menu_keyboard_async(None, user=user))
        == (await menu.build_main_menu_keyboard(user, None))
        == screen.markup
    )
    assert await menu.get_main_menu_text(user, None, None) == screen.text
    if status == 'disabled':
        assert 'Отключена' in screen.text


def test_cabinet_preserves_section_and_button_order_and_escapes_data():
    user, _ = account('active', balance=95000)
    screen = screens.cabinet(user, 8, 20708, '4')
    assert all(t in screen.text for t in ['&lt;Test&gt;', '101', 'Рефералов: 8', '207,08 ₽', '4/3', 'Rage &lt;VPN&gt;'])
    assert '950' not in screen.text
    assert actions(screen) == [
        ['acct:renew'],
        ['devices'],
        ['promo:cabinet'],
        ['acct:referral'],
        ['https://t.me/ragevpnsupport'],
        ['acct:about'],
        ['ob:home'],
    ]
    user.subscription.imported_panel_identity['lifetime'] = True
    assert 'Бессрочно' in screens.cabinet(user, 8, 0, '—').text
    assert ['acct:renew'] not in actions(screens.cabinet(user, 8, 0, '—'))


@pytest.mark.parametrize('imported', [False, True])
def test_expired_cabinet_keeps_the_same_copy_link_after_renewal(imported):
    user, _ = account('active')
    sub = user.subscription
    user.remnawave_id = sub.remnawave_id
    if imported:
        sub.imported_panel_identity.update(id=sub.remnawave_id, public_code='original-public-code')
    else:
        sub.imported_panel_identity = None
    original = screens.active_link(sub)
    sub.end_date = datetime.now(UTC) - timedelta(days=7)
    screen = screens.cabinet(user, 0, 0, 0, profile_link='https://invalid.test/reserve')
    assert original in screen.text and 'Срок истёк' in screen.text
    assert screen.rows[0][0].copy_text.text == original
    assert ['acct:renew'] in actions(screen)
    assert screens.active_link(sub) is None
    assert original not in screens.connection('connect', sub).text
    sub.end_date = datetime.now(UTC) + timedelta(days=30)
    assert screens.active_link(sub) == original


@pytest.mark.parametrize('change', ['owner', 'panel_id', 'short_code', 'public_code', 'sync', 'delivery', 'restricted'])
def test_expired_cabinet_hides_unverified_links(change):
    user, _ = account('expired')
    sub = user.subscription
    user.remnawave_id = sub.remnawave_id
    pin = sub.imported_panel_identity
    pin.update(id=sub.remnawave_id, public_code='personal-code')
    if change == 'owner':
        user.remnawave_id = 99
    elif change == 'panel_id':
        pin['id'] = 99
    elif change == 'short_code':
        sub.remnawave_short_uuid = 'changed'
    elif change == 'public_code':
        del pin['public_code']
    elif change == 'restricted':
        user.restriction_subscription = True
    else:
        pin[change] = False
    screen = screens.cabinet(user, 0, 0, 0, profile_link='https://invalid.test/reserve')
    assert 'Нет доступной ссылки' in screen.text and 'reserve' not in screen.text
    assert not any(b.copy_text for row in screen.rows for b in row)


@pytest.mark.parametrize(('platform', 'client'), [(p, c) for p, clients in screens.AVAILABLE.items() for c in clients])
def test_platform_install_guide_and_back(platform, client):
    sub = account('trial')[0].subscription
    assert any('ob:apps:' + platform in row for row in actions(screens.connection('connect', sub)))
    assert any(
        'ob:guide:' + platform + ':' + client in row for row in actions(screens.connection('ob:apps:' + platform, sub))
    )
    install = screens.connection('ob:install:' + platform, sub)
    assert actions(install)[-1] == ['ob:apps:' + platform]
    assert all(row[0].url.startswith('https://') for row in install.rows[:-2])
    guide = screens.connection(f'ob:guide:{platform}:{client}', sub)
    assert guide.rows[0][0].copy_text.text == 'https://sub.vpnrage.ru/api/sub/synthetic-key'
    assert actions(guide)[-1] == ['ob:apps:' + platform]
    assert 'отметили' in screens.connection(actions(guide)[1][0], sub).text


@pytest.mark.parametrize(
    'value',
    ['http://example.test', 'https://user@example.test', 'https://example.test/path', 'https://example.test/?x=1'],
)
def test_subscription_origin_rejects_non_https_or_extra_url_parts(value):
    with pytest.raises(ValueError):
        Settings.validate_rage_subscription_origin(value)


def test_new_trial_uses_stage_origin_for_copy_and_open(monkeypatch):
    stage = 'https://sub-stage.vpnrage.ru'
    monkeypatch.setattr(settings, 'RAGE_SUBSCRIPTION_ORIGIN', stage)
    monkeypatch.setattr(settings, 'RAGE_CLIENT_IMPORT_ENABLED', True)
    sub = account('trial')[0].subscription
    sub.imported_panel_identity = None
    guide = screens.connection('ob:guide:ios:happ', sub)
    expected = f'{stage}/api/sub/synthetic-key'
    assert guide.rows[1][0].copy_text.text == expected
    assert expected in guide.text
    target = urlsplit(guide.rows[0][0].url)
    assert (target.scheme, target.netloc, target.path) == ('https', 'sub-stage.vpnrage.ru', '/open/happ')
    assert unquote(target.fragment) == expected

    sub.status = 'disabled'
    assert screens.active_link(sub) is None


def test_imported_subscription_keeps_verified_origin(monkeypatch):
    monkeypatch.setattr(settings, 'RAGE_SUBSCRIPTION_ORIGIN', 'https://sub-stage.vpnrage.ru')
    assert screens.active_link(account('active')[0].subscription) == 'https://sub.vpnrage.ru/api/sub/synthetic-key'


@pytest.mark.parametrize('change', ['disabled', 'expired', 'limited', 'delivery', 'different', 'invalid', 'missing'])
def test_legacy_guides_fail_closed(change):
    sub = account('active')[0].subscription
    if change in {'disabled', 'expired', 'limited'}:
        sub.status = change
    elif change == 'delivery':
        sub.imported_panel_identity['delivery'] = False
    elif change == 'missing':
        sub.imported_panel_identity = {}
    else:
        sub.remnawave_short_uuid = 'other' if change == 'different' else 'key?foo'
    assert 'synthetic-key' not in screens.connection('ob:guide:ios:happ', sub).text
    assert screens.active_link(sub) is None


@pytest.mark.parametrize(
    'action',
    [
        'rn:wallet',
        'rn:check',
        'rn:cash:44',
        'xpay:wallet',
        'xcheck:old',
        'acct:confirm:id',
        'ref:confirm:old',
        'ref:clear',
        'gift:recovery_old',
        'mk:12:pay',
        'bp:old',
        'ob:guide:bad:happ',
        'rage:invalid',
    ],
)
async def test_old_buttons_through_dispatcher_cannot_execute(action, state, monkeypatch):
    dp = Dispatcher()
    navigation.register_handlers(dp)
    user, _ = account('active')
    display = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    for _ in range(2):
        await dp.callback_query.trigger(tap(action), db_user=user, db=None, state=state)
    assert display.await_count == 2
    keyboard = display.await_args.args[2]
    allowed = {'balance_history', 'dashboard', None}
    assert all(b.callback_data in allowed for row in keyboard.inline_keyboard for b in row)


async def test_foreign_button_never_reads_owner_or_renders(state, monkeypatch):
    answer = AsyncMock()
    display = AsyncMock()
    monkeypatch.setattr(CallbackQuery, 'answer', answer)
    monkeypatch.setattr(navigation, 'edit_screen', display)
    await navigation.navigate(tap('dashboard', owner=102), account('active')[0], None, state)
    answer.assert_awaited_once()
    display.assert_not_awaited()


async def test_quote_reprices_and_invalidates_previous_payment_button(state, monkeypatch):
    user, tariff = account(balance=25000)
    monkeypatch.setattr(checkout, 'lock_user_for_pricing', AsyncMock(return_value=user))
    monkeypatch.setattr(checkout, 'get_tariffs_for_user', AsyncMock(return_value=[tariff]))
    native = AsyncMock(return_value=True)
    monkeypatch.setattr(checkout, 'fulfill', native)
    monkeypatch.setattr(checkout, 'payment_options', AsyncMock(return_value={'rewards': 'Оплатить вознаграждениями'}))
    form = await checkout.renewal('acct:renew', tap('acct:renew'), user, None, state)
    assert 'Цена: 249 ₽' in form.text
    consent = actions(form)[-2][0]
    assert form.rows[-2][0].text == 'Выбрать способ оплаты'
    form = await checkout.renewal(consent, tap(consent), user, None, state)
    assert form.rows[-2][0].text == 'Оплатить вознаграждениями'
    old = actions(form)[-2][0]
    form = await checkout.renewal('rage:quote:1:90:3', tap('test'), user, None, state)
    consent = actions(form)[-2][0]
    assert form.rows[-2][0].text == 'Выбрать способ оплаты'
    form = await checkout.renewal(consent, tap(consent), user, None, state)
    assert form.rows[-2][0].text == 'Оплатить вознаграждениями' and 'устройств: 3' in form.text
    assert 'устарела' in (await checkout.renewal(old, tap(old), user, None, state)).text
    current = actions(form)[-2][0]
    assert 'оформлена' in (await checkout.renewal(current, tap(current), user, None, state)).text
    order = native.await_args.args[1]
    assert (order.tariff_id, order.period_days, order.device_limit) == (1, 90, 3)
    assert 'устарела' in (await checkout.renewal(current, tap(current), user, None, state)).text
    native.assert_awaited_once()


async def test_admission_catalog_and_changed_price(state, monkeypatch):
    user, tariff = account()
    monkeypatch.setattr(checkout, 'lock_user_for_pricing', AsyncMock(return_value=user))
    monkeypatch.setattr(checkout, 'payment_options', AsyncMock(return_value={'freekassa_card': 'Карта'}))
    other = Tariff(id=2, name='Other')
    monkeypatch.setattr(checkout, 'get_tariffs_for_user', AsyncMock(return_value=[tariff, other]))
    assert actions(await checkout.renewal('acct:renew', tap('test'), user, None, state))[:2] == [
        ['rage:plan:1'],
        ['rage:plan:2'],
    ]
    form = await checkout.renewal('rage:plan:1', tap('test'), user, None, state)
    tariff.period_prices = {'30': 26000}
    assert 'изменились' in (await checkout.renewal(actions(form)[-2][0], tap('test'), user, None, state)).text
    assert 'устарела' in (await checkout.renewal('rage:quote:100:30:2', tap('test'), user, None, state)).text
    user.restriction_subscription = True
    assert 'недоступна' in (await checkout.renewal('acct:renew', tap('test'), user, None, state)).text


async def test_device_confirmation_survives_reorder_and_rejects_replay(state, monkeypatch):
    user, _ = account('active')
    items = [{'hwid': 'synthetic-1', 'deviceModel': 'First'}, {'hwid': 'synthetic-2', 'deviceModel': 'Second'}]
    api = SimpleNamespace(
        get_user_devices=AsyncMock(return_value={'devices': items, 'total': 2}),
        remove_device=AsyncMock(return_value=True),
    )

    @asynccontextmanager
    async def client():
        yield api

    monkeypatch.setattr(devices, 'RemnaWaveService', lambda: SimpleNamespace(get_api_client=client))
    monkeypatch.setattr(devices, 'get_aliases_for_user', AsyncMock(return_value={}))
    monkeypatch.setattr(devices, 'observed_names', AsyncMock(return_value={}))
    items[0]['deviceModel'] = None
    observed = SimpleNamespace(model='Pixel <9>', platform='Android', client='Happ')
    monkeypatch.setattr(
        devices, 'observed_names', AsyncMock(return_value={devices.delivery_key('synthetic-1'): observed})
    )
    screen = await devices.device_screen('devices', user, state, None)
    assert 'Pixel &lt;9&gt; · Android' in screen.text and 'Second' in screen.text
    menu = await devices.device_screen('acct:remove', user, state, None)
    assert menu.rows[0][0].text == 'Pixel <9> · Android'
    selected = actions(menu)[0][0]
    assert 'synthetic' not in selected
    prompt = await devices.device_screen(selected, user, state, None)
    assert 'Pixel &lt;9&gt; · Android' in prompt.text
    confirm = actions(prompt)[0][0]
    items[1].update(deviceModel='Pixel <9>', platform='Android')
    twins = await devices.device_screen('acct:remove', user, state, None)
    titles = [row[0].text for row in twins.rows[:2]]
    assert len(set(titles)) == 2 and all(t.startswith('Pixel <9> · Android · ') for t in titles)
    items.reverse()
    assert 'удалено' in (await devices.device_screen(confirm, user, state, None)).text
    assert 'устарела' in (await devices.device_screen(confirm, user, state, None)).text
    api.remove_device.assert_awaited_once_with(17, 'synthetic-1')
    api.get_user_devices.side_effect = RuntimeError()
    screen = await devices.device_screen('devices', user, state, None)
    assert 'Обновите' in screen.text and ['devices'] in actions(screen)


async def test_promo_back_cancel_timeout_and_deep_link(state, monkeypatch):
    user, _ = account()
    monkeypatch.setattr(navigation, 'edit_screen', AsyncMock())
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('promo:cabinet'), user, None, state)
    assert await state.get_state() == PromoCodeStates.waiting_for_code.state
    assert (await state.get_data())['rage_promo_origin'] == 'dashboard'
    message = SimpleNamespace(chat=SimpleNamespace(id=101), text='/cancel@test', answer=AsyncMock(), bot=None)
    draw = AsyncMock()
    monkeypatch.setattr(navigation, 'render', draw)
    await navigation.command(message, user, state)
    assert draw.await_args.kwargs['asset'] == screens.START_VIDEO
    assert await state.get_state() is None
    await state.update_data(rage_promo_until=1)
    activate = AsyncMock(return_value={'success': True, 'description': 'synthetic'})
    monkeypatch.setattr(promocode, 'activate_promocode_for_registration', activate)
    await promocode._process_code(message, user, state, None, 'Synthetic')
    activate.assert_not_awaited()
    assert 'истекло' in message.answer.await_args.args[0]
    await state.update_data(rage_start_promo='Synthetic')
    for _ in range(2):
        await promocode.redeem_start_promo(message, user, state, None)
    activate.assert_awaited_once_with(None, user.id, 'Synthetic', None)


@pytest.mark.parametrize(
    ('status', 'paid', 'owner', 'link'),
    [
        ('pending', False, 10, True),
        ('success', True, 10, False),
        ('pending', True, 10, False),
        ('expired', False, 10, False),
        ('pending', False, 11, False),
    ],
)
async def test_check_new_payment_is_read_only_and_personal(status, paid, owner, link, monkeypatch):
    from app.database.models import FreekassaPayment
    from app.handlers.rage import payment

    invoice = FreekassaPayment(
        user_id=owner, status=status, is_paid=paid, amount_kopeks=24901, payment_url='https://cash.invalid/test'
    )
    read = AsyncMock(return_value=invoice)
    monkeypatch.setattr(payment, 'get_freekassa_payment_by_id', read)
    screen = await payment.payment_status('rage:payment:3', account()[0], None)
    assert (['https://cash.invalid/test'] in actions(screen)) is link
    if owner == 10:
        assert '249,01 ₽' in screen.text
    else:
        assert '249' not in screen.text
    read.assert_awaited_once_with(None, 3)


async def test_deleted_start_denied_before_clear_or_reregistration():
    from app.handlers.start import _evaluate_telegram_registration_access

    user, _ = account()
    user.status = 'deleted'
    result = await _evaluate_telegram_registration_access(
        None, SimpleNamespace(id=101), existing_user=user, start_parameter=None, lock_limited=False
    )
    assert not result.allowed


@pytest.mark.parametrize('admin', [False, True])
@pytest.mark.parametrize('status', [None, 'trial', 'active', 'expired'])
async def test_admin_entry_on_home_and_retired_more_button(monkeypatch, state, status, admin):
    user, _ = account(status)
    monkeypatch.setattr(settings, 'ADMIN_IDS', '101' if admin else '102')
    keyboard = await menu.build_main_menu_keyboard(user, None)
    keys = [b.callback_data for row in keyboard.inline_keyboard for b in row]
    assert keys.count('admin_panel') == int(admin)
    assert 'rage:more' not in keys
    assert (await get_main_menu_keyboard_async(None, user=user)) == keyboard
    assert not {'rage:more', 'admin_panel'}.intersection(
        b.callback_data for row in screens.cabinet(user, 0, 0, 0).rows for b in row
    )

    display = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    dp = Dispatcher()
    navigation.register_handlers(dp)
    await dp.callback_query.trigger(tap('rage:more'), db_user=user, db=None, state=state)
    assert display.await_args.args[2] == keyboard


@pytest.mark.parametrize('admin', [False, True])
async def test_native_navigation_keeps_its_menu(monkeypatch, admin):
    from app.keyboards.inline import get_main_menu_keyboard

    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', False)
    monkeypatch.setattr(settings, 'MENU_LAYOUT_ENABLED', False)
    actual = await get_main_menu_keyboard_async(None, user=account()[0], is_admin=admin)
    assert actual == get_main_menu_keyboard(is_admin=admin)


@pytest.mark.parametrize('pending', [None, 'rage:payment:pg:8'])
async def test_cabinet_keeps_pending_invoice_access(monkeypatch, state, pending):
    user, _ = account('active')
    display = AsyncMock()
    latest = AsyncMock(return_value=pending)
    monkeypatch.setattr(navigation, 'get_referral_purchase_counts', AsyncMock(return_value=(0, 0)))
    monkeypatch.setattr(
        navigation.referral_withdrawal_service,
        'get_referral_balance_stats',
        AsyncMock(return_value={'available_referral': 0}),
    )
    monkeypatch.setattr(navigation, 'get_current_devices_count', AsyncMock(return_value=1))
    monkeypatch.setattr(navigation, 'held_profile_link', AsyncMock(return_value=None))
    monkeypatch.setattr(navigation, 'latest_payment_action', latest)
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('dashboard'), user, None, state)
    latest.assert_awaited_once_with(None, user.id)
    invoice_keys = [
        b.callback_data
        for row in display.await_args.args[2].inline_keyboard
        for b in row
        if b.text == 'Проверить последний счёт'
    ]
    assert invoice_keys == ([pending] if pending else [])


async def test_preferences_preserve_migration_delivery_state(monkeypatch):
    from app.handlers.rage import preferences

    user, _ = account()
    user.notification_settings = {'telegram_blocked': True, 'promo_offers_enabled': False}
    db = AsyncMock()
    monkeypatch.setattr(preferences, 'lock_user_for_update', AsyncMock(return_value=user))
    for _ in range(2):
        screen = await preferences.preferences('rage:pref:news_enabled:0', user, db)
    assert user.notification_settings == {
        'telegram_blocked': True,
        'promo_offers_enabled': False,
        'news_enabled': False,
    }
    assert ['rage:pref:news_enabled:1'] in actions(screen)
    assert actions(screen)[-1] == ['ob:home']
    assert 'устарела' in (await preferences.preferences('rage:pref:telegram_blocked:0', user, db)).text


async def test_withdrawal_confirmation_masks_details_and_rejects_replaced_or_replayed_prompt(state, monkeypatch):
    from app.handlers import referral

    user, _ = account()
    await state.set_state(ReferralWithdrawalStates.waiting_for_payment_details)
    await state.update_data(withdrawal_amount=201111)
    message = SimpleNamespace(text='Банк +70000001111', answer=AsyncMock(), delete=AsyncMock())
    await referral.process_payment_details(message, user, None, state)
    assert '+70000001111' not in message.answer.await_args.args[0]
    assert '1111' in message.answer.await_args.args[0]
    first = (await state.get_data())['withdrawal_confirmation']
    await state.set_state(ReferralWithdrawalStates.waiting_for_payment_details)
    message.text = 'Банк +70000002222'
    await referral.process_payment_details(message, user, None, state)
    second = (await state.get_data())['withdrawal_confirmation']
    service = AsyncMock(return_value=(None, 'test'))
    monkeypatch.setattr(referral.referral_withdrawal_service, 'create_withdrawal_request', service)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    for action in (first, 'referral_withdrawal_confirm', second, second):
        await referral.confirm_withdrawal_request(tap(action), user, None, state)
    service.assert_awaited_once_with(None, user.id, 201111, message.text)


@pytest.mark.parametrize('blocked', [False, True])
async def test_inline_invite_uses_only_query_owner(blocked, monkeypatch):
    user, _ = account()
    query = SimpleNamespace(
        query='invite',
        from_user=SimpleNamespace(id=101, username=None),
        answer=AsyncMock(),
        bot=SimpleNamespace(get_me=AsyncMock(return_value=SimpleNamespace(username='SyntheticBot'))),
    )
    monkeypatch.setattr(navigation.blacklist_service, 'is_user_blacklisted', AsyncMock(return_value=(blocked, None)))

    @asynccontextmanager
    async def session():
        yield None

    monkeypatch.setattr(navigation, 'AsyncSessionLocal', session)
    read = AsyncMock(return_value=user)
    monkeypatch.setattr(navigation, 'get_user_by_telegram_id', read)
    await navigation.invite(query)
    results = query.answer.await_args.args[0]
    assert query.answer.await_args.kwargs == {'cache_time': 0, 'is_personal': True}
    if blocked:
        assert results == []
        read.assert_not_awaited()
    else:
        read.assert_awaited_once_with(None, 101)
        assert results[0].input_message_content.message_text.endswith('start=synthetic-invite')


@pytest.mark.parametrize(
    ('payload', 'expected'),
    [
        ('ad_missing_subid_example', {}),
        ('ad_known', {'campaign_id': 72}),
        ('ref_old_subid_example', {'referral_code': 'ref_old_subid_example'}),
        ('PROMODAYS', {'rage_start_promo': 'PROMODAYS'}),
    ],
)
async def test_registered_start_entry_preserves_payload_through_registration(payload, expected, state, monkeypatch):
    from app.handlers import start

    await state.update_data(language='ru', campaign_notification_sent=True)
    message = SimpleNamespace(text='/start ' + payload, from_user=SimpleNamespace(id=101), bot=None)
    campaign = (
        SimpleNamespace(id=72, start_parameter=payload, partner_user_id=None, name='test')
        if payload == 'ad_known'
        else None
    )
    monkeypatch.setattr(start, 'get_pending_payload_from_redis', AsyncMock(return_value=None))
    monkeypatch.setattr(start, 'get_user_by_telegram_id', AsyncMock(return_value=None))
    monkeypatch.setattr(
        start,
        '_evaluate_telegram_registration_access',
        AsyncMock(return_value=SimpleNamespace(allowed=True, reason=None)),
    )
    lookup = AsyncMock(return_value=campaign)
    monkeypatch.setattr(start, 'get_campaign_by_start_parameter', lookup)
    monkeypatch.setattr(
        start,
        'get_user_by_referral_code',
        AsyncMock(return_value=SimpleNamespace(id=2, telegram_id=102) if payload.startswith('ref_') else None),
    )
    monkeypatch.setattr(start, 'save_pending_referral', AsyncMock())
    monkeypatch.setattr(start, 'save_pending_campaign', AsyncMock())
    complete = AsyncMock()
    monkeypatch.setattr(start, '_continue_registration_after_language', complete)
    await start.cmd_start(message, state, None)
    lookup.assert_awaited_once_with(None, payload, only_active=True)
    complete.assert_awaited_once()
    data = await state.get_data()
    assert {
        k: data[k] for k in ('campaign_id', 'referral_code', 'rage_start_promo', 'pending_subid') if k in data
    } == expected


async def test_promo_in_quote_preserves_selected_period_and_allows_retry(state, monkeypatch):
    user, _ = account()
    await state.update_data(rage_quote={'selection': 'rage:quote:1:90:3'})
    monkeypatch.setattr(navigation, 'edit_screen', AsyncMock())
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('rage:quote_promo'), user, None, state)
    assert (await state.get_data())['rage_promo_origin'] == 'rage:quote:1:90:3'
    message = SimpleNamespace(answer=AsyncMock(), bot=None)
    redeem = AsyncMock(
        side_effect=[
            {'success': False, 'error': 'expired'},
            {'success': True, 'description': 'ok', 'promocode': {'type': 'subscription_days'}},
        ]
    )
    monkeypatch.setattr(promocode, 'activate_promocode_for_registration', redeem)
    await promocode._process_code(message, user, state, None, 'EXPIRED')
    assert await state.get_state() == PromoCodeStates.waiting_for_code.state
    await promocode._process_code(message, user, state, None, 'VALID')
    keyboard = message.answer.await_args.kwargs['reply_markup']
    assert [row[0].callback_data for row in keyboard.inline_keyboard] == ['connect', 'rage:quote:1:90:3']


async def test_referral_card_invite_paid_pending_and_back(monkeypatch):
    user, _ = account('active')
    bot = SimpleNamespace(get_me=AsyncMock(return_value=SimpleNamespace(username='SyntheticBot')))
    monkeypatch.setattr(navigation, 'get_referral_purchase_counts', AsyncMock(return_value=(6, 2)))
    monkeypatch.setattr(
        navigation.referral_withdrawal_service,
        'get_referral_balance_stats',
        AsyncMock(return_value={'available_referral': 701, 'pending': 202011}),
    )
    card = await navigation.referrals(user, None, bot)
    assert all(
        v in card.text for v in ['Приглашено: 6', 'подписку: 2', '7,01 ₽', '2 020,11 ₽', 'start=synthetic-invite']
    )
    assert actions(card)[-1] == ['dashboard']
    assert any(b.switch_inline_query == 'invite' for row in card.rows for b in row)


@pytest.mark.parametrize(
    ('action', 'expected'),
    [
        ('ob:about', 'ob:home'),
        ('acct:about', 'dashboard'),
        ('phone', 'ob:home'),
        ('privacy', 'ob:home'),
        ('support', 'ob:home'),
        ('acct:add:old', 'devices'),
    ],
)
async def test_legacy_readonly_destination_and_back(action, expected, state, monkeypatch):
    display = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap(action), account('active')[0], None, state)
    rows = display.await_args.args[2].inline_keyboard
    assert rows[-1][0].callback_data == expected
    if action.endswith('about'):
        assert rows[0][0].url.endswith('/legal/terms') and rows[1][0].url.endswith('/legal/privacy')


@pytest.mark.parametrize(('current', 'deleted'), [('other', False), ('mine', True), (None, False)])
async def test_cancel_only_current_checkout(current, deleted, state, monkeypatch):
    user, _ = account()
    cart = {'tariff_checkout_id': current} if current else None
    monkeypatch.setattr(navigation.user_cart_service, 'get_user_cart', AsyncMock(return_value=cart))
    remove = AsyncMock(return_value=True)
    monkeypatch.setattr(navigation.user_cart_service, 'delete_processed_cart', remove)
    display = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('rage:cancel_cart:mine'), user, None, state)
    if deleted:
        remove.assert_awaited_once_with(user.id, cart)
        assert 'отменён' in display.await_args.args[1]
    else:
        remove.assert_not_awaited()
        assert 'устарела' in display.await_args.args[1]


async def test_old_period_opens_fresh_form_without_purchase(state, monkeypatch):
    user, tariff = account()
    monkeypatch.setattr(checkout, 'get_tariffs_for_user', AsyncMock(return_value=[tariff]))
    native = AsyncMock(return_value=True)
    monkeypatch.setattr(checkout, 'fulfill', native)
    display = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('rn:p:90'), user, None, state)
    assert 'Цена: 249 ₽' in display.await_args.args[1]
    native.assert_not_awaited()


@pytest.mark.parametrize(('method', 'ps'), [('freekassa_sbp', 44), ('freekassa_card', 36)])
async def test_invoice_uses_native_provider_and_links_to_own_status(method, ps, monkeypatch):
    from app.handlers.balance import freekassa

    stub = AsyncMock(return_value={'local_payment_id': 7, 'payment_url': 'https://cash.invalid/pay'})
    monkeypatch.setattr(freekassa.PaymentService, 'create_freekassa_payment', stub)
    message = SimpleNamespace(answer=AsyncMock())
    user, _ = account()
    await freekassa._create_freekassa_payment_and_respond(message, user, None, 10101, payment_method=method)
    assert stub.await_args.kwargs['payment_system_id'] == ps
    assert stub.await_args.kwargs['user_id'] == user.id
    rows = message.answer.await_args.kwargs['reply_markup'].inline_keyboard
    assert '101,01' in rows[0][0].text
    assert rows[0][0].url == 'https://cash.invalid/pay'
    assert rows[1][0].callback_data == 'rage:payment:7'


def test_private_command_menu_exposes_legacy_commands_and_preserves_admin_commands(monkeypatch):
    from app.services.bot_commands import build_menu

    monkeypatch.setattr(settings, 'TELEGRAM_STARS_ENABLED', False)
    assert [cmd.command for cmd in build_menu('ru')] == ['start', 'menu', 'help', 'cancel', 'contests']
    assert [cmd.command for cmd in build_menu('ru', admin=True)] == [
        'start',
        'contests',
        'admin_help',
        'rules_stats',
        'clear_rules',
        'monitoring',
    ]


async def test_paid_invoice_links_to_active_subscription(monkeypatch):
    from app.handlers.rage import payment

    invoice = SimpleNamespace(user_id=10, is_success=True, status='success', amount_kopeks=20101)
    monkeypatch.setattr(payment, 'get_freekassa_payment_by_id', AsyncMock(return_value=invoice))
    assert ['connect'] in actions(await payment.payment_status('rage:payment:1', account('active')[0], None))
    assert ['connect'] not in actions(await payment.payment_status('rage:payment:1', account('disabled')[0], None))


async def test_invoice_without_url_can_be_checked_without_creating_another(monkeypatch):
    from app.handlers.balance import freekassa

    stub = AsyncMock(return_value={'local_payment_id': 9, 'payment_url': None})
    monkeypatch.setattr(freekassa.PaymentService, 'create_freekassa_payment', stub)
    message = SimpleNamespace(answer=AsyncMock())
    await freekassa._create_freekassa_payment_and_respond(message, account()[0], None, 10010)
    keyboard = message.answer.await_args.kwargs['reply_markup']
    assert [r[0].callback_data for r in keyboard.inline_keyboard] == ['rage:payment:9', 'menu_balance']
    assert 'недоступна' in message.answer.await_args.args[0]
    stub.assert_awaited_once()


@pytest.mark.parametrize(('payload', 'expected'), [({}, '—'), ({'total': 0}, '0')])
async def test_profile_distinguishes_missing_device_count_from_zero(payload, expected, monkeypatch):
    from app.handlers.subscription.devices import get_current_devices_count
    from app.services.remnawave_service import RemnaWaveService

    @asynccontextmanager
    async def client(self):
        yield SimpleNamespace(get_user_devices=AsyncMock(return_value=payload))

    monkeypatch.setattr(RemnaWaveService, 'get_api_client', client)
    user, _ = account('active')
    assert await get_current_devices_count(user, user.subscription) == expected


@pytest.mark.parametrize(
    ('handler_name', 'action'),
    [
        ('confirm_tariff_purchase', 'tariff_confirm:1:30:old'),
        ('confirm_tariff_extend', 'tariff_ext_confirm:5:1:30'),
    ],
)
async def test_old_balance_confirmation_requires_fresh_payment_choice(handler_name, action, state, monkeypatch):
    user, tariff = account('active')
    monkeypatch.setattr(navigation, 'get_tariff_by_id', AsyncMock(return_value=tariff))
    display = AsyncMock()
    monkeypatch.setattr(navigation, 'navigate', display)
    native = AsyncMock()
    callback = SimpleNamespace(__name__=handler_name, __module__='app.handlers.subscription.tariff_purchase')
    await navigation.guard_native_purchase(
        native,
        tap(action),
        {
            'handler': SimpleNamespace(callback=callback),
            'db_user': user,
            'db': None,
            'state': state,
        },
    )
    native.assert_not_awaited()
    assert display.await_args.args[0].data == 'rage:plan:1'


@pytest.mark.parametrize('restriction', ['sync', 'review_expiry', 'read_only'])
def test_order_requires_a_writable_panel_account(monkeypatch, restriction):
    user, _ = account('active')
    if restriction == 'read_only':
        monkeypatch.setattr(settings, 'REMNAWAVE_READ_ONLY', True)
    else:
        user.subscription.imported_panel_identity[restriction] = restriction == 'review_expiry'
    assert not screens.renewable(user)
    assert 'acct:renew' not in [key for row in actions(screens.cabinet(user, 0, 0, 0)) for key in row]


@pytest.mark.parametrize('cart', [None, {'cart_mode': 'add_devices'}])
async def test_old_device_topup_never_opens_tariff(cart, state, monkeypatch):
    display = AsyncMock()
    renew = AsyncMock()
    monkeypatch.setattr(navigation, 'edit_screen', display)
    monkeypatch.setattr(navigation, 'renewal', renew)
    monkeypatch.setattr(navigation.user_cart_service, 'get_user_cart', AsyncMock(return_value=cart))
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    await navigation.navigate(tap('topup_amount|platega_m2|12000'), account('active')[0], None, state)
    renew.assert_not_awaited()
    if cart:
        assert display.await_args.args[2].inline_keyboard[0][0].callback_data == 'subscription_change_devices'
    else:
        assert 'устарела' in display.await_args.args[1]


def test_device_names_with_partial_or_missing_metadata():
    from app.services.rage_device_names import display_name, header_metadata

    item = {'hwid': 'private-example', 'deviceModel': 'unknown', 'model': 'Tablet'}
    assert display_name(item, 'Личный планшет', None) == 'Личный планшет'
    assert display_name(item, '', None) == 'Tablet'
    item.pop('model')
    item['userAgent'] = 'Happ/3.0'
    first = display_name(item, '', None)
    assert first.startswith('Happ · ') and item['hwid'] not in first
    item['hwid'] = 'different'
    assert display_name(item, '', None) != first
    item.pop('userAgent')
    assert display_name(item, '', None).startswith('Модель неизвестна · ')
    assert header_metadata({'x-device-model': ' \n Device ', 'user-agent': 'private-token'}) == {
        'deviceModel': '',
        'platform': '',
        'client': '',
    }


@pytest.mark.parametrize('status', [None, 'trial', 'active', 'expired'])
async def test_device_stepper_and_period_share_screen_with_floor_of_two(status, state, monkeypatch):
    user, tariff = account(status)
    if user.subscription:
        user.subscription.device_limit = 2
    monkeypatch.setattr(checkout, 'get_tariffs_for_user', AsyncMock(return_value=[tariff]))
    create = AsyncMock()
    monkeypatch.setattr(checkout, 'create_invoice', create)
    form = await checkout.renewal('acct:renew', tap('test'), user, None, state)

    def buttons(screen):
        return {b.text: b.callback_data for row in screen.rows for b in row}

    at_two = buttons(form)
    assert '−' not in at_two and 'Устройства: 2' in at_two and '+' in at_two and '90 дн.' in at_two
    at_three = buttons(await checkout.renewal(at_two['+'], tap('test'), user, None, state))
    assert at_three['−'] == 'rage:quote:1:30:2'
    at_ninety = buttons(await checkout.renewal(at_three['90 дн.'], tap('test'), user, None, state))
    assert at_ninety['−'] == 'rage:quote:1:90:2' and 'Устройства: 3' in at_ninety
    again = buttons(await checkout.renewal(at_ninety['−'], tap('test'), user, None, state))
    assert '−' not in again and 'Устройства: 2' in again and again['+'] == 'rage:quote:1:90:3'
    at_max = buttons(await checkout.renewal('rage:quote:1:90:10', tap('test'), user, None, state))
    assert '+' not in at_max and '−' in at_max
    for invalid in [0, 1, 11]:
        assert 'устарела' in (await checkout.renewal(f'rage:quote:1:90:{invalid}', tap('test'), user, None, state)).text
    create.assert_not_awaited()
