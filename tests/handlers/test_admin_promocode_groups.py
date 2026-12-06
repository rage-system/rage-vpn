from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from aiogram import types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import func, select

from app.config import settings
from app.database.crud.promocode import reserve_grouped_promocode_use
from app.database.models import PromoCode, PromoCodeRedemptionGroup, PromoCodeUse, PromoGroup, User
from app.handlers.admin import promocode_groups as ui, promocodes
from app.keyboards.admin import PromoCodeGroupsPage, get_admin_promocodes_keyboard
from app.states import AdminStates
from tests.fixtures.sqlite_memory import memory_session


TABLES = [PromoCodeRedemptionGroup.__table__, PromoCode.__table__, PromoCodeUse.__table__, PromoGroup.__table__]


def event(kind):
    e = MagicMock(spec=kind)
    e.from_user = SimpleNamespace(id=101)
    e.answer = AsyncMock()
    if kind is types.CallbackQuery:
        e.message = SimpleNamespace(edit_text=AsyncMock())
    return e


def buttons(markup):
    return {b.text: b.callback_data for row in markup.inline_keyboard for b in row}


async def test_manage_create_assign_remove_and_cancel(monkeypatch):
    monkeypatch.setattr(settings, 'ADMIN_IDS', '101')
    callback, message = event(types.CallbackQuery), event(types.Message)
    admin = User(id=1, language='ru')
    state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=101, user_id=101))
    async with memory_session(monkeypatch, TABLES) as db:
        db.add(PromoCode(id=1, code='OLD', type='discount', max_uses=10))
        await db.commit()
        menu = PromoCodeGroupsPage.unpack(buttons(get_admin_promocodes_keyboard())['Группы'])
        await ui.list_groups(callback, admin, db, state, menu)
        assert 'Групп пока нет' in callback.message.edit_text.await_args.args[0]
        await ui.start_creation(callback, admin, state)
        assert await state.get_state() == AdminStates.naming_promocode_group.state
        await ui.list_groups(callback, admin, db, state, menu)
        assert await state.get_state() is None
        await ui.start_creation(callback, admin, state)
        message.text = 'A' * 65
        await ui.create_group(message, admin, db, state)
        assert await state.get_state() == AdminStates.naming_promocode_group.state
        message.text = ' <Зима> '
        await ui.create_group(message, admin, db, state)
        assert await state.get_state() is None
        assert '&lt;Зима&gt;' in message.answer.await_args.args[0]
        await ui.start_creation(callback, admin, state)
        await ui.create_group(message, admin, db, state)
        assert 'уже есть' in message.answer.await_args.args[0]
        assert await db.scalar(select(func.count()).select_from(PromoCodeRedemptionGroup)) == 1
        await ui.list_groups(callback, admin, db, state, menu)
        callback.data = 'promo_edit_1'
        await promocodes.show_promocode_edit_menu(callback, admin, db)
        keyboard = buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])
        pick = PromoCodeGroupsPage.unpack(keyboard['Группа: Без группы'])
        await ui.list_groups(callback, admin, db, state, pick)
        keyboard = buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])
        assert '✓ Без группы' in keyboard
        assignment = ui.SetGroup.unpack(keyboard['<Зима>'])
        await ui.set_group(callback, admin, db, assignment)
        assert (await db.get(PromoCode, 1)).redemption_group_id == assignment.group_id
        await ui.list_members(callback, admin, db, ui.GroupMembers(group_id=assignment.group_id))
        assert buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])['OLD'] == 'promo_edit_1'
        await ui.list_groups(callback, admin, db, state, pick)
        keyboard = buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])
        assert '✓ <Зима>' in keyboard
        await ui.set_group(callback, admin, db, ui.SetGroup.unpack(keyboard['Без группы']))
        assert (await db.get(PromoCode, 1)).redemption_group_id is None
        await ui.set_group(callback, admin, db, ui.SetGroup(promo_id=1, group_id=999))
        assert callback.answer.await_args.kwargs['show_alert']
        assert (await db.get(PromoCode, 1)).redemption_group_id is None
        db.add_all([PromoCodeRedemptionGroup(name=f'Group {i:02}') for i in range(10)])
        await db.commit()
        await ui.list_groups(callback, admin, db, state, pick)
        next_page = buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])['▶']
        await ui.list_groups(callback, admin, db, state, PromoCodeGroupsPage.unpack(next_page))
        assert '◀' in buttons(callback.message.edit_text.await_args.kwargs['reply_markup'])


async def test_unauthorized_group_assignment_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, 'ADMIN_IDS', '')
    callback = event(types.CallbackQuery)
    db = AsyncMock()
    await ui.set_group(callback, User(language='ru'), db, ui.SetGroup(promo_id=1, group_id=2))
    db.get.assert_not_awaited()
    db.commit.assert_not_awaited()


async def test_sqlite_group_claim_is_checked_at_insert(monkeypatch):
    async with memory_session(monkeypatch, TABLES) as db:
        group = PromoCodeRedemptionGroup(name='Winter')
        a, b = [PromoCode(code=code, type='discount', redemption_group=group) for code in ('A', 'B')]
        db.add_all([group, a, b])
        await db.commit()
        assert await reserve_grouped_promocode_use(db, a, 1)
        assert not await reserve_grouped_promocode_use(db, b, 1)
        assert await reserve_grouped_promocode_use(db, b, 2)
        await db.rollback()
        assert await db.scalar(select(func.count()).select_from(PromoCodeUse)) == 0
