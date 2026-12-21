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

"""Routes and gates every vertical honors; each test_contract.py star-imports it."""

import asyncio
import re
from collections.abc import Iterable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel

from demo_common import SESSION_HEADER
from demo_common.storefront_fixtures import load_catalog, load_json
from demo_common.tests.fixtures import showcase_products, start_shopper
from shopping_agent import SearchFilters, ShoppingSessionContext

IDENTITY_FIELDS = {"user_id", "session_id", "merchant_id", "operator"}
STOREFRONT_PUBLIC = {
    "/api/session",
    "/api/products",
    "/api/products/{product_id:path}",
    "/api/health",
}


# -- fixtures ------------------------------------------------------------------------


@pytest.fixture
def seeded_shopper(client):
    """Returns shopper headers over a freshly reseeded memory; reseeds again afterwards."""
    client.post("/api/reset", json={"clear_memory": True}, headers=start_shopper(client))
    yield start_shopper(client)
    client.post("/api/reset", json={"clear_memory": True}, headers=start_shopper(client))


def _routes(app: FastAPI) -> list[Any]:
    """Every ``/api/`` path operation with its effective path, methods, and dependant.

    FastAPI 0.137 stopped copying an included router's operations into ``app.routes``;
    ``iter_route_contexts`` walks the nested shape, and older releases keep the flat one.
    """
    try:
        from fastapi.routing import iter_route_contexts
    except ImportError:  # FastAPI < 0.137
        routes: Iterable[Any] = app.routes
    else:
        routes = iter_route_contexts(app.routes)
    return [
        r
        for r in routes
        if isinstance(getattr(r, "original_route", r), APIRoute) and r.path.startswith("/api/")
    ]


def _dependency_of(route: Any):
    """The route's session dependency: the last one declared (a route-level hook such as
    the ticketing example's before_turn precedes it), or None on a public route."""
    calls = [dep.call for dep in route.dependant.dependencies]
    return calls[-1] if calls else None


def _resolver(current_session: Any):
    """The callable behind a role's ``CurrentSession`` annotation."""
    return current_session.__metadata__[0].dependency


def _declared_fields(route: Any) -> set[str]:
    dependant = route.dependant
    declared = {param.name for param in (*dependant.query_params, *dependant.path_params)}
    for body in dependant.body_params:
        annotation = body.field_info.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            declared |= set(annotation.model_fields)
        else:
            declared.add(body.name)
    return declared


# -- identity ------------------------------------------------------------------------


def test_no_route_reads_identity_from_the_request(main):
    for route in _routes(main.app):
        if not route.path.endswith("/session"):
            assert not (_declared_fields(route) & IDENTITY_FIELDS), route.path


def test_public_route_sets_are_closed_and_each_role_has_its_own_token_store(
    main, extra_public_routes
):
    routes = _routes(main.app)
    storefront = [r for r in routes if not r.path.startswith("/api/merchant")]
    assert {r.path for r in storefront if _dependency_of(r) is None} == (
        STOREFRONT_PUBLIC | extra_public_routes
    )
    resolver = _resolver(main.host.CurrentSession)
    assert all(_dependency_of(r) is resolver for r in storefront if _dependency_of(r))


def test_every_scoped_route_refuses_a_missing_or_unknown_token(main, client):
    made_up = {SESSION_HEADER: "not-a-token"}
    for route in _routes(main.app):
        if _dependency_of(route) is None:
            continue
        path = re.sub(r"\{[^}]+\}", "x", route.path)
        for method in route.methods:
            assert client.request(method, path, json={}).status_code == 401, (method, path)
            assert client.request(method, path, json={}, headers=made_up).status_code == 401


def test_storefront_session_binds_the_profile_and_reset_reissues_it(main, client):
    started = client.post("/api/session", json={"user_id": "demo-user-2"}).json()
    assert started["user_id"] == "demo-user-2" and started["name"]
    assert main.host.sessions.require(started["session_id"]).user_id == "demo-user-2"
    assert client.post("/api/session", json={}).json()["user_id"] == "demo-user"
    assert (
        client.post("/api/session").json()["user_id"] == "demo-user"
    )  # the storefront sends no body
    assert client.post("/api/session", json={"user_id": ""}).status_code == 422

    mine, theirs = start_shopper(client), start_shopper(client, "demo-user-2")
    assert client.post("/api/reset", json={}, headers=theirs).status_code == 200
    fresh = client.post("/api/reset", json={}, headers=mine).json()["session_id"]
    assert client.get("/api/cart", headers=mine).status_code == 401
    assert main.host.sessions.require(fresh).user_id == "demo-user"


# -- host hardening --------------------------------------------------------------------


def test_non_loopback_host_names_are_rejected_before_any_route(main):
    for host, status in (
        ("http://localhost", 200),
        ("http://127.0.0.1", 200),
        ("http://evil.example.com", 400),
        ("http://testserver", 400),
        ("http://localhost.evil.example", 400),
    ):
        assert TestClient(main.app, base_url=host).get("/api/health").status_code == status, host


def test_json_body_without_a_content_type_is_not_parsed(client):
    # A cross-site "simple request" cannot set a JSON Content-Type.
    shopper = start_shopper(client)
    body = b'{"key": "x", "value": "y"}'
    assert client.request("PATCH", "/api/memory", content=body).status_code == 401
    assert client.request("PATCH", "/api/memory", content=body, headers=shopper).status_code == 422
    text = shopper | {"Content-Type": "text/plain"}
    assert client.request("PATCH", "/api/memory", content=body, headers=text).status_code == 422


def test_health_names_the_store_and_the_model(main, client):
    storefront = client.get("/api/health").json()
    assert storefront["store"] == main.backend.store_name
    assert storefront["products"] == len(main.backend.products)
    assert storefront["model"] == main.agent.config.model


# -- memory --------------------------------------------------------------------------


def _facts(main, user_id: str = "demo-user") -> dict:
    return {fact.key: fact for fact in asyncio.run(main.host.memory_store.get_facts(user_id))}


def test_memory_routes_carry_the_key_in_the_body(main):
    routes = [r for r in _routes(main.app) if r.path.endswith("/memory")]
    assert {(m, r.path) for r in routes for m in r.methods} == {
        ("GET", "/api/memory"),
        ("PATCH", "/api/memory"),
        ("DELETE", "/api/memory"),
    }
    assert not any(r.dependant.path_params or r.dependant.query_params for r in routes)


def test_seed_file_matches_what_a_fresh_shopper_sees(main, client, seeded_shopper):
    seed = load_json(main.DATA_DIR, "memory-seed.json")
    listed = client.get("/api/memory", headers=seeded_shopper).json()["facts"]
    assert {fact["key"] for fact in listed} == {fact["key"] for fact in seed["demo-user"]}
    assert all(fact["updated_at"] for fact in listed)
    assert (
        client.get("/api/memory", headers=start_shopper(client, "demo-user-2")).json()["facts"]
        == []
    )


def test_delete_and_edit_touch_exactly_one_fact_of_the_callers_own(main, client, seeded_shopper):
    key, *rest = sorted(_facts(main))
    stranger = start_shopper(client, "demo-user-2")
    assert (
        client.request("DELETE", "/api/memory", json={"key": key}, headers=stranger).status_code
        == 404
    )
    assert (
        client.patch("/api/memory", json={"key": key, "value": "x"}, headers=stranger).status_code
        == 404
    )

    edited = client.patch(
        "/api/memory", json={"key": key, "value": "corrected"}, headers=seeded_shopper
    )
    assert edited.status_code == 200
    assert _facts(main)[key].value == "corrected"
    rejected = client.patch(
        "/api/memory",
        json={"key": key, "value": "card on file 4000 1234 5678 9010"},
        headers=seeded_shopper,
    )
    assert rejected.status_code == 400 and "4000" not in rejected.text
    assert _facts(main)[key].value == "corrected"

    deleted = client.request("DELETE", "/api/memory", json={"key": key}, headers=seeded_shopper)
    assert deleted.json() == {"ok": True, "deleted": key}
    assert set(_facts(main)) == set(rest)
    assert (
        client.request(
            "DELETE", "/api/memory", json={"key": key}, headers=seeded_shopper
        ).status_code
        == 404
    )


def test_purge_deletes_everything_and_clear_memory_reseeds(main, client, seeded_shopper):
    assert (
        client.post("/api/reset", json={"purge_memory": True}, headers=seeded_shopper).status_code
        == 200
    )
    assert _facts(main) == {}
    assert asyncio.run(main.host.memory_store.purge_generation("demo-user")) >= 1
    client.post("/api/reset", json={"clear_memory": True}, headers=start_shopper(client))
    assert _facts(main)


# -- storefront backend --------------------------------------------------------------


async def test_orders_are_newest_first_per_user_and_resolve_case_insensitively(
    backend, session, other_session
):
    orders = await backend.get_orders(session)
    assert orders and [order.placed_at for order in orders] == sorted(
        (o.placed_at for o in orders), reverse=True
    )
    found = await backend.get_order(session, orders[0].order_id.lower())
    assert found is not None and found.order_id == orders[0].order_id
    assert await backend.get_order(other_session, orders[0].order_id) is None


async def test_unknown_users_get_a_guest_profile(backend, session):
    known = await backend.get_preferences(session)
    assert known.user_id == session.user_id and known.display_name not in (None, "Guest")
    stranger = ShoppingSessionContext(session_id="s-9", user_id="someone-new")
    assert (await backend.get_preferences(stranger)).display_name == "Guest"


async def test_cart_lines_belong_to_the_session(backend, session, other_session, cart_product):
    await backend.add_to_cart(session, cart_product, 1)
    assert (await backend.add_to_cart(session, cart_product, 2)).item_count == 3
    assert (await backend.get_cart(other_session)).item_count == 0
    assert (await backend.update_cart_item(session, cart_product, 1)).item_count == 1
    assert (await backend.remove_from_cart(session, cart_product)).items == []


async def test_a_non_relevance_sort_keeps_only_relevant_matches(backend, session, relevance_probe):
    query, sort, hero, faint = relevance_probe
    results = await backend.search_products(session, query, SearchFilters(sort=sort), limit=6)
    ids = [product.product_id for product in results]
    assert ids and ids[0] == hero, ids
    assert set(ids).isdisjoint(faint), ids


# -- showcase fixtures ---------------------------------------------------------------


def test_showcase_products_are_catalog_records_plus_the_backends_stamps(main, showcase_stamps):
    # The catalog as the backends load it: a family record's options are derived there.
    _, listings, variants = load_catalog(main.DATA_DIR)
    records = {
        product_id: product.model_dump(mode="json", exclude_unset=True)
        for product_id, product in (listings | variants).items()
    }
    for fixture in showcase_products(main.DATA_DIR.parent):
        record = records[fixture["product_id"]]
        pairs = [(key, value, record) for key, value in fixture.items() if key != "attributes"]
        pairs += [
            (key, value, record.get("attributes", {}))
            for key, value in fixture.get("attributes", {}).items()
        ]
        for key, value, source in pairs:
            if key in showcase_stamps and key not in source:
                continue
            assert source.get(key) == value, (fixture["product_id"], key)


# -- presentation extensions ---------------------------------------------------------


def test_presentation_extensions_advertise_their_payload_models(main):
    extensions = list(main.agent.extra_presentation_tools)
    for extension in extensions:
        model_schema = extension.payload_model.model_json_schema()
        advertised = extension.input_schema["properties"]
        assert extension.input_schema.get("additionalProperties") is False, extension.name
        assert set(advertised) == set(model_schema["properties"]), extension.name
        assert sorted(extension.input_schema.get("required", [])) == sorted(
            model_schema.get("required", [])
        ), extension.name
        for name, field_schema in model_schema["properties"].items():
            if "maxItems" in field_schema:
                assert advertised[name].get("maxItems") == field_schema["maxItems"], (
                    extension.name,
                    name,
                )
