# Copyright 2026 Visa, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#
# See the License for the specific language governing permissions and
# limitations under the License.

"""The retail example's CyberSource Unified Checkout routes: generate a capture context
for the storefront's own ``/checkout`` page, then take the widget's completed transient
token and run the authorization. Nothing here is reachable by the model — the storefront
calls these directly from ``/checkout``, outside the chat turn (``docs/backends.md``'s
"checkout is a route in your own app" case; ``checkout_handoff`` stays at its default).

Requests are built as plain dicts matching CyberSource's documented (camelCase) wire
shape and sent as a JSON string, not as SDK model instances: passing a
``GenerateUnifiedCheckoutV1CaptureContextRequest`` object directly, as the SDK's own
generated docstring example shows, hits a bug in this SDK build's developer-id tracker
(``sdk_tracker.insert_developer_id_tracker``), which calls ``str.replace`` on the request
body and assumes it already is a string. Confirmed against the live sandbox.

Route parameters below are annotated with a dependency built at call time (``CurrentSession``
is a closure variable, not a module global), so this module evaluates its annotations
eagerly, like ``demo_common/storefront.py`` — no ``from __future__ import annotations``.
"""

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import CyberSource
import jwt
from CyberSource.rest import ApiException
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from demo_common.storefront import StorefrontHost
from shopping_agent import Cart, Order, OrderItem, OrderStatus

from .cybersource_config import (
    APPLICATION_NAME,
    CyberSourceNotConfigured,
    build_cybersource_config,
    target_origin,
    unwrap,
)
from .mock_retail import MockRetail

logger = logging.getLogger(__name__)

# ACME retail is US-only in this demo; a deployment with other markets would source these
# from the request instead of a constant.
_ALLOWED_CARD_NETWORKS = ["VISA", "MASTERCARD", "AMEX", "DISCOVER"]
# GOOGLEPAY, not GPAY — CyberSource's documented allowedPaymentTypes value.
_ALLOWED_PAYMENT_TYPES = ["PANENTRY", "GOOGLEPAY", "PAZE"]
_COUNTRY = "US"
_LOCALE = "en_US"

# paymentAccountInformation.card.type codes for the networks this checkout allows; falls
# back to the raw code for anything else CyberSource returns.
_CARD_BRANDS = {"001": "Visa", "002": "Mastercard", "003": "American Express", "004": "Discover"}


class PaymentRequest(BaseModel):
    transient_token_jwt: str


def _decode_capture_context(capture_context: str) -> tuple[str, str]:
    """The widget's script src and its integrity hash, both carried inside the capture
    context's own claims (``ctx[0].data``). Decoded without verifying the signature: this
    is our own response from CyberSource, not something a client sent us."""
    claims = jwt.decode(capture_context, options={"verify_signature": False})
    data = claims["ctx"][0]["data"]
    return data["clientLibrary"], data["clientLibraryIntegrity"]


def _describe_payment(result: Any, cart: Cart) -> str:
    """A note for the next chat turn (``docs/backends.md``'s "queue an app event" step):
    the CyberSource order id and telemetry a customer might ask about next. Never the PAN —
    ``payment_account_information.card`` carries only the brand code and last four digits."""
    parts = [
        f"Customer completed checkout via Unified Checkout: order {result.id} authorized "
        f"for {cart.subtotal:.2f} {cart.currency}."
    ]
    card = result.payment_account_information.card if result.payment_account_information else None
    if card and card.suffix:
        brand = _CARD_BRANDS.get(card.type, card.type or "card")
        parts.append(f"Paid with {brand} ending {card.suffix}.")
    processor = result.processor_information
    if processor and processor.approval_code:
        parts.append(f"Auth code {processor.approval_code}.")
    # Captured by the widget under the merchant's own Business Center billing/shipping
    # settings (this capture context requests neither explicitly), echoed back on the
    # payment response rather than something we asked for here.
    ship_to = result.order_information.ship_to if result.order_information else None
    if ship_to and ship_to.address1:
        name = f"{ship_to.firstname or ''} {ship_to.lastname or ''}".strip()
        parts.append(
            f"Shipping to {name}, {ship_to.address1}, {ship_to.locality}, "
            f"{ship_to.administrative_area} {ship_to.postal_code}."
        )
    return " ".join(parts)


def _order_from_payment(result: Any, cart: Cart) -> Order:
    """A real order record, in the shared ``Order`` shape the fixtures already use, so
    ``get_orders``/``get_order`` and the Orders tab see this the same way. No address
    fields here — ``Order`` carries none for any vertical; that detail lives only in the
    app-event note above."""
    return Order(
        order_id=result.id,
        status=OrderStatus.PROCESSING,
        # Aware, to match the fixture orders' "...Z" timestamps: orders_for's sort compares
        # placed_at across every order for the user, and a naive/aware mix raises there.
        placed_at=datetime.now(UTC),
        items=[
            OrderItem(
                product_id=item.product_id,
                title=item.title,
                quantity=item.quantity,
                price=item.price,
                option_values=item.option_values,
                variant_of=item.variant_of,
            )
            for item in cart.items
        ],
        total=cart.subtotal,
        currency=cart.currency,
    )


def create_checkout_router(
    host: StorefrontHost, backend: MockRetail, example_root: Path
) -> APIRouter:
    router = APIRouter()
    CurrentSession = host.CurrentSession

    def _config() -> dict:
        try:
            return build_cybersource_config(example_root)
        except CyberSourceNotConfigured as error:
            raise HTTPException(status_code=503, detail=str(error)) from None

    @router.post("/checkout/capture-context")
    async def capture_context(record: CurrentSession) -> dict:
        session = host.context(record)
        cart = await backend.get_cart(session)
        print(f"Generating capture context for cart: {cart}")
        if not cart.items:
            raise HTTPException(status_code=400, detail="Cart is empty")
        # Prefill from what the profile already has, so the widget asks for less. First name
        # and city come from the profile fields every vertical has; last name, email, and
        # phone are retail-only, so they live in the free-form preferences bag rather than a
        # UserPreferences field every other vertical would carry unused. Last name never
        # appears outside this billTo — the welcome page greets by first name only. The
        # customer can still edit any of these, same as any other prefilled checkout field.
        prefs = await backend.get_preferences(session)
        bill_to = {}
        if prefs.display_name:
            bill_to["firstName"] = prefs.display_name
        if last_name := prefs.preferences.get("last_name"):
            bill_to["lastName"] = last_name
        if prefs.default_location:
            bill_to["locality"] = prefs.default_location
        if email := prefs.preferences.get("email"):
            bill_to["email"] = email
        if phone := prefs.preferences.get("phone"):
            bill_to["phoneNumber"] = phone
        order_information: dict[str, Any] = {
            "amountDetails": {"totalAmount": f"{cart.subtotal:.2f}", "currency": cart.currency}
        }
        if bill_to:
            order_information["billTo"] = bill_to
        api_instance = CyberSource.UnifiedCheckoutV1CaptureContextApi(_config())
        request_body = json.dumps(
            {
                "targetOrigins": [target_origin()],
                "country": _COUNTRY,
                "locale": _LOCALE,
                "allowedCardNetworks": _ALLOWED_CARD_NETWORKS,
                "allowedPaymentTypes": _ALLOWED_PAYMENT_TYPES,
                "data": {"orderInformation": order_information},
            }
        )
        try:
            capture_context_jwt = unwrap(
                await asyncio.to_thread(
                    api_instance.generate_unified_checkout_v1_capture_context, request_body
                )
            )
        except ApiException:
            print(f"checkout: capture-context request failed")
            logger.exception("checkout: capture-context request failed")
            raise HTTPException(status_code=502, detail="Could not start checkout") from None
        client_library, client_library_integrity = _decode_capture_context(capture_context_jwt)
        return {
            "capture_context": capture_context_jwt,
            "client_library": client_library,
            "client_library_integrity": client_library_integrity,
        }

    @router.post("/checkout/payments")
    async def payments(request: PaymentRequest, record: CurrentSession) -> dict:
        session = host.context(record)
        cart = await backend.get_cart(session)
        if not cart.items:
            raise HTTPException(status_code=400, detail="Cart is empty")
        api_instance = CyberSource.PaymentsApi(_config())
        payment_body = json.dumps(
            {
                "clientReferenceInformation": {
                    "code": record.session_id,
                    "applicationName": APPLICATION_NAME,
                },
                "orderInformation": {
                    "amountDetails": {
                        "totalAmount": f"{cart.subtotal:.2f}",
                        "currency": cart.currency,
                    }
                },
                "tokenInformation": {"transientTokenJwt": request.transient_token_jwt},
            }
        )
        try:
            result = unwrap(await asyncio.to_thread(api_instance.create_payment, payment_body))
        except ApiException:
            logger.exception("checkout: payment request failed")
            raise HTTPException(status_code=502, detail="Payment could not be processed") from None
        ok = result.status == "AUTHORIZED"
        if ok:
            backend.add_order(record.user_id, _order_from_payment(result, cart))
            backend.reset_session(record.session_id)
            record.pending_app_events.append(_describe_payment(result, cart))
        return {
            "ok": ok,
            "status": result.status,
            "id": result.id,
            "cart": await host.cart_payload(record),
        }

    return router
