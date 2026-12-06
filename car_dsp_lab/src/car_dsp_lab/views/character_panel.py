"""Photo-sized upper dot strip. Lit layers use max blending; black never cuts the horizon."""

import hashlib
from collections import OrderedDict

import numpy as np
import pygame


class CharacterPanel:
    def __init__(self, scene):
        self.scene = scene
        self.roi = pygame.Rect(scene.roi)
        if hashlib.sha256(scene.texture_path.read_bytes()).hexdigest() != scene.texture_sha256:
            raise ValueError("上部の発光テクスチャーが照合値と異なります。")
        self.texture = pygame.image.load(str(scene.texture_path))
        if self.texture.get_size() != (17, 17):
            raise ValueError("上部の発光テクスチャーは17×17です。")
        self.half = 8
        size = self.roi.size
        self.base = pygame.Surface(size, depth=32)
        xx, yy = np.indices(size)
        grain = (np.sin(xx * 0.91 + yy * 1.7) + np.cos(xx * 1.13 - yy * 0.73)) * 0.7
        rgb = np.clip(np.array((3, 7, 10)) + grain[..., None], 0, 255).astype(np.uint8)
        pygame.surfarray.blit_array(self.base, rgb)
        for py in scene.y_centers:
            for px in scene.x_centers:
                pygame.draw.circle(
                    self.base,
                    (16, 26, 30),
                    (round(px), round(py)),
                    2,
                )
        self.unlit = self.base.copy()
        steps = scene.ground
        self.ground_points = []
        step = 0
        for px in np.arange(steps[0][0], steps[-1][0] + 0.1, scene.pitch[0]):
            while step + 1 < len(steps) and px >= steps[step + 1][0]:
                step += 1
            py = steps[step][1]
            self.ground_points.append((px, py))
            self.base.blit(
                self.texture,
                (round(px - self.roi.x - 8), round(py - self.roi.y - 8)),
                special_flags=pygame.BLEND_RGB_MAX,
            )
        self.sprites = {}
        for name, shape in scene.shapes.items():
            width = round(len(shape.rows[0]) * scene.pitch[0]) + 18
            height = round(len(shape.rows) * scene.pitch[1]) + 18
            sprite = pygame.Surface((width, height), depth=32)
            sprite.fill((0, 0, 0))
            sprite.fblits(
                [(self.texture, (round(x), round(y))) for x, y in shape.points],
                pygame.BLEND_RGB_MAX,
            )
            self.sprites[name, 1.0] = sprite
            dim = sprite.copy()
            dim.fill((153, 153, 153), special_flags=pygame.BLEND_RGB_MULT)
            self.sprites[name, 0.6] = dim
        self.backgrounds = OrderedDict()
        self.last_state = self.last_frame = None

    def draw_items(self, destination, items):
        for item in items:
            shape = self.scene.shapes[item.shape]
            pos = (
                round(item.x - shape.anchor[0] - self.roi.x - 8),
                round(item.y - shape.anchor[1] - self.roi.y - 8),
            )
            destination.blit(
                self.sprites[item.shape, item.level], pos, special_flags=pygame.BLEND_RGB_MAX
            )

    def render(self, state):
        if state == self.last_state:
            return self.last_frame
        key = state.scenery
        if key not in self.backgrounds:
            background = self.base.copy()
            self.draw_items(background, state.scenery)
            self.backgrounds[key] = background
            if len(self.backgrounds) > 12:
                self.backgrounds.popitem(last=False)
        self.backgrounds.move_to_end(key)
        frame = self.backgrounds[key].copy()
        self.draw_items(frame, state.actors)
        if self.scene.render_scale != 1:
            size = tuple(max(1, round(n * self.scene.render_scale)) for n in self.roi.size)
            frame = pygame.transform.smoothscale(
                pygame.transform.smoothscale(frame, size), self.roi.size
            )
        self.last_state, self.last_frame = state, frame
        return frame

    def calibrate(self, destination, state):
        previous_clip = destination.get_clip()
        destination.set_clip(self.roi)
        for x in self.scene.x_centers:
            px = round(self.roi.x + x)
            pygame.draw.line(
                destination, (34, 58, 61), (px, self.roi.top), (px, self.roi.bottom - 1)
            )
        for y in self.scene.y_centers:
            py = round(self.roi.y + y)
            pygame.draw.line(
                destination, (34, 58, 61), (self.roi.left, py), (self.roi.right - 1, py)
            )
        pygame.draw.rect(destination, (255, 200, 70), self.roi, 1)
        for item in state.actors:
            pygame.draw.circle(destination, (255, 100, 100), (round(item.x), round(item.y)), 4, 1)
        destination.set_clip(previous_clip)
