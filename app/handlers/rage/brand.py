"""Presentation of the bundled Rage screens in private Telegram chats."""

import json
import re
from functools import cache
from html import unescape
from pathlib import Path

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile, InaccessibleMessage, InputMediaPhoto, InputMediaVideo, LinkPreviewOptions

from app.config import settings
from app.utils.message_patch import caption_exceeds_telegram_limit, retire_menu_message


ASSETS = Path(__file__).resolve().parents[3] / 'assets' / 'rage'
START_VIDEO = 'rage-start.mp4'
GUIDES = {('ios', client): f'rage-ios-{client}.mp4' for client in ('happ', 'incy', 'karing')}
# The packaged files are immutable for the lifetime of the process.
_file_ids: dict[tuple[int, str], str] = {}

# Only known labels are decorated. Button actions, copy text and URL are preserved.
BUTTON_ICONS = {
    'Продлить подписку': ('renew', '🔄'),
    'Устройства': ('devices', '📱'),
    'Промокод': ('promo', '🎟'),
    'Ввести промокод': ('promo', '🎟'),
    'Реферальная программа': ('referral', '👥'),
    'Пригласить друзей': ('referral', '👥'),
    'Поддержка': ('support', '💬'),
    'О сервисе': ('about', '❓'),
    'Личный кабинет': ('profile', '👤'),
    'Назад': ('back', '◀️'),
    'Отмена': ('back', '◀️'),
    'Подключить устройство': ('connect', '📲'),
    'Удалить устройство': ('delete', '🗑'),
    'Да, отключить': ('delete', '🗑'),
    'Докупить устройство': ('buy', '🛒'),
    'Купить подписку': ('buy', '🛒'),
    'Скопировать ссылку': ('tariff_info', '📋'),
    'QR-код': ('tariff_info', '📋'),
    'Готово, я подключился': ('active', '✅'),
    'Вывести вознаграждения': ('balance', '💳'),
    'Оплатить вознаграждениями': ('balance', '💳'),
    'Выбрать способ оплаты': ('balance', '💳'),
    'СБП (QR код)': ('balance', '💳'),
    'Карта РФ': ('balance', '💳'),
    'iOS': ('ios', '📱'),
    'Android': ('android', '🤖'),
    'Windows': ('windows', '💻'),
    'macOS': ('macos', '🍎'),
}
# Match template headings only, never replace emoji inside names, links or code blocks.
HEADINGS = {
    '👨‍💻 <b>Профиль': 'profile',
    '👤 <b>Имя:': 'name',
    '🆔 <code>': 'id',
    '👥 <b>Рефералов:': 'referrals',
    '💳 <b>Вознаграждения:': 'balance',
    '💳 <b>Выберите способ оплаты': 'balance',
    '🌐 <b>Ваша подписка': 'subscription',
    '📋 <b>Информация о тарифе': 'tariff_info',
    '💎 <b>Тариф:': 'tariff',
    '📱 <b>Устройства': 'phone',
    '✅ <b>Активна': 'active',
    '🔄 <b>Срок действия': 'expiry',
    '🔄 <b>Продлить подписку': 'renew',
    '📲 <b>Подключение через': 'connect',
    '👥 <b>Реферальная программа': 'referral',
    '🎟 <b>Промокод': 'promo',
    '⚡ <b>Подключение Rage VPN': 'connect_header',
    '📲 <b>Установка': 'install',
}
_PREFIXES = {icon for _, icon in BUTTON_ICONS.values()} | {'ℹ️', '➕'}


@cache
def icon_ids():
    try:
        icons = json.loads((ASSETS / 'rage-menu-icons.json').read_text())['icons']
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    if not isinstance(icons, dict):
        return {}
    return {key: value for key, value in icons.items() if isinstance(value, str) and re.fullmatch('[0-9]+', value)}


def appearance(text, keyboard, custom):
    ids = icon_ids() if custom else {}
    for heading, key in HEADINGS.items():
        if key in ids:
            emoji, label = heading.split(' ', 1)
            text = text.replace(heading, f'<tg-emoji emoji-id="{ids[key]}">{emoji}</tg-emoji> {label}')
    rows = []
    for row in keyboard.inline_keyboard:
        buttons = []
        for button in row:
            first, _, rest = button.text.partition(' ')
            label = rest if first in _PREFIXES else button.text
            pair = BUTTON_ICONS.get(label)
            if label.startswith('Открыть в ') and button.url:
                pair = ('connect', '📲')
            if not custom and button.icon_custom_emoji_id:
                button = button.model_copy(update={'icon_custom_emoji_id': None})
            if pair and not button.icon_custom_emoji_id:
                key, emoji = pair
                icon = ids.get(key)
                button = button.model_copy(
                    update={
                        'text': label if icon else f'{first if first in _PREFIXES else emoji} {label}',
                        'icon_custom_emoji_id': icon,
                    }
                )
            buttons.append(button)
        rows.append(buttons)
    return text, keyboard.model_copy(update={'inline_keyboard': rows})


async def _replace_old(message):
    if message is not None and not isinstance(message, InaccessibleMessage):
        await retire_menu_message(message)


def _emoji_error(error):
    return any(
        s in error.message.lower()
        for s in ('custom emoji', 'custom_emoji', 'premium', 'document_invalid', 'emoji_id', 'button_icon_invalid')
    )


async def _deliver(bot, chat_id, message, text, keyboard, asset, preferred_id):
    common = dict(chat_id=chat_id, reply_markup=keyboard)
    edit = {} if message is None or isinstance(message, InaccessibleMessage) else {'message_id': message.message_id}
    if asset and not caption_exceeds_telegram_limit(text):
        video = asset.endswith('.mp4')
        path = ASSETS / asset
        key = (bot.id, asset)
        file_id = preferred_id or _file_ids.get(key)
        sources = ([file_id] if file_id else []) + ([FSInputFile(path)] if path.is_file() else [])
        for source in sources:
            media = (InputMediaVideo if video else InputMediaPhoto)(media=source, caption=text, parse_mode='HTML')
            try:
                photos = getattr(message, 'photo', None)
                current = getattr(message, 'video', None) if video else photos[-1] if photos else None
                if edit and current and current.file_id == source:
                    result = await bot.edit_message_caption(caption=text, parse_mode='HTML', **edit, **common)
                elif edit:
                    result = await bot.edit_message_media(media=media, **edit, **common)
                elif video:
                    result = await bot.send_video(video=source, caption=text, parse_mode='HTML', **common)
                else:
                    result = await bot.send_photo(photo=source, caption=text, parse_mode='HTML', **common)
            except TelegramBadRequest as error:
                if 'message is not modified' in error.message.lower():
                    return
                if _emoji_error(error):
                    raise
                if edit and any(
                    reason in error.message.lower()
                    for reason in ("can't be edited", 'to edit not found', 'message_id_invalid', 'cannot be edited')
                ):
                    await _deliver(bot, chat_id, None, text, keyboard, asset, preferred_id)
                    await _replace_old(message)
                    return
                if source == file_id:
                    _file_ids.pop(key, None)
                continue
            except OSError:
                continue
            if result is not True:
                attachment = result.video if video else result.photo[-1] if result.photo else None
                if attachment:
                    _file_ids[key] = attachment.file_id
            return

    options = dict(parse_mode='HTML', link_preview_options=LinkPreviewOptions(is_disabled=True))
    if edit and message.text:
        try:
            await bot.edit_message_text(text=text, **edit, **options, **common)
            return
        except TelegramBadRequest as error:
            if 'message is not modified' in error.message.lower():
                return
            if _emoji_error(error):
                raise
    await bot.send_message(text=text, **options, **common)
    await _replace_old(message)


async def render(bot, chat_id, text, keyboard, *, asset=None, message=None, preferred_id=None):
    plain = unescape(re.sub(r'<[^<>]+>', '', text))
    if len(plain) > 4096:
        # Keep all content and a single actionable keyboard. Use Unicode from the
        # first chunk so an emoji rejection cannot replay an already sent prefix.
        _, markup = appearance(text, keyboard, False)
        for offset in range(0, len(plain), 4096):
            await bot.send_message(
                chat_id=chat_id,
                text=plain[offset : offset + 4096],
                parse_mode=None,
                reply_markup=markup if offset + 4096 >= len(plain) else None,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        await _replace_old(message)
        return
    custom = settings.RAGE_CUSTOM_EMOJI_ENABLED
    try:
        body, markup = appearance(text, keyboard, custom)
        await _deliver(bot, chat_id, message, body, markup, asset, preferred_id)
    except TelegramBadRequest as error:
        if not custom or not _emoji_error(error):
            raise
        body, markup = appearance(text, keyboard, False)
        await _deliver(bot, chat_id, message, body, markup, asset, preferred_id)


async def edit_screen(callback, text, keyboard, *, asset=None):
    await render(callback.bot, callback.message.chat.id, text, keyboard, asset=asset, message=callback.message)
