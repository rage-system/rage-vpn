"""Chat screens for the Rage deployment. Values come from the current Bedolaga account."""

from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from urllib.parse import quote, urljoin
from zoneinfo import ZoneInfo

from aiogram.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup

from app.config import settings
from app.localization.texts import get_texts
from app.utils.formatters import format_days_declension
from app.utils.subscription_utils import (
    get_display_subscription_link,
    get_expired_cabinet_link,
    imported_panel_write_blocked,
)

from .brand import GUIDES, START_VIDEO


@dataclass
class Screen:
    text: str
    rows: list[list[InlineKeyboardButton]]
    asset: str | None = None

    @property
    def markup(self):
        return InlineKeyboardMarkup(inline_keyboard=self.rows)


def button(text, action, *, style=None):
    return InlineKeyboardButton(text=text, callback_data=action, style=style)


def back(action='dashboard'):
    return [button('◀️ Назад', action)]


def support():
    url = settings.get_support_contact_url()
    if url:
        return InlineKeyboardButton(text='💬 Поддержка', url=url)
    return button('💬 Поддержка', 'menu_support')


def lifetime(sub):
    identity = sub.imported_panel_identity if sub else None
    return isinstance(identity, dict) and bool(identity.get('lifetime'))


def renewable(user):
    sub = user.subscription
    return not (
        settings.REMNAWAVE_READ_ONLY
        or user.restriction_subscription
        or lifetime(sub)
        or imported_panel_write_blocked(sub)
        or (sub and sub.actual_status == 'disabled')
    )


def expiry(end):
    if not end:
        return '—'
    if end.year == 9999:
        return 'Бессрочно'
    local = end.replace(tzinfo=UTC) if end.tzinfo is None else end
    local = local.astimezone(ZoneInfo('Europe/Moscow'))
    months = [
        'января',
        'февраля',
        'марта',
        'апреля',
        'мая',
        'июня',
        'июля',
        'августа',
        'сентября',
        'октября',
        'ноября',
        'декабря',
    ]
    return f'{local.day} {months[local.month - 1]} {local.year}, {local:%H:%M} (МСК)'


def money(kopeks):
    whole, fraction = divmod(abs(kopeks), 100)
    number = f'{whole:,}'.replace(',', ' ')
    return ('−' if kopeks < 0 else '') + number + (f',{fraction:02}' if fraction else '') + ' ₽'


def active_link(sub):
    if not sub or sub.actual_status not in {'active', 'trial'}:
        return None
    return get_display_subscription_link(sub)


def home(user):
    texts = get_texts(user.language)
    sub = user.subscription
    cabinet = [button('👤 Личный кабинет', 'dashboard')]
    rows = [cabinet, [support()]]
    asset = None
    if sub and sub.actual_status in {'active', 'trial'}:
        detail = texts.RAGE_ACCESS_UNTIL.format(end='Бессрочно' if lifetime(sub) else expiry(sub.end_date))
    elif not sub and not user.is_trial_already_used():
        asset = START_VIDEO
        detail = texts.RAGE_WELCOME
        rows = []
        if renewable(user):
            trial = settings.TRIAL_DURATION_DAYS > 0 and not settings.is_trial_disabled_for_user(user.auth_type)
            if trial:
                paid = settings.is_trial_paid_activation_enabled()
                label = f'🎁 Пробный доступ на {settings.TRIAL_DURATION_DAYS} дн.'
                if not paid:
                    days = format_days_declension(settings.TRIAL_DURATION_DAYS, user.language)
                    detail += '\n\n' + texts.RAGE_TRIAL_INVITE.format(days=days)
                    label = texts.RAGE_TRIAL_BUTTON.format(days=days)
                rows.append([button(label, 'menu_trial' if paid else 'trial_activate')])
            else:
                rows.append([button('Купить подписку', 'acct:renew')])
        rows.extend([[button('🎟 Промокод', 'pay')], [button('ℹ️ О сервисе', 'ob:about'), support()]])
    else:
        detail = sub.status_display if sub else 'Действующей подписки нет.'
        if renewable(user):
            rows.insert(0, [button('🔄 Продлить подписку', 'acct:renew')])
    if settings.is_admin(user.telegram_id):
        rows.append([button(texts.MENU_ADMIN, 'admin_panel')])
    return Screen('<b>⚡ RAGE VPN</b>\n\n' + detail, rows, asset)


def about(origin):
    text = '<b>⚡ RAGE VPN</b>\n\nПерсональная подписка для iOS, Android, Windows и macOS.'
    if settings.TRIAL_DURATION_DAYS > 0 and not settings.is_trial_disabled_for_user('telegram'):
        text += f'\nПробный доступ предоставляется один раз на {settings.TRIAL_DURATION_DAYS} дн.'
        if settings.TRIAL_DEVICE_LIMIT:
            text += f' Лимит устройств на тесте: {settings.TRIAL_DEVICE_LIMIT}.'
    return Screen(
        text,
        [
            [InlineKeyboardButton(text='📄 Пользовательское соглашение', url='https://origin.vpnrage.ru/legal/terms')],
            [
                InlineKeyboardButton(
                    text='🔐 Политика конфиденциальности', url='https://origin.vpnrage.ru/legal/privacy'
                )
            ],
            [support()],
            back(origin),
        ],
    )


def cabinet(user, invited, rewards, device_count, *, profile_link=None, pending_payment=None):
    sub = user.subscription
    expired = sub is not None and sub.actual_status == 'expired'
    url = get_expired_cabinet_link(user) if expired else profile_link or active_link(sub)
    name = '@' + user.username if user.username else user.full_name
    text = (
        f'👨‍💻 <b>Профиль:</b>\n<blockquote>👤 <b>Имя:</b> {escape(name or "—")}\n'
        f'🆔 <code>{user.telegram_id}</code>\n👥 <b>Рефералов: {invited}</b>\n💳 <b>Вознаграждения:</b> {money(rewards)}</blockquote>'
        '\n\n🌐 <b>Ваша подписка:</b>\n<blockquote>'
        + (f'<code>{escape(url)}</code>' if url else 'Нет доступной ссылки')
        + '</blockquote>'
    )
    if sub:
        tariff = sub.tariff.name if sub.tariff else 'не выбран'
        limit = '∞' if sub.device_limit == 0 else str(sub.device_limit or '—')
        status = '✅ <b>Активна</b>' if sub.status_display == '🟢 Активна' else sub.status_display
        text += (
            f'\n\n📋 <b>Информация о тарифе:</b>\n<blockquote>💎 <b>Тариф:</b> {escape(tariff)}\n'
            f'📱 <b>Устройства (HWID):</b> {device_count}/{limit}\n{status}</blockquote>\n\n'
            f'🔄 <b>{"Срок истёк" if expired else "Срок действия"}:</b> {"Бессрочно" if lifetime(sub) else expiry(sub.end_date)}'
        )
    else:
        text += '\nТариф не выбран.'
    if user.promo_offer_discount_percent and (
        not user.promo_offer_discount_expires_at or user.promo_offer_discount_expires_at > datetime.now(UTC)
    ):
        text += f'\n🎟 Скидка: {user.promo_offer_discount_percent}%'
        if user.imported_offer_periods:
            text += ' · дни: ' + escape(', '.join(map(str, user.imported_offer_periods)))
        if user.promo_offer_discount_expires_at:
            text += ' · до ' + expiry(user.promo_offer_discount_expires_at)
    rows = []
    if url and (profile_link or sub.imported_panel_identity is None or sub.imported_panel_identity.get('public_code')):
        rows.append([InlineKeyboardButton(text='Моя подписка', copy_text=CopyTextButton(text=url))])
    if renewable(user):
        rows.append([button('🔄 Продлить подписку' if sub else 'Купить подписку', 'acct:renew')])
    if pending_payment:
        rows.append([button('Проверить последний счёт', pending_payment)])
    rows.extend([[button('📱 Устройства', 'devices')], [button('🎟 Промокод', 'promo:cabinet')]])
    if settings.is_referral_program_enabled():
        rows.append([button('👥 Реферальная программа', 'acct:referral')])
    rows.extend([[support()], [button('❓ О сервисе', 'acct:about')], back('ob:home')])
    return Screen(text, rows, 'rage-cabinet.png')


PLATFORMS = {'ios': 'iOS', 'android': 'Android', 'windows': 'Windows', 'macos': 'macOS'}
CLIENTS = {'happ': 'Happ', 'incy': 'INCY', 'v2box': 'V2Box', 'karing': 'Karing', 'v2rayn': 'v2rayN'}
AVAILABLE = {
    'ios': ('happ', 'incy', 'v2box', 'karing'),
    'android': ('happ', 'incy', 'karing'),
    'windows': ('karing', 'happ', 'incy', 'v2rayn'),
    'macos': ('happ', 'incy', 'v2box', 'karing'),
}
APPLE = {
    'incy': 'https://apps.apple.com/app/id6756943388',
    'v2box': 'https://apps.apple.com/app/id6446814690',
    'karing': 'https://apps.apple.com/app/id6472431552',
}
DESKTOP = {
    'karing': 'https://github.com/KaringX/karing/releases/latest',
    'happ': 'https://github.com/Happ-proxy/happ-desktop/releases/latest',
    'incy': 'https://github.com/INCY-DEV/incy-platforms/releases/latest',
}
INSTALL = {
    'ios': APPLE,
    'macos': {**APPLE, 'happ': DESKTOP['happ']},
    'android': {**DESKTOP, 'happ': 'https://www.happ.su/main'},
    'windows': {**DESKTOP, 'v2rayn': 'https://github.com/2dust/v2rayN/releases/latest'},
}


def connection(action, sub, *, profile_link=None):
    url = profile_link or active_link(sub)
    if not url:
        return Screen('Ссылка для подключения сейчас недоступна. Проверьте подписку в кабинете.', [[support()], back()])
    parts = action.split(':')
    if action in {'connect', 'ob:devices', 'subscription_connect'}:
        buttons = [button(label, 'ob:apps:' + key) for key, label in PLATFORMS.items()]
        end = 'Бессрочно' if lifetime(sub) else expiry(sub.end_date)
        return Screen(
            f'⚡ <b>Подключение Rage VPN</b>\nДоступ действует до: {end}\n\nНа каком устройстве будете подключаться?',
            [buttons[:2], buttons[2:], back('ob:home' if action == 'ob:devices' else 'devices')],
            'rage-connect.png',
        )
    platform = parts[2] if len(parts) >= 3 else ''
    if platform not in AVAILABLE:
        return stale()
    apps = 'ob:apps:' + platform
    if len(parts) == 3 and parts[1] == 'apps':
        buttons = [button(CLIENTS[key], f'ob:guide:{platform}:{key}') for key in AVAILABLE[platform]]
        rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
        return Screen(
            PLATFORMS[platform] + ' — подключение\nКакое из этих приложений у вас уже установлено?',
            [*rows, [button('🤷 У меня нет ни одного из них', 'ob:install:' + platform)], back('ob:devices')],
        )
    if len(parts) == 3 and parts[1] == 'install':
        return Screen(
            '📲 <b>Установка</b>\n\nУстановите приложение для '
            + PLATFORMS[platform]
            + '. Доступность приложения в магазине зависит от региона. После установки вернитесь в бот.',
            [
                *[
                    [InlineKeyboardButton(text='Скачать ' + CLIENTS[key], url=link)]
                    for key, link in INSTALL[platform].items()
                ],
                [button('Установил — выбрать приложение', apps)],
                back(apps),
            ],
        )
    if len(parts) != 4 or parts[3] not in AVAILABLE[platform]:
        return stale()
    client = parts[3]
    if parts[1] == 'done':
        return Screen(
            'Вы отметили настройку как завершённую.\nСрок действия: '
            + ('Бессрочно' if lifetime(sub) else expiry(sub.end_date)),
            [[button('👤 Личный кабинет', 'dashboard')], [support()]],
        )
    if parts[1] != 'guide':
        return stale()
    if client == 'v2rayn':
        instruction = (
            'В v2rayN с ядром Xray откройте «Подписки» → «Настройки подписки», добавьте Rage VPN и вставьте URL. '
            'Сохраните, затем выберите «Обновить подписку без прокси». Выберите профиль и нажмите Enter. '
            'Включите системный прокси или TUN с правами администратора.'
        )
    else:
        permission = {
            'ios': 'Разрешите добавление VPN-конфигурации в iOS.',
            'macos': 'Разрешите добавление VPN-конфигурации в macOS.',
            'android': 'Подтвердите системный запрос Android на VPN-подключение.',
            'windows': 'Включите VPN/TUN. Если Windows запросит права администратора, подтвердите запрос.',
        }[platform]
        instruction = f'1. Скопируйте ссылку кнопкой ниже.\n2. Откройте {CLIENTS[client]}, нажмите «+» и импортируйте подписку из буфера обмена.\n3. {permission} Выберите профиль и включите VPN.'

    open_rows = []
    if client != 'v2rayn' and settings.RAGE_CLIENT_IMPORT_ENABLED:
        instruction = (
            f'Нажмите «Открыть в {CLIENTS[client]}» и подтвердите импорт.\n\nДля ручной настройки:\n' + instruction
        )
        open_rows.append(
            [
                InlineKeyboardButton(
                    text='📲 Открыть в ' + CLIENTS[client],
                    url=urljoin(url, f'/open/{client}#{quote(url, safe="")}'),
                )
            ]
        )
    return Screen(
        f'📲 <b>Подключение через {CLIENTS[client]}</b>\n\n{instruction}\n\n<code>{escape(url)}</code>\n\nПосле подключения вернитесь в бот.',
        [
            *open_rows,
            [InlineKeyboardButton(text='📋 Скопировать ссылку', copy_text=CopyTextButton(text=url))],
            [button('✅ Готово, я подключился', f'ob:done:{platform}:{client}')],
            back(apps),
        ],
        GUIDES.get((platform, client)) if settings.RAGE_CLIENT_IMPORT_ENABLED else None,
    )


def purchase_receipt(sub, tariff, payment, period):
    limit = '∞' if sub.device_limit == 0 else str(sub.device_limit or '—')
    url = active_link(sub)
    text = (
        f'✅ <b>Оплата подтверждена</b>\n\n💎 Тариф: {escape(tariff.name)}\n'
        f'💳 Списано: {money(abs(payment.amount_kopeks))}\n⏳ Период: {period} дн.\n'
        f'📱 Устройства: {limit}\n📅 Срок действия: {expiry(sub.end_date)}'
    )
    rows = []
    if url:
        text += f'\n\n🌐 <b>Ваша подписка:</b>\n<code>{escape(url)}</code>'
        rows.append([button('Подключить устройство', 'connect')])
    return Screen(text, [*rows, [button('👤 Личный кабинет', 'dashboard')], [support()]])


def stale():
    return Screen(
        '⚠️ Эта кнопка устарела. Откройте личный кабинет, чтобы продолжить.',
        [[button('👤 Личный кабинет', 'dashboard')], [support()]],
    )
