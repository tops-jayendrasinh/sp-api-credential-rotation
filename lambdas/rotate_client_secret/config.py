"""Runtime configuration, resolved from environment variables."""

import os
from dataclasses import dataclass

from common_layer.errors import ConfigurationError

# North America SP-API host. Override SP_API_BASE_URL for eu/fe deployments.
DEFAULT_SP_API_BASE_URL = "https://sellingpartnerapi-na.amazon.com"
DEFAULT_LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigurationError(f"Required environment variable {name!r} is not set")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    """Resolved configuration for one Lambda invocation.

    Built via `from_env()` inside the handler rather than at import time: a
    missing variable then fails that invocation with a clear error instead of
    breaking module import.
    """

    secret_name: str
    sp_api_base_url: str
    lwa_token_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            secret_name=_require("SECRET_NAME"),
            sp_api_base_url=os.environ.get("SP_API_BASE_URL", DEFAULT_SP_API_BASE_URL),
            lwa_token_url=os.environ.get("LWA_TOKEN_URL", DEFAULT_LWA_TOKEN_URL),
        )
