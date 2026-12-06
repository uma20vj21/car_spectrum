"""Observed 9000MJ dot artwork with live spectrum, peaks and audio-driven timing."""

import base64
import json
import math
import zlib
from pathlib import Path

import numpy as np

from car_dsp_lab.models.dpx9000_opening import RETURN_WIPE_DURATION
from car_dsp_lab.models.reference_frame import FrameProfile
from car_dsp_lab.processing.dpx9000_atlas import AtlasMotion
from car_dsp_lab.processing.dpx9000_beams import CircleBeams
from car_dsp_lab.processing.dpx9000_beat import BeatClock
from car_dsp_lab.processing.dpx9000_bubbles import AquamarineBubbles, AquamarineWaves
from car_dsp_lab.processing.dpx9000_dragon import DragonFlow
from car_dsp_lab.processing.dpx9000_geometry import WHITE, room_boundaries, room_surfaces
from car_dsp_lab.processing.dpx9000_illusion import IllusionMotion
from car_dsp_lab.processing.dpx9000_motion import (
    BoundaryMotion,
    ContourMotion,
    HeartFlashMotion,
    HeldMotion,
)
from car_dsp_lab.processing.dpx9000_music import MusicalArt9000
from car_dsp_lab.processing.dpx9000_peak_hold import BANDS as PEAK_HOLD_BANDS
from car_dsp_lab.processing.dpx9000_peak_hold import PeakHoldRed, PeakHoldWhite
from car_dsp_lab.processing.dpx9000_spiders_net import SpidersNet

ASSETS = Path(__file__).resolve().parents[1] / "assets/dpx9000"
SILENCE_HOLD_SECONDS = 0.5
ROOM_PEAK_HOLD_SECONDS = 0.16
ROOM_RISE_ROWS_PER_SECOND = 60
ROOM_FALL_ROWS_PER_SECOND = 30
ROOM_BAR_RELEASE_SECONDS = 0.63
# Red wall height in rows for the shared, unclipped FFT strength. The
# usual listening range uses the steeper middle section.
_ROOM_RED_LEVELS = (0.0, 0.52, 1.08, 1.55, 2.30)
_ROOM_RED_ROWS = (0.0, 2.0, 13.0, 17.0, 19.0)
_ROOM_PLAYING_RISE = 100
_ROOM_PLAYING_FALL = 75


class DotSequence:
    """A bounded, immutable table of observed dot states, without movie audio."""

    def __init__(self, data):
        """Validate decoded dimensions before exposing frames to the renderer."""
        shape = tuple(data["shape"])
        if len(shape) != 3 or not 1 <= shape[0] <= 600 or shape[1:] not in ((32, 64), (24, 265)):
            raise ValueError("9000MJ演出の格子寸法が不正です。")
        self.fps = float(data["fps"])
        if not math.isfinite(self.fps) or not 1 <= self.fps <= 60:
            raise ValueError("9000MJ演出の周期が不正です。")
        expected = math.prod(shape)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(base64.b85decode(data["packed"]), expected + 1)
        if len(raw) != expected or not decoder.eof or decoder.unconsumed_tail:
            raise ValueError("9000MJ演出の点灯表が壊れています。")
        self.frames = np.frombuffer(raw, np.uint8).reshape(shape)
        if self.frames.max() > 3:
            raise ValueError("9000MJ演出の色データが不正です。")
        self.duration = len(self.frames) / self.fps

    def at(self, elapsed, *, loop=True):
        """Hold source frames between timestamp boundaries; never interpolate dots."""
        index = max(0, int(elapsed * self.fps + 1e-7))
        index = index % len(self.frames) if loop else min(len(self.frames) - 1, index)
        return self.frames[index]


class Patterns9000:
    """Keep independent red/white motifs and three coupled musical graphics."""

    def __init__(self, config):
        """Load point tables once; retain the approved four-dot eleven-bar geometry."""
        data = json.loads((ASSETS / "effects.json").read_text(encoding="utf-8"))
        if data.get("version") != 1:
            raise ValueError("9000MJ演出資産の版が不明です。")
        self.sequences = {name: DotSequence(value) for name, value in data["sequences"].items()}
        required = {f"{colour}_{i}" for colour in ("red", "white") for i in range(1, 11)}
        required |= {
            "drumming",
            "dynamics",
            "driving",
            "opening",
            "opening_upper",
            "source_tuner",
            "source_disc",
            "source_aux",
        }
        required |= {f"preset_{i}" for i in (0, 2, 3, 4, 5, 6, 7, 8, 9)}
        if set(self.sequences) != required:
            raise ValueError("9000MJの演出が不足しています。")
        revision = json.loads((ASSETS / "review_art.json").read_text(encoding="utf-8"))
        if revision.get("version") != 2:
            raise ValueError("9000MJ HD修正資産の版が異なります。")
        self.sequences.update(
            {name: DotSequence(value) for name, value in revision["sequences"].items()}
        )
        opening = json.loads((ASSETS / "opening.json").read_text(encoding="utf-8"))
        self.opening_center = DotSequence(opening["center"])
        self.opening_upper = DotSequence(opening["upper"])
        self.return_wipe = DotSequence(json.loads((ASSETS / "opening_return.json").read_text("utf-8")))
        if self.return_wipe.duration != RETURN_WIPE_DURATION:
            raise ValueError("起動後の斜線の長さが不正です。")
        batch = json.loads((ASSETS / "batch_art.json").read_text(encoding="utf-8"))
        if batch.get("version") != 1:
            raise ValueError("9000MJ一括修正資産の版が異なります。")
        self.sequences.update(
            {name: DotSequence(value) for name, value in batch["sequences"].items()}
        )
        peak_red = json.loads((ASSETS / "peak_hold_red.json").read_text(encoding="utf-8"))
        self.sequences["red_2"] = DotSequence(peak_red["cycle"])
        heart_flash = json.loads((ASSETS / "heart_flash.json").read_text(encoding="utf-8"))
        if heart_flash.get("version") != 1:
            raise ValueError("Heart Flash修正資産の版が異なります。")
        self.heart_entry = DotSequence(heart_flash["entry"])
        heart_normal = DotSequence(heart_flash["normal"])
        heart_right = heart_flash.get("right")
        self.sequences["red_3"] = self.sequences["white_3"] = heart_normal
        self.heart_started = 0.0
        aquarium = json.loads((ASSETS / "aquamarine.json").read_text(encoding="utf-8"))
        if aquarium.get("version") != 1:
            raise ValueError("Aquamarine修正資産の版が異なります。")
        self.sequences["red_5"] = DotSequence(aquarium["red_normal"])
        thunder = json.loads((ASSETS / "thunder.json").read_text(encoding="utf-8"))
        if thunder.get("version") != 2:
            raise ValueError("Thunderの点灯表の版が異なります。")
        for colour, bit, other_sites in (("red", 1, WHITE), ("white", 2, ~WHITE)):
            sequence = DotSequence(thunder[colour])
            if (
                sequence.frames.shape[1:] != WHITE.shape
                or (sequence.frames & (3 ^ bit)).any()
                or sequence.frames[:, other_sites].any()
            ):
                raise ValueError("Thunderの点灯表が赤白の格子を外れています。")
            self.sequences[f"{colour}_8"] = sequence
        quiet = DotSequence(thunder["white_quiet"])
        white = self.sequences["white_8"]
        if (
            quiet.frames.shape != white.frames.shape
            or quiet.fps != white.fps
            or ((quiet.frames & white.frames) != quiet.frames).any()
        ):
            raise ValueError("Thunderの無音時の点灯表が白の動きに合っていません。")
        self.thunder_quiet = HeldMotion(quiet)
        self.bubbles = AquamarineBubbles()
        self.spiders = SpidersNet()
        self.spiders_started = None
        self.atlas = AtlasMotion()
        self.music = MusicalArt9000()
        beams = json.loads((ASSETS / "circle_beams.json").read_text(encoding="utf-8"))
        if beams.get("version") != 2:
            raise ValueError("Circle Beamsの点灯表の版が異なります。")
        self.beams = CircleBeams(tuple(DotSequence(track) for track in beams["tracks"]))
        self.dragon = DragonFlow()
        self.peak_hold = PeakHoldWhite()
        self.room_dark = room_boundaries()
        self.room_surfaces = room_surfaces()
        self.cheetah_art = revision["header"]["cheetah"]
        self.cheetah_poses = [
            np.asarray([[v == "1" for v in row] for row in pose])
            for pose in self.cheetah_art["poses"]
        ]
        self.motion = {
            name: HeldMotion(seq) if name in ("red_8", "white_8") else BoundaryMotion(seq)
            for name, seq in self.sequences.items()
            if seq.frames.shape[1:] == (32, 64) and name not in ("red_2", "red_3", "white_3", "red_5")
        }
        self.motion["red_2"] = PeakHoldRed(self.sequences["red_2"], DotSequence(peak_red["crossing"]))
        self.motion["red_3"] = self.motion["white_3"] = HeartFlashMotion(
            heart_normal,
            DotSequence(heart_flash["first"]),
            DotSequence(heart_right) if heart_right is not None else None,
        )
        self.motion["red_5"] = AquamarineWaves()
        self.illusion = IllusionMotion(
            ASSETS / "illusion.json",
            self.sequences["red_4"].frames,
            self.sequences["white_4"].frames,
        )
        # Whole-ring point correspondences keep bubble seeds and thin contours
        # from disappearing halfway between fitted/source poses.
        self.motion["driving"] = ContourMotion(self.sequences["driving"])
        self.config = config
        self.frame = FrameProfile()
        self.peaks = np.zeros(11, float)
        self.hold = np.zeros(11, float)
        self.surface = None
        self.red_phase = self.white_phase = 0.0
        self.beat = BeatClock()
        self.beat_enabled = False
        self.beat_source = None
        # Animation time already gained or lost during beat sync.
        self.illusion_offset = self.heart_offset = self.driving_offset = 0.0
        self.active = False
        self.quiet_s = SILENCE_HOLD_SECONDS
        self.room_height = 0.0  # Rows above the floor, before rounding to the display grid.
        self.room_hold = 0.0  # Seconds left before the red surface can descend.
        yy, xx = np.indices((32, 64))
        self.stagger = (xx + yy) % 2 == 0
        self.empty = np.zeros((32, 64), np.float32)

    def configure_beat(self, enabled, source):
        """Apply a live preference and discard the old song's beat estimate."""
        if source != self.beat_source:
            self.spiders.reset_tempo()
        if enabled != self.beat_enabled or source != self.beat_source:
            self.beat.reset()
        self.beat_enabled, self.beat_source = enabled, source

    def start_heart(self, seconds):
        """Anchor normal motion at the end of the selection enlargement."""
        self.heart_started = seconds
        self.heart_offset = 0.0

    def start_spiders(self, seconds):
        """Anchor the fixed entrance or start a fresh independent white sweep."""
        self.spiders_started = seconds
        self.spiders.white_offset = 0.0

    def _advance_beat(self, levels, elapsed, audible):
        """Retain continuous animation time through beat locks and setting changes."""
        self.beat.advance(elapsed, levels, audible=audible)
        if not self.beat.period:
            return
        previous = self.red_phase - elapsed
        illusion_in = self.illusion.next_flash_in(previous + self.illusion_offset)
        self.illusion_offset += self.beat.step(elapsed, event_in=illusion_in) - elapsed
        heart_dt = min(elapsed, max(0.0, self.red_phase - self.heart_started))
        heart_position = max(0.0, previous - self.heart_started) + self.heart_offset
        heart_in = self.motion["red_3"].next_right_in(heart_position)
        self.heart_offset += self.beat.step(heart_dt, event_in=heart_in) - heart_dt
        self.driving_offset += self.beat.step(elapsed, accent=0.24) - elapsed

    def cheetah(self, age):
        """Run the observed left-facing poses in held steps across the header."""
        if "cheetah_upper" in self.sequences:
            sequence = self.sequences["cheetah_upper"]
            elapsed = float(age) - self.cheetah_art["traversal_delay_s"]
            if 0 <= elapsed < sequence.duration:
                return sequence.at(elapsed, loop=False)
            return np.zeros((24, 265), np.uint8)
        mask = np.zeros((24, 265), np.uint8)
        age = float(age) - self.cheetah_art["run_delay_s"]
        if age < 0:
            return mask
        step = int(age / (7 / 60))
        left = 212 - round(step * 16.5)
        pose = self.cheetah_poses[int(age * 30) % len(self.cheetah_poses)]
        start, stop = max(0, left), min(265, left + pose.shape[1])
        if start < stop:
            mask[:, start:stop] = pose[:, start - left : stop - left]
        return mask

    def entry_offset(self, age):
        """Translate text only once the cheetah passes its measured start mark."""
        if "left_edges" not in self.cheetah_art:
            return round(int(max(0, age - 0.80) / (7 / 60)) * 16.5)
        elapsed = float(age) - self.cheetah_art["traversal_delay_s"]
        if elapsed < 0:
            return 0
        edges = self.cheetah_art["left_edges"]
        index = min(len(edges) - 1, int(elapsed * 30 + 1e-7))
        return round(max(0, 212 - edges[index]) * 1.2)

    def bars(self, heights, *, peaks=True):
        """Draw four columns per band with one untouched column between neighbours."""
        mask = self.empty.copy()
        c = self.config
        baseline = c.bar_grid_y1 - 1
        for i, height in enumerate(heights):
            x = c.band_column(i)
            h = int(np.clip(height, 0, c.steps))
            mask[baseline - h : baseline, x : x + 4] = 1
            if peaks and self.peaks[i] > 0:
                y = baseline - math.ceil(self.peaks[i])
                if c.bar_grid_y0 <= y < baseline:
                    mask[y, x : x + 4] = 1
        return mask * self.stagger

    def advance(self, heights, targets, dt, *, surface=None, atlas_targets=None,
                atlas_motion_targets=None, dragon_targets=None, peak_hold_targets=None,
                peak_hold_selected=True, spiders_white_dt=None):
        """Keep real-time motif clocks and a held silence gate, not audio dimming."""
        elapsed = max(0.0, float(dt))
        dt = min(elapsed, 0.2)
        h = np.asarray(heights, float)
        rising = h >= self.peaks
        self.peaks[rising] = h[rising]
        self.hold[rising] = 0.45
        self.hold[~rising] = np.maximum(0, self.hold[~rising] - dt)
        falling = ~rising & (self.hold <= 0)
        self.peaks[falling] = np.maximum(h[falling], self.peaks[falling] - dt * 9)
        self.surface = None if surface is None else np.asarray(surface, float)
        if self.surface is not None and (
            self.surface.shape != (64,) or not np.isfinite(self.surface).all()
        ):
            raise ValueError("山形スペアナには有限の64列の高さが必要です。")
        if peak_hold_selected:
            if peak_hold_targets is None:
                # Display-only callers can provide existing surface or bar heights.
                profile = self.surface
                if profile is None:
                    profile = np.interp(np.arange(64), np.linspace(0, 63, len(h)), h)
                peak_hold_targets = profile.reshape(PEAK_HOLD_BANDS, -1).max(1) / self.config.steps
            self.peak_hold.advance(peak_hold_targets, elapsed)
        else:
            self.peak_hold.clear()
        t = np.asarray(targets, float)
        energy = float(np.max(t, initial=0))
        if energy > 0.01:
            self.active = True
            self.quiet_s = 0.0
        elif energy < 0.002:
            self.quiet_s += elapsed
            if self.quiet_s >= SILENCE_HOLD_SECONDS:
                self.active = False
        self.red_phase += elapsed
        self.white_phase += elapsed
        if self.beat_enabled:
            self._advance_beat(atlas_motion_targets, elapsed, energy >= 0.002)
        if atlas_targets is None:
            # Compatibility for display-only callers without PCM. The real
            # controller supplies the four bands from its shared FFT.
            hz = np.geomspace(self.config.freq_min, self.config.freq_max, len(t))
            atlas_targets = [
                t[(hz >= lo) & (hz < hi)].max(initial=0)
                for lo, hi in ((40, 180), (180, 600), (600, 2500), (2500, 12000))
            ]
        self.atlas.advance(atlas_targets if atlas_motion_targets is None else atlas_motion_targets, elapsed)
        self._advance_room(energy, elapsed, atlas_motion_targets)
        motion_bands = None
        if atlas_motion_targets is not None:
            # Keep onset differences in loud input after the normal meter saturates.
            motion_bands = (max(atlas_motion_targets[:2]), *atlas_motion_targets[2:])
        self.music.advance(atlas_targets, elapsed, drum_bands=motion_bands)
        self.beams.advance(atlas_targets if motion_bands is None else motion_bands, dt)
        self.dragon.advance(
            t, atlas_targets, elapsed,
            surface=dragon_targets if dragon_targets is not None
            else None if self.surface is None else self.surface / self.config.steps,
        )
        self.bubbles.advance(energy, elapsed, active=self.active)
        bass_detail = None
        if self.surface is not None:
            # Three adjacent bass columns on the existing 60 Hz–16 kHz spectrum.
            bass_detail = (
                self.surface[6] + 2 * self.surface[7] + self.surface[8]
            ) / (4 * self.config.steps)
        self.spiders.advance(atlas_motion_targets, elapsed, bass_detail=bass_detail)
        self.spiders.advance_white(
            atlas_motion_targets, elapsed, spiders_white_dt, audible=energy >= 0.002
        )

    def _advance_room(self, energy, elapsed, motion_bands):
        """Follow short level changes in the red wall and ease back to the lit floor."""
        full_height = len(self.room_surfaces) - 1
        rise = ROOM_RISE_ROWS_PER_SECOND
        fall = ROOM_FALL_ROWS_PER_SECOND
        rest = True
        if motion_bands is None:
            target = min(full_height, energy * self.config.steps)
        else:
            level = max(motion_bands)
            target = float(np.interp(level, _ROOM_RED_LEVELS, _ROOM_RED_ROWS))
            rest = level < 0.002
            rise = _ROOM_PLAYING_RISE
            if not rest:
                fall = _ROOM_PLAYING_FALL
        if target >= self.room_height:
            self.room_height = min(target, self.room_height + rise * elapsed)
            self.room_hold = ROOM_PEAK_HOLD_SECONDS
        else:
            held = min(self.room_hold, elapsed) if rest else 0.0
            self.room_hold -= held
            self.room_height = max(target, self.room_height - fall * (elapsed - held))

    def colour(self, colour, choice, elapsed, heights, frame_step, strength):
        """Select, scan, or extinguish one colour without changing the other."""
        if choice == 11:
            return self.empty
        index = int(elapsed / 4) % 10 if choice == 10 else choice
        if index == 0 and colour == "white":
            return self.atlas.render()
        if index == 6 and colour == "red":
            return self.spiders.red_at(frame_step)
        if index == 4 and colour == "white":
            # Existing bubbles remain visible in silence until their ascent
            # finishes; the shared audio gate only stops new births.
            return self.bubbles.render()
        if index == 8 and colour == "white":
            return self.beams.render()
        if index == 5:
            return self.dragon.render(2 if colour == "white" else 1)
        if index == 1 and colour == "white":
            return self.peak_hold.render()
        if index == 7:
            if colour == "red":
                return self.motion["red_8"].at(self.red_phase, 1)
            # Use the current spectrum so only the flashes disappear with the input.
            thunder = self.motion["white_8"] if strength > 0.01 else self.thunder_quiet
            return thunder.at(self.white_phase, 2)
        if index == 9 and colour == "white":
            return self.bars(heights, peaks=False)
        if not self.active and strength <= 0.01:
            return self.empty
        if index == 6 and colour == "white":
            selected = self.spiders_started is not None
            phase = elapsed - self.spiders_started if selected else self.white_phase
            return self.spiders.white_at(phase + self.spiders.white_offset, selected=selected)
        bit = 1 if colour == "red" else 2
        if index == 3:
            return self.illusion.at(self.red_phase + self.illusion_offset, bit)
        name = f"{colour}_{index + 1}"
        phase = self.red_phase if colour == "red" else self.white_phase
        if index == 2:
            phase = elapsed - self.heart_started + self.heart_offset
        mask = self.motion[name].at(phase, bit)
        if name == "red_10":
            mask = mask * ~self.room_dark
        return mask

    @staticmethod
    def white_choice(state, elapsed):
        """Resolve the white component for named, independent and scan modes."""
        return (
            (int(elapsed / 4) % 10 if state.white == 10 else state.white)
            if state.custom else state.analyzer
        )

    def render(self, state, elapsed, heights, frame_step, targets, *,
               white_bar_heights=None, white_bar_quiet_s=None):
        """Return distinct artwork for all thirteen factory identities."""
        selected_white = self.white_choice(state, elapsed)
        bar_heights = white_bar_heights if selected_white == 9 and white_bar_heights is not None else heights
        self.beams.select(selected_white == 8)
        selected_red = (
            (int(elapsed / 4) % 10 if state.red == 10 else state.red)
            if state.custom else state.analyzer
        )
        # Temporarily blanking both colours is an output switch, not a mode
        # replacement. Preserve its passage when either colour is re-enabled.
        if not (state.custom and selected_white == selected_red == 11):
            self.dragon.select(selected_white == 5 or selected_red == 5)
        if not state.custom and state.analyzer == 0:
            return self.atlas.red, self.atlas.render()
        if not state.custom and state.analyzer == 9:
            red = self.room_surfaces[round(self.room_height)]
            # Keep each white dot at normal brightness as the bar loses rows.
            quiet = self.quiet_s if white_bar_quiet_s is None else white_bar_quiet_s
            bar_limit = math.ceil(self.config.steps * max(0.0, 1.0 - quiet / ROOM_BAR_RELEASE_SECONDS))
            white = self.bars(np.minimum(bar_heights, bar_limit), peaks=False) if bar_limit else self.empty
            return red, white
        strength = float(np.max(targets, initial=0))
        if not state.custom and state.analyzer == 10:
            return self.music.drums()
        if not state.custom and state.analyzer == 11:
            return self.music.dynamics()
        if not state.custom and state.analyzer == 12:
            clock = (self.red_phase + self.white_phase) / 2 + self.driving_offset
            return self.motion["driving"].render(clock, strength)
        if (
            not state.custom
            and state.analyzer not in (0, 1, 4, 5, 7, 8)
            and not self.active
            and strength <= 0.01
        ):
            return self.empty, self.empty
        red = state.red if state.custom else state.analyzer
        white = state.white if state.custom else state.analyzer
        return (
            self.colour("red", red, elapsed, heights, frame_step, strength),
            self.colour("white", white, elapsed, bar_heights, frame_step, strength),
        )

    def eq_curve(self, gains, selected=None, *, pulse=False):
        """Draw the observed two-row, alternating red/white six-column marks.

        Nine EQ marks are wider than the eleven spectrum bars. Their zero
        line is rows 14/15; a +2dB edit moves the pair two rows upward. Only
        the selected mark blinks, rather than introducing a full-height bar.
        """
        red = self.empty.copy()
        white = self.empty.copy()
        for i, gain in enumerate(gains):
            if selected == i and not pulse:
                continue
            left = -2 if i == 0 else i * 8 - 3
            right = min(64, left + 6)
            row = int(np.clip(round(14 - float(gain)), 0, 30))
            red[row : row + 2, max(0, left) : right] = 1
            white[row : row + 2, max(0, left) : right] = 1
        return red * ~self.stagger, white * self.stagger

    def eq_sweep(self, previous, gains, age, red=None, white=None):
        """Reveal the new curve behind two white fronts moving centre to edges.

        Native footage shows about eight columns per 30Hz frame and a 3-column
        front. The old curve remains outside the fronts for roughly 0.15s.
        """
        old_red, old_white = self.eq_curve(previous)
        if red is None or white is None:
            red, white = self.eq_curve(gains)
        columns = np.arange(64)[None, :]
        radius = max(0, age) * 240
        left = max(1, round(31 - radius))
        right = min(61, round(31 + radius))
        passed = (columns >= left) & (columns <= right)
        front = (np.abs(columns - left) <= 1) | (np.abs(columns - right) <= 1)
        # The source retains the old red marks about one camera frame behind
        # the leading white sweep. Preserve that mixed old/new phase instead
        # of changing both colours instantaneously.
        red_passed = np.abs(columns - 31) <= max(0, radius - 8)
        red = np.where(red_passed, red, old_red)
        white = np.maximum(np.where(passed, white, old_white), front * self.stagger)
        return red.astype(np.float32), white.astype(np.float32)
