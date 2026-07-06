"""SQS consumer that drives the two-phase SP-API client-secret rotation.

Amazon's rotation is an asynchronous conversation over one SQS queue:

  Phase 1  APPLICATION_OAUTH_CLIENT_SECRET_EXPIRY  -> we call rotateApplicationClientSecret
  Phase 2  APPLICATION_OAUTH_CLIENT_NEW_SECRET     -> we stage, verify, and promote the new secret

Both notification types land on the same queue and are dispatched here by type.
The handler returns partial-batch failures so only the messages that failed are
retried; a message that keeps failing lands in the DLQ, whose alarm pages a human.
"""

import json
from typing import Any

import boto3

import secrets_manager
from common_layer import notifications
from common_layer.credentials import Credentials
from common_layer.errors import SecretVerificationError, UnknownNotificationError
from common_layer.http_client import build_client
from common_layer.logging_setup import configure_logger
from common_layer.lwa import NOTIFICATIONS_SCOPE, ROTATION_SCOPE, fetch_grantless_token
from common_layer.sqs_types import (
    SQSBatchItemFailure,
    SQSBatchResponse,
    SQSEvent,
    SQSRecord,
)
from config import Settings
from sp_api import request_client_secret_rotation

logger = configure_logger()

# Reused across warm invocations rather than rebuilt per event.
_secrets_client = boto3.client("secretsmanager")


def lambda_handler(event: SQSEvent, context: Any) -> SQSBatchResponse:
    settings = Settings.from_env()
    failures: list[SQSBatchItemFailure] = []
    for record in event.get("Records", []):
        try:
            process_record(record, settings)
        except Exception:
            # No secret material is logged — see process_record for why.
            logger.exception("Failed to process messageId=%s", record.get("messageId"))
            failures.append(SQSBatchItemFailure(itemIdentifier=record["messageId"]))
    return SQSBatchResponse(batchItemFailures=failures)


def process_record(record: SQSRecord, settings: Settings) -> None:
    """Dispatch one notification to its phase handler.

    Owns the SQS/JSON mechanics only; the rotation logic lives in the phase
    handlers. We log the id and type but never the body: a NEW_SECRET body
    carries the freshly rotated client secret, which must not reach CloudWatch.
    """
    body = json.loads(record["body"])
    kind = notifications.notification_type(body)
    logger.info("Processing messageId=%s notificationType=%s", record["messageId"], kind)

    if kind == notifications.EXPIRY:
        handle_expiry(settings)
    elif kind == notifications.NEW_SECRET:
        handle_new_secret(body, settings)
    else:
        raise UnknownNotificationError(f"Unhandled notificationType {kind!r}")


def handle_expiry(settings: Settings) -> None:
    """Phase 1: the secret is nearing expiry — ask Amazon to rotate it.

    Idempotent: if a rotation is already in flight (an AWSPENDING version exists),
    a redelivered expiry notification is ignored so we never rotate twice.
    """
    if secrets_manager.has_pending_version(_secrets_client, settings.secret_name):
        logger.info("Rotation already in flight (AWSPENDING exists); skipping rotate request")
        return

    credentials = secrets_manager.get_current_credentials(_secrets_client, settings.secret_name)
    with build_client() as http:
        access_token = fetch_grantless_token(
            http=http,
            token_url=settings.lwa_token_url,
            client_id=credentials.client_id,
            client_secret=credentials.client_secret,
            scope=ROTATION_SCOPE,
        )
        request_client_secret_rotation(
            http=http,
            base_url=settings.sp_api_base_url,
            access_token=access_token,
        )
    logger.info("Requested client-secret rotation; awaiting NEW_SECRET notification")


def handle_new_secret(body: dict[str, Any], settings: Settings) -> None:
    """Phase 2: Amazon delivered the new secret — stage it, verify it, then promote it.

    Consumers keep reading the old (still-valid) AWSCURRENT secret until the new
    one is proven to work, so there is no outage window.
    """
    new_secret = notifications.extract_new_client_secret(body)
    current = secrets_manager.get_current_credentials(_secrets_client, settings.secret_name)
    rotated = current.with_client_secret(new_secret)

    secrets_manager.stage_pending_credentials(_secrets_client, settings.secret_name, rotated)
    verify_credentials(rotated, settings)
    secrets_manager.promote_pending_to_current(_secrets_client, settings.secret_name)
    logger.info("Verified and promoted the new client secret to AWSCURRENT")


def verify_credentials(credentials: Credentials, settings: Settings) -> None:
    """Prove the rotated secret works by exchanging it for a grantless token.

    On failure, AWSCURRENT is left pointing at the old (still-valid) secret and a
    SecretVerificationError is raised, so the message is retried and ultimately
    routed to the DLQ for a human — an unverified secret is never promoted.
    """
    try:
        with build_client() as http:
            fetch_grantless_token(
                http=http,
                token_url=settings.lwa_token_url,
                client_id=credentials.client_id,
                client_secret=credentials.client_secret,
                scope=NOTIFICATIONS_SCOPE,
            )
    except Exception as exc:
        raise SecretVerificationError(
            "Rotated client secret failed verification; leaving AWSCURRENT unchanged"
        ) from exc
