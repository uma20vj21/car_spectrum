"""Render the photographed DPX-770MD glass and address its individual phosphors."""

from collections import OrderedDict

import numpy as np
import pygame
from scipy.ndimage import gaussian_filter

from car_dsp_lab.models.dpx770 import ASSETS, BLUE_SITES, WHITE_SITES, motion
from car_dsp_lab.processing.japanese_text import FONT
from car_dsp_lab.views.dpx770_header import Header770

SIZE = (960, 464)
_MINT = (54, 231, 190)
_RED = (245, 73, 58)
_CYAN = (54, 168, 237)
_C_MARK = pygame.Rect(32, 271, 85, 71)
_CD_MARK = pygame.Rect(200, 128, 123, 38)
_EYE = pygame.Rect(783, 28, 147, 79)
_SEAT_BOXES = tuple(pygame.Rect(x, y, 30, 25) for y in (253, 286) for x in (846, 884))
_SEATS = {
    "Front": (0, 1),
    "Front Left": (0,),
    "Front Right": (1,),
    "Rear": (2, 3),
    "All": (0, 1, 2, 3),
}


def _phosphor(row, column, blue):
    # Dimensions fitted to the idle glass. The photographed pitch grows
    # towards the front while each light remains about six pixels tall.
    pitch = 31.01 + 0.473 * row
    cx = 473.06 - 0.114 * row + (column - 11.5) * pitch
    cy = 171.69 + 8.479 * row + (column - 11.5) * 0.095
    half_width = 10.1 + row * 0.25
    skew = (-0.114 + (column - 11.5) * 0.473) / 8.479
    left, top = int(cx - half_width - 10), int(cy - 10)
    y, x = np.mgrid[top : top + 21, left : int(cx + half_width + 11)]
    across = abs(x - cx - (y - cy) * skew)
    height = 4.2 if row >= 25 else 3.8
    core = (half_width + 0.5 - across).clip(0, 1) * (height - abs(y - cy)).clip(0, 1)
    core_ink, halo_ink = (
        ((84, 179, 221), (19, 60, 105)) if blue else ((166, 220, 206), (62, 85, 95))
    )
    rgb = (
        gaussian_filter(core, 1.04)[..., None] * core_ink
        + gaussian_filter(core, 3.3)[..., None] * halo_ink
        + gaussian_filter(core, 6.5)[..., None] * (3, 15, 39)
    )
    sprite = pygame.surfarray.make_surface(rgb.clip(0, 255).astype("uint8").swapaxes(0, 1))
    return sprite, (left, top), None, pygame.BLEND_RGB_ADD


def _disc_mark():
    """Small tilted playback disc below SRC on the corrected CD photos."""
    ink = pygame.Surface((52, 38))
    pygame.draw.ellipse(ink, (163, 239, 252), (7, 9, 38, 20), 5)
    pygame.draw.ellipse(ink, (163, 239, 252), (21, 16, 10, 6))
    ink = pygame.transform.rotozoom(ink, 30, 1)
    glow = pygame.transform.gaussian_blur(ink, 3)
    glow.blit(ink, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return glow


def _blue_accents(image):
    """Recolour only the red light in the optional two-colour illumination."""
    rgb = pygame.surfarray.array3d(image).astype(float)
    red = np.maximum(0, rgb[..., 0] - np.maximum(rgb[..., 1], rgb[..., 2]))
    rgb += red[..., None] * (-0.88, 0.52, 0.93)
    return pygame.surfarray.make_surface(rgb.clip(0, 255).astype("uint8"))


def _eye_frames(glass, lamps):
    """Expose successive outer segments of the photographed concentric indicator."""
    x, y = np.mgrid[_EYE.left : _EYE.right, _EYE.top : _EYE.bottom]
    u, v = (x - 854) / 54, (y - 67) / 22
    radius = np.hypot(u, v)
    sector = np.rint(np.arctan2(v, u) * 12 / np.pi).astype(int) % 24
    background = pygame.surfarray.array3d(glass.subsurface(_EYE))
    ink = pygame.surfarray.array3d(lamps.subsurface(_EYE))
    frames = []
    for mask in motion("eye"):
        outer = np.clip((radius - 0.70) / 0.16, 0, 1) * (0.13 + 0.87 * mask[sector])
        light = np.where(radius > 1.14, 1.0, outer)
        rgb = background + ink * light[..., None]
        frames.append(pygame.surfarray.make_surface(rgb.clip(0, 255).astype("uint8")))
    return frames


class View770:
    def __init__(self):
        self.header = Header770()
        self.small_font = pygame.font.Font(str(FONT), 16)
        self.small_font.bold = True
        self.labels = OrderedDict()
        self.disc = _disc_mark()
        self.glass = pygame.image.load(str(ASSETS / "glass.png"))
        lamps = pygame.image.load(str(ASSETS / "lamps.png"))
        self.lamps = (_blue_accents(lamps), lamps)
        self.eyes = tuple(_eye_frames(self.glass, atlas) for atlas in self.lamps)
        self.faces = []
        for atlas in self.lamps:
            fixed = atlas.copy()
            for box in (_C_MARK, _CD_MARK, *_SEAT_BOXES):
                fixed.fill((0, 0, 0), box)
            face = self.glass.copy()
            face.blit(fixed, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            self.faces.append(face)

        # A frame only blits selected, precomputed emitter sprites.
        self.sites = []
        for sites, blue in ((BLUE_SITES, True), (WHITE_SITES, False)):
            bank = {
                int(row * sites.shape[1] + col): _phosphor(int(row), int(col), blue)
                for row, col in zip(*np.nonzero(sites))
            }
            self.sites.append(bank)

    def _label(self, panel, text, color, box):
        if not text:
            return
        key = text, color, box.size
        surface = self.labels.get(key)
        if surface is None:
            raw = self.small_font.render(text, True, color)
            ratio = min(1.0, box.w / max(1, raw.get_width()), box.h / raw.get_height())
            size = (max(1, round(raw.get_width() * ratio)), max(1, round(raw.get_height() * ratio)))
            ink = pygame.Surface((size[0] + 8, size[1] + 8))
            ink.blit(pygame.transform.smoothscale(raw, size), (4, 4))
            surface = pygame.transform.gaussian_blur(ink, 2)
            surface.blit(ink, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            self.labels[key] = surface
            if len(self.labels) > 64:
                self.labels.popitem(last=False)
        else:
            self.labels.move_to_end(key)
        panel.blit(surface, surface.get_rect(center=box.center), special_flags=pygame.BLEND_RGB_ADD)

    def _indicators(self, panel, frame):
        atlas = self.lamps[frame.red_enabled]
        accent = _RED if frame.red_enabled else _CYAN
        if frame.playing or frame.tuner:
            poses = self.eyes[frame.red_enabled]
            panel.blit(poses[int(frame.display_age * 15) % len(poses)], _EYE)
        for seat in _SEATS.get(frame.position, _SEATS["All"]):
            box = _SEAT_BOXES[seat]
            panel.blit(atlas, box, box, special_flags=pygame.BLEND_RGB_ADD)
        if frame.tuner:
            # The antenna replaces the slanted C on the FM photograph.
            pygame.draw.lines(panel, _MINT, False, [(38, 340), (75, 273), (88, 273)], 3)
            for i in range(7):
                pygame.draw.line(
                    panel, _MINT, (38 + i * 2, 274 + i * 5), (69 - i * 2, 274 + i * 5), 2
                )
            self._label(panel, "TUN", _MINT, pygame.Rect(379, 132, 58, 19))
            pygame.draw.line(panel, accent, (382, 158), (432, 158), 3)
        else:
            panel.blit(atlas, _C_MARK, _C_MARK, special_flags=pygame.BLEND_RGB_ADD)
            if frame.playing:
                panel.blit(
                    self.disc,
                    self.disc.get_rect(center=(50, 178)),
                    special_flags=pygame.BLEND_RGB_ADD,
                )
                self._label(panel, "IN", accent, pygame.Rect(70, 172, 25, 20))

        if frame.source == "CD":
            panel.blit(atlas, _CD_MARK, _CD_MARK, special_flags=pygame.BLEND_RGB_ADD)
        elif not frame.tuner or frame.source != "TUNER":
            self._label(panel, frame.source, _MINT, pygame.Rect(116, 132, 198, 21))
            if not frame.tuner:
                pygame.draw.line(panel, accent, (205, 158), (259, 158), 3)
        self._label(panel, frame.detail, (137, 203, 218), pygame.Rect(473, 133, 270, 20))
        if frame.dsp_enabled:
            self._label(panel, "DSP", accent, pygame.Rect(766, 140, 63, 22))
        if frame.eq_enabled:
            self._label(panel, "EQ", accent, pygame.Rect(845, 140, 63, 22))
        if frame.attenuated:
            self._label(panel, "ATT", accent, pygame.Rect(851, 328, 64, 26))

    def fitted(self, frame, size):
        if frame.blackout:
            panel = self.glass
        else:
            panel = self.faces[frame.red_enabled].copy()
            for bank, mask in zip(self.sites, (frame.crosslight.blue, frame.crosslight.white)):
                panel.blits([bank[i] for i in np.flatnonzero(mask)], doreturn=False)
            self._indicators(panel, frame)
            self.header.paint(panel, frame)
        if size == SIZE:
            return panel
        scale = min(size[0] / SIZE[0], size[1] / SIZE[1])
        dims = tuple(max(1, round(value * scale)) for value in SIZE)
        scaled = pygame.transform.smoothscale(panel, dims)
        if dims == size:
            return scaled
        result = pygame.Surface(size)
        result.blit(scaled, scaled.get_rect(center=result.get_rect().center))
        return result
