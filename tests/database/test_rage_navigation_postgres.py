"""Rage form -> native Telegram checkout -> SQL. HTTP and Telegram stay offline."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.config import settings
from app.database.crud.subscription import can_resume_after_channel_check, deactivate_subscription
from app.database.models import Subscription, Transaction
from app.handlers.rage import checkout as rage
from app.handlers.subscription import tariff_purchase as native
from app.services import subscription_auto_purchase_service as auto
from tests.database.test_quick_tariff_renewal_postgres import checkout
from tests.handlers.test_rage_navigation import tap


pytestmark = pytest.mark.postgres


@pytest.mark.parametrize(
    'flow',
    [
        'new',
        'expired',
        'pay',
        'price_changed',
        'insufficient',
        'topup',
        'topup_price_changed',
        'restricted',
        'disabled',
    ],
)
async def test_existing_subscription_checkout(postgres_database, monkeypatch, flow):
    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
    messages = AsyncMock()
    monkeypatch.setattr(Message, 'edit_text', messages)
    monkeypatch.setattr(CallbackQuery, 'answer', AsyncMock())
    monkeypatch.setattr(native, '_reject_unavailable_checkout_squads', AsyncMock(return_value=False))
    monkeypatch.setattr(auto, '_reject_unavailable_saved_squads', AsyncMock(return_value=False))
    monkeypatch.setattr(
        'app.services.subscription_service.SubscriptionService.update_remnawave_user', AsyncMock(return_value=None)
    )
    monkeypatch.setattr(
        'app.services.subscription_service.SubscriptionService.create_remnawave_user', AsyncMock(return_value=None)
    )
    async with checkout(postgres_database, monkeypatch) as c:
        balance = 100 if flow in {'insufficient', 'topup', 'topup_price_changed'} else 400000
        c.user.balance_kopeks = balance
        if flow == 'new':
            await c.db.delete(c.sub)
        elif flow == 'expired':
            c.sub.status = 'expired'
            c.sub.end_date = c.now - timedelta(days=7)
        await c.db.commit()
        await c.db.refresh(c.user, ['subscriptions'])
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
        screen = await rage.renewal('rage:quote:1:30:3', tap('test'), c.user, c.db, state)
        assert 'Цена: 300 ₽' in screen.text
        assert list(await c.db.scalars(select(Transaction))) == []
        action = screen.rows[-2][0].callback_data
        assert await rage.renewal(action, tap(action), c.user, c.db, state) is None
        keyboard = messages.await_args.kwargs['reply_markup']
        if balance == 100:
            cart = c.cart_store.await_args.args[1]
            assert cart['subscription_id'] == c.sub.id and cart['confirmed_total_kopeks'] == 30000
            assert keyboard.inline_keyboard[-1][0].callback_data == 'rage:cancel_cart:' + cart['tariff_checkout_id']
            assert list(await c.db.scalars(select(Transaction))) == []
            if flow != 'insufficient':
                c.user.balance_kopeks = 400000
                if flow == 'topup_price_changed':
                    c.sub.tariff.period_prices = {'30': 50000}
                await c.db.commit()
                for _ in range(2):
                    await auto._auto_purchase_tariff(c.db, c.user, dict(cart))
                await c.db.refresh(c.user)
                await c.db.refresh(c.sub)
                purchased = flow == 'topup'
                assert c.user.balance_kopeks == 400000 - (30000 if purchased else 0)
                assert c.sub.end_date == c.end + (timedelta(days=30) if purchased else timedelta())
                assert len(list(await c.db.scalars(select(Transaction)))) == int(purchased)
            return
        confirm = next(
            b.callback_data
            for row in keyboard.inline_keyboard
            for b in row
            if (b.callback_data or '').startswith('tariff_confirm:')
        )
        if flow == 'price_changed':
            c.sub.tariff.period_prices = {'30': 50000}
        elif flow == 'restricted':
            c.user.restriction_subscription = True
        elif flow == 'disabled':
            c.sub.status = 'disabled'
        await c.db.commit()
        for _ in range(2):
            await native.confirm_tariff_purchase(tap(confirm), c.user, c.db, state)
        await c.db.refresh(c.user)
        sub = (await c.db.scalars(select(Subscription).where(Subscription.user_id == c.user.id))).one()
        await c.db.refresh(sub)
        success = flow in {'pay', 'expired', 'new'}
        assert c.user.balance_kopeks == balance - (30000 if success else 0)
        if flow in {'new', 'expired'}:
            assert c.now + timedelta(days=30) <= sub.end_date <= datetime.now(UTC) + timedelta(days=30)
            assert sub.device_limit == 3
        else:
            assert sub.end_date == c.end + (timedelta(days=30) if success else timedelta())
        assert len(list(await c.db.scalars(select(Transaction)))) == int(success)
        last_text = messages.await_args.args[0]
        buttons = messages.await_args.kwargs['reply_markup'].inline_keyboard
        assert 'dashboard' in [b.callback_data for row in buttons for b in row]
        if success:
            assert 'Оплата подтверждена' in last_text and 'Списано: 300 ₽' in last_text
        else:
            assert 'Заказ не подтверждён' in last_text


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
