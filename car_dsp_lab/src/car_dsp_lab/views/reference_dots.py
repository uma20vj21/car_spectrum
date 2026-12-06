"""Soft, textured Pygame dots and a beveled frame calibrated to the supplied photo."""

import math
from collections import OrderedDict

import numpy as np
import pygame
from scipy.ndimage import center_of_mass, gaussian_filter, maximum_filter, shift

from car_dsp_lab.models.reference_frame import FrameProfile


def smooth_ramp(distance, width):
    if width == 0:
        return np.ones_like(distance, dtype=float)
    t = np.clip(distance / width, 0, 1)
    return t * t * (3 - 2 * t)


def feather_mask(size, width):
    """Black at the outside edge, with a zero-slope transition to full intensity."""
    x, y = np.indices(size)
    distance = np.minimum.reduce((x, size[0] - 1 - x, y, size[1] - 1 - y))
    return smooth_ramp(distance, width)


class DotPanel:
    def __init__(self, config, photo):
        self.config = c = config
        self.style = a = c.appearance
        self.size = tuple(round(v * a.render_scale) for v in c.center_roi[2:])
        self.cell = self.size[0] / c.grid_cols, self.size[1] / c.grid_rows
        self.radius = min(self.cell) * c.dot_radius_ratio
        self.materials = self.photo_materials(photo)
        self.sprites = {
            "off": self.sprite(a.unlit_color, glow=0.035),
            "red": self.sprite(c.color_red, glow=a.glow_strength),
            "white": self.sprite(c.color_white, glow=a.glow_strength),
        }
        self.base = pygame.Surface(self.size)
        x, y = np.indices(self.size)
        grain = (np.sin(x * 1.7 + y * 0.63) + np.sin(x * 0.71 - y * 1.91)) * a.grain_strength
        rgb = np.clip(np.array(c.color_off) + grain[..., None], 0, 255).astype(np.uint8)
        pygame.surfarray.blit_array(self.base, rgb)
        for col in range(c.grid_cols):
            for row in range(c.grid_rows):
                self.dot(self.base, col, row, "off")
        self.unlit = self.base
        self.profile = FrameProfile()
        self.frames = {}
        self.base = self.frame_base(0)
        self.strips = {}
        self.masks = OrderedDict()
        self.dimmed = {}
        self.positions = {
            kind: {
                (x, y): (
                    self.center(x, y)[0] - sprite.get_width() // 2,
                    self.center(x, y)[1] - sprite.get_height() // 2,
                )
                for y in range(32)
                for x in range(64)
            }
            for kind, sprite in self.sprites.items()
        }

    def sprite(self, color, *, glow):
        # Rounded, slightly grainy emitters rather than sharp vector circles.
        half = math.ceil(min(self.cell) * 0.95)
        x, y = np.mgrid[-half : half + 1, -half : half + 1].astype(float)
        r = self.radius * (self.style.lit_radius_gain if glow > 0.1 else 1)
        core = np.exp(-0.5 * ((x / (r * 0.83)) ** 4 + (y / (r * 0.85)) ** 4))
        halo = np.exp(-0.5 * (x * x + y * y) / (r * 1.45) ** 2)
        texture = 1 + 0.025 * np.sin(x * 1.3 + y * 2.7)
        intensity = np.clip(core * texture + halo * glow, 0, 1)
        intensity = gaussian_filter(intensity, self.style.softness_px * self.style.render_scale)
        material = self.materials[
            "off"
            if color == self.style.unlit_color
            else "red"
            if color == self.config.color_red
            else "white"
        ]
        # The photographed emitter contributes the small irregularities and grain.
        sample_size = tuple(round(v * self.style.render_scale) for v in material.get_size())
        sampled_surface = pygame.Surface(intensity.shape)
        sampled_surface.blit(
            pygame.transform.smoothscale(material, sample_size),
            (
                (intensity.shape[0] - sample_size[0]) // 2,
                (intensity.shape[1] - sample_size[1]) // 2,
            ),
        )
        sampled = pygame.surfarray.array3d(sampled_surface).astype(float).mean(axis=2)
        sampled /= max(1, np.percentile(sampled, 98))
        # Preserve a camera-like halo without adding a sharply outlined overlay.
        intensity = (0.25 * sampled + 0.75 * intensity) * (1.16 if glow > 0.1 else 1)
        rgb = np.clip(intensity[..., None] * color, 0, 255).astype(np.uint8)
        return pygame.surfarray.make_surface(rgb)

    def photo_materials(self, photo):
        """Measure dot texture inside this exact photo, never synthesize a new photo."""
        roi = pygame.Rect(self.config.center_roi)
        rgb = pygame.surfarray.array3d(photo.subsurface(roi)).astype(float)
        r, g, b = np.moveaxis(rgb, 2, 0)
        scores = {"off": (r + g + b) / 3, "red": r - 0.6 * g - 0.6 * b, "white": np.minimum(g, b)}
        materials = {}
        for kind, score in scores.items():
            valid = np.ones(score.shape, bool)
            if kind == "off":
                valid[:] = False
                valid[220:850, 95:210] = True  # Empty central grid above every photographed bar.
                valid &= score < 100
            elif kind == "red":
                valid &= (r > 150) & (g < 120) & (b < 120)
            else:
                valid &= (r > 150) & (g > 190) & (b > 190)
                valid[:, :230] = False
            score = gaussian_filter(score, 0.8)
            peaks = valid & (score == maximum_filter(score, size=13)) & (score > 20)
            positions = np.argwhere(peaks)
            half = 9
            patches = [
                rgb[x - half : x + half + 1, y - half : y + half + 1]
                for x, y in positions
                if half <= x < roi.w - half and half <= y < roi.h - half
            ]
            if not patches:
                raise ValueError(f"提供写真の{kind}ドットを採取できません。")
            # A small median keeps the source's imperfect, softly resolved dot shape.
            patch = np.median(patches[:7], axis=0)
            edge = np.median(
                np.concatenate((patch[0], patch[-1], patch[:, 0], patch[:, -1])), axis=0
            )
            patch = np.clip(patch - edge, 0, 255)
            cx, cy = center_of_mass(patch.mean(axis=2))
            patch = shift(patch, (half - cx, half - cy, 0), order=1, mode="constant")
            materials[kind] = pygame.surfarray.make_surface(patch.astype(np.uint8))
        return materials

    def center(self, col, row):
        return round((col + 0.5) * self.cell[0]), round((row + 0.5) * self.cell[1])

    def lit(self, col, row):
        return not self.style.staggered_lights or (col + row) % 2 == 0

    def dot(self, surface, col, row, kind, x_offset=0):
        sprite = self.sprites[kind]
        x, y = self.center(col, row)
        surface.blit(
            sprite,
            (x - sprite.get_width() // 2 - x_offset, y - sprite.get_height() // 2),
            special_flags=pygame.BLEND_RGB_MAX,
        )

    def frame_base(self, step):
        if step in self.frames:
            return self.frames[step]
        c, a = self.config, self.style
        surface = self.unlit.copy()
        if c.red_mask is None:
            mask = self.profile.at(step)
            rows = np.arange(c.grid_rows) * 32 // c.grid_rows
            cols = np.arange(c.grid_cols) * 64 // c.grid_cols
            yy, xx = np.nonzero(mask[rows[:, None], cols])
            points = zip(xx, yy)
        else:
            points = c.red_mask
        for col, row in points:
            if self.lit(col, row):
                self.dot(surface, col, row, "red")
        if a.floor_markers:
            for col in range(1, c.grid_cols, 2):
                self.dot(surface, col, c.grid_rows - 1, "white")
        self.frames[step] = surface
        return surface

    def bar(self, index, height):
        key = index, height
        if key not in self.strips:
            c = self.config
            width = self.style.bar_width_cols
            col0 = c.band_column(index) + (c.dots_per_band - width) // 2
            half = self.sprites["white"].get_width() // 2
            left = self.center(col0, 0)[0] - half
            right = self.center(col0 + width - 1, 0)[0] + half + 1
            strip = pygame.Surface((right - left, self.size[1]))
            for col in range(col0, col0 + width):
                for row in range(c.bar_grid_y1 - height, c.bar_grid_y1):
                    if self.lit(col, row):
                        self.dot(strip, col, row, "white", left)
            self.strips[key] = strip, left
        return self.strips[key]

    def render(self, heights, frame_step=0):
        surface = self.frame_base(frame_step).copy()
        for index, height in enumerate(heights):
            if height:
                strip, left = self.bar(index, int(height))
                surface.blit(strip, (left, 0), special_flags=pygame.BLEND_RGB_MAX)
        return pygame.transform.smoothscale(surface, self.config.center_roi[2:])

    def render_masks(self, red, white):
        """Draw observed/analytic colour masks using the same photographed dots."""
        values = []
        for mask in (red, white):
            a = np.asarray(mask, float)
            if a.shape != (32, 64) or not np.isfinite(a).all() or (a < 0).any() or (a > 1).any():
                raise ValueError("9000MJの点灯表は32×64、明るさ0〜1です。")
            values.append(np.rint(a * 4).astype(np.uint8))
        key = tuple(a.tobytes() for a in values)
        if key not in self.masks:
            result = self.unlit.copy()
            for kind, mask in zip(("red", "white"), values):
                for level in range(1, 5):
                    if (kind, level) not in self.dimmed:
                        sprite = self.sprites[kind].copy()
                        sprite.fill(
                            (round(255 * level / 4),) * 3, special_flags=pygame.BLEND_RGB_MULT
                        )
                        self.dimmed[kind, level] = sprite
                    sprite = self.dimmed[kind, level]
                    yy, xx = np.nonzero(mask == level)
                    result.fblits(
                        [
                            (
                                sprite,
                                self.positions[kind][x, y],
                            )
                            for y, x in zip(yy, xx)
                        ],
                        pygame.BLEND_RGB_MAX,
                    )
            self.masks[key] = (
                result
                if result.get_size() == self.config.center_roi[2:]
                else pygame.transform.smoothscale(result, self.config.center_roi[2:])
            )
            if len(self.masks) > 8:
                self.masks.popitem(last=False)
        self.masks.move_to_end(key)
        return self.masks[key]
