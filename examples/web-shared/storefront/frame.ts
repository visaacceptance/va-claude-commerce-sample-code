// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0
//
// Modifications Copyright 2026 Visa, Inc.
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
//
// See the License for the specific language governing permissions and
// limitations under the License.

"use client";

import { createContext, useContext } from "react";
import type { AgentTurn } from "../turn";

/**
 * What everything inside `StoreShell` reads instead of taking props: the conversation, the
 * assistant's name, `ask` (send a message and bring the conversation into view), and
 * `openPanel`/`closePanel` (the bag drawer below `xl`; a no-op from `xl` on, where it is
 * always docked open). The default lets a bag panel or home block render outside the frame,
 * as `/showcase` does.
 */
export interface StoreFrame {
  chat: AgentTurn | null;
  assistantName: string;
  ask: (message: string) => void;
  openPanel: () => void;
  closePanel: () => void;
}

export const FrameContext = createContext<StoreFrame>({
  chat: null,
  assistantName: "ACME Assistant",
  ask: () => {},
  openPanel: () => {},
  closePanel: () => {},
});

export function useStoreFrame(): StoreFrame {
  return useContext(FrameContext);
}
