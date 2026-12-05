"""Offline Bot API presentation contracts for the Rage deployment."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from string import Formatter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import SendMessage
from aiogram.types import FSInputFile, InaccessibleMessage, InputMediaPhoto, InputMediaVideo

from app.config import settings
from app.handlers import start
from app.handlers.rage import brand, screens
from app.localization import loader
from app.services import start_media_service

from .test_rage_navigation import account


@pytest.fixture
def bot(monkeypatch):
    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', True)
    monkeypatch.setattr(settings, 'RAGE_CUSTOM_EMOJI_ENABLED', True)
    monkeypatch.setattr(brand, '_file_ids', {})
    api = AsyncMock()
    api.id = 101
    api.send_photo.return_value = SimpleNamespace(photo=[SimpleNamespace(file_id='photo-test')])
    api.send_video.return_value = SimpleNamespace(video=SimpleNamespace(file_id='video-test'))
    api.edit_message_media.return_value = True
    return api


def source(text=None):
    return SimpleNamespace(
        message_id=7, chat=SimpleNamespace(id=42), text=text, delete=AsyncMock(), edit_reply_markup=AsyncMock()
    )


def reject(reason):
    return TelegramBadRequest(method=SendMessage(chat_id=42, text='test'), message=reason)


@pytest.mark.parametrize('before', ['text', None])
@pytest.mark.parametrize(
    ('asset', 'kind'), [('rage-cabinet.png', InputMediaPhoto), (brand.START_VIDEO, InputMediaVideo)]
)
async def test_edit_media_in_place(bot, before, asset, kind):
    old = source(before)
    await brand.render(bot, 42, '👨‍💻 <b>Профиль:</b>', screens.stale().markup, asset=asset, message=old)
    kwargs = bot.edit_message_media.await_args.kwargs
    assert (kwargs['chat_id'], kwargs['message_id']) == (42, 7)
    assert isinstance(kwargs['media'], kind) and kwargs['media'].media.path.name == asset
    assert '<tg-emoji' in kwargs['media'].caption
    assert kwargs['reply_markup'].inline_keyboard[0][0].icon_custom_emoji_id == brand.icon_ids()['profile']
    bot.send_photo.assert_not_awaited()
    bot.send_video.assert_not_awaited()
    old.delete.assert_not_awaited()


async def test_edit_text_and_repeat_are_quiet(bot):
    old = source('first')
    for error in [None, reject('message is not modified')]:
        bot.edit_message_text.side_effect = error
        await brand.render(bot, 42, 'text', screens.stale().markup, message=old)
    assert bot.edit_message_text.await_count == 2
    bot.send_message.assert_not_awaited()
    bot.edit_message_media.side_effect = reject('message is not modified')
    await brand.render(bot, 42, 'text', screens.stale().markup, message=old, asset=brand.START_VIDEO)
    bot.send_video.assert_not_awaited()
    old.delete.assert_not_awaited()


@pytest.mark.parametrize('before', ['existing', None])
async def test_replace_only_after_success_and_retire_old_buttons(bot, before):
    old = source(before)
    bot.edit_message_text.side_effect = reject("message can't be edited")
    bot.send_message.side_effect = TelegramNetworkError(method=SendMessage(chat_id=42, text='test'), message='offline')
    with pytest.raises(TelegramNetworkError):
        await brand.render(bot, 42, 'next', screens.stale().markup, message=old)
    old.delete.assert_not_awaited()
    bot.send_message.side_effect = None
    old.delete.side_effect = reject("message can't be deleted")
    await brand.render(bot, 42, 'next', screens.stale().markup, message=old)
    old.edit_reply_markup.assert_awaited_once_with(reply_markup=None)


async def test_inaccessible_and_noneditable_media(bot):
    old = InaccessibleMessage.model_validate(dict(message_id=7, chat={'id': 42, 'type': 'private'}, date=0))
    await brand.render(bot, 42, 'test', screens.stale().markup, message=old, asset=brand.START_VIDEO)
    bot.send_video.assert_awaited_once()
    bot.edit_message_media.assert_not_awaited()
    old = source()
    bot.edit_message_media.side_effect = reject('message to edit not found')
    await brand.render(bot, 42, 'test', screens.stale().markup, message=old, asset=brand.START_VIDEO)
    assert bot.send_video.await_count == 2
    old.delete.assert_awaited_once()


@pytest.mark.parametrize('asset', [None, 'rage-cabinet.png'])
async def test_refused_custom_emoji_preserves_text_and_keyboard(bot, asset):
    user, _ = account('active')
    screen = screens.cabinet(user, 4, 201, 2)
    send = bot.send_photo if asset else bot.send_message
    send.side_effect = [reject('CUSTOM_EMOJI_NOT_ALLOWED'), True]
    await brand.render(bot, 42, screen.text, screen.markup, asset=asset)
    first, second = [call.kwargs for call in send.await_args_list]
    field = 'caption' if asset else 'text'
    assert '<tg-emoji' in first[field] and second[field] == screen.text
    assert first['reply_markup'].inline_keyboard[0][0].icon_custom_emoji_id
    assert second['reply_markup'] == brand.appearance(screen.text, screen.markup, False)[1]
    assert second['reply_markup'].inline_keyboard[0][0].text == '🔄 Продлить подписку'
    assert [b.callback_data or b.url for row in second['reply_markup'].inline_keyboard for b in row] == [
        b.callback_data or b.url for row in screen.rows for b in row
    ]


async def test_invalid_cached_id_then_local_upload_and_missing_file(bot, monkeypatch, tmp_path):
    keyboard = screens.stale().markup
    bot.send_video.side_effect = [
        reject('wrong file identifier'),
        SimpleNamespace(video=SimpleNamespace(file_id='new-id')),
    ]
    await brand.render(bot, 42, 'test', keyboard, asset=brand.START_VIDEO, preferred_id='old-id')
    first, second = [call.kwargs['video'] for call in bot.send_video.await_args_list]
    assert first == 'old-id' and isinstance(second, FSInputFile)
    bot.send_video.side_effect = None
    await brand.render(bot, 42, 'test', keyboard, asset=brand.START_VIDEO)
    assert bot.send_video.await_args.kwargs['video'] == 'new-id'
    monkeypatch.setattr(brand, 'ASSETS', tmp_path)
    bot.id = 102
    await brand.render(bot, 42, 'test', keyboard, asset=brand.START_VIDEO)
    assert bot.send_video.await_count == 3
    bot.send_message.assert_awaited_once()


async def test_rejected_upload_still_delivers_caption_and_actions(bot):
    screen = screens.stale()
    bot.send_photo.side_effect = reject('invalid photo')
    await brand.render(bot, 42, screen.text, screen.markup, asset='rage-connect.png')
    assert bot.send_message.await_args.kwargs['text'] == screen.text
    assert bot.send_message.await_args.kwargs['reply_markup'].inline_keyboard[0][0].callback_data == 'dashboard'


@pytest.mark.parametrize(('length', 'media', 'messages'), [(1024, 1, 0), (1025, 0, 1), (4096, 0, 1), (4097, 0, 2)])
async def test_parsed_limits_preserve_every_character(bot, length, media, messages):
    value = '🎁' * (length - 1) + '&'
    html = '<b>' + value[:-1] + '&amp;</b>'
    await brand.render(bot, 42, html, screens.stale().markup, asset='rage-connect.png')
    assert (bot.send_photo.await_count, bot.send_message.await_count) == (media, messages)
    if messages == 2:
        chunks = [c.kwargs for c in bot.send_message.await_args_list]
        assert ''.join(c['text'] for c in chunks) == value
        assert chunks[0]['reply_markup'] is None and chunks[-1]['reply_markup']


@pytest.mark.parametrize('direct', [True, False])
async def test_real_start_media_entries_use_operator_setting(bot, monkeypatch, direct):
    lookup = AsyncMock(return_value='configured-test')
    monkeypatch.setattr(start_media_service, 'get_start_video_file_id', lookup)
    keyboard = screens.home(account()[0]).markup
    if direct:
        await start.send_menu_with_media(bot, 42, 'menu', keyboard, None)
    else:
        await start.answer_menu_with_media(
            SimpleNamespace(bot=bot, chat=SimpleNamespace(id=42)), 'menu', keyboard, None
        )
    assert bot.send_video.await_args.kwargs['video'] == 'configured-test'
    lookup.assert_awaited_once()


@pytest.mark.parametrize('enabled', [True, False])
def test_all_platforms_media_markup_and_actions(bot, monkeypatch, enabled):
    monkeypatch.setattr(settings, 'RAGE_CLIENT_IMPORT_ENABLED', enabled)
    user, _ = account('trial')
    cases = [
        screens.home(user),
        screens.home(account()[0]),
        screens.about('dashboard'),
        screens.cabinet(user, 1, 1500, 0),
        screens.connection('connect', user.subscription),
        screens.stale(),
    ]
    for p, clients in screens.AVAILABLE.items():
        for step in ('apps', 'install'):
            cases.append(screens.connection(f'ob:{step}:{p}', user.subscription))
        for c in clients:
            guide = screens.connection(f'ob:guide:{p}:{c}', user.subscription)
            assert guide.asset == (brand.GUIDES.get((p, c)) if enabled else None)
            cases.extend([guide, screens.connection(f'ob:done:{p}:{c}', user.subscription)])
    for screen in cases:
        for custom in (False, True):
            text, markup = brand.appearance(screen.text, screen.markup, custom)
            root = ET.fromstring(f'<div>{text}</div>')  # noqa: S314 -- local template and synthetic values
            assert len(''.join(root.itertext())) <= (1024 if screen.asset else 4096)
            assert all(
                node.text and node.attrib['emoji-id'] in brand.icon_ids().values() for node in root.iter('tg-emoji')
            )
            for row in markup.inline_keyboard:
                assert all(b.text and len((b.callback_data or '').encode()) <= 64 for b in row)
        if screen.asset:
            assert (brand.ASSETS / screen.asset).is_file()
    assert len(brand.icon_ids()) == 27
    assert set(brand.icon_ids()) == {p.stem for p in (brand.ASSETS / 'emoji').glob('*.webp')}


def test_branded_locale_honors_operator_edits_and_preserves_fields(bot, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, 'LOCALES_PATH', str(tmp_path))
    (tmp_path / 'ru.json').write_text(json.dumps({'BALANCE_INFO': 'operator {balance}'}))
    loader.clear_locale_cache()
    branded = loader.load_locale('ru')
    original = loader._load_default_locale('ru')
    assert branded['BALANCE_INFO'] == 'operator {balance}'
    assert branded['WEBHOOK_SUB_EXPIRES_24H'] != original['WEBHOOK_SUB_EXPIRES_24H']
    for key, text in json.loads((Path(loader.__file__).parent / 'rage/ru.json').read_text()).items():
        fields = {field for _, field, _, _ in Formatter().parse(text) if field}
        if key in original:
            assert fields == {field for _, field, _, _ in Formatter().parse(original[key]) if field}
        ET.fromstring('<div>' + text.format(**dict.fromkeys(fields, '&lt;Тест&gt;')) + '</div>')  # noqa: S314 -- local template and synthetic values
    monkeypatch.setattr(settings, 'RAGE_CHAT_NAVIGATION', False)
    assert loader.load_locale('ru')['WEBHOOK_SUB_EXPIRES_24H'] == original['WEBHOOK_SUB_EXPIRES_24H']
    loader.clear_locale_cache()


async def test_same_cover_changes_only_caption(bot):
    old = source()
    old.photo = [SimpleNamespace(file_id='cover-id')]
    brand._file_ids[bot.id, 'rage-renew.png'] = 'cover-id'
    bot.edit_message_caption.return_value = True
    await brand.render(bot, 42, 'Новый период', screens.stale().markup, asset='rage-renew.png', message=old)
    assert bot.edit_message_caption.await_args.kwargs['caption'] == 'Новый период'
    bot.edit_message_media.assert_not_awaited()
    old.delete.assert_not_awaited()


async def test_native_checkout_from_photo_keeps_menu_if_send_fails(bot, monkeypatch):
    from app.utils import message_patch

    monkeypatch.setattr(settings, 'ENABLE_LOGO_MODE', False)
    native_send = AsyncMock(side_effect=reject('failed'))
    monkeypatch.setattr(message_patch, '_original_answer', native_send)
    old = source()
    old.chat.type = 'private'
    with pytest.raises(TelegramBadRequest):
        await message_patch._edit_with_photo(old, 'Подтверждение')
    old.delete.assert_not_awaited()
    native_send.side_effect = None
    await message_patch._edit_with_photo(old, 'Подтверждение')
    old.delete.assert_awaited_once()


async def test_confirmed_guide_keeps_copy_and_open_actions_on_emoji_failure(bot, monkeypatch):
    monkeypatch.setattr(settings, 'RAGE_CLIENT_IMPORT_ENABLED', True)
    guide = screens.connection('ob:guide:ios:happ', account('active')[0].subscription)
    bot.edit_message_media.side_effect = [reject('invalid custom emoji'), True]
    await brand.render(bot, 42, guide.text, guide.markup, message=source(), asset=guide.asset)
    assert bot.edit_message_media.await_count == 2
    delivered = bot.edit_message_media.await_args.kwargs['reply_markup'].inline_keyboard
    assert delivered[0][0].url == guide.rows[0][0].url
    assert delivered[1][0].copy_text == guide.rows[1][0].copy_text
    assert delivered[0][0].icon_custom_emoji_id is None


def test_unavailable_icon_only_affects_that_label(bot, monkeypatch):
    known = brand.icon_ids()
    monkeypatch.setattr(brand, 'icon_ids', lambda: {'support': known['support']})
    screen = screens.stale()
    _, markup = brand.appearance(screen.text, screen.markup, True)
    cabinet, support = (row[0] for row in markup.inline_keyboard)
    assert cabinet.text == '👤 Личный кабинет' and cabinet.icon_custom_emoji_id is None
    assert support.text == 'Поддержка' and support.icon_custom_emoji_id == known['support']


async def test_new_and_renewal_form_use_matching_art_and_button_styles(bot, monkeypatch):
    from app.handlers.rage import checkout

    monkeypatch.setattr(checkout, 'payment_options', AsyncMock(return_value={'freekassa_sbp': 'СБП'}))
    for status in (None, 'active'):
        user, tariff = account(status)
        monkeypatch.setattr(checkout, 'get_tariffs_for_user', AsyncMock(return_value=[tariff]))
        screen = await checkout.renewal('acct:renew', None, user, None, AsyncMock())
        assert screen.asset == ('rage-renew.png' if status else None)
        assert [b.style for b in screen.rows[0]] == ['primary', None, None]
        assert screen.rows[-2][0].style == 'success'
        body, markup = brand.appearance(screen.text, screen.markup, True)
        assert 'Rage &lt;VPN&gt;' in body
        assert markup.inline_keyboard[-2][0].style == 'success'
