"""Login with Amazon (LWA) grantless token exchange."""

from typing import Final

import httpx

from common_layer.errors import LWATokenError

# Scope that authorizes rotateApplicationClientSecret. Singular "credential" —
# LWA rejects the plural with invalid_scope.
ROTATION_SCOPE: Final = "sellingpartnerapi::client_credential:rotation"
# Grantless notifications scope. Authorizes the destination operations; notably it
# does NOT authorize createSubscription, which needs the role tied to the
# notification type. Used here to prove a rotated secret works (see
# verify_credentials) rather than to subscribe anything.
NOTIFICATIONS_SCOPE: Final = "sellingpartnerapi::notifications"


def fetch_grantless_token(
    *,
    http: httpx.Client,
    token_url: str,
    client_id: str,
    client_secret: str,
    scope: str,
) -> str:
    """Exchange LWA client credentials for a grantless access token.

    Grantless tokens authorize operations on the application itself (secret
    rotation, notification subscriptions) rather than on a selling account, so no
    refresh token is involved. A successful exchange also doubles as proof that
    `client_secret` is valid — which is exactly how post-rotation verification
    works. Raises LWATokenError on any non-success response or a missing token.
    """
    response = http.post(
        token_url,
        data={
            "grant_type": "client_credentials",
            "scope": scope,
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    if response.status_code != httpx.codes.OK:
        raise LWATokenError(
            f"LWA token request failed for scope {scope!r}: {response.status_code} {response.text}"
        )
    token = response.json().get("access_token")
    if not token:
        raise LWATokenError("LWA token response did not contain an 'access_token'")
    return token
