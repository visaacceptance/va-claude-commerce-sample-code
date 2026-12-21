# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
#
# Modifications Copyright 2026 Visa, Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#
# See the License for the specific language governing permissions and
# limitations under the License.

"""Host code the storefront examples share: the app and its middleware, the session
store, and the storefront routes (in ``storefront_fixtures``, the helpers the mock
backends call). A vertical's ``api/`` package constructs its backends, agents, and
configs, mounts these, and adds only its own routes. This module exports what the
verticals and their tests import; the fixture helpers are imported from their own
modules."""

from .host import REPO_ROOT, host_approval_default, load_demo_env, spawn_background
from .memory import MemorySeeder
from .sessions import (
    SESSION_HEADER,
    SessionConflictError,
    SessionRecord,
    SessionStore,
    UnknownSessionError,
    session_dependency,
)
from .storefront import CartAddRequest, StorefrontHost, build_storefront_host

__all__ = [
    "REPO_ROOT",
    "SESSION_HEADER",
    "CartAddRequest",
    "MemorySeeder",
    "SessionConflictError",
    "SessionRecord",
    "SessionStore",
    "StorefrontHost",
    "UnknownSessionError",
    "build_storefront_host",
    "host_approval_default",
    "load_demo_env",
    "session_dependency",
    "spawn_background",
]
