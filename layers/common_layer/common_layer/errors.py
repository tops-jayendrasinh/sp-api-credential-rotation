"""Domain exceptions for the rotation service.

These wrap lower-level failures (HTTP, boto3, JSON) so callers handle rotation
problems by intent rather than by third-party exception type.
"""


class CredentialRotationError(Exception):
    """Base class for every error raised by the client-secret rotation service."""


class ConfigurationError(CredentialRotationError):
    """A required environment variable is missing or invalid."""


class LWATokenError(CredentialRotationError):
    """Login with Amazon refused to issue an access token for the supplied credentials."""


class ClientSecretRotationApiError(CredentialRotationError):
    """The SP-API rotateApplicationClientSecret call failed."""


class SecretStagingError(CredentialRotationError):
    """A Secrets Manager staging operation could not find the version it expected."""


class SecretVerificationError(CredentialRotationError):
    """A newly rotated client secret failed its post-rotation validation."""


class UnknownNotificationError(CredentialRotationError):
    """An SP-API notification arrived whose type or shape this service does not handle."""
