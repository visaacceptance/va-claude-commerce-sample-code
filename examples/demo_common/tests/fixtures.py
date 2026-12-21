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

"""Shared fixtures; a vertical conftest star-imports them and defines ``main``, ``make_storefront``,
``extra_public_routes``, ``cart_product``, ``relevance_probe``, and, where the vertical has them,
``showcase_stamps``."""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from commerce_common.skills import SkillRegistry
from demo_common import SESSION_HEADER
from shopping_agent import ShoppingSessionContext, ShoppingSessionState
from shopping_agent.executor import ShoppingToolExecutor


def start_shopper(client: TestClient, user_id: str = "demo-user") -> dict[str, str]:
    """Returns the headers of a new storefront session for ``user_id``."""
    token = client.post("/api/session", json={"user_id": user_id}).json()["session_id"]
    return {SESSION_HEADER: token}


def session_record(main, headers: dict[str, str]):
    """Returns the host's session record behind ``headers``."""
    return main.host.sessions.require(headers[SESSION_HEADER])


@pytest.fixture
def client(main) -> TestClient:
    return TestClient(main.app, base_url="http://localhost")


@pytest.fixture
def shopper(main, client):
    """Returns ``start(*product_ids, user_id=...)``, the headers of a new session that has seen those products."""

    def start(*seen: str, user_id: str = "demo-user") -> dict[str, str]:
        headers = start_shopper(client, user_id)
        record = session_record(main, headers)
        record.state.remember_products([main.backend.product(pid) for pid in seen])
        main.host.sessions.save(record)
        return headers

    return start


@pytest.fixture
def backend(make_storefront):
    return make_storefront()


@pytest.fixture
def session() -> ShoppingSessionContext:
    return ShoppingSessionContext(session_id="s-1", user_id="demo-user")


@pytest.fixture
def other_session() -> ShoppingSessionContext:
    return ShoppingSessionContext(session_id="s-2", user_id="demo-user-2")


@pytest.fixture
def state() -> ShoppingSessionState:
    return ShoppingSessionState()


@pytest.fixture
def make_executor(main, backend, state):
    """Returns a builder for the deployment's executor over ``backend`` and ``state`` for a session."""

    def build(session: ShoppingSessionContext) -> ShoppingToolExecutor:
        return ShoppingToolExecutor(
            backend=backend,
            config=main.agent.config,
            skills=SkillRegistry([]),
            session=session,
            state=state,
            extensions=list(main.agent.extra_presentation_tools),
        )

    return build


@pytest.fixture
def executor(make_executor, session) -> ShoppingToolExecutor:
    return make_executor(session)


@pytest.fixture(scope="session")
def showcase_stamps() -> set[str]:
    """Returns the search-time stamps a showcase product may carry beyond its catalog record."""
    return set()


_PRODUCT_LITERAL = re.compile(
    r"^const\s+\w+:\s*Product\s*=\s*(\{.*?\n\});", re.MULTILINE | re.DOTALL
)
_KEY = re.compile(r"(^|[{,])(\s*)([A-Za-z_]\w*)\s*:", re.MULTILINE)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


def showcase_products(example_root: Path) -> list[dict]:
    """Returns the product literals in the storefront's ``showcase-fixtures.ts`` as dicts."""
    source = (example_root / "storefront-web" / "lib" / "showcase-fixtures.ts").read_text(
        encoding="utf-8"
    )
    literals = _PRODUCT_LITERAL.findall(source)
    assert literals, "no `const X: Product = {...}` literals in showcase-fixtures.ts"
    return [_literal_to_dict(literal) for literal in literals]


def _literal_to_dict(literal: str) -> dict:
    """Returns a TypeScript object literal parsed as JSON after dropping comments and trailing commas."""
    code = "\n".join(line for line in literal.splitlines() if not line.lstrip().startswith("//"))
    return json.loads(_TRAILING_COMMA.sub(r"\1", _KEY.sub(r'\1\2"\3":', code)))
