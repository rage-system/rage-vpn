"""Manage the groups in which each user can redeem a single promo code."""

from html import escape

from aiogram import Dispatcher, F, types
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.crud.promocode import update_promocode
from app.database.models import PromoCode, PromoCodeRedemptionGroup, User
from app.keyboards.admin import PromoCodeGroupsPage
from app.localization.texts import get_texts
from app.states import AdminStates
from app.utils.decorators import admin_required, error_handler


PAGE_SIZE = 10


class GroupMembers(CallbackData, prefix='pcmembers'):
    group_id: int = Field(gt=0, le=2_147_483_647)
    page: int = Field(default=0, ge=0, le=214_748_364)


class SetGroup(CallbackData, prefix='pcassign'):
    promo_id: int = Field(gt=0, le=2_147_483_647)
    group_id: int = Field(ge=0, le=2_147_483_647)  # Zero removes the assignment.


def button(label, action):
    return types.InlineKeyboardButton(
        text=label, callback_data=action.pack() if isinstance(action, CallbackData) else action
    )


def page_rows(route, has_next):
    arrows = []
    if route.page > 0:
        arrows.append(button('◀', route.model_copy(update={'page': route.page - 1})))
    if has_next:
        arrows.append(button('▶', route.model_copy(update={'page': route.page + 1})))
    return [arrows] if arrows else []


@admin_required
@error_handler
async def list_groups(
    callback: types.CallbackQuery,
    db_user: User,
    db: AsyncSession,
    state: FSMContext,
    callback_data: PromoCodeGroupsPage,
):
    texts = get_texts(db_user.language)
    await state.clear()
    promo = await db.get(PromoCode, callback_data.promo_id) if callback_data.promo_id else None
    if callback_data.promo_id and not promo:
        await callback.answer(texts.t('ADMIN_PROMOCODE_UI_062'), show_alert=True)
        return
    groups = (
        await db.scalars(
            select(PromoCodeRedemptionGroup)
            .order_by(PromoCodeRedemptionGroup.name, PromoCodeRedemptionGroup.id)
            .offset(callback_data.page * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    rows = []
    for group in groups[:PAGE_SIZE]:
        if promo:
            label = ('✓ ' if promo.redemption_group_id == group.id else '') + group.name
            rows.append([button(label, SetGroup(promo_id=promo.id, group_id=group.id))])
        else:
            rows.append([button(group.name, GroupMembers(group_id=group.id))])
    rows.extend(page_rows(callback_data, len(groups) > PAGE_SIZE))
    if promo:
        title = texts.t('ADMIN_CODE_GROUP_PICK').format(code=escape(promo.code))
        label = ('' if promo.redemption_group_id else '✓ ') + texts.t('ADMIN_CODE_GROUP_NONE')
        rows.extend(
            [[button(label, SetGroup(promo_id=promo.id, group_id=0))], [button(texts.BACK, f'promo_edit_{promo.id}')]]
        )
    else:
        title = texts.t('ADMIN_CODE_GROUPS_INFO')
        rows.extend(
            [
                [button(texts.t('ADMIN_CODE_GROUP_CREATE'), 'admin_code_group_create')],
                [button(texts.BACK, 'admin_promocodes')],
            ]
        )
    if not groups and callback_data.page == 0:
        title += '\n\n' + texts.t('ADMIN_CODE_GROUPS_EMPTY')
    await callback.message.edit_text(title, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@admin_required
@error_handler
async def list_members(callback: types.CallbackQuery, db_user: User, db: AsyncSession, callback_data: GroupMembers):
    texts = get_texts(db_user.language)
    group = await db.get(PromoCodeRedemptionGroup, callback_data.group_id)
    if not group:
        await callback.answer(texts.t('ADMIN_CODE_GROUP_MISSING'), show_alert=True)
        return
    codes = (
        await db.execute(
            select(PromoCode.id, PromoCode.code)
            .where(PromoCode.redemption_group_id == group.id)
            .order_by(PromoCode.code, PromoCode.id)
            .offset(callback_data.page * PAGE_SIZE)
            .limit(PAGE_SIZE + 1)
        )
    ).all()
    rows = [[button(code, f'promo_edit_{pid}')] for pid, code in codes[:PAGE_SIZE]]
    rows.extend(page_rows(callback_data, len(codes) > PAGE_SIZE))
    rows.append([button(texts.BACK, PromoCodeGroupsPage())])
    title = texts.t('ADMIN_CODE_GROUP_CURRENT').format(name=escape(group.name))
    if not codes:
        title += '\n\n' + texts.t('ADMIN_CODE_GROUP_NO_MEMBERS')
    await callback.message.edit_text(title, reply_markup=types.InlineKeyboardMarkup(inline_keyboard=rows))
    await callback.answer()


@admin_required
@error_handler
async def start_creation(callback: types.CallbackQuery, db_user: User, state: FSMContext):
    texts = get_texts(db_user.language)
    await state.set_state(AdminStates.naming_promocode_group)
    await callback.message.edit_text(
        texts.t('ADMIN_CODE_GROUP_INPUT'),
        reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[button(texts.BACK, PromoCodeGroupsPage())]]),
    )
    await callback.answer()


@admin_required
@error_handler
async def create_group(message: types.Message, db_user: User, db: AsyncSession, state: FSMContext):
    texts = get_texts(db_user.language)
    name = (message.text or '').strip()
    markup = types.InlineKeyboardMarkup(inline_keyboard=[[button(texts.t('ADMIN_CODE_GROUPS'), PromoCodeGroupsPage())]])
    if not (1 <= len(name) <= 64 and name.isprintable()):
        await message.answer(texts.t('ADMIN_CODE_GROUP_INPUT'), reply_markup=markup)
        return
    db.add(PromoCodeRedemptionGroup(name=name))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if not await db.scalar(select(PromoCodeRedemptionGroup.id).where(PromoCodeRedemptionGroup.name == name)):
            raise
        await message.answer(texts.t('ADMIN_CODE_GROUP_DUPLICATE'), reply_markup=markup)
        return
    await state.clear()
    await message.answer(texts.t('ADMIN_CODE_GROUP_CREATED').format(name=escape(name)), reply_markup=markup)


@admin_required
@error_handler
async def set_group(callback: types.CallbackQuery, db_user: User, db: AsyncSession, callback_data: SetGroup):
    texts = get_texts(db_user.language)
    promo = await db.get(PromoCode, callback_data.promo_id, with_for_update=True, populate_existing=True)
    if not promo:
        await callback.answer(texts.t('ADMIN_PROMOCODE_UI_062'), show_alert=True)
        return
    group = await db.get(PromoCodeRedemptionGroup, callback_data.group_id) if callback_data.group_id else None
    if callback_data.group_id and not group:
        await callback.answer(texts.t('ADMIN_CODE_GROUP_MISSING'), show_alert=True)
        return
    name = escape(group.name) if group else texts.t('ADMIN_CODE_GROUP_NONE')
    await update_promocode(db, promo, redemption_group_id=callback_data.group_id or None)
    await callback.message.edit_text(
        texts.t('ADMIN_CODE_GROUP_SAVED').format(code=escape(promo.code), name=name),
        reply_markup=types.InlineKeyboardMarkup(inline_keyboard=[[button(texts.BACK, f'promo_edit_{promo.id}')]]),
    )
    await callback.answer()


def register_handlers(dp: Dispatcher):
    dp.callback_query.register(list_groups, PromoCodeGroupsPage.filter())
    dp.callback_query.register(list_members, GroupMembers.filter())
    dp.callback_query.register(start_creation, F.data == 'admin_code_group_create')
    dp.message.register(create_group, AdminStates.naming_promocode_group)
    dp.callback_query.register(set_group, SetGroup.filter())
