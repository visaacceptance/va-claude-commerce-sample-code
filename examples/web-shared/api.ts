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

import type { AgentEvent, MemoryFact, Order } from "./protocol";

const SESSION_HEADER = "X-Session-Id";

/**
 * The client both roles' web apps use; the storefront's cart, orders, and memory reads live here
 * too. The session token travels only in the session header. Reads return null on any failure
 * so callers keep their last good state.
 */
export class AgentApi {
  session: string | null = null;
  readonly base: string;

  /** `root` is the API's URL; `prefix` the role's route prefix ("/api", "/api/merchant"). */
  constructor(
    readonly root: string,
    prefix: string,
  ) {
    this.base = `${root}${prefix}`;
  }

  /** Files the API serves by path ("/products/AR-1002.webp"). */
  assetUrl(path: string | null | undefined): string | null {
    if (!path) return null;
    return path.startsWith("/") ? `${this.root}${path}` : path;
  }

  headers(json = false): Record<string, string> {
    const headers: Record<string, string> = {};
    if (this.session) headers[SESSION_HEADER] = this.session;
    if (json) headers["Content-Type"] = "application/json";
    return headers;
  }

  async get<T>(path: string, params?: Record<string, string>): Promise<T | null> {
    const query = params && Object.keys(params).length ? `?${new URLSearchParams(params)}` : "";
    return this.request<T>(`${path}${query}`, { headers: this.headers() });
  }

  async post<T>(path: string, body?: unknown): Promise<T | null> {
    return this.send<T>("POST", path, body);
  }

  async patch<T>(path: string, body: unknown): Promise<T | null> {
    return this.send<T>("PATCH", path, body);
  }

  async delete<T>(path: string, body?: unknown): Promise<T | null> {
    return this.send<T>("DELETE", path, body);
  }

  private async send<T>(method: string, path: string, body?: unknown): Promise<T | null> {
    return this.request<T>(path, {
      method,
      headers: this.headers(body !== undefined),
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  private async request<T>(path: string, init: RequestInit): Promise<T | null> {
    try {
      const response = await fetch(`${this.base}${path}`, init);
      if (!response.ok) return null;
      return (await response.json()) as T;
    } catch {
      return null;
    }
  }

  /** A storefront passes its profile as `{ user_id }` and gets the shopper's name back; a merchant session names its operator. */
  async startSession(body?: Record<string, unknown>): Promise<{ sessionId: string; operator?: string; shopper?: { name: string; tier?: string } } | null> {
    const data = await this.post<{ session_id: string; operator?: string; name?: string | null; tier?: string | null }>("/session", body);
    if (!data?.session_id) return null;
    const shopper = data.name ? { name: data.name, tier: data.tier ?? undefined } : undefined;
    return { sessionId: data.session_id, operator: data.operator, shopper };
  }

  async fetchMemory(): Promise<MemoryFact[] | null> {
    const data = await this.get<{ facts?: MemoryFact[] }>("/memory");
    return data ? (data.facts ?? []) : null;
  }

  /** The corrected fact, or null when the store refused the value. */
  async editMemoryFact(key: string, value: string): Promise<MemoryFact | null> {
    const data = await this.patch<{ fact: MemoryFact }>("/memory", { key, value });
    return data?.fact ?? null;
  }

  async forgetMemoryFact(key: string): Promise<boolean> {
    return (await this.delete<{ ok: boolean }>("/memory", { key })) !== null;
  }

  /** The bag as the vertical's API shapes it (lines, count, subtotal, plus its own extras). */
  async fetchCart<T>(): Promise<T | null> {
    return this.get<T>("/cart");
  }

  /** The signed-in customer's orders, newest first. */
  async fetchOrders(): Promise<Order[] | null> {
    const data = await this.get<{ orders: Order[] }>("/orders");
    return data?.orders ?? null;
  }

  /** Throws when the request itself fails. */
  async *chatStream(message: string): AsyncGenerator<AgentEvent> {
    const response = await fetch(`${this.base}/chat`, {
      method: "POST",
      headers: this.headers(true),
      body: JSON.stringify({ message }),
    });
    if (!response.ok || !response.body) throw new Error(`chat request failed: ${response.status}`);
    yield* readEventStream(response.body);
  }
}

const MAX_BUFFER_BYTES = 1000000;
const MAX_LINES_PER_CHUNK = 10;

interface SseState {
  buffer: string;
  eventType: string | null;
}

async function* readEventStream(body: ReadableStream<Uint8Array>): AsyncGenerator<AgentEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const state: SseState = { buffer: "", eventType: null };
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    state.buffer += decoder.decode(value, { stream: true });
    if (state.buffer.length > MAX_BUFFER_BYTES) throw new Error("SSE buffer exceeded limit");
    yield* drainLines(state);
  }
}

/**
 * Consumes every complete line in the buffer, yielding the events they complete.
 *
 * The number of iterations is bounded by MAX_LINES_PER_CHUNK so that a large
 * server response (whose size is indirectly driven by the user message sent in
 * chatStream) cannot cause an unbounded loop in a single synchronous call.
 * Any lines that remain after the limit are left in the buffer and will be
 * processed on the next drainLines call (i.e. after the next reader.read()
 * tick), keeping back-pressure intact rather than crashing the stream.
 */
function* drainLines(state: SseState): Generator<AgentEvent> {
  let lineCount = 0;
  let newline = state.buffer.indexOf("\n");
  while (newline >= 0 && lineCount < MAX_LINES_PER_CHUNK) {
    lineCount++;
    const line = state.buffer.slice(0, newline).trimEnd();
    state.buffer = state.buffer.slice(newline + 1);
    const event = parseLine(line, state);
    if (event) yield event;
    newline = state.buffer.indexOf("\n");
  }
  // If more complete lines remain we hit the per-chunk guard. Leave them in
  // the buffer so the next read() tick can process them instead of throwing.
  if (newline >= 0) {
    console.warn(
      `SSE chunk contained more than ${MAX_LINES_PER_CHUNK} lines; ` +
        `${state.buffer.split("\n").length - 1} lines deferred to next read tick.`,
    );
  }
}


function parseLine(line: string, state: SseState): AgentEvent | null {
  if (line.startsWith("event: ")) {
    state.eventType = line.slice(7).trim();
  } else if (line.startsWith("data: ") && state.eventType) {
    try {
      return { type: state.eventType, data: JSON.parse(line.slice(6)) } as AgentEvent;
    } catch {
      // A malformed frame is dropped; the stream continues.
    }
  } else if (line === "") {
    state.eventType = null;
  }
  return null;
}
