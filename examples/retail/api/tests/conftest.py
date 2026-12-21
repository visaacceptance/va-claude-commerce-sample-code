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

import pytest

from demo_common.tests.fixtures import *  # noqa: F403
from retail.api import main as main_module
from retail.api.mock_retail import MockRetail


@pytest.fixture(scope="session")
def main():
    return main_module


@pytest.fixture(scope="session")
def make_storefront():
    return MockRetail


@pytest.fixture(scope="session")
def extra_public_routes() -> set[str]:
    return set()


@pytest.fixture(scope="session")
def restockable_listing() -> str:
    return "AR-1601"


@pytest.fixture(scope="session")
def cart_product() -> str:
    return "AR-1301"


@pytest.fixture(scope="session")
def relevance_probe() -> tuple[str, str, str, set[str]]:
    """Returns (query, non-relevance sort, product that must lead, faint matches that must be cut)."""
    return ("sleeping bag camping", "rating", "AR-1203", {"AR-2003", "AR-1507"})


@pytest.fixture(scope="session")
def showcase_stamps() -> set[str]:
    return {"low_stock"}
