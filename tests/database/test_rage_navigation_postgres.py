"""Rage checkout, signed provider receipts and reward accounting on isolated PostgreSQL."""

import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.crud.subscription import can_resume_after_channel_check, deactivate_subscription
from app.database.models import (
    FreekassaPayment,
    ReferralEarning,
    Subscription,
    Tariff,
    Transaction,
    User,
    WithdrawalRequest,
)
from app.handlers.rage import checkout as rage
from app.services import subscription_auto_purchase_service as auto
from app.services.freekassa_service import freekassa_service
from app.services.payment.freekassa import FreekassaPaymentMixin
from app.services.payment_method_config_service import ensure_payment_method_configs
from app.services.referral_service import referral_payment_reward
from app.services.referral_withdrawal_service import referral_withdrawal_service
from tests.database.test_quick_tariff_renewal_postgres import checkout
from tests.handlers.test_rage_navigation import tap


pytestmark = pytest.mark.postgres


@pytest.fixture
def gateway(monkeypatch):
    for key, value in {
        'FREEKASSA_ENABLED': True,
        'FREEKASSA_SHOP_ID': 42,
        'FREEKASSA_API_KEY': 'synthetic',
        'FREEKASSA_SECRET_WORD_1': 'synthetic',
        'FREEKASSA_SECRET_WORD_2': 'synthetic',
        'FREEKASSA_SBP_ENABLED': True,
        'FREEKASSA_CARD_ENABLED': True,
        'REFERRAL_PROVIDER_FEE_BPS': 700,
        'REFERRAL_PROGRAM_ENABLED': True,
    }.items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(freekassa_service, '_shop_id', 42)
    monkeypatch.setattr(freekassa_service, '_secret2', 'synthetic')
    monkeypatch.setattr(freekassa_service, 'verify_webhook_ip', lambda ip: ip == '127.0.0.1')
    url = AsyncMock(return_value='https://test.invalid/invoice')
    monkeypatch.setattr(freekassa_service, 'create_order_and_get_url', url)
    monkeypatch.setattr(rage, 'validate_checkout_squads', AsyncMock())
    monkeypatch.setattr(auto, '_reject_unavailable_saved_squads', AsyncMock(return_value=False))
    monkeypatch.setattr(auto.SubscriptionService, 'create_remnawave_user', AsyncMock())
    monkeypatch.setattr('app.database.crud.transaction.emit_transaction_side_effects', AsyncMock())
    return url


async def methods(c, state, form):
    action = form.rows[-2][0].callback_data
    assert action.startswith('rage:methods:')
    return await rage.renewal(action, tap(action), c.user, c.db, state)


def button_action(screen, key):
    return next(
        b.callback_data for row in screen.rows for b in row if (b.callback_data or '').startswith(f'rage:order:{key}:')
    )


async def notify(db, order_id, amount='300.00', receipt='12345'):
    sig = hashlib.md5(f'42:{amount}:synthetic:{order_id}'.encode()).hexdigest()
    try:
        return await FreekassaPaymentMixin().process_freekassa_webhook(
            db, merchant_id=42, amount=amount, order_id=order_id, sign=sig, intid=receipt, client_ip='127.0.0.1'
        )
    finally:
        await db.rollback()


@pytest.mark.parametrize(
    'flow', ['new', 'expired', 'renew', 'trial', 'discount', 'review', 'panel_locked', 'panel_offline', 'url_failure']
)
async def test_direct_tariff_order(postgres_database, monkeypatch, gateway, flow):
    async with checkout(postgres_database, monkeypatch) as c:
        await ensure_payment_method_configs(c.db)
        inviter = User(id=2, telegram_id=102, balance_kopeks=300, referral_commission_percent=50)
        c.db.add(inviter)
        await c.db.flush()
        c.user.referred_by_id = inviter.id
        c.user.balance_kopeks = 123
        if flow == 'new':
            await c.db.delete(c.sub)
        elif flow == 'expired':
            c.sub.status = 'expired'
            c.sub.end_date = c.now - timedelta(days=7)
        elif flow == 'trial':
            c.sub.is_trial = True
            c.sub.status = 'trial'
        elif flow == 'discount':
            c.user.promo_offer_discount_percent = 20
            c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        elif flow == 'url_failure':
            gateway.side_effect = TimeoutError()
        await c.db.commit()
        await c.db.refresh(c.user, ['subscriptions'])
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        screen = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        price = 24000 if flow == 'discount' else 30000
        assert 'Баланс:' not in screen.text and f'Цена: {price // 100} ₽' in screen.text.replace('<s>300 ₽</s> ', '')
        key = 'freekassa_card' if flow == 'new' else 'freekassa_sbp'
        screen = await methods(c, state, screen)
        action = button_action(screen, key)
        assert not any('вознаграждениями' in b.text for row in screen.rows for b in row)
        invoice = await rage.renewal(action, tap(action), c.user, c.db, state)
        assert 'устарела' in (await rage.renewal(action, tap(action), c.user, c.db, state)).text
        [payment] = (await c.db.scalars(select(FreekassaPayment))).all()
        payment_id, order_id = payment.id, payment.order_id
        assert payment.amount_kopeks == price and payment.metadata_json['order']['period_days'] == 30
        assert gateway.await_args.kwargs['payment_system_id'] == (36 if flow == 'new' else 44)
        assert gateway.await_args.args[1] == price / 100 and gateway.await_count == 1
        assert c.cart_store.await_count == 0
        if flow == 'url_failure':
            assert not payment.payment_url and 'недоступна' in invoice.text
            assert not list(await c.db.scalars(select(Transaction)))
            return
        assert f'Заказ №{payment_id} · 30 дн. · устройств: 3' in invoice.text
        assert invoice.rows[0][0].url == 'https://test.invalid/invoice'
        # Neither the current FSM nor a new catalogue price may substitute the paid order.
        await state.clear()
        tariff = await c.db.get(Tariff, 1)
        tariff.period_prices = {'30': 50000}
        c.user.restriction_subscription = flow == 'review'
        if flow == 'panel_offline':
            from unittest.mock import Mock

            from app.services.remnawave_retry_queue import remnawave_retry_queue
            from app.services.subscription_service import SubscriptionService

            async def unavailable(service, db, subscription, **kwargs):
                await db.rollback()

            retry = Mock()
            monkeypatch.setattr(SubscriptionService, 'create_remnawave_user', unavailable)
            monkeypatch.setattr(remnawave_retry_queue, 'enqueue', retry)
        if flow == 'panel_locked':
            c.sub.imported_panel_identity = {'sync': False, 'review_expiry': False}
        await c.db.commit()
        async with AsyncSession(c.db.bind, expire_on_commit=False) as other:
            assert not await notify(other, order_id, amount='299.99')
            assert all(
                await asyncio.gather(
                    notify(c.db, order_id, f'{price / 100:.2f}'), notify(other, order_id, f'{price / 100:.2f}')
                )
            )
        payment = await c.db.get(FreekassaPayment, payment_id)
        await c.db.refresh(c.user)
        await c.db.refresh(inviter)
        assert c.user.balance_kopeks == 123 and payment.is_paid
        if flow in {'review', 'panel_locked'}:
            assert payment.status == 'review' and payment.transaction_id is None and inviter.balance_kopeks == 300
            assert not list(await c.db.scalars(select(Transaction)))
            return
        assert payment.status == 'success' and payment.transaction_id
        txn = await c.db.get(Transaction, payment.transaction_id)
        assert txn.type == 'subscription_payment' and txn.payment_method == 'freekassa' and txn.amount_kopeks == -price
        assert not await c.db.scalar(select(Transaction.id).where(Transaction.type == 'deposit'))
        [reward] = (await c.db.scalars(select(ReferralEarning))).all()
        assert reward.amount_kopeks == referral_payment_reward(price, 50)
        assert reward.referral_transaction_id == txn.id and inviter.balance_kopeks == 300 + reward.amount_kopeks
        sub = (await c.db.scalars(select(Subscription).where(Subscription.user_id == 1))).one()
        assert not sub.is_trial and sub.device_limit == 3
        if flow == 'panel_offline':
            await c.db.refresh(c.user, ['subscriptions'])
            screen = await rage.payment_status(f'rage:payment:{payment_id}', c.user, c.db)
            assert 'Ожидаем обновления доступа' in screen.text
            assert not any(b.callback_data == 'connect' for row in screen.rows for b in row)
            retry.assert_called_once_with(subscription_id=sub.id, user_id=1, action='create')
            assert sub.pending_panel_expire_at == sub.end_date == c.end + timedelta(days=30)
        if flow in {'renew', 'discount'}:
            assert sub.end_date == c.end + timedelta(days=30)
        elif flow in {'new', 'expired'}:
            assert c.now + timedelta(days=30) <= sub.end_date <= datetime.now(UTC) + timedelta(days=30)


@pytest.mark.parametrize('reserved', [True, False])
async def test_spend_only_unreserved_rewards(postgres_database, monkeypatch, gateway, reserved):
    async with checkout(postgres_database, monkeypatch) as c:
        await ensure_payment_method_configs(c.db)
        c.user.balance_kopeks = 100000
        c.user.imported_withdrawal_credit = 30000
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        screen = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        action = button_action(await methods(c, state, screen), 'rewards')
        if reserved:
            c.db.add(WithdrawalRequest(user_id=1, amount_kopeks=100, status='pending'))
            await c.db.commit()
        result = await rage.renewal(action, tap(action), c.user, c.db, state)
        if reserved:
            assert 'недоступен' in result.text
            assert not list(await c.db.scalars(select(Transaction)))
            assert c.user.balance_kopeks == 100000 and c.sub.end_date == c.end
        else:
            assert 'Списано вознаграждений: 300 ₽' in result.text
            assert 'устарела' in (await rage.renewal(action, tap(action), c.user, c.db, state)).text
            assert c.user.balance_kopeks == 70000 and c.sub.end_date == c.end + timedelta(days=30)
            assert (await referral_withdrawal_service.get_referral_balance_stats(c.db, 1))['available_referral'] == 0
            assert not list(await c.db.scalars(select(ReferralEarning)))
        assert not list(await c.db.scalars(select(FreekassaPayment)))
        gateway.assert_not_awaited()


async def test_imported_channel_disable_is_distinct_from_admin_disable(postgres_database, monkeypatch):
    async with checkout(postgres_database, monkeypatch) as c:
        c.sub.imported_panel_identity = {'short_uuid': 'test', 'delivery': True}
        await deactivate_subscription(c.db, c.sub)
        assert not can_resume_after_channel_check(c.sub)
        c.sub.status = 'active'
        await deactivate_subscription(c.db, c.sub, by_channel=True)
        assert can_resume_after_channel_check(c.sub)
        await deactivate_subscription(c.db, c.sub)
        assert not can_resume_after_channel_check(c.sub)


async def test_manual_check_requires_exact_authenticated_order(postgres_database, monkeypatch, gateway):
    async with checkout(postgres_database, monkeypatch) as c:
        await ensure_payment_method_configs(c.db)
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        for _ in range(2):
            form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
            action = button_action(await methods(c, state, form), 'freekassa_card')
            await rage.renewal(action, tap(action), c.user, c.db, state)
        gateway.assert_awaited_once()
        [payment] = (await c.db.scalars(select(FreekassaPayment))).all()
        processor = FreekassaPaymentMixin()
        row = dict(status=1, merchant_order_id=payment.order_id, fk_order_id=1234, amount='300.00', currency='RUB')
        get_status = AsyncMock()
        monkeypatch.setattr(freekassa_service, 'get_order_status', get_status)
        for override in (
            {'amount': '299.999'},
            {'currency': 'USD'},
            {'fk_order_id': None},
            {'merchant_order_id': 'other'},
        ):
            get_status.return_value = {'orders': [row | override]}
            assert not (await processor.get_freekassa_payment_status(c.db, payment.id))['is_paid']
        get_status.return_value = {'orders': [row]}
        assert (await processor.get_freekassa_payment_status(c.db, payment.id))['status'] == 'success'
        assert await notify(c.db, payment.order_id, receipt='1234')
        assert len(list(await c.db.scalars(select(Transaction)))) == 1


async def test_payment_policy_and_zero_price(postgres_database, monkeypatch, gateway):
    from app.database.models import PaymentMethodConfig

    async with checkout(postgres_database, monkeypatch) as c:
        await ensure_payment_method_configs(c.db)
        card = await c.db.scalar(select(PaymentMethodConfig).where(PaymentMethodConfig.method_id == 'freekassa_card'))
        card.min_amount_kopeks = 40000
        sbp = await c.db.scalar(select(PaymentMethodConfig).where(PaymentMethodConfig.method_id == 'freekassa_sbp'))
        sbp.is_enabled = False
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        assert 'нет доступных способов' in (await methods(c, state, form)).text
        c.user.promo_offer_discount_percent = 100
        c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        await c.db.commit()
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        action = button_action(await methods(c, state, form), 'free')
        result = await rage.renewal(action, tap(action), c.user, c.db, state)
        assert 'Подписка оформлена' in result.text
        assert c.user.promo_offer_discount_percent == 0 and c.user.balance_kopeks == 400000
        assert c.sub.end_date == c.end + timedelta(days=30)
        gateway.assert_not_awaited()


@pytest.mark.parametrize(('base', 'total'), [(4890, 2400), (200, 100), (199, 100), (198, 0)])
async def test_round_discounted_order_once(postgres_database, monkeypatch, gateway, base, total):
    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        c.sub.tariff.period_prices = {'30': base}
        c.sub.tariff.device_price_kopeks = 0
        c.user.promo_offer_discount_percent = 50
        c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        choices = await methods(c, state, form)
        assert f'Итого: {total // 100} ₽' in choices.text
        terms = (await state.get_data())['rage_quote']['terms'][0]
        assert terms['amount'] == total and terms['promo_percent'] == 50
        if total == 0:
            action = button_action(choices, 'free')
            result = await rage.renewal(action, tap(action), c.user, c.db, state)
            assert 'Подписка оформлена' in result.text
            assert c.user.promo_offer_discount_percent == 0
        gateway.assert_not_awaited()


async def test_existing_fractional_invoice_keeps_agreed_price(postgres_database, monkeypatch, gateway):
    async with checkout(postgres_database, monkeypatch) as c:
        await ensure_payment_method_configs(c.db)
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', False)
        c.sub.tariff.period_prices = {'30': 20045}
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        action = button_action(await methods(c, state, form), 'freekassa_sbp')
        await rage.renewal(action, tap(action), c.user, c.db, state)
        payment = await c.db.scalar(select(FreekassaPayment))
        assert payment.amount_kopeks == 30045
        order_id, payment_id = payment.order_id, payment.id
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        assert not await notify(c.db, order_id, '300.00')
        assert await notify(c.db, order_id, '300.45')
        assert await notify(c.db, order_id, '300.45')
        row = await c.db.get(FreekassaPayment, payment_id)
        txn = await c.db.get(Transaction, row.transaction_id)
        assert txn.amount_kopeks == -30045


def enable_platega(monkeypatch):
    for key, value in {
        'PLATEGA_ENABLED': True,
        'PLATEGA_MERCHANT_ID': 'synthetic-merchant',
        'PLATEGA_SECRET': 'synthetic',
        'PLATEGA_ACTIVE_METHODS': '2,11',
    }.items():
        monkeypatch.setattr(settings, key, value)


@pytest.mark.parametrize('providers', ['freekassa', 'platega', 'both', 'filtered', 'over_limit'])
async def test_methods_follow_available_gateways(postgres_database, monkeypatch, gateway, providers):
    from app.database.models import PaymentMethodConfig, PlategaPayment

    async with checkout(postgres_database, monkeypatch) as c:
        enable_platega(monkeypatch)
        monkeypatch.setattr(settings, 'PLATEGA_ENABLED', providers != 'freekassa')
        monkeypatch.setattr(settings, 'FREEKASSA_ENABLED', providers != 'platega')
        await ensure_payment_method_configs(c.db)
        if providers in {'filtered', 'over_limit'}:
            platega_config = await c.db.scalar(
                select(PaymentMethodConfig).where(PaymentMethodConfig.method_id == 'platega')
            )
            if providers == 'filtered':
                platega_config.sub_options = {'2': False, '11': False}
            else:
                platega_config.max_amount_kopeks = 29999
            await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        assert not any((b.callback_data or '').startswith('rage:order:') for row in form.rows for b in row)
        choices = await methods(c, state, form)
        labels = [r[0].text for r in choices.rows[:-1]]
        assert labels == (['СБП1', 'Карта1', 'СБП2', 'Карта2'] if providers == 'both' else ['СБП', 'Карта'])
        method = 'platega_2' if providers in {'both', 'platega'} else 'freekassa_sbp'
        action = button_action(choices, method)
        if providers == 'both':
            monkeypatch.setattr(settings, 'PLATEGA_ENABLED', False)
            assert 'недоступен' in (await rage.renewal(action, tap(action), c.user, c.db, state)).text
        back = choices.rows[-1][0].callback_data
        assert back == 'rage:quote:1:30:3'
        await rage.renewal(back, tap(back), c.user, c.db, state)
        assert 'устарела' in (await rage.renewal(action, tap(action), c.user, c.db, state)).text
        assert not list(await c.db.scalars(select(PlategaPayment)))
        assert not list(await c.db.scalars(select(FreekassaPayment)))
        gateway.assert_not_awaited()


@pytest.mark.parametrize(
    'channel',
    [
        'webhook',
        'api',
        'timeout',
        'disputed',
        'trial_conversion',
        'telegram_error',
        'muted',
        'first_check',
        'check_mismatch',
    ],
)
async def test_platega_direct_settlement(postgres_database, monkeypatch, gateway, channel):
    from app.database.models import PlategaPayment
    from app.handlers.rage.payment import latest_payment_action, payment_status
    from app.services.payment.platega import PlategaPaymentMixin
    from app.services.platega_service import PlategaService

    code = 11 if channel == 'api' else 2
    external = '9c999999-0000-4000-8000-000000000001'
    create = AsyncMock(
        return_value={'transactionId': external, 'redirect': 'https://test.invalid/platega', 'expiresIn': '00:20:00'}
    )
    if channel == 'timeout':
        create.side_effect = TimeoutError()
    monkeypatch.setattr(PlategaService, 'create_payment', create)
    async with checkout(postgres_database, monkeypatch) as c:
        enable_platega(monkeypatch)
        monkeypatch.setattr(settings, 'ENABLE_NOTIFICATIONS', channel == 'webhook')
        monkeypatch.setattr(settings, 'RAGE_PAYMENT_RECEIPTS_ENABLED', channel != 'muted')
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        # 200.99 for the period plus 100 for two extra devices.
        tariff = await c.db.get(Tariff, 1)
        tariff.period_prices = {'30': 20099}
        if channel == 'first_check':
            await c.db.delete(c.sub)
        if channel == 'trial_conversion':
            c.sub.status = 'trial'
            c.sub.is_trial = True
        await ensure_payment_method_configs(c.db)
        inviter = User(id=2, telegram_id=102, balance_kopeks=0, referral_commission_percent=50)
        c.db.add(inviter)
        await c.db.flush()
        c.user.referred_by_id = inviter.id
        c.user.balance_kopeks = 123
        await c.db.commit()
        await c.db.refresh(c.user, ['subscriptions'])
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        for _ in range(2):
            form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
            choices = await methods(c, state, form)
            assert '300 ₽' in form.text and 'Итого: 300 ₽' in choices.text
            action = button_action(choices, f'platega_{code}')
            invoice = await rage.renewal(action, tap(action), c.user, c.db, state)
        assert 'Platega' in invoice.text
        if channel == 'timeout':
            assert 'недоступна' in invoice.text
        else:
            assert invoice.rows[0][0].url == 'https://test.invalid/platega'
        gateway.assert_not_awaited()
        create.assert_awaited_once()
        assert create.await_args.kwargs['payment_method'] == code and create.await_args.kwargs['amount'] == 300
        assert create.await_args.kwargs['retry'] is False
        [payment] = (await c.db.scalars(select(PlategaPayment))).all()
        payment_id = payment.id
        status_key = await latest_payment_action(c.db, c.user.id)
        assert status_key == f'rage:payment:pg:{payment_id}'
        assert 'устарела' in (await payment_status(status_key, inviter, c.db)).text
        callback = dict(
            id=external, amount=300, currency='RUB', paymentMethod=code, status='CONFIRMED', payload=payment.payload
        )
        processor = PlategaPaymentMixin()
        processor.bot = AsyncMock()
        if channel == 'telegram_error':
            processor.bot.send_message.side_effect = TimeoutError()
        processor.platega_service = PlategaService()

        async def webhook(db, data):
            try:
                return await processor.process_platega_webhook(db, data)
            finally:
                await db.rollback()

        await c.db.commit()
        for bad in (
            {'currency': 'USD'},
            {'amount': 299.99},
            {'paymentMethod': 6},
            {'merchantId': 'other'},
            {'payload': 'platega:other'},
        ):
            assert not await webhook(c.db, callback | bad)
        assert (None if channel == 'first_check' else c.end) == await c.db.scalar(
            select(Subscription.end_date).where(Subscription.id == 10)
        )
        if channel == 'disputed':
            assert await webhook(c.db, callback | {'status': 'DISPUTED'})
            assert await webhook(c.db, callback)
            await c.db.refresh(payment)
            assert payment.status == 'review' and payment.is_paid and not payment.transaction_id
            processor.bot.send_message.assert_not_awaited()
            assert not list(await c.db.scalars(select(Transaction)))
            assert (None if channel == 'first_check' else c.end) == await c.db.scalar(
                select(Subscription.end_date).where(Subscription.id == 10)
            )
            return
        if channel in ('first_check', 'check_mismatch'):
            await c.db.refresh(c.user)
            await c.db.refresh(c.user, ['subscriptions'])
            price = 301 if channel == 'check_mismatch' else 300
            remote = dict(
                id=external,
                status='CONFIRMED',
                paymentDetails={'amount': price, 'currency': 'RUB'},
                payload=callback['payload'],
            )
            get = AsyncMock(return_value=remote)
            monkeypatch.setattr(PlategaService, 'get_transaction', get)
            checked = await payment_status(status_key, c.user, c.db, check_with_provider=True, bot=processor.bot)
            get.assert_awaited_once_with(external)
            if channel == 'check_mismatch':
                assert 'сумма отличается' in checked.text and payment.status == 'review'
                assert not payment.transaction_id and not list(await c.db.scalars(select(Transaction)))
                return
            assert 'подтверждена' in checked.text
            assert c.user.subscription and not c.user.subscription.is_trial
            # A later webhook must observe exactly the same completed purchase.
            c.sub = c.user.subscription
        if channel == 'api':
            get_status = AsyncMock(
                return_value=dict(
                    id=external,
                    status='CONFIRMED',
                    paymentDetails={'amount': 300, 'currency': 'RUB'},
                    payload=callback['payload'],
                )
            )
            monkeypatch.setattr(processor.platega_service, 'get_transaction', get_status)
            assert (await processor.get_platega_payment_status(c.db, payment_id))['is_paid']
        async with AsyncSession(c.db.bind, expire_on_commit=False) as other:
            assert all(await asyncio.gather(webhook(c.db, callback), webhook(other, callback)))
        assert await webhook(c.db, callback | {'status': 'PENDING'})
        await c.db.refresh(c.user)
        await c.db.refresh(c.sub)
        await c.db.refresh(inviter)
        await c.db.refresh(payment)
        if channel == 'muted':
            processor.bot.send_message.assert_not_awaited()
        else:
            processor.bot.send_message.assert_awaited_once()
            confirmation = processor.bot.send_message.await_args.kwargs
            assert (
                confirmation['chat_id'] == 101 and '300 ₽' in confirmation['text'] and '30 дн.' in confirmation['text']
            )
            assert confirmation['reply_markup'].inline_keyboard[-1][0].callback_data == status_key
        assert c.user.balance_kopeks == 123
        if channel in ('first_check', 'trial_conversion'):
            assert not c.sub.is_trial and c.sub.status == 'active'
        else:
            assert c.sub.end_date == c.end + timedelta(days=30)
        txn = await c.db.get(Transaction, payment.transaction_id)
        assert (txn.type, txn.payment_method, txn.amount_kopeks, txn.external_id) == (
            'subscription_payment',
            'platega',
            -30000,
            external,
        )
        [reward] = (await c.db.scalars(select(ReferralEarning))).all()
        assert reward.referral_transaction_id == txn.id and inviter.balance_kopeks == referral_payment_reward(30000, 50)
        await c.db.refresh(c.user, ['subscriptions'])
        assert 'подтверждена' in (await payment_status(status_key, c.user, c.db)).text
        assert not await c.db.scalar(select(Transaction.id).where(Transaction.type == 'deposit'))


@pytest.mark.parametrize('flow', ['settle', 'timeout', 'offline', 'changed_term', 'under_minimum', 'cart_changed'])
async def test_device_addon_checkout(postgres_database, monkeypatch, gateway, flow):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.database.models import PlategaPayment
    from app.handlers.rage import device_checkout
    from app.handlers.rage.payment import payment_status
    from app.handlers.subscription.devices import confirm_change_devices
    from app.services.payment.platega import PlategaPaymentMixin
    from app.services.platega_service import PlategaService
    from app.services.remnawave_service import RemnaWaveService

    external = '9c999999-0000-4000-8000-000000000003'
    create = AsyncMock(return_value={'transactionId': external, 'redirect': 'https://test.invalid/addon'})
    monkeypatch.setattr(PlategaService, 'create_payment', create)
    async with checkout(postgres_database, monkeypatch) as c:
        enable_platega(monkeypatch)
        for key, value in {
            'PLATEGA_ACTIVE_METHODS': '2,13',
            'RAGE_CHAT_NAVIGATION': True,
            'ENABLE_NOTIFICATIONS': False,
            'RAGE_PAYMENT_RECEIPTS_ENABLED': True,
            'REMNAWAVE_READ_ONLY': False,
            'FREEKASSA_ENABLED': False,
        }.items():
            monkeypatch.setattr(settings, key, value)
        await ensure_payment_method_configs(c.db)
        c.user.balance_kopeks = 25
        c.sub.remnawave_short_uuid = 'test-code'
        # Five remaining days: 72594 * 5 // 30 = 12099 kopeks before rounding.
        c.sub.tariff.device_price_kopeks = 600 if flow == 'under_minimum' else 72594
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        edit = AsyncMock()
        monkeypatch.setattr(device_checkout, 'edit_screen', edit)
        cart = {'cart_mode': 'add_devices', 'subscription_id': c.sub.id} if flow in {'settle', 'cart_changed'} else None
        monkeypatch.setattr(device_checkout.user_cart_service, 'get_user_cart', AsyncMock(return_value=cart))
        discard = AsyncMock(return_value=flow != 'cart_changed')
        monkeypatch.setattr(device_checkout.user_cart_service, 'delete_processed_cart', discard)
        await confirm_change_devices(SimpleNamespace(data='change_devices_4', answer=AsyncMock()), c.user, c.db, state)
        _, summary, markup = edit.await_args.args
        assert 'Докупка устройств' in summary and '3 → 4' in summary
        actions = {b.text: b.callback_data for row in markup.inline_keyboard for b in row}
        if flow == 'under_minimum':
            assert 'нет доступных способов' in summary and not any('devicepay' in a for a in actions.values() if a)
            create.assert_not_awaited()
            return
        assert 'места: 120 ₽' in summary
        assert {'СБП', 'Криптовалюта'} <= actions.keys()
        action = actions['СБП']
        discard.assert_not_awaited()
        screen = await device_checkout.pay_for_devices(action, c.user, c.db, state)
        if cart:
            discard.assert_awaited_once_with(c.user.id, cart)
        if flow == 'cart_changed':
            assert 'устарела' in screen.text
            create.assert_not_awaited()
            return
        assert 'Докупка устройств' in screen.text and screen.rows[0][0].url == 'https://test.invalid/addon'
        assert 'устарела' in (await device_checkout.pay_for_devices(action, c.user, c.db, state)).text
        await confirm_change_devices(SimpleNamespace(data='change_devices_4', answer=AsyncMock()), c.user, c.db, state)
        crypto = next(
            b.callback_data for row in edit.await_args.args[2].inline_keyboard for b in row if b.text == 'Криптовалюта'
        )
        assert 'уже есть счёт' in (await device_checkout.pay_for_devices(crypto, c.user, c.db, state)).text
        create.assert_awaited_once()
        assert create.await_args.kwargs['amount'] == 120
        [payment] = (await c.db.scalars(select(PlategaPayment))).all()
        payment_id = payment.id
        callback = dict(
            id=external, amount=120, currency='RUB', paymentMethod=2, status='CONFIRMED', payload=payment.payload
        )
        panel_user = SimpleNamespace(
            id=9001,
            telegram_id=101,
            short_uuid='test-code',
            status=SimpleNamespace(value='ACTIVE'),
            expire_at=c.end.replace(microsecond=c.end.microsecond // 1000 * 1000),
            hwid_device_limit=3,
        )

        async def change_limit(panel_id, *, hwid_device_limit):
            assert panel_id == 9001 and hwid_device_limit == 4
            panel_user.hwid_device_limit = hwid_device_limit
            if flow == 'timeout':
                raise TimeoutError
            return panel_user

        api = SimpleNamespace(
            get_user_by_id=AsyncMock(return_value=panel_user), update_user=AsyncMock(side_effect=change_limit)
        )

        @asynccontextmanager
        async def panel(self):
            yield api

        monkeypatch.setattr(RemnaWaveService, 'get_api_client', panel)
        monkeypatch.setattr('app.services.rage_device_order.emit_transaction_side_effects', AsyncMock())
        if flow == 'changed_term':
            c.sub.end_date += timedelta(days=1)
        await c.db.commit()
        processor = PlategaPaymentMixin()
        processor.bot = AsyncMock()
        processor.platega_service = PlategaService()

        async def webhook(db):
            try:
                return await processor.process_platega_webhook(db, callback)
            finally:
                await db.rollback()

        if flow == 'offline':
            api.get_user_by_id.side_effect = TimeoutError()
            with pytest.raises(TimeoutError):
                await webhook(c.db)
            await c.db.refresh(payment)
            assert payment.status == 'paid_waiting' and payment.is_paid
            await c.db.refresh(c.user)
            await c.db.refresh(c.user, ['subscriptions'])
            action = f'rage:payment:pg:{payment_id}'
            assert 'Ожидаем подтверждения лимита' in (await payment_status(action, c.user, c.db)).text
            api.get_user_by_id.side_effect = None
            assert 'Лимит устройств увеличен' in (await payment_status(action, c.user, c.db)).text
            await c.db.commit()
        async with AsyncSession(c.db.bind, expire_on_commit=False) as other:
            assert all(await asyncio.gather(webhook(c.db), webhook(other)))
        await c.db.refresh(c.user)
        await c.db.refresh(c.user, ['subscriptions'])
        await c.db.refresh(c.sub)
        await c.db.refresh(payment)
        assert c.user.balance_kopeks == 25 and c.sub.remnawave_short_uuid == 'test-code' and c.sub.tariff_id == 1
        if flow == 'offline':
            # Manual reconciliation already returned confirmation on the status screen.
            processor.bot.send_message.assert_not_awaited()
        else:
            processor.bot.send_message.assert_awaited_once()
            confirmation = processor.bot.send_message.await_args.kwargs
            assert confirmation['chat_id'] == 101 and '120 ₽' in confirmation['text']
            assert ('требует сверки' if flow == 'changed_term' else 'с 3 до 4') in confirmation['text']
        if flow == 'changed_term':
            assert c.sub.device_limit == 3 and c.sub.end_date == c.end + timedelta(days=1)
            assert payment.status == 'review' and payment.is_paid and not payment.transaction_id
            api.update_user.assert_not_awaited()
        else:
            assert c.sub.device_limit == 4 and c.sub.end_date == c.end
            api.update_user.assert_awaited_once()
            assert payment.status == 'CONFIRMED' and payment.is_paid
            [txn] = (await c.db.scalars(select(Transaction))).all()
            assert (txn.id, txn.amount_kopeks, txn.external_id) == (payment.transaction_id, -12000, external)
            assert (
                'Лимит устройств увеличен' in (await payment_status(f'rage:payment:pg:{payment_id}', c.user, c.db)).text
            )


async def test_platega_can_requote_after_connection_failure(postgres_database, monkeypatch, gateway):
    from aiohttp import ClientConnectorError

    from app.database.models import PlategaPayment
    from app.services.platega_service import PlategaService

    create = AsyncMock(
        side_effect=[
            ClientConnectorError(None, ConnectionResetError(104, 'test')),
            {'transactionId': 'synthetic-id', 'redirect': 'https://test.invalid/invoice'},
        ]
    )
    monkeypatch.setattr(PlategaService, 'create_payment', create)
    async with checkout(postgres_database, monkeypatch) as c:
        enable_platega(monkeypatch)
        await ensure_payment_method_configs(c.db)
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        selection = 'rage:quote:1:30:3'
        for attempt in range(2):
            form = await rage.renewal(selection, tap(selection), c.user, c.db, state)
            action = button_action(await methods(c, state, form), 'platega_2')
            invoice = await rage.renewal(action, tap(action), c.user, c.db, state)
            if attempt == 0:
                assert 'Не удалось соединиться' in invoice.text
                assert invoice.rows[0][0].callback_data == selection
            else:
                assert invoice.rows[0][0].url == 'https://test.invalid/invoice'
        first, second = (await c.db.scalars(select(PlategaPayment).order_by(PlategaPayment.id))).all()
        assert first.status == 'CREATE_NOT_SENT' and not first.platega_transaction_id
        assert second.status == 'PENDING' and second.platega_transaction_id == 'synthetic-id'
        assert not first.is_paid and not second.is_paid and not await c.db.scalar(select(Transaction.id))
        assert create.await_count == 2


@pytest.mark.parametrize(
    'period,selected,promo,expected',
    [
        (30, 2, 0, 249),
        (30, 3, 0, 369),
        (90, 3, 0, 999),
        (180, 4, 50, 1249),
    ],
)
async def test_selected_period_seats_and_paid_expiry(
    postgres_database, monkeypatch, gateway, period, selected, promo, expected
):
    from app.database.models import ImportedDeviceSeat

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        await ensure_payment_method_configs(c.db)
        tariff = c.sub.tariff
        tariff.device_limit = 2
        tariff.max_device_limit = 10
        tariff.device_price_kopeks = 12000
        tariff.period_prices = {'30': 24900, '90': 67500, '180': 127500}
        c.user.promo_offer_discount_percent = promo
        c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        screen = await rage.renewal(f'rage:quote:1:{period}:{selected}', tap('test'), c.user, c.db, state)
        assert any(b.text == '+' for row in screen.rows for b in row)
        action = button_action(await methods(c, state, screen), 'freekassa_sbp')
        await rage.renewal(action, tap(action), c.user, c.db, state)
        [invoice] = list(await c.db.scalars(select(FreekassaPayment)))
        order_id = invoice.order_id
        assert invoice.amount_kopeks == expected * 100
        assert invoice.metadata_json['order']['device_limit'] == selected
        assert await notify(c.db, order_id, amount=f'{expected}.00')
        assert await notify(c.db, order_id, amount=f'{expected}.00')
        sub = await c.db.get(Subscription, 10)
        assert sub.end_date == c.end + timedelta(days=period)
        assert sub.device_limit == max(3, selected)
        seats = (await c.db.scalars(select(ImportedDeviceSeat))).all()
        if selected == 2:
            assert [(s.slot, s.expires_at) for s in seats] == [(3, c.end)]
        elif selected > 3:
            assert len(seats) == 1 and seats[0].slot == 4
            assert c.now + timedelta(days=period) <= seats[0].expires_at < sub.end_date
        else:
            assert not seats
        [txn] = list(await c.db.scalars(select(Transaction)))
        assert txn.amount_kopeks == -expected * 100


async def test_rage_seat_expiry_retries_after_panel_failure(postgres_database, monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.database.models import ImportedDeviceSeat
    from app.services.rage_device_terms import settle_device_terms
    from app.services.remnawave_service import RemnaWaveService

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        c.sub.remnawave_short_uuid = 'test-code'
        c.db.add(
            ImportedDeviceSeat(
                subscription_id=10,
                slot=3,
                state='term',
                expires_at=c.now - timedelta(seconds=1),
                original_end=c.end,
                original_limit=3,
            )
        )
        await c.db.commit()
        owner = SimpleNamespace(
            id=9001,
            telegram_id=101,
            short_uuid='test-code',
            status=SimpleNamespace(value='ACTIVE'),
            hwid_device_limit=3,
            expire_at=c.end,
        )

        async def patch(pid, *, hwid_device_limit):
            owner.hwid_device_limit = hwid_device_limit
            raise TimeoutError

        api = AsyncMock()
        api.get_user_by_id.return_value = owner
        api.update_user.side_effect = patch
        api.get_user_devices_all.return_value = {
            'total': 3,
            'devices': [
                {'userId': 9001, 'hwid': str(i), 'createdAt': (c.now - timedelta(days=i)).isoformat()}
                for i in (0, 1, 2)
            ],
        }

        async def remove(pid, hwid):
            inventory = api.get_user_devices_all.return_value
            inventory['devices'] = [row for row in inventory['devices'] if row['hwid'] != hwid]
            inventory['total'] = len(inventory['devices'])
            return True

        api.remove_device.side_effect = remove

        @asynccontextmanager
        async def client(self):
            yield api

        monkeypatch.setattr(RemnaWaveService, 'get_api_client', client)
        with pytest.raises(TimeoutError):
            await settle_device_terms(c.db, 10, c.now)
        await c.db.rollback()
        await settle_device_terms(c.db, 10, c.now)
        await settle_device_terms(c.db, 10, c.now)
        assert (await c.db.get(Subscription, 10)).device_limit == 2
        api.update_user.assert_awaited_once()
        api.remove_device.assert_awaited_once_with(9001, '0')
        assert not list(await c.db.scalars(select(ImportedDeviceSeat)))


async def test_device_rewards_preserve_checkout_discount_and_ignore_replay(postgres_database, monkeypatch, gateway):
    from app.handlers.rage import device_checkout
    from app.services.remnawave_retry_queue import remnawave_retry_queue

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        await ensure_payment_method_configs(c.db)
        tariff = c.sub.tariff
        tariff.device_limit = 2
        tariff.device_price_kopeks = 12000
        c.sub.remnawave_short_uuid = 'test-code'
        c.user.balance_kopeks = c.user.imported_withdrawal_credit = 10000
        c.user.promo_offer_discount_percent = 50
        c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        await c.db.commit()
        edit = AsyncMock()
        monkeypatch.setattr(device_checkout, 'edit_screen', edit)
        monkeypatch.setattr(device_checkout.user_cart_service, 'get_user_cart', AsyncMock(return_value=None))
        from unittest.mock import Mock

        queue = Mock()
        monkeypatch.setattr(remnawave_retry_queue, 'enqueue', queue)
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        callback = AsyncMock()
        # Five remaining days, one additional device. A subscription promo is saved for renewal.
        await device_checkout.show_device_payment(callback, c.db, state, c.user, c.sub, tariff, 4, 2000)
        action = next(
            b.callback_data
            for row in edit.await_args.args[2].inline_keyboard
            for b in row
            if b.callback_data and ':rewards:' in b.callback_data
        )
        assert '20 ₽' in (await device_checkout.pay_for_devices(action, c.user, c.db, state)).text
        assert 'устарела' in (await device_checkout.pay_for_devices(action, c.user, c.db, state)).text
        assert c.sub.device_limit == 4 and c.sub.end_date == c.end
        assert c.user.balance_kopeks == 8000 and c.user.promo_offer_discount_percent == 50
        assert (await referral_withdrawal_service.get_referral_balance_stats(c.db, 1))['available_referral'] == 8000
        assert not list(await c.db.scalars(select(FreekassaPayment)))
        queue.assert_called_once()
        gateway.assert_not_awaited()


async def test_days_promo_keeps_independent_paid_seat(postgres_database, monkeypatch, gateway):
    from app.database.models import ImportedDeviceSeat, PromoCode
    from app.services.promocode_service import PromoCodeService

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        c.sub.tariff.device_limit = 2
        c.db.add(PromoCode(code='TESTDAYS', type='subscription_days', subscription_days=30, max_uses=10))
        await c.db.commit()
        svc = PromoCodeService()
        monkeypatch.setattr(svc.subscription_service, 'update_remnawave_user', AsyncMock(return_value=True))
        result = await svc.activate_promocode(c.db, c.user.id, 'TESTDAYS')
        assert result['success']
        assert not (await svc.activate_promocode(c.db, c.user.id, 'TESTDAYS'))['success']
        await c.db.refresh(c.sub)
        assert c.sub.end_date == c.end + timedelta(days=30) and c.sub.device_limit == 3
        [seat] = list(await c.db.scalars(select(ImportedDeviceSeat)))
        assert seat.expires_at == c.end and seat.slot == 3
        gateway.assert_not_awaited()


@pytest.mark.parametrize('first_kind', ['subscription', 'add_devices'])
async def test_device_invoice_excludes_competing_renewal(postgres_database, monkeypatch, gateway, first_kind):
    from app.handlers.rage import device_checkout

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        await ensure_payment_method_configs(c.db)
        c.sub.tariff.device_price_kopeks = 12000
        c.sub.tariff.device_limit = 2
        c.sub.remnawave_short_uuid = 'test-code'
        c.sub.end_date = c.now + timedelta(days=30)
        await c.db.commit()
        edit = AsyncMock()
        monkeypatch.setattr(device_checkout, 'edit_screen', edit)
        monkeypatch.setattr(device_checkout.user_cart_service, 'get_user_cart', AsyncMock(return_value=None))
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))

        async def open_renewal():
            screen = await rage.renewal('rage:quote:1:30:2', tap('test'), c.user, c.db, state)
            action = button_action(await methods(c, state, screen), 'freekassa_sbp')
            return await rage.renewal(action, tap(action), c.user, c.db, state)

        async def open_addon():
            await device_checkout.show_device_payment(AsyncMock(), c.db, state, c.user, c.sub, c.sub.tariff, 4, 12000)
            action = next(
                b.callback_data
                for row in edit.await_args.args[2].inline_keyboard
                for b in row
                if b.callback_data and ':freekassa_sbp:' in b.callback_data
            )
            return await device_checkout.pay_for_devices(action, c.user, c.db, state)

        first, second = (open_renewal, open_addon) if first_kind == 'subscription' else (open_addon, open_renewal)
        await first()
        assert 'уже есть счёт' in (await second()).text
        [invoice] = list(await c.db.scalars(select(FreekassaPayment)))
        assert invoice.metadata_json['order']['kind'] == (
            'paid_renewal' if first_kind == 'subscription' else 'add_devices'
        )
        assert c.sub.device_limit == 3
        gateway.assert_awaited_once()


async def test_trial_and_old_add_button_use_same_quote_even_with_funded_wallet(postgres_database, monkeypatch, gateway):
    from app.database.models import ImportedDeviceSeat
    from app.handlers.rage import device_checkout
    from app.handlers.subscription import devices
    from app.services import subscription_auto_purchase_service as auto

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        await ensure_payment_method_configs(c.db)
        c.sub.tariff.device_price_kopeks = 12000
        c.sub.tariff.device_limit = 2
        c.sub.is_trial = True
        c.sub.status = 'trial'
        c.sub.remnawave_short_uuid = 'test-code'
        c.user.balance_kopeks = c.user.imported_withdrawal_credit = 10000
        c.db.add(
            ImportedDeviceSeat(
                subscription_id=c.sub.id,
                slot=3,
                state='active',
                expires_at=c.end - timedelta(days=1),
                original_end=c.end,
                original_limit=3,
            )
        )
        await c.db.commit()
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        monkeypatch.setattr(devices, '_resolve_subscription', AsyncMock(return_value=(c.sub, c.sub.id)))
        callback = AsyncMock()
        await devices.handle_change_devices(callback, c.user, c.db, state)
        assert 'Докупить' in callback.message.edit_text.await_args.args[0]
        edit = AsyncMock()
        monkeypatch.setattr(device_checkout, 'edit_screen', edit)
        monkeypatch.setattr(device_checkout.user_cart_service, 'get_user_cart', AsyncMock(return_value=None))
        from unittest.mock import Mock

        from app.services.remnawave_retry_queue import remnawave_retry_queue

        monkeypatch.setattr(remnawave_retry_queue, 'enqueue', Mock())
        callback.data = 'add_devices_1'
        await devices.confirm_add_devices(callback, c.user, c.db, state)
        assert c.user.balance_kopeks == 10000 and c.sub.device_limit == 3
        action = next(
            b.callback_data
            for row in edit.await_args.args[2].inline_keyboard
            for b in row
            if b.callback_data and ':rewards:' in b.callback_data
        )
        clear = AsyncMock()
        monkeypatch.setattr(auto, '_delete_cart_for_subscription', clear)
        assert not await auto._auto_add_devices(
            c.db, c.user, dict(subscription_id=c.sub.id, devices_to_add=1, price_kopeks=2000)
        )
        clear.assert_awaited_once()
        assert '20 ₽' in (await device_checkout.pay_for_devices(action, c.user, c.db, state)).text
        [seat] = list(await c.db.scalars(select(ImportedDeviceSeat)))
        assert (seat.state, seat.slot, seat.original_limit, seat.expires_at) == (
            'term',
            3,
            4,
            c.end - timedelta(days=1),
        )
        assert c.user.balance_kopeks == 8000 and c.sub.device_limit == 4 and c.sub.end_date == c.end
        gateway.assert_not_awaited()


async def test_trial_conversion_preserves_paid_seat_even_if_base_trial_days_reset(postgres_database, monkeypatch):
    from app.database.crud.subscription import extend_subscription
    from app.database.models import ImportedDeviceSeat

    async with checkout(postgres_database, monkeypatch) as c:
        monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
        monkeypatch.setattr(settings, 'TARIFF_SWITCH_RESET_FREE_DAYS', True)
        c.sub.tariff.device_limit = 2
        c.sub.is_trial = True
        c.sub.status = 'trial'
        await c.db.commit()
        sub = await extend_subscription(c.db, c.sub, 30, tariff_id=1, device_limit=3, device_term_purchase=True)
        [seat] = list(await c.db.scalars(select(ImportedDeviceSeat)))
        assert sub.device_limit == 3 and not sub.is_trial
        assert seat.expires_at == c.end + timedelta(days=30) and seat.expires_at > sub.end_date
