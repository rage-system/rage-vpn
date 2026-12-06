"""A paid increase of an existing device limit, valid only for the quoted subscription term."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select

from app.config import settings
from app.database.crud.transaction import create_transaction, emit_transaction_side_effects
from app.database.models import FreekassaPayment, PaymentMethod, PlategaPayment, Subscription, TransactionType
from app.services.panel_sync.expiry import approved_panel_end
from app.services.remnawave_service import RemnaWaveService
from app.utils.subscription_utils import imported_panel_write_blocked


@dataclass(frozen=True)
class RageDeviceOrder:
    token: str
    user_id: int
    subscription_id: int
    tariff_id: int
    panel_id: int
    old_limit: int
    device_limit: int
    end_date: str
    amount: int
    kind: str = 'add_devices'

    @property
    def description(self):
        return f'Докупка устройств Rage VPN: {self.old_limit} → {self.device_limit}'

    def matches(self, user, sub):
        pin = getattr(sub, 'imported_panel_identity', None) or {}
        return bool(
            sub
            and self.kind == 'add_devices'
            and self.amount >= 0
            and self.user_id == user.id == sub.user_id
            and user.status == 'active'
            and not user.restriction_subscription
            and not settings.REMNAWAVE_READ_ONLY
            and not imported_panel_write_blocked(sub)
            and not pin.get('lifetime')
            and pin.get('delivery', True)
            and sub.id == self.subscription_id
            and sub.tariff_id == self.tariff_id
            and sub.remnawave_id == self.panel_id == user.remnawave_id
            and self.panel_id
            and sub.remnawave_short_uuid
            and sub.status in {'active', 'trial'}
            and sub.end_date > datetime.now(UTC)
            and sub.end_date.isoformat() == self.end_date
            and sub.device_limit == self.old_limit
            and 0 < self.old_limit < self.device_limit
        )


async def conflicting_device_invoice(db, order):
    """Two invoices must not compete to replace the same device limit."""
    if not order.subscription_id:
        return None
    for model in (PlategaPayment, FreekassaPayment):
        terms = model.metadata_json['order']
        statement = (
            select(model)
            .where(
                model.user_id == order.user_id,
                or_(
                    order.kind == 'add_devices',
                    terms['kind'].as_string() == 'add_devices',
                    getattr(order, 'previous_device_limit', None) not in (None, order.device_limit),
                    terms['previous_device_limit'].as_integer() != terms['device_limit'].as_integer(),
                ),
                terms['subscription_id'].as_integer() == order.subscription_id,
                or_(
                    model.status == 'paid_waiting',
                    model.status.in_(['PENDING', 'INPROGRESS', 'pending']) & (model.expires_at > datetime.now(UTC)),
                ),
            )
            .order_by(model.id.desc())
            .limit(1)
        )
        existing = await db.scalar(statement)
        if existing is not None:
            return existing
    return None


async def pay_device_rewards(db, user, order):
    """Locked buyer. Persist wallet, paid limit and pending panel sync in one commit."""
    from app.database.crud.user import subtract_user_balance
    from app.services.rage_device_terms import update_term_limit
    from app.services.referral_withdrawal_service import REWARD_PREFIX, referral_withdrawal_service
    from app.services.remnawave_retry_queue import remnawave_retry_queue

    sub = await db.scalar(
        select(Subscription)
        .where(Subscription.id == order.subscription_id, Subscription.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order.matches(user, sub):
        return False
    external = REWARD_PREFIX + order.token
    from app.database.models import Transaction

    if await db.scalar(
        select(Transaction.id).where(
            Transaction.external_id == external, Transaction.payment_method == PaymentMethod.BALANCE.value
        )
    ):
        return False
    stats = await referral_withdrawal_service.get_referral_balance_stats(db, user.id)
    if stats['available_referral'] < order.amount or not await subtract_user_balance(
        db, user, order.amount, order.description, commit=False
    ):
        return False
    await update_term_limit(db, sub, sub.device_limit, order.device_limit)
    sub.device_limit = order.device_limit
    sub.pending_panel_expire_at = sub.end_date
    transaction = await create_transaction(
        db,
        user.id,
        TransactionType.SUBSCRIPTION_PAYMENT,
        order.amount,
        order.description,
        payment_method=PaymentMethod.BALANCE,
        external_id=external,
        commit=False,
    )
    await db.commit()
    remnawave_retry_queue.enqueue(sub.id, user.id, action='update')
    await emit_transaction_side_effects(
        db,
        transaction,
        amount_kopeks=order.amount,
        user_id=user.id,
        type=TransactionType.SUBSCRIPTION_PAYMENT,
        payment_method=PaymentMethod.BALANCE,
        external_id=external,
        description=order.description,
    )
    return True


async def fulfil_device_order(db, user, order, payment):
    from app.services.rage_tariff_order import credit_inviter

    sub = await db.scalar(
        select(Subscription)
        .where(Subscription.id == order.subscription_id, Subscription.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if order.amount <= 0 or not order.matches(user, sub):
        return False

    from app.services.rage_device_terms import update_term_limit, validate_device_terms

    try:
        await validate_device_terms(db, sub)
    except ValueError:
        return False

    # The receipt is already durably paid_waiting. An ambiguous PATCH or failed SQL commit can
    # retry the same absolute target under these locks without adding a second device.
    async with RemnaWaveService().get_api_client() as api:
        panel = await api.get_user_by_id(order.panel_id, enrich_happ_links=False)
        panel_end = approved_panel_end(sub.end_date, sub.imported_panel_identity)
        if not (
            panel
            and panel.id == order.panel_id
            and panel.telegram_id == user.telegram_id
            and panel.short_uuid == sub.remnawave_short_uuid
            and panel.status.value == 'ACTIVE'
            and panel.expire_at == panel_end.replace(microsecond=panel_end.microsecond // 1000 * 1000)
            and panel.hwid_device_limit in (order.old_limit, order.device_limit)
        ):
            return False
        if panel.hwid_device_limit != order.device_limit:
            try:
                updated = await api.update_user(order.panel_id, hwid_device_limit=order.device_limit)
            except Exception:
                # The panel may have applied the PATCH before the response was lost.
                updated = await api.get_user_by_id(order.panel_id, enrich_happ_links=False)
            if not (
                updated
                and updated.id == panel.id
                and updated.telegram_id == user.telegram_id
                and updated.status.value == 'ACTIVE'
                and updated.short_uuid == panel.short_uuid
                and updated.expire_at == panel.expire_at
                and updated.hwid_device_limit == order.device_limit
            ):
                raise RuntimeError('Panel device update not acknowledged')

    pg = isinstance(payment, PlategaPayment)
    method = PaymentMethod.PLATEGA if pg else PaymentMethod.FREEKASSA
    external = payment.platega_transaction_id if pg else payment.order_id
    await update_term_limit(db, sub, sub.device_limit, order.device_limit)
    sub.device_limit = order.device_limit
    transaction = await create_transaction(
        db,
        user.id,
        TransactionType.SUBSCRIPTION_PAYMENT,
        order.amount,
        order.description,
        payment_method=method,
        external_id=external,
        commit=False,
    )
    payment.transaction_id = transaction.id
    payment.status = 'CONFIRMED' if pg else 'success'
    user.has_made_first_topup = True
    await credit_inviter(db, user, transaction, order.amount)
    await db.commit()
    await emit_transaction_side_effects(
        db,
        transaction,
        amount_kopeks=order.amount,
        user_id=user.id,
        type=TransactionType.SUBSCRIPTION_PAYMENT,
        payment_method=method,
        external_id=external,
        description=order.description,
    )
    return True
