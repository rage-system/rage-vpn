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


@pytest.mark.parametrize('flow', ['new', 'expired', 'renew', 'trial', 'discount', 'review', 'url_failure'])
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
        if flow == 'review':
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
        action = button_action(screen, 'rewards')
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
            action = button_action(form, 'freekassa_card')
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
        assert 'нет доступных способов' in form.text
        c.user.promo_offer_discount_percent = 100
        c.user.promo_offer_discount_expires_at = c.now + timedelta(days=2)
        await c.db.commit()
        form = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        action = button_action(form, 'free')
        result = await rage.renewal(action, tap(action), c.user, c.db, state)
        assert 'Подписка оформлена' in result.text
        assert c.user.promo_offer_discount_percent == 0 and c.user.balance_kopeks == 400000
        assert c.sub.end_date == c.end + timedelta(days=30)
        gateway.assert_not_awaited()
