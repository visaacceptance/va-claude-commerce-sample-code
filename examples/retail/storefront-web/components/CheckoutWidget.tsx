// Copyright 2026 Visa, Inc.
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

import { useEffect, useRef, useState } from "react";
import { fetchCheckoutCaptureContext, submitCheckoutPayment } from "@/lib/api";
import type { CheckoutPaymentResult } from "@/lib/api";

// Injected by the script the capture context's clientLibrary field names; not typed by
// CyberSource. Confirmed against the CyberSource docs (JavaScript API Reference, v1) —
// this v1 endpoint's widget exposes `window.VAS`, not the older Flex-based `window.Accept`.
declare global {
  interface Window {
    VAS?: {
      UnifiedCheckout: (captureContext: string) => Promise<UnifiedCheckoutClient>;
    };
  }
}

interface UnifiedCheckoutClient {
  createCheckout: (options?: { autoProcessing?: boolean }) => Promise<Checkout>;
  destroy: () => void;
}

interface Checkout {
  // A transient token JWT with autoProcessing: false (our case — the server, not the
  // widget, runs the authorization); a completed payment result JWT otherwise.
  mount: (target: string | { paymentSelection: string; paymentScreen?: string }) => Promise<string>;
  destroy: () => void;
}

interface CaptureContext {
  captureContext: string;
  clientLibrary: string;
  clientLibraryIntegrity: string;
}

type Stage = "loading" | "ready" | "submitting" | "declined" | "error";

const CONTAINER_ID = "uc-payment-selection";

/**
 * Mounts Unified Checkout in place, under the cart lines — the panel shows this the moment
 * the cart holds anything, instead of a "Check out" button that only reveals it on a
 * click. `onDone` fires once on an authorized payment. The caller should remount this (a
 * `key` keyed to the cart's amount) whenever the cart changes while it's showing, since a
 * mounted capture context's amount is fixed for its own lifetime.
 */
export default function CheckoutWidget({ onDone }: { onDone: (result: CheckoutPaymentResult) => void }) {
  const [stage, setStage] = useState<Stage>("loading");
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void run();
  }, []);

  async function run(): Promise<void> {
    const context = await fetchCheckoutCaptureContext();
    if (!context) {
      setStage("error");
      return;
    }
    await mountWidget(context);
  }

  function retry(): void {
    started.current = false;
    setStage("loading");
    void run();
  }

  function mountWidget(context: CaptureContext): Promise<void> {
    return new Promise((resolve) => {
      const script = document.createElement("script");
      script.src = context.clientLibrary;
      script.integrity = context.clientLibraryIntegrity;
      script.crossOrigin = "anonymous";
      script.async = true;
      script.onerror = () => {
        setStage("error");
        resolve();
      };
      let client: UnifiedCheckoutClient | null = null;
      let checkout: Checkout | null = null;
      script.onload = async () => {
        try {
          client = await window.VAS!.UnifiedCheckout(context.captureContext);
          // Our capture context has no completeMandate, so this is already the inferred
          // default — explicit because it's the one thing this flow depends on:
          // mount() then hands back a transient token, not a completed payment.
          checkout = await client.createCheckout({ autoProcessing: false });
          setStage("ready");
          const transientToken = await checkout.mount(`#${CONTAINER_ID}`);
          // Tear down now, before any further stage change re-renders (and could unmount)
          // the container div the widget just filled with its own iframes — React's
          // reconciliation must never find that div's children changed out from under it.
          checkout.destroy();
          client.destroy();
          checkout = null;
          client = null;
          setStage("submitting");
          const result = await submitCheckoutPayment(transientToken);
          if (!result) setStage("error");
          else if (result.ok) onDone(result);
          else setStage("declined");
        } catch (error) {
          console.error("Unified Checkout failed", error);
          setStage("error");
        } finally {
          checkout?.destroy();
          client?.destroy();
        }
        resolve();
      };
      document.head.appendChild(script);
    });
  }

  const widgetVisible = stage === "loading" || stage === "ready" || stage === "submitting";

  return (
    <div className="flex flex-col gap-2">
      {stage === "error" ? (
        <p className="text-[13px] text-(--ink-soft)">
          Something went wrong starting checkout.{" "}
          <button onClick={retry} className="underline">
            Try again
          </button>
          .
        </p>
      ) : null}
      {stage === "declined" ? (
        <p className="text-[13px] text-(--ink-soft)">
          That payment method was declined.{" "}
          <button onClick={retry} className="underline">
            Try again
          </button>
          .
        </p>
      ) : null}

      {widgetVisible ? (
        <>
          {stage === "loading" ? <p className="text-[13px] text-(--ink-soft)">Loading checkout…</p> : null}
          {stage === "submitting" ? <p className="text-[13px] text-(--ink-soft)">Finishing up…</p> : null}
          <div id={CONTAINER_ID} className="min-h-[120px]" />
        </>
      ) : null}
    </div>
  );
}
