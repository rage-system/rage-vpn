"""One-off Platega invoices bound to a Rage tariff quote."""

import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import aiohttp
import structlog
from sqlalchemy import select

from app.config import settings
from app.database.crud import platega
from app.database.models import PlategaPayment
from app.services.payment.payer_identity import resolve_user_payer
from app.services.platega_service import PlategaService
from app.services.rage_tariff_order import ORDER_TYPE, finish_provider_payment, same_invoice_terms


logger = structlog.get_logger(__name__)


async def create_invoice(db, order, user, code):
    service = PlategaService()
    terms = asdict(order)
    now = datetime.now(UTC)
    candidates = await db.scalars(
        select(PlategaPayment)
        .where(
            PlategaPayment.user_id == user.id,
            PlategaPayment.payment_method_code == code,
            PlategaPayment.status.in_(['PENDING', 'INPROGRESS']),
            PlategaPayment.is_paid.is_(False),
            PlategaPayment.metadata_json['type'].as_string() == ORDER_TYPE,
        )
        .order_by(PlategaPayment.id.desc())
    )
    for payment in candidates:
        meta = payment.metadata_json
        if (
            meta.get('merchant_id') == service.merchant_id
            and (payment.expires_at or payment.created_at + timedelta(hours=2)) > now
            and same_invoice_terms(meta['order'], order)
        ):
            return payment

    payer = await resolve_user_payer(db, user.id)
    correlation = uuid4().hex
    payment = await platega.create_platega_payment(
        db,
        user_id=user.id,
        amount_kopeks=order.amount,
        currency='RUB',
        description=order.description,
        status='PENDING',
        payment_method_code=code,
        correlation_id=correlation,
        payload='platega:' + correlation,
        platega_transaction_id=None,
        redirect_url=None,
        expires_at=now + timedelta(hours=2),
        return_url=settings.get_platega_return_url(),
        failed_url=settings.get_platega_failed_url(),
        metadata={'type': ORDER_TYPE, 'merchant_id': service.merchant_id, 'order': terms},
    )
    try:
        response = await service.create_payment(
            payer=payer,
            payment_method=code,
            amount=order.amount / 100,
            currency=payment.currency,
            description=payment.description,
            return_url=payment.return_url,
            failed_url=payment.failed_url,
            payload=payment.payload,
            retry=False,
        )
    except aiohttp.ClientConnectorError as error:
        payment = await platega.get_platega_payment_by_id_for_update(db, payment.id)
        if (
            payment.status == 'PENDING'
            and not payment.is_paid
            and not payment.transaction_id
            and not payment.platega_transaction_id
            and not payment.redirect_url
            and not payment.callback_payload
        ):
            payment.status = 'CREATE_NOT_SENT'
            await db.commit()
        logger.warning(
            'Rage Platega connection failed before invoice submission',
            payment_id=payment.id,
            error_type=type(error).__name__,
        )
        return payment
    except Exception as error:
        logger.warning('Rage Platega invoice URL unavailable', payment_id=payment.id, error_type=type(error).__name__)
        return payment
    if not response:
        return payment
    external_id = response.get('transactionId') or response.get('id')
    if not external_id:
        return payment
    # A webhook may already have bound and fulfilled this local order during POST.
    payment = await platega.get_platega_payment_by_id_for_update(db, payment.id)
    if payment.platega_transaction_id not in (None, str(external_id)):
        logger.warning('Conflicting Platega invoice identity', payment_id=payment.id)
        return payment
    payment.platega_transaction_id = str(external_id)
    payment.redirect_url = service.parse_redirect_url(response)
    payment.expires_at = service.parse_expires_at(response.get('expiresIn')) or payment.expires_at
    await db.commit()
    return payment


async def apply_status(db, payment, payload, bot, *, from_api=False):
    """Apply authenticated gateway evidence to a locked direct invoice."""
    status = str(payload.get('status') or '').upper()
    external_id = payload.get('id')
    if (
        not isinstance(external_id, str)
        or not external_id
        or not settings.PLATEGA_MERCHANT_ID
        or not settings.PLATEGA_SECRET
        or payment.metadata_json.get('merchant_id') != settings.PLATEGA_MERCHANT_ID
        or any(payload[key] != settings.PLATEGA_MERCHANT_ID for key in ('merchantId', 'mechantId') if payload.get(key))
        or payment.platega_transaction_id not in (None, external_id)
        or (not payment.platega_transaction_id and payload.get('payload') != payment.payload)
        or (payload.get('payload') and payload['payload'] != payment.payload)
    ):
        return False

    if status == 'CONFIRMED':
        details = payload.get('paymentDetails') if from_api else payload
        if not isinstance(details, dict):
            return False
        amount = str(details.get('amount'))
        if (
            details.get('currency') != payment.currency
            or not re.fullmatch(r'[0-9]{1,10}(?:\.[0-9]{1,2})?', amount)
            or (
                not from_api
                and payload.get('paymentMethod') is not None
                and str(payload['paymentMethod']) != str(payment.payment_method_code)
            )
        ):
            return False
        mismatch = Decimal(amount) * 100 != payment.amount_kopeks
        refunded = from_api and (
            payload.get('fullyRefunded') or payload.get('refundedAmount') not in (0, 0.0, '0', '0.00', None)
        )
        if mismatch or refunded:
            if from_api and not payment.is_paid and not payment.transaction_id:
                payment.status = 'review'
                payment.callback_payload = {
                    'id': external_id,
                    'status': status,
                    'paymentDetails': details,
                    'review_reason': 'refund' if refunded else 'amount_mismatch',
                }
                await db.commit()
            return False
        if payment.transaction_id:
            return True
        payment.platega_transaction_id = external_id
        payment.callback_payload = payload
        payment.is_paid = True
        payment.paid_at = payment.paid_at or datetime.now(UTC)
        if payment.status == 'review':
            await db.commit()
            return True
        payment.status = 'CONFIRMED'
        return await finish_provider_payment(db, payment, bot)
    if status in {'DISPUTED', 'PARTIALLY_REFUNDED', 'CHARGEBACKED'}:
        payment.status = 'review'
    elif status in {'FAILED', 'CANCELED', 'EXPIRED', 'INPROGRESS', 'PENDING'}:
        if payment.is_paid or payment.status == 'review':
            return True
        payment.status = status
    else:
        return False
    payment.platega_transaction_id = external_id
    payment.callback_payload = payload
    await db.commit()
    return True
