"""One-time bootstrap: create and seed the SP-API credentials secret.

The stack references the secret by name and never owns its value, so the secret
must exist before the first deploy. Run this once per environment:

    uv run python scripts/bootstrap_secret.py \
        --stage prod --region us-east-1 \
        --client-id amzn1.application-oa2-client.xxx \
        --client-secret amzn1.oa2-cs.v1.xxx \
        --refresh-token 'Atzr|...'

Re-run with --update to overwrite the value of an existing secret.
"""

import argparse
import sys
from pathlib import Path

import boto3

# The layer package is not on the path when running this script locally; add it
# so `common_layer` imports resolve.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "layers" / "common_layer"))

from common_layer.credentials import Credentials  # noqa: E402


def secret_name_for_stage(stage: str) -> str:
    return f"sp-api/{stage}/lwa-credentials"


def bootstrap_secret(
    *,
    region: str,
    secret_name: str,
    credentials: Credentials,
    update: bool,
) -> None:
    """Create the secret, or overwrite its value when `update` is set.

    Raises SystemExit if the secret already exists and `update` was not passed,
    so an accidental re-run never silently clobbers a live secret.
    """
    client = boto3.client("secretsmanager", region_name=region)
    try:
        client.create_secret(Name=secret_name, SecretString=credentials.to_json())
        print(f"Created secret {secret_name!r}")
    except client.exceptions.ResourceExistsException:
        if not update:
            raise SystemExit(
                f"Secret {secret_name!r} already exists. "
                f"Re-run with --update to overwrite its value."
            ) from None
        client.put_secret_value(SecretId=secret_name, SecretString=credentials.to_json())
        print(f"Updated the value of existing secret {secret_name!r}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, help="Deployment stage, e.g. dev or prod")
    parser.add_argument("--region", default="us-east-1", help="AWS region (default: us-east-1)")
    parser.add_argument(
        "--secret-name",
        help="Override the derived name (default: sp-api/{stage}/lwa-credentials)",
    )
    parser.add_argument("--client-id", required=True, help="LWA application client id")
    parser.add_argument("--client-secret", required=True, help="LWA application client secret")
    parser.add_argument("--refresh-token", required=True, help="SP-API refresh token")
    parser.add_argument(
        "--update",
        action="store_true",
        help="Overwrite the value if the secret already exists",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    secret_name = args.secret_name or secret_name_for_stage(args.stage)
    credentials = Credentials(
        client_id=args.client_id,
        client_secret=args.client_secret,
        refresh_token=args.refresh_token,
    )
    bootstrap_secret(
        region=args.region,
        secret_name=secret_name,
        credentials=credentials,
        update=args.update,
    )


if __name__ == "__main__":
    main()
