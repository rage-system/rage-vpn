"""Settlement of a fixed-price Rage Telegram order using Bedolaga tariff provisioning."""

import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import structlog

from app.config import settings
from app.database.crud import freekassa, platega
from app.database.crud.referral import get_user_campaign_id
from app.database.crud.user import add_user_balance, lock_user_for_pricing
from app.database.models import FreekassaPayment, PlategaPayment, ReferralEarning, TransactionType
from app.services.freekassa_service import FREEKASSA_PAYMENT_SYSTEMS, freekassa_service
from app.services.payment_method_config_service import get_enabled_methods_for_user
from app.services.rage_device_order import RageDeviceOrder, fulfil_device_order
from app.services.referral_service import referral_payment_reward
from app.services.referral_withdrawal_service import referral_withdrawal_service
from app.utils.subscription_utils import imported_panel_write_blocked
from app.utils.user_utils import get_effective_referral_commission_percent


logger = structlog.get_logger(__name__)
ORDER_TYPE = 'rage_tariff'
FREEKASSA_METHOD_LABELS = {42: 'СБП', 44: 'СБП', 36: 'Карта'}
PLATEGA_METHOD_LABELS = {'2': 'СБП', '11': 'Карта', '12': 'Международная карта', '13': 'Криптовалюта'}


def is_direct_payment(payment):
    metadata = getattr(payment, 'metadata_json', None)
    return isinstance(metadata, dict) and metadata.get('type') == ORDER_TYPE


def receipt_matches(payment, merchant_id, amount, receipt, currency):
    return (
        payment.metadata_json.get('merchant_id') == merchant_id
        and currency == payment.currency == 'RUB'
        and re.fullmatch(r'[1-9][0-9]{0,19}', str(receipt)) is not None
        and payment.freekassa_order_id in (None, str(receipt))
        and re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,2})?', str(amount)) is not None
        and Decimal(str(amount)) * 100 == payment.amount_kopeks
    )


@dataclass(frozen=True)
class RageTariffOrder:
    token: str
    user_id: int
    tariff_id: int
    period_days: int
    device_limit: int
    traffic_gb: int
    subscription_id: int | None
    kind: str
    amount: int
    promo_percent: int
    promo_source: str | None
    previous_device_limit: int | None = None

    @classmethod
    def from_quote(cls, token, user, tariff, sub, period, quote):
        discounted = quote.pricing.promo_offer_discount > 0
        return cls(
            token,
            user.id,
            tariff.id,
            period,
            quote.devices.effective_limit,
            quote.traffic_limit_gb,
            sub.id if sub else None,
            quote.purchase_kind,
            quote.pricing.final_total,
            user.promo_offer_discount_percent if discounted else 0,
            user.promo_offer_discount_source if discounted else None,
            sub.device_limit if sub and not sub.is_trial else None,
        )

    @property
    def description(self):
        return f'Подписка Rage VPN на {self.period_days} дн.'

    @property
    def cart(self):
        return dict(
            tariff_id=self.tariff_id,
            period_days=self.period_days,
            subscription_id=self.subscription_id,
            confirmed_total_kopeks=self.amount,
        )

    def matches(self, user, tariff, sub):
        group = user.get_primary_promo_group()
        return (
            user.id == self.user_id
            and user.status == 'active'
            and not user.restriction_subscription
            and not settings.REMNAWAVE_READ_ONLY
            and not imported_panel_write_blocked(sub)
            and tariff.is_available_for_promo_group(group.id if group else None)
            and self.subscription_id == getattr(sub, 'id', None)
            and (
                not sub
                or (
                    sub.is_trial == (self.kind == 'trial_conversion')
                    and (sub.is_trial or sub.tariff_id in (None, tariff.id))
                    and (
                        sub.is_trial
                        or sub.device_limit
                        == (self.device_limit if self.previous_device_limit is None else self.previous_device_limit)
                    )
                )
            )
            and self.traffic_gb == tariff.traffic_limit_gb
            and not tariff.is_daily
            and not settings.is_multi_tariff_enabled()
            and (
                not self.promo_percent
                or (
                    self.promo_percent == user.promo_offer_discount_percent
                    and self.promo_source == user.promo_offer_discount_source
                )
            )
        )


async def payment_options(db, user, amount):
    options = {}
    if amount == 0:
        return {'free': 'Активировать подписку'}
    freekassa_methods = {}
    platega_methods = {}
    freekassa_enabled = (
        settings.is_freekassa_enabled()
        and settings.FREEKASSA_CURRENCY == 'RUB'
        and settings.FREEKASSA_MIN_AMOUNT_KOPEKS <= amount <= settings.FREEKASSA_MAX_AMOUNT_KOPEKS
    )
    platega_enabled = (
        settings.is_platega_enabled()
        and settings.PLATEGA_MERCHANT_ID
        and settings.PLATEGA_SECRET
        and settings.PLATEGA_CURRENCY == 'RUB'
        and settings.PLATEGA_MIN_AMOUNT_KOPEKS <= amount <= settings.PLATEGA_MAX_AMOUNT_KOPEKS
    )
    if not user.restriction_topup and (freekassa_enabled or platega_enabled):
        split = settings.is_freekassa_sbp_enabled() or settings.is_freekassa_card_enabled()
        for method in await get_enabled_methods_for_user(db, user, is_first_topup=not user.has_made_first_topup):
            if not method['min_amount_kopeks'] <= amount <= method['max_amount_kopeks']:
                continue
            key = method['id']
            if freekassa_enabled and key in FREEKASSA_PAYMENT_SYSTEMS and (key != 'freekassa' or not split):
                code = FREEKASSA_PAYMENT_SYSTEMS[key] or settings.FREEKASSA_PAYMENT_SYSTEM_ID
                freekassa_methods[key] = FREEKASSA_METHOD_LABELS.get(code, method['name'])
            if platega_enabled and key == 'platega':
                for option in method['options'] or []:
                    code = option['id']
                    platega_methods[f'platega_{code}'] = PLATEGA_METHOD_LABELS.get(code, option['name'])
    gateways = [methods for methods in (freekassa_methods, platega_methods) if methods]
    for index, methods in enumerate(gateways, start=1):
        suffix = str(index) if len(gateways) > 1 else ''
        options.update({key: label + suffix for key, label in methods.items()})
    if (
        user.balance_kopeks >= amount
        and (await referral_withdrawal_service.get_referral_balance_stats(db, user.id))['available_referral'] >= amount
    ):
        options['rewards'] = 'Оплатить вознаграждениями'
    return options


def same_invoice_terms(saved, order):
    terms = dict(saved or {}, token=order.token)
    if isinstance(order, RageTariffOrder) and 'previous_device_limit' not in terms:
        # Legacy renewals could only buy their current limit.
        terms['previous_device_limit'] = terms.get('device_limit') if terms.get('kind') == 'paid_renewal' else None
    return terms == asdict(order)


async def create_invoice(db, order, user, method):
    """Persist the selected method and agreed terms before contacting its provider."""
    if method.startswith('platega_'):
        from app.services.rage_platega import create_invoice as create_platega_invoice

        return await create_platega_invoice(db, order, user, int(method.removeprefix('platega_')))
    order_id = f'rage_{user.id}_{order.token}'
    payment = await freekassa.get_freekassa_payment_by_order_id(db, order_id)
    if payment:
        return payment
    # The caller holds the buyer lock. Reopening the same unpaid choice reuses its invoice.
    terms = asdict(order)
    for candidate in await freekassa.get_pending_freekassa_payments(db, user.id):
        meta = candidate.metadata_json or {}
        if (
            meta.get('type') == ORDER_TYPE
            and meta.get('merchant_id') == freekassa_service.shop_id
            and meta.get('payment_method') == method
            and candidate.expires_at
            and candidate.expires_at > datetime.now(UTC)
            and same_invoice_terms(meta.get('order'), order)
        ):
            return candidate
    payment = await freekassa.create_freekassa_payment(
        db,
        user_id=user.id,
        order_id=order_id,
        amount_kopeks=order.amount,
        currency='RUB',
        description=order.description,
        metadata_json={
            'type': ORDER_TYPE,
            'merchant_id': freekassa_service.shop_id,
            'order': terms,
            'payment_method': method,
        },
        expires_at=datetime.now(UTC) + timedelta(seconds=settings.FREEKASSA_PAYMENT_TIMEOUT_SECONDS),
    )
    try:
        # Match the Telegram checkout contact used by the original Rage merchant integration.
        email = user.email or f'{user.telegram_id}@telegram.org'
        ps_id = FREEKASSA_PAYMENT_SYSTEMS[method] or settings.FREEKASSA_PAYMENT_SYSTEM_ID
        if ps_id or settings.FREEKASSA_USE_API:
            url = await freekassa_service.create_order_and_get_url(
                order_id,
                order.amount / 100,
                'RUB',
                email=email,
                payment_system_id=ps_id,
            )
        else:
            url = freekassa_service.build_payment_url(order_id, order.amount / 100, 'RUB', email=email)
    except Exception as error:
        # The provider might have accepted the order. Keep its ID for reconciliation.
        logger.warning('Rage invoice URL unavailable', payment_id=payment.id, error_type=type(error).__name__)
        return payment
    payment.payment_url = url
    await db.commit()
    await db.refresh(payment)
    return payment


async def fulfill(db, order, user, *, payment=None, bot=None):
    from app.services.subscription_auto_purchase_service import _auto_purchase_tariff

    return await _auto_purchase_tariff(db, user, order.cart, bot=bot, rage_order=order, provider_payment=payment)


async def finish_provider_payment(db, payment: FreekassaPayment | PlategaPayment, bot):
    """Acknowledge the money independently of subscription issuance; retries lock the same receipt."""
    from app.handlers.rage.payment import send_order_confirmation, status_action

    payment_id = payment.id
    action = status_action(payment)
    lock_payment = (
        platega.get_platega_payment_by_id_for_update
        if isinstance(payment, PlategaPayment)
        else freekassa.get_freekassa_payment_by_id_for_update
    )
    if payment.status in {'success', 'CONFIRMED'} and payment.transaction_id is None:
        payment.status = 'paid_waiting'
        await db.commit()
    payment = await lock_payment(db, payment_id)
    if payment.transaction_id or payment.status == 'review':
        return True
    if not payment.is_paid or payment.status != 'paid_waiting':
        return False
    terms = payment.metadata_json['order']
    device_order = terms.get('kind') == 'add_devices'
    order = RageDeviceOrder(**terms) if device_order else RageTariffOrder(**terms)
    if order.amount != payment.amount_kopeks or order.user_id != payment.user_id:
        raise ValueError('Inconsistent Rage order')
    user = await lock_user_for_pricing(db, order.user_id)
    chat_id = user.telegram_id
    if device_order:
        fulfilled = await fulfil_device_order(db, user, order, payment)
    else:
        fulfilled = await fulfill(db, order, user, payment=payment, bot=bot)
    if not fulfilled:
        # Provisioning can roll back its own work. Preserve the independently recorded receipt.
        await db.rollback()
        payment = await lock_payment(db, payment_id)
        if payment.transaction_id or payment.status == 'review':
            return True
        payment.status = 'review'
        logger.warning('Paid Rage order requires review', payment_id=payment.id)
        await db.commit()

    # Only the invocation which committed settlement (or review) sends a message.
    # A transport failure cannot roll back money or cause a second grant on webhook replay.
    receipts = settings.RAGE_PAYMENT_RECEIPTS_ENABLED
    if bot and chat_id and (settings.is_notifications_enabled() if receipts is None else receipts):
        try:
            await send_order_confirmation(bot, chat_id, action, order, review=not fulfilled)
        except Exception as error:
            logger.warning(
                'Rage payment confirmation delivery failed', payment_id=payment_id, error_type=type(error).__name__
            )
    return True


async def credit_inviter(db, user, transaction, amount):
    """Legacy Rage pays the direct inviter a share of the external payment after the provider fee."""
    if not user.referred_by_id or not settings.is_referral_program_enabled():
        return
    inviter = await lock_user_for_pricing(db, user.referred_by_id)
    reward = referral_payment_reward(amount, get_effective_referral_commission_percent(inviter))
    if reward <= 0:
        return
    if not await add_user_balance(
        db,
        inviter,
        reward,
        'Вознаграждение за оплату подписки',
        transaction_type=TransactionType.REFERRAL_REWARD,
        commit=False,
    ):
        raise RuntimeError('Could not credit referral reward')
    db.add(
        ReferralEarning(
            user_id=inviter.id,
            referral_id=user.id,
            amount_kopeks=reward,
            reason='referral_commission',
            referral_transaction_id=transaction.id,
            campaign_id=await get_user_campaign_id(db, user.id),
        )
    )
