"""One-time (per environment) subscription of this app's rotation notifications.

Registers the stack's SQS queue as an SP-API notification destination and
subscribes the two client-secret rotation notification types to it. Run once
after the stack is deployed (the queue ARN comes from the stack's output):

    uv run python scripts/subscribe_notifications.py \
        --stage prod --region us-east-1 \
        --queue-arn arn:aws:sqs:us-east-1:123456789012:sp-api-credentials-rotation-...

Idempotent and self-correcting: re-running ensures the CURRENT queue is
subscribed even if the queue's ARN changed. A stale destination pointing at an
old ARN is left in place (inert) rather than deleted.
"""

import argparse
import sys
from pathlib import Path

import boto3
import httpx

# The layer package is not on the path when running this script locally; add it
# so `common_layer` imports resolve.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "layers" / "common_layer"))

from common_layer.credentials import Credentials  # noqa: E402
from common_layer.http_client import build_client  # noqa: E402
from common_layer.lwa import NOTIFICATIONS_SCOPE, fetch_grantless_token  # noqa: E402
from common_layer.notifications import EXPIRY, NEW_SECRET  # noqa: E402

DEFAULT_SP_API_BASE_URL = "https://sellingpartnerapi-na.amazon.com"
DEFAULT_LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
# The notification payload schema version for the APPLICATION_OAUTH_* types.
DEFAULT_PAYLOAD_VERSION = "1.0"


def _auth(token: str) -> dict[str, str]:
    return {"x-amz-access-token": token}


def read_credentials(region: str, secret_name: str) -> Credentials:
    client = boto3.client("secretsmanager", region_name=region)
    response = client.get_secret_value(SecretId=secret_name, VersionStage="AWSCURRENT")
    return Credentials.from_json(response["SecretString"])


def find_destination_id(
    http: httpx.Client, base_url: str, token: str, queue_arn: str
) -> str | None:
    """Return the id of an existing destination bound to `queue_arn`, or None."""
    response = http.get(f"{base_url}/notifications/v1/destinations", headers=_auth(token))
    response.raise_for_status()
    for destination in response.json().get("payload", []):
        arn = destination.get("resource", {}).get("sqs", {}).get("arn")
        if arn == queue_arn:
            return destination["destinationId"]
    return None


def create_destination(
    http: httpx.Client, base_url: str, token: str, queue_arn: str, name: str
) -> str:
    response = http.post(
        f"{base_url}/notifications/v1/destinations",
        headers=_auth(token),
        json={"name": name, "resourceSpecification": {"sqs": {"arn": queue_arn}}},
    )
    response.raise_for_status()
    return response.json()["payload"]["destinationId"]


def subscription_targets_destination(
    http: httpx.Client, base_url: str, token: str, notification_type: str, destination_id: str
) -> bool:
    """True if `notification_type` is already subscribed to `destination_id`."""
    response = http.get(
        f"{base_url}/notifications/v1/subscriptions/{notification_type}",
        headers=_auth(token),
    )
    if response.status_code == httpx.codes.NOT_FOUND:
        return False
    response.raise_for_status()
    return response.json().get("payload", {}).get("destinationId") == destination_id


def create_subscription(
    http: httpx.Client,
    base_url: str,
    token: str,
    notification_type: str,
    destination_id: str,
    payload_version: str,
) -> None:
    response = http.post(
        f"{base_url}/notifications/v1/subscriptions/{notification_type}",
        headers=_auth(token),
        json={"payloadVersion": payload_version, "destinationId": destination_id},
    )
    response.raise_for_status()


def subscribe(args: argparse.Namespace) -> None:
    secret_name = args.secret_name or f"sp-api/{args.stage}/lwa-credentials"
    credentials = read_credentials(args.region, secret_name)

    with build_client() as http:
        token = fetch_grantless_token(
            http=http,
            token_url=args.lwa_token_url,
            client_id=credentials.client_id,
            client_secret=credentials.client_secret,
            scope=NOTIFICATIONS_SCOPE,
        )

        destination_id = find_destination_id(http, args.sp_api_base_url, token, args.queue_arn)
        if destination_id is None:
            destination_id = create_destination(
                http, args.sp_api_base_url, token, args.queue_arn, args.destination_name
            )
            print(f"Created destination {destination_id} for {args.queue_arn}")
        else:
            print(f"Reusing existing destination {destination_id} for {args.queue_arn}")

        for notification_type in (EXPIRY, NEW_SECRET):
            if subscription_targets_destination(
                http, args.sp_api_base_url, token, notification_type, destination_id
            ):
                print(f"Subscription for {notification_type} already present")
            else:
                create_subscription(
                    http,
                    args.sp_api_base_url,
                    token,
                    notification_type,
                    destination_id,
                    args.payload_version,
                )
                print(f"Subscribed {notification_type}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, help="Deployment stage, e.g. dev or prod")
    parser.add_argument("--region", default="us-east-1", help="AWS region (default: us-east-1)")
    parser.add_argument("--queue-arn", required=True, help="ARN of the stack's notification queue")
    parser.add_argument(
        "--secret-name",
        help="Override the derived name (default: sp-api/{stage}/lwa-credentials)",
    )
    parser.add_argument("--sp-api-base-url", default=DEFAULT_SP_API_BASE_URL)
    parser.add_argument("--lwa-token-url", default=DEFAULT_LWA_TOKEN_URL)
    parser.add_argument("--payload-version", default=DEFAULT_PAYLOAD_VERSION)
    parser.add_argument(
        "--destination-name",
        default="sp-api-credentials-rotation",
        help="Human-readable name for the SP-API destination",
    )
    return parser.parse_args()


def main() -> None:
    subscribe(parse_args())


if __name__ == "__main__":
    main()
