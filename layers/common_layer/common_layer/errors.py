"""Domain exceptions for the rotation service.

These wrap lower-level failures (HTTP, boto3, JSON) so callers handle rotation
problems by intent rather than by third-party exception type.
"""


class CredentialsRotationError(Exception):
    """Base class for every error raised by the client-secret rotation service."""


class ConfigurationError(CredentialsRotationError):
    """A required environment variable is missing or invalid."""


class LWATokenError(CredentialsRotationError):
    """Login with Amazon refused to issue an access token for the supplied credentials."""


class ClientSecretRotationApiError(CredentialsRotationError):
    """The SP-API rotateApplicationClientSecret call failed."""


class SecretStagingError(CredentialsRotationError):
    """A Secrets Manager staging operation could not find the version it expected."""


class SecretVerificationError(CredentialsRotationError):
    """A newly rotated client secret failed its post-rotation validation."""


class UnknownNotificationError(CredentialsRotationError):
    """An SP-API notification arrived whose type or shape this service does not handle."""
