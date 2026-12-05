from app.database.crud.user import lock_user_for_update
from app.utils.notification_prefs import get_user_notification_pref

from .screens import Screen, back, button, stale


CATEGORIES = {
    'subscription_expiry_enabled': 'Окончание подписки',
    'traffic_warning_enabled': 'Остаток трафика',
    'balance_low_enabled': 'Низкий баланс',
    'news_enabled': 'Новости',
    'promo_offers_enabled': 'Предложения и скидки',
}


async def preferences(action, user, db):
    if action != 'rage:notifications':
        parts = action.split(':')
        if len(parts) != 4 or parts[2] not in CATEGORIES or parts[3] not in {'0', '1'}:
            return stale()
        user = await lock_user_for_update(db, user)
        user.notification_settings = {**(user.notification_settings or {}), parts[2]: parts[3] == '1'}
        await db.commit()
    rows = []
    for key, name in CATEGORIES.items():
        enabled = get_user_notification_pref(user, key)
        rows.append([button(('✓ ' if enabled else '○ ') + name, f'rage:pref:{key}:{int(not enabled)}')])
    return Screen('🔔 <b>Уведомления</b>\n\nВыберите категорию, чтобы изменить настройку.', [*rows, back('rage:more')])
