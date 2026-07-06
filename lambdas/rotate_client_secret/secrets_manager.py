"""Secrets Manager access for the staged rotation flow.

Uses the native staging labels so consumers never read an unverified secret:

    AWSCURRENT   what every consumer reads (the live secret)
    AWSPENDING   a rotated-but-not-yet-verified secret
    AWSPREVIOUS  the prior secret (Amazon keeps it valid for 7 days)

The flow is: stage the new secret as AWSPENDING, verify it, then promote it to
AWSCURRENT (which demotes the old one to AWSPREVIOUS).
"""

from typing import TYPE_CHECKING, Final

from common_layer.credentials import Credentials
from common_layer.errors import SecretStagingError

if TYPE_CHECKING:
    from mypy_boto3_secretsmanager import SecretsManagerClient

_PENDING: Final = "AWSPENDING"
_CURRENT: Final = "AWSCURRENT"


def get_current_credentials(client: "SecretsManagerClient", secret_name: str) -> Credentials:
    """Read the live (AWSCURRENT) credentials."""
    response = client.get_secret_value(SecretId=secret_name, VersionStage=_CURRENT)
    return Credentials.from_json(response["SecretString"])


def has_pending_version(client: "SecretsManagerClient", secret_name: str) -> bool:
    """Return True if a rotation is already in flight (an AWSPENDING version exists).

    Used to make the expiry handler idempotent: a redelivered expiry notification
    must not kick off a second rotation while the first is still awaiting its
    new-secret notification.
    """
    response = client.list_secret_version_ids(SecretId=secret_name, IncludeDeprecated=False)
    return any(
        _PENDING in version.get("VersionStages", []) for version in response.get("Versions", [])
    )


def stage_pending_credentials(
    client: "SecretsManagerClient",
    secret_name: str,
    credentials: Credentials,
) -> None:
    """Write `credentials` as a new AWSPENDING version, leaving AWSCURRENT untouched."""
    client.put_secret_value(
        SecretId=secret_name,
        SecretString=credentials.to_json(),
        VersionStages=[_PENDING],
    )


def promote_pending_to_current(client: "SecretsManagerClient", secret_name: str) -> None:
    """Promote the staged AWSPENDING version to AWSCURRENT.

    Secrets Manager atomically moves the label and demotes the old current
    version to AWSPREVIOUS. Raises SecretStagingError if there is no pending
    version to promote.
    """
    metadata = client.describe_secret(SecretId=secret_name)
    version_stages = metadata.get("VersionIdsToStages", {})
    pending_id = _version_id_for_stage(version_stages, _PENDING, secret_name)
    current_id = _version_id_for_stage(version_stages, _CURRENT, secret_name)
    client.update_secret_version_stage(
        SecretId=secret_name,
        VersionStage=_CURRENT,
        MoveToVersionId=pending_id,
        RemoveFromVersionId=current_id,
    )


def _version_id_for_stage(
    version_stages: dict[str, list[str]],
    stage: str,
    secret_name: str,
) -> str:
    for version_id, stages in version_stages.items():
        if stage in stages:
            return version_id
    raise SecretStagingError(f"Secret {secret_name!r} has no version labelled {stage}")
