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

import { AgentApi } from "web-shared";
import type { CartPayload, Product, ProductDetails } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const api = new AgentApi(API_URL, "/api");

export const UNREACHABLE =
  "Couldn't reach the retail API on port 8000. Start it with " +
  "`uvicorn retail.api.main:app --app-dir examples --port 8000` and try again.";

export async function fetchProducts(): Promise<Product[] | null> {
  const data = await api.get<{ products: Product[] }>("/products", { limit: "100" });
  return data?.products ?? null;
}

export function fetchProduct(productId: string): Promise<ProductDetails | null> {
  return api.get<ProductDetails>(`/products/${encodeURIComponent(productId)}`);
}

export async function addToCart(productId: string, quantity = 1): Promise<CartPayload | null> {
  const data = await api.post<{ cart: CartPayload }>("/cart/add", { product_id: productId, quantity });
  return data?.cart ?? null;
}

export interface CheckoutCaptureContext {
  captureContext: string;
  clientLibrary: string;
  clientLibraryIntegrity: string;
}

/** Starts a Unified Checkout session for the current cart; null on an empty cart or a
 * misconfigured integration (see examples/retail/.env.example). */
export async function fetchCheckoutCaptureContext(): Promise<CheckoutCaptureContext | null> {
  const data = await api.post<{
    capture_context: string;
    client_library: string;
    client_library_integrity: string;
  }>("/checkout/capture-context");
  if (!data) return null;
  return {
    captureContext: data.capture_context,
    clientLibrary: data.client_library,
    clientLibraryIntegrity: data.client_library_integrity,
  };
}

export interface CheckoutPaymentResult {
  ok: boolean;
  status: string;
  id: string;
  cart: CartPayload;
}

/** Takes the widget's completed transient token and runs the authorization server-side. */
export async function submitCheckoutPayment(transientTokenJwt: string): Promise<CheckoutPaymentResult | null> {
  return api.post<CheckoutPaymentResult>("/checkout/payments", { transient_token_jwt: transientTokenJwt });
}
