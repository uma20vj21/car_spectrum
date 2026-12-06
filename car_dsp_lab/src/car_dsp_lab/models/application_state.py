"""Mutable data shared by the application controllers."""

import queue
from dataclasses import dataclass, field

from car_dsp_lab.audio.file_player import Player
from car_dsp_lab.models.sound_presets import Settings


@dataclass
class ApplicationState:
    settings: Settings = field(default_factory=Settings)
    player: Player = field(default_factory=Player)
    source_path: str | None = None
    source_duration: float = 12.0
    original: object = None
    effect: object = None
    live: object = None
    last_live: object = None
    events: queue.Queue = field(default_factory=queue.Queue)
    busy: bool = False
    hydrating: bool = False
    pending_apply: object = None
    preview_dirty: bool = False
    reference: bool = False
