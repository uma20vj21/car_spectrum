"""Identities for legacy audio capture and file playback."""

from dataclasses import dataclass


@dataclass(frozen=True)
class OutputDevice:
    id: int
    name: str
    channels: int = 2
    endpoint_id: str | None = None


@dataclass(frozen=True)
class AudioSource:
    id: str | int
    name: str
    kind: str = "loopback"
    channels: int = 2
    endpoint_id: str | None = None
