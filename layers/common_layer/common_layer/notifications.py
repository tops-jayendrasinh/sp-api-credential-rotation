"""SP-API application-credentials notification parsing.

Amazon delivers two notification types to the subscribed SQS queue during a
rotation. Each SQS message body is a JSON envelope of the shape:

    {
      "notificationType": "APPLICATION_OAUTH_CLIENT_NEW_SECRET",
      "payload": {
        "applicationOAuthClientNewSecret": {
          "clientId": "...",
          "newClientSecret": "...",
          "newClientSecretExpiryTime": "...",
          "oldClientSecretExpiryTime": "..."
        }
      }
    }

The accessors below read that envelope defensively — Amazon owns the schema, so we
validate the fields we depend on and raise a clear error rather than trusting the
shape blindly.
"""

from collections.abc import Mapping
from typing import Any, Final

from common_layer.errors import UnknownNotificationError

# Sent ahead of the 180-day deadline: our trigger to call rotateApplicationClientSecret.
EXPIRY: Final = "APPLICATION_OAUTH_CLIENT_SECRET_EXPIRY"
# Sent by Amazon after a rotation, carrying the freshly generated secret.
NEW_SECRET: Final = "APPLICATION_OAUTH_CLIENT_NEW_SECRET"


def notification_type(body: Mapping[str, Any]) -> str:
    """Return the envelope's `notificationType`, or raise if it is absent."""
    value = body.get("notificationType")
    if not isinstance(value, str):
        raise UnknownNotificationError("Notification body is missing 'notificationType'")
    return value


def extract_new_client_secret(body: Mapping[str, Any]) -> str:
    """Pull the freshly rotated client secret out of a NEW_SECRET notification.

    Raises UnknownNotificationError if the expected `newClientSecret` field is
    missing or empty.
    """
    payload = body.get("payload")
    details = (
        payload.get("applicationOAuthClientNewSecret") if isinstance(payload, Mapping) else None
    )
    secret = details.get("newClientSecret") if isinstance(details, Mapping) else None
    if not isinstance(secret, str) or not secret:
        raise UnknownNotificationError(
            "APPLICATION_OAUTH_CLIENT_NEW_SECRET payload did not contain a 'newClientSecret'"
        )
    return secret
