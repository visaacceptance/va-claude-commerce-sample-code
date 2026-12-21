// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
//
// Modifications Copyright 2026 Visa, Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//    http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
//
// See the License for the specific language governing permissions and
// limitations under the License.

"use client";

import type { AgentTurn, AssistantChatItem, UISegment } from "web-shared";
import { AskLink, BagPanel, formatMoney, optionValuesLabel, plural, RemoveLink, Stepper, TotalRow, useCatalogIndex, useStoreFrame } from "web-shared";
import type { CheckoutPaymentResult } from "@/lib/api";
import { fetchProducts } from "@/lib/api";
import { STORE_POLICY } from "@/lib/storePolicy";
import type { CartItem, CartPayload, CheckoutPayload, Product } from "@/lib/types";
import CheckoutWidget from "./CheckoutWidget";
import { DeliveryPromise, ProductImage, ProductTitle } from "./ProductTile";

/**
 * Reflects a completed CyberSource payment in the chat. If the model already showed a
 * "Ready to check out" card before the customer paid, patches that card in place. But the
 * panel's Unified Checkout widget shows the moment the cart holds anything, so a purchase
 * can complete with no such card ever having been rendered — in that case, inserts a fresh
 * one (`turn: -1`, a sentinel that never collides with a real turn number, which start at
 * 1) so the order confirmation is never silent. `chat.setItems` is the escape hatch
 * `AgentTurn` exposes for exactly this: a host-driven patch outside the normal event
 * stream, since a payment completing in the panel is not itself a chat turn.
 */
function recordCheckoutPaid(chat: AgentTurn | null, cart: CartPayload, orderId: string): void {
  if (!chat) return;
  chat.setItems((items) => {
    for (let i = items.length - 1; i >= 0; i--) {
      const item = items[i];
      if (item.kind !== "assistant") continue;
      let segIndex = -1;
      for (let j = item.segments.length - 1; j >= 0; j--) {
        const segment = item.segments[j];
        // A card already carrying a paid_order_id is a past purchase's confirmation, not
        // this one's pending "Ready to check out" — skip it so a second purchase in the
        // same conversation appends its own card instead of overwriting the first one.
        if (segment.type === "ui" && segment.block.component === "checkout" && !(segment.block.payload as CheckoutPayload).paid_order_id) {
          segIndex = j;
          break;
        }
      }
      if (segIndex < 0) continue;
      const segment = item.segments[segIndex] as UISegment;
      const payload = segment.block.payload as CheckoutPayload;
      const segments = [...item.segments];
      segments[segIndex] = {
        ...segment,
        block: { ...segment.block, payload: { ...payload, paid_order_id: orderId } },
      };
      const next = [...items];
      next[i] = { ...item, segments };
      return next;
    }
    const confirmation: AssistantChatItem = {
      kind: "assistant",
      turn: -1,
      segments: [
        {
          type: "ui",
          block: { component: "checkout", payload: { cart, paid_order_id: orderId } satisfies CheckoutPayload },
          slotKey: "checkout-confirmation",
          status: "final",
        },
      ],
      suggestions: [],
      pending: false,
      tools: [],
    };
    return [...items, confirmation];
  });
}

/** The policy says "over" the threshold, so a cart at exactly the threshold is not free. */
function FreeShippingMeter({ subtotal }: { subtotal: number }) {
  const threshold = STORE_POLICY.freeShippingThreshold;
  const free = subtotal > threshold;
  const remaining = threshold - subtotal;
  const pct = Math.min((subtotal / threshold) * 100, 100);
  return (
    <div data-free-shipping-meter className="mb-3">
      <div className={`text-[13px] ${free ? "font-semibold text-(--ok)" : "text-(--ink-2)"}`}>
        {free ? (
          <>Free shipping on this order ✓</>
        ) : remaining > 0 ? (
          <>
            <span className="font-bold text-(--ink)">{formatMoney(remaining)}</span> away from free shipping
          </>
        ) : (
          <>Anything more ships free</>
        )}
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-(--well)">
        <div className={`h-full rounded-full transition-[width] duration-500 ease-out ${free ? "bg-(--ok)" : "bg-(--accent)"}`} style={{ width: `${pct}%` }} />
      </div>
      {!free ? <div className="mt-1 text-[11.5px] text-(--ink-soft)">Standard shipping is free on orders over {formatMoney(threshold)}.</div> : null}
    </div>
  );
}

/** The listing behind a line; a variant's line borrows its family's brand and image. */
function asProduct(item: CartItem, catalog: Record<string, Product>): Product {
  const family = item.variant_of ? catalog[item.variant_of] : undefined;
  return (
    catalog[item.product_id] ?? {
      ...family,
      product_id: item.product_id,
      title: item.title,
      price: item.price,
      image_url: item.image_url ?? family?.image_url,
      options: undefined,
      option_values: item.option_values,
    }
  );
}

/** "the ACME Sleep Hybrid Mattress (queen)": what a message to the assistant calls a line. */
function lineName(item: CartItem): string {
  const chosen = optionValuesLabel(item);
  return chosen ? `${item.title} (${chosen})` : item.title;
}

/**
 * The docked cart. Quantity changes and "ask about this cart" are messages to the
 * assistant; checkout stays in the panel too — `CheckoutWidget` shows the moment the cart
 * holds anything, right under the total, instead of behind a "Check out" click. Keyed to
 * the cart's item count and subtotal so changing a quantity mid-checkout remounts it with
 * a fresh capture context rather than showing stale payment buttons for the old amount.
 */
export default function CartPanel({
  cart,
  onCartUpdate,
  showCheckout = true,
}: {
  cart: CartPayload | null;
  onCartUpdate: (cart: CartPayload) => void;
  /** False for /showcase's static fixture cart, which has no live API behind it and
   * shouldn't fire a real capture-context request just to preview the cart's styling. */
  showCheckout?: boolean;
}) {
  const { ask, chat } = useStoreFrame();
  const items = cart?.items ?? [];
  const count = cart?.item_count ?? 0;
  const catalog = useCatalogIndex(fetchProducts);

  return (
    <BagPanel
      title="Cart"
      count={plural(count, "item")}
      isEmpty={items.length === 0}
      empty={
        <>
          Nothing in the cart yet.
          <br />
          Ask ACME Assistant for anything in the store.
        </>
      }
      footer={
        <>
          {items.length ? <FreeShippingMeter subtotal={cart?.subtotal ?? 0} /> : null}
          <TotalRow label={count ? `Subtotal · ${plural(count, "item")}` : "Subtotal"} value={formatMoney(cart?.subtotal ?? 0, cart?.currency)} />
          {items.length && showCheckout ? (
            <div className="mt-3">
              <CheckoutWidget
                key={`${count}-${cart?.subtotal ?? 0}`}
                onDone={(result: CheckoutPaymentResult) => {
                  recordCheckoutPaid(chat, cart!, result.id);
                  onCartUpdate(result.cart);
                }}
              />
            </div>
          ) : null}
          {items.length ? (
            <div className="mt-2.5 flex justify-center">
              <AskLink label="Ask about this cart" prompt="Look over my cart: anything missing or worth swapping?" />
            </div>
          ) : null}
        </>
      }
    >
      <ul className="divide-y divide-(--line)">
        {items.map((item) => {
          const product = asProduct(item, catalog);
          return (
            <li key={item.product_id} className="ac-reveal flex gap-3 py-3 first:pt-0">
              <ProductImage product={product} className="h-16 w-16 shrink-0 rounded-[10px] !text-3xl" />
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    {product.brand ? <div className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-(--ink-soft)">{product.brand}</div> : null}
                    {/* A two-line clamp cuts long names in half. */}
                    <ProductTitle title={item.title} className="line-clamp-3 text-[13.5px] font-semibold leading-snug text-(--ink)" />
                    {optionValuesLabel(item) ? <div className="text-[11.5px] text-(--ink-soft)">{optionValuesLabel(item)}</div> : null}
                  </div>
                  <div className="shrink-0 text-right">
                    <div className="text-[14px] font-bold tabular-nums text-(--ink)">{formatMoney(item.line_total)}</div>
                    {item.quantity > 1 ? <div className="text-[11px] text-(--ink-soft)">{formatMoney(item.price)} each</div> : null}
                  </div>
                </div>
                <DeliveryPromise product={product} className="mt-0.5" />
                <div className="mt-2 flex items-center gap-2.5">
                  <Stepper
                    quantity={item.quantity}
                    itemTitle={lineName(item)}
                    onChange={(quantity) =>
                      ask(quantity < 1 ? `Remove the ${lineName(item)} from my cart.` : `Change the ${lineName(item)} quantity to ${quantity}.`)
                    }
                  />
                  <RemoveLink itemTitle={lineName(item)} onClick={() => ask(`Remove the ${lineName(item)} from my cart.`)} />
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </BagPanel>
  );
}
