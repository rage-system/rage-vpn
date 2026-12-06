"""Device selection for new tariff purchases, shared by all checkout channels.

The caller must resolve the purchase target and check ownership first. A catalog
purchase can resolve to an existing paid subscription: it is not a new purchase.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import settings
from app.services.pricing_engine import PricingEngine
from app.utils.pricing_utils import apply_percentage_discount, prorated_charge_for_days, rage_order_total
from app.utils.subscription_utils import resolve_tariff_purchase_device_limit


MAX_DEVICE_LIMIT = 2_147_483_647


class DeviceSelectionError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class PurchaseDeviceSelection:
    effective_limit: int
    included_limit: int
    selectable: bool
    min_limit: int | None
    max_limit: int | None
    reason: str | None


def resolve_purchase_device_selection(
    tariff, subscription, selected_device_limit: int | None, *, allow_renewal_selection: bool = False
) -> PurchaseDeviceSelection:
    """Resolve the current entitlement and the bounds of the requested checkout."""
    included = tariff.device_limit if tariff.device_limit is not None else 1
    effective = resolve_tariff_purchase_device_limit(tariff, subscription)
    configured_max = tariff.max_device_limit or settings.MAX_DEVICES_LIMIT
    maximum = min(configured_max, MAX_DEVICE_LIMIT) if configured_max > 0 else MAX_DEVICE_LIMIT
    rage_period = allow_renewal_selection or (settings.RAGE_CHAT_NAVIGATION and not getattr(tariff, 'is_daily', False))
    minimum = max(2, included) if rage_period and included > 0 else included
    if rage_period and included > 0:
        if maximum < minimum:
            raise DeviceSelectionError('invalid_device_configuration')
        if effective:
            effective = max(minimum, effective)
            if allow_renewal_selection:
                effective = min(maximum, effective)
    reason = None
    if (
        (tariff.max_device_limit is not None and tariff.max_device_limit < 0)
        or included < 0
        or included > MAX_DEVICE_LIMIT
        or maximum < included
    ):
        reason = 'invalid_device_configuration'
    elif included == 0:
        reason = 'unlimited_devices'
    elif subscription is not None and not subscription.is_trial and (not allow_renewal_selection or effective == 0):
        reason = 'existing_paid_subscription'
    elif tariff.device_price_kopeks is None or tariff.device_price_kopeks <= 0:
        reason = 'extra_devices_not_available'
    elif maximum == minimum:
        reason = 'device_limit_reached'

    if selected_device_limit is not None:
        if type(selected_device_limit) is not int or not 1 <= selected_device_limit <= MAX_DEVICE_LIMIT:
            raise DeviceSelectionError('invalid_device_limit')
        if reason is not None:
            raise DeviceSelectionError('device_selection_not_available')
        if not minimum <= selected_device_limit <= maximum:
            raise DeviceSelectionError('invalid_device_limit')
        effective = selected_device_limit

    return PurchaseDeviceSelection(
        effective_limit=effective,
        included_limit=included,
        selectable=reason is None,
        min_limit=minimum if reason is None else None,
        max_limit=maximum if reason is None else None,
        reason=reason,
    )


def uses_rage_device_checkout(tariff):
    return bool(
        settings.RAGE_CHAT_NAVIGATION and not settings.is_multi_tariff_enabled() and tariff and not tariff.is_daily
    )


def prorated_device_price(user, sub, target, tariff, monthly_price):
    included = tariff.device_limit if tariff else settings.DEFAULT_DEVICE_LIMIT
    extra = max(0, target - max(sub.device_limit, included or 0))
    days = max(1, math.ceil((sub.end_date - datetime.now(UTC)).total_seconds() / 86400))
    percent = (
        0 if uses_rage_device_checkout(tariff) else PricingEngine.get_addon_discount_percent(user, 'devices', days)
    )
    discounted, discount = apply_percentage_discount(extra * monthly_price, percent)
    price = prorated_charge_for_days(discounted, days)
    return rage_order_total(price), days, discount * days // 30, percent
