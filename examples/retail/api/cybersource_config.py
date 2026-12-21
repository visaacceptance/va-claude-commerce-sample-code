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

"""CyberSource SDK configuration for the retail example's Unified Checkout integration:
JWT authentication with a P12 certificate, read from ``examples/retail/.env`` (see
``.env.example`` for the variables and where the ``.p12`` file goes)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from CyberSource.logging.log_configuration import LogConfiguration


class CyberSourceNotConfigured(Exception):
    """Raised when a required CyberSource credential is missing from the environment."""


# Tags every payment this app sends with clientReferenceInformation.applicationName, so a
# later CyberSource Transaction Search (mock_merchant.py) can tell our own checkout's
# authorizations apart from other integrations sharing this sandbox merchant id.
APPLICATION_NAME = "acme-retail-storefront"


def unwrap(result: Any) -> Any:
    """This SDK build's methods sometimes return ``(data, status, headers)`` despite
    setting ``_return_http_data_only=True`` internally; take ``data`` either way.
    Confirmed on ``generate_unified_checkout_v1_capture_context``, ``create_payment``,
    and ``TransactionDetailsApi.get_transaction``."""
    return result[0] if isinstance(result, tuple) else result


def build_cybersource_config(example_root: Path) -> dict:
    """The CyberSource Python SDK's configuration dict. ``example_root`` is
    ``examples/retail``, the directory ``.env`` and the P12 keys directory live in."""
    merchant_id = os.environ.get("CYBS_MERCHANT_ID")
    key_file_name = os.environ.get("CYBS_P12_KEY_FILE_NAME")
    key_password = os.environ.get("CYBS_P12_KEY_PASSWORD")
    if not (merchant_id and key_file_name and key_password):
        raise CyberSourceNotConfigured(
            "Set CYBS_MERCHANT_ID, CYBS_P12_KEY_FILE_NAME, and CYBS_P12_KEY_PASSWORD in "
            "examples/retail/.env (see .env.example) before using checkout."
        )
    keys_directory = Path(os.environ.get("CYBS_P12_KEYS_DIRECTORY", "keys"))
    if not keys_directory.is_absolute():
        keys_directory = example_root / keys_directory
    # The SDK's own MerchantConfiguration.validate_merchant_details logs this dict by
    # round-tripping it through json.dumps then ast.literal_eval; with enable_log left at
    # its False default, a real Python bool (isSDK, required below) serializes to JSON's
    # `true`, which ast.literal_eval rejects as invalid Python syntax and raises. Enabling
    # logging routes the same values through str() first, avoiding the crash.
    log_config = LogConfiguration()
    log_config.set_enable_log(True)
    log_config.set_log_directory(str(example_root / "logs"))
    log_config.set_log_file_name("cybersource")
    log_config.set_enable_masking(True)
    # Matches the reference sample's Configuration.py: its WARNING default silently drops
    # the SDK's auth/config diagnostics (merchant id used, key file resolution), leaving
    # the file empty.
    log_config.set_log_level(os.environ.get("CYBS_LOG_LEVEL", "Debug"))
    return {
        "authentication_type": "JWT",
        "merchantid": merchant_id,
        "run_environment": os.environ.get("CYBS_RUN_ENVIRONMENT", "apitest.cybersource.com"),
        "keys_directory": str(keys_directory),
        "key_file_name": key_file_name,
        "key_password": key_password,
        "key_alias": os.environ.get("CYBS_P12_KEY_ALIAS") or merchant_id,
        "isSDK": True,
        "log_config": log_config,
    }


def target_origin() -> str:
    return os.environ.get("CYBS_UC_TARGET_ORIGIN", "https://localhost:3000")
