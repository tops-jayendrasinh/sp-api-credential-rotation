"""SP-API application-management calls."""

from typing import Final

import httpx

from common_layer.errors import ClientSecretRotationApiError

_CLIENT_SECRET_PATH: Final = "/applications/2023-11-30/clientSecret"


def request_client_secret_rotation(
    *,
    http: httpx.Client,
    base_url: str,
    access_token: str,
) -> None:
    """Ask Amazon to rotate this application's LWA client secret.

    The new secret is not returned here: Amazon generates it asynchronously and
    delivers it in an APPLICATION_OAUTH_CLIENT_NEW_SECRET notification to the
    subscribed SQS queue. `access_token` must carry the rotation scope (see
    lwa.ROTATION_SCOPE). Raises ClientSecretRotationApiError on failure.
    """
    response = http.post(
        f"{base_url}{_CLIENT_SECRET_PATH}",
        headers={"x-amz-access-token": access_token},
    )
    if response.status_code not in (httpx.codes.OK, httpx.codes.NO_CONTENT):
        raise ClientSecretRotationApiError(
            f"rotateApplicationClientSecret failed: {response.status_code} {response.text}"
        )
