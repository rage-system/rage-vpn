"""Manage HWIDs on the caller's current panel account; legacy profile IDs are never accepted."""

from collections import Counter
from hashlib import sha256
from html import escape
from secrets import token_hex

from app.database.crud.user_device_alias import get_aliases_for_user
from app.services.rage_delivery import NATIVE_HWID, Unavailable, device_key as delivery_key
from app.services.rage_device_names import display_name, observed_names, short_code
from app.services.rage_profile_link import held_profile_link
from app.services.remnawave_service import RemnaWaveService
from app.utils.fsm_selection import mutate_fsm_if_current

from .screens import Screen, active_link, back, button, renewable, stale, support


def device_key(sub, item):
    identity = f'{sub.id}:{sub.remnawave_id}:{item["hwid"]}:{item.get("createdAt", "")}'
    return sha256(identity.encode()).hexdigest()[:24]


async def device_screen(action, user, state, db):
    sub = user.subscription
    if not sub or not sub.remnawave_id:
        return Screen('Для этой подписки пока нет привязки к панели.', [[support()], back()])
    try:
        async with RemnaWaveService().get_api_client() as api:
            response = await api.get_user_devices(sub.remnawave_id)
            items = response['devices']
            count = response['total']
            aliases = await get_aliases_for_user(db, user.id) if items else {}
            observed = await observed_names(db, sub.id) if items else {}

            def base_name(item):
                hwid = item.get('hwid') or ''
                try:
                    key = hwid if NATIVE_HWID.fullmatch(hwid) else delivery_key(hwid)
                except Unavailable:
                    key = None
                return display_name(item, aliases.get(hwid), observed.get(key))

            names = {item.get('hwid'): base_name(item) for item in items}
            counts = Counter(names.values())

            def label(item):
                name = names[item.get('hwid')]
                return f'{name} · {short_code(item)}' if counts[name] > 1 else name

            if action.startswith(('rage:hwid:', 'rage:forget:')):
                if not active_link(sub):
                    return stale()
                current_state = await state.get_state()
                data = await state.get_data()
                saved = data.get('rage_remove') or {}
                confirm = action.startswith('rage:forget:')
                key = saved.get('key') if confirm else action.split(':')[-1]
                device = next((d for d in items if d.get('hwid') and device_key(sub, d) == key), None)
                if not device or (confirm and action != 'rage:forget:' + saved.get('token', '')):
                    return stale()
                if not confirm:
                    token = token_hex(8)
                    await state.update_data(rage_remove=dict(key=key, token=token))
                    return Screen(
                        f'Удалить устройство <b>{escape(label(device))}</b> из списка HWID?',
                        [[button('Да, отключить', 'rage:forget:' + token)], [button('Отмена', 'devices')]],
                    )
                if not await mutate_fsm_if_current(state, current_state, data, updates={'rage_remove': None}):
                    return stale()
                if not await api.remove_device(sub.remnawave_id, device['hwid']):
                    return Screen('Панель не подтвердила удаление. Проверьте список.', [back('devices')])
                return Screen('Устройство удалено из списка HWID.', [back('devices')])
    except Exception:
        return Screen(
            'Не удалось получить подтверждение от панели. Обновите список устройств.',
            [[button('Обновить', 'devices')], [support()], back()],
        )
    if action == 'acct:remove':
        rows = [[button(label(item), 'rage:hwid:' + device_key(sub, item))] for item in items[:20] if item.get('hwid')]
        return Screen(
            'Выберите устройство для удаления.' if rows else 'Подключённых устройств пока нет.',
            [*rows, back('devices')],
        )
    limit = '∞' if sub.device_limit == 0 else str(sub.device_limit or '—')
    lines = [f'<b>📱 Устройства</b>\n\nЛимит по тарифу: {limit}\nПодключено (HWID): {count}']
    lines.extend(f'{i}. {escape(label(item))}' for i, item in enumerate(items[:10], 1))
    rows = []
    managed_link = active_link(sub)
    if managed_link or await held_profile_link(db, user):
        rows.append([button('Подключить устройство', 'connect')])
        if items and managed_link:
            rows.append([button('Удалить устройство', 'acct:remove')])
    tariff = sub.tariff
    if (
        renewable(user)
        and sub.actual_status == 'active'
        and not sub.is_trial
        and sub.device_limit
        and tariff
        and tariff.device_price_kopeks
        and (not tariff.max_device_limit or sub.device_limit < tariff.max_device_limit)
    ):
        rows.append([button('Докупить устройство', 'subscription_change_devices')])
    return Screen('\n'.join(lines), [*rows, back()])
