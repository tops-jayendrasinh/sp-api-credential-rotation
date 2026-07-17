"""The SP-API credentials set — a pure value object with no I/O."""

import json
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Credentials:
    """The SP-API / Login-with-Amazon credentials stored in Secrets Manager.

    Only `client_secret` is rotated by this service. `client_id` and
    `refresh_token` are carried through every rotation unchanged — the refresh
    token is bound to the client id, not the secret, so rotating the secret never
    invalidates it.
    """

    client_id: str
    client_secret: str
    refresh_token: str

    @classmethod
    def from_json(cls, raw: str) -> "Credentials":
        """Parse the JSON string held in a Secrets Manager secret version.

        Raises ValueError if any of the three required keys is absent, so a
        malformed secret fails loudly at the boundary rather than deep in the
        rotation flow.
        """
        data = json.loads(raw)
        try:
            return cls(
                client_id=data["client_id"],
                client_secret=data["client_secret"],
                refresh_token=data["refresh_token"],
            )
        except (KeyError, TypeError) as exc:
            raise ValueError(
                "Secret JSON must contain 'client_id', 'client_secret' and 'refresh_token'"
            ) from exc

    def to_json(self) -> str:
        return json.dumps(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
            }
        )

    def with_client_secret(self, client_secret: str) -> "Credentials":
        """Return a copy carrying a newly rotated client secret."""
        return replace(self, client_secret=client_secret)
