"""Windows playback endpoint and required-setup error."""

from dataclasses import dataclass


class SetupRequired(RuntimeError):
    pass


class RegistrationRequired(SetupRequired):
    """A supported endpoint needs per-device APO registration."""


@dataclass(frozen=True)
class DefaultEndpoint:
    id: str
    name: str
    rate: int
    channels: int
