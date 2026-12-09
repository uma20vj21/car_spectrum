"""Photo, upper characters, masked spectrum and independent controls."""

import logging

import numpy as np
import pygame
from scipy.ndimage import gaussian_filter

from car_dsp_lab.models.dpx9000 import SOUND_FIELDS
from car_dsp_lab.views.character_panel import CharacterPanel
from car_dsp_lab.views.dpx9000_opening import OpeningTrim
from car_dsp_lab.views.reference_dots import DotPanel, feather_mask

LOGGER = logging.getLogger(__name__)


def fit_rect(source_size, viewport):
    scale = min(viewport[0] / source_size[0], viewport[1] / source_size[1])
    w, h = round(source_size[0] * scale), round(source_size[1] * scale)
    return pygame.Rect((viewport[0] - w) // 2, (viewport[1] - h) // 2, w, h)


class ReferenceRenderer:
    def __init__(self, config, image_path, *, character_scene=None):
        self.config = config
        self.background = pygame.image.load(str(image_path))
        if self.background.get_size() != (config.source_width, config.source_height):
            raise ValueError("読み込んだ背景の寸法が設定と異なります。")
        self.roi = pygame.Rect(config.center_roi)
        self.cell = self.roi.w / config.grid_cols, self.roi.h / config.grid_rows
        self.panel = DotPanel(config, self.background)
        self.panel_backdrop = pygame.transform.smoothscale(self.panel.unlit, self.roi.size)
        # A 32-bit destination allows SDL's fast alpha blend for the feathered panel.
        self.photo = pygame.Surface(self.background.get_size(), depth=32)
        self.photo.blit(self.background, (0, 0))
        fade = feather_mask(self.photo.get_size(), config.appearance.edge_fade_px)
        rgb = pygame.surfarray.pixels3d(self.photo)
        rgb[:] = np.rint(rgb * fade[..., None]).astype(np.uint8)
        del rgb
        # The photo's DSP legend must not pretend the main DSP is on during
        # OFF/comparison. Dim only green phosphor inside this fixed label.
        self.dsp_roi = pygame.Rect(40, 470, 128, 34)
        self.dsp_off = self.photo.subsurface(self.dsp_roi).copy()
        pixels = pygame.surfarray.pixels3d(self.dsp_off)
        values = pixels.astype(float)
        green = (
            (values[..., 1] > 45)
            & (values[..., 1] > values[..., 0] * 1.8)
            & (values[..., 1] > values[..., 2] * 1.4)
        )
        pixels[green] = (9, 12, 14)
        del pixels
        self.cd_roi = pygame.Rect(158, 215, 76, 48)
        self.cd_off = self.photo.subsurface(self.cd_roi).copy()
        self.cd_off.fill((30, 30, 30), special_flags=pygame.BLEND_RGB_MULT)
        self.att_roi = pygame.Rect(54, 332, 90, 36)
        self.att_off, self.att_on = self._att_lamp()
        self.opening_trim = OpeningTrim()
        self.seam_alpha = np.rint(
            feather_mask(self.roi.size, config.appearance.seam_feather_px) * 255
        ).astype(np.uint8)
        self._fitted_key = self._fitted = None
        self._fit_static_key = self._fit_static = None
        self._fit_center_key = self._fit_center = None
        self._fit_header_key = self._fit_header = None
        self._center_key = self._center_frame = None
        self.characters = None
        if character_scene:
            try:
                self.characters = CharacterPanel(character_scene)
            except (OSError, ValueError, KeyError, pygame.error) as error:
                LOGGER.warning("Upper texture unavailable; using static photo: %s", error)
        self._upper_state = self._upper_frame = None
        self.text_9000 = None
        self._visual_upper_key = self._visual_upper = None
        if self.characters:
            upper = self.characters.roi
            upper_fade = fade[upper.x : upper.right, upper.y : upper.bottom]
            self.upper_fade = pygame.surfarray.make_surface(
                np.rint(upper_fade[..., None] * np.full(3, 255)).astype(np.uint8)
            )

    def _att_lamp(self):
        """Draw the fixed ATT letters in the space directly above the disc icon."""
        mask = pygame.Surface(self.att_roi.size, depth=32)
        pygame.draw.polygon(
            mask,
            "white",
            ((8, 29), (17, 7), (23, 7), (32, 29), (26, 29), (24, 24), (16, 24), (14, 29)),
        )
        pygame.draw.polygon(mask, "black", ((20, 13), (23, 20), (17, 20)))
        for x in (35, 60):
            pygame.draw.rect(mask, "white", (x, 7, 21, 5))
            pygame.draw.rect(mask, "white", (x + 8, 12, 5, 18))
        strokes = pygame.surfarray.array3d(mask)[..., 0].astype(float) / 255
        off = strokes[..., None] * (42, 51, 69)
        halo = gaussian_filter(strokes, 1.3)
        on = strokes[..., None] * (255, 48, 29) + halo[..., None] * (74, 12, 7)
        return (
            pygame.surfarray.make_surface(off.astype(np.uint8)),
            pygame.surfarray.make_surface(np.clip(on, 0, 255).astype(np.uint8)),
        )

    def _center_canvas(self, heights, calibration, frame_step, visual=None):
        c = self.config
        if len(heights) != c.band_count or any(
            h < 0 or h > c.steps or int(h) != h for h in heights
        ):
            raise ValueError("表示段数が範囲外です。")
        key = (
            (calibration, visual.red.tobytes(), visual.white.tobytes())
            if visual
            else (tuple(heights), calibration, frame_step)
        )
        if key == self._center_key:
            return self._center_frame
        # Cache only the central rectangle. Copying a full photograph here and
        # again for the upper strip wasted bandwidth on every changing mask.
        surface = (
            self.panel_backdrop.copy()
            if visual is not None
            else self.photo.subsurface(self.roi).copy()
        )
        panel = pygame.Surface(self.roi.size, pygame.SRCALPHA)
        panel.blit(
            self.panel.render_masks(visual.red, visual.white)
            if visual is not None and visual.red is not None
            else self.panel.render(heights, frame_step),
            (0, 0),
        )
        alpha = pygame.surfarray.pixels_alpha(panel)
        alpha[:] = self.seam_alpha
        del alpha
        surface.blit(panel, (0, 0), special_flags=pygame.BLEND_ALPHA_SDL2)
        bounds = surface.get_rect()
        if calibration:
            for col in range(c.grid_cols + 1):
                x = round(col * self.cell[0])
                pygame.draw.line(surface, (60, 80, 95), (x, 0), (x, bounds.h - 1))
            for row in range(c.grid_rows + 1):
                y = round(row * self.cell[1])
                pygame.draw.line(surface, (60, 80, 95), (0, y), (bounds.w - 1, y))
            pygame.draw.rect(surface, (255, 200, 70), bounds, 2)
            pygame.draw.rect(
                surface,
                (80, 235, 200),
                pygame.Rect(
                    c.bar_grid_x0 * self.cell[0],
                    c.bar_grid_y0 * self.cell[1],
                    (c.bar_grid_x1 - c.bar_grid_x0) * self.cell[0],
                    c.steps * self.cell[1],
                ),
                1,
            )
        self._center_key, self._center_frame = key, surface
        return surface

    def _fixed_canvas(self, visual):
        """Build the photographed legends, including the opening's side lights."""
        surface = self.photo.copy()
        if visual is None:
            return surface
        if visual.source == "AUX":
            surface.blit(self.cd_off, self.cd_roi)
        if visual.dsp_enabled is False:
            surface.blit(self.dsp_off, self.dsp_roi)
        lamp = self.att_on if visual.attenuated else self.att_off
        surface.blit(lamp, self.att_roi, special_flags=pygame.BLEND_RGB_MAX)
        if visual.opening_lights is not None:
            self.opening_trim.draw(surface, visual.opening_lights)
        return surface

    def _compose(self, heights, calibration, frame_step, character_state, visual):
        """Draw the upper and central grids at full brightness for scaling."""
        surface = self._fixed_canvas(visual)
        surface.blit(self._center_canvas(heights, calibration, frame_step, visual), self.roi)
        if visual is not None and (visual.upper is not None or visual.info.kind != "characters"):
            roi = self.characters.roi if self.characters else pygame.Rect(12, 10, 1752, 158)
            key = (
                visual.info,
                visual.text_brightness,
                visual.upper.tobytes() if visual.upper is not None else None,
            )
            if key != self._visual_upper_key:
                upper = (
                    self.characters.unlit.copy()
                    if self.characters
                    else pygame.Surface(roi.size, depth=32)
                )
                if visual.upper is not None and self.characters:
                    yy, xx = np.nonzero(visual.upper)
                    scene = self.characters.scene
                    texture = self.characters.texture
                    upper.fblits(
                        [
                            (
                                texture,
                                (round(scene.x_centers[x]) - 8, round(scene.y_centers[y]) - 8),
                            )
                            for y, x in zip(yy, xx)
                        ],
                        pygame.BLEND_RGB_MAX,
                    )
                if visual.text_brightness and (
                    visual.upper is None or visual.info.kind in ("eq_entry", "dsp_entry")
                ):
                    if self.text_9000 is None:
                        from car_dsp_lab.views.dpx9000_text import Text9000

                        self.text_9000 = Text9000()
                    text = self.text_9000.render(visual.info)
                    size = (roi.w, round(131 * roi.w / 1560))
                    text = pygame.transform.smoothscale(text, size)
                    if visual.text_brightness < 255:
                        text.fill((visual.text_brightness,) * 3, special_flags=pygame.BLEND_RGB_MULT)
                    upper.blit(
                        text,
                        (0, (roi.h - size[1]) // 2),
                        special_flags=pygame.BLEND_RGB_MAX,
                    )
                if self.characters:
                    upper.blit(self.upper_fade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
                self._visual_upper_key, self._visual_upper = key, upper
            surface.blit(self._visual_upper, roi)
            return surface
        if self.characters and character_state is not None:
            try:
                if character_state != self._upper_state:
                    upper = self.characters.render(character_state).copy()
                    upper.blit(self.upper_fade, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
                    self._upper_state, self._upper_frame = character_state, upper
                surface.blit(self._upper_frame, self.characters.roi)
                if calibration:
                    self.characters.calibrate(surface, character_state)
            except (ValueError, KeyError, pygame.error):
                LOGGER.exception("Upper display failed; using static photo")
                self.characters = None
        return surface

    def canvas(self, heights, calibration=False, frame_step=0, character_state=None, visual=None):
        """Render the entire unscaled VFD, including the shared opening fade."""
        lights = visual.opening_lights if visual is not None else None
        if lights is not None and lights.brightness == 0:
            return pygame.Surface(self.photo.get_size(), depth=32)
        surface = self._compose(heights, calibration, frame_step, character_state, visual)
        if lights is not None and lights.brightness < 255:
            surface.fill((lights.brightness,) * 3, special_flags=pygame.BLEND_RGB_MULT)
        return surface

    def fitted(
        self, heights, viewport, calibration=False, frame_step=0, character_state=None, visual=None
    ):
        key = (
            tuple(heights),
            tuple(viewport),
            calibration,
            frame_step,
            character_state if self.characters else None,
            visual.key if visual else None,
        )
        if key == self._fitted_key:
            return self._fitted
        lights = visual.opening_lights if visual is not None else None
        if lights is not None and lights.brightness == 0:
            target = pygame.Surface(viewport, depth=32)
        elif visual is not None and not calibration:
            target = self._fitted_layers(heights, viewport, frame_step, character_state, visual)
            if lights is not None and lights.brightness < 255:
                target.fill((lights.brightness,) * 3, special_flags=pygame.BLEND_RGB_MULT)
        else:
            target = pygame.Surface(viewport)
            target.fill((0, 0, 0))
            destination = fit_rect(self.background.get_size(), viewport)
            target.blit(
                pygame.transform.smoothscale(
                    self.canvas(heights, calibration, frame_step, character_state, visual),
                    destination.size,
                ),
                destination,
            )
        self._fitted_key, self._fitted = key, target
        return target

    def _fitted_layers(self, heights, viewport, frame_step, character_state, visual):
        """Scale moving regions only; retain the full-resolution source artwork.

        Side legends and black margins do not change every audio frame. Cache
        their fit and resize the centre/header separately with a source-pixel
        gutter, keeping the original photo, sprites and all logical dots.
        """
        destination = fit_rect(self.background.get_size(), viewport)
        lights = visual.opening_lights
        trim = (lights.walls, lights.marks) if lights is not None else None
        geometry = (
            tuple(viewport),
            tuple(destination),
            visual.dsp_enabled,
            visual.attenuated,
            visual.source,
            trim,
        )
        if geometry != self._fit_static_key:
            base = self._fixed_canvas(visual)
            background = pygame.Surface(viewport)
            background.fill((0, 0, 0))
            background.blit(pygame.transform.smoothscale(base, destination.size), destination)
            self._fit_static_key, self._fit_static = geometry, background
        source = self._compose(heights, False, frame_step, character_state, visual)
        target = self._fit_static.copy()

        def scaled_patch(rect):
            """Include edge context so separate scaled regions have no hard seam."""
            patch = pygame.Rect(rect).inflate(4, 4).clip(source.get_rect())
            sx, sy = destination.w / source.get_width(), destination.h / source.get_height()
            left, top = round(patch.left * sx), round(patch.top * sy)
            size = (round(patch.right * sx) - left, round(patch.bottom * sy) - top)
            image = pygame.transform.smoothscale(source.subsurface(patch), size)
            return image, (destination.x + left, destination.y + top)

        center_key = geometry, self._center_key
        if center_key != self._fit_center_key:
            self._fit_center = scaled_patch(self.roi)
            self._fit_center_key = center_key
        target.blit(*self._fit_center)
        if (
            visual.upper is not None
            or visual.info.kind != "characters"
            or (self.characters is not None and character_state is not None)
        ):
            header_key = (
                geometry,
                visual.info,
                visual.text_brightness,
                visual.upper.tobytes() if visual.upper is not None else None,
                character_state,
            )
            if header_key != self._fit_header_key:
                rect = self.characters.roi if self.characters else pygame.Rect(12, 10, 1752, 158)
                self._fit_header = scaled_patch(rect)
                self._fit_header_key = header_key
            target.blit(*self._fit_header)
        return target


class ReferenceView:
    def __init__(self, renderer):
        self.renderer = renderer
        self.font = pygame.font.SysFont("meiryo,yugothicui", 15)
        self.small = pygame.font.SysFont("meiryo,yugothicui", 13)
        self.buttons = []
        self.panel = "display"
        self.text_cache = {}

    def actions(self, controller):
        """Keep related controls reachable in three short tabs at small widths."""
        s = controller.display.state
        mode_actions = [
            ("vfd_dsp", "DSP"),
            ("vfd_eq_adjust", "EQ"),
            ("vfd_adjust_exit", "調整終了"),
        ]
        if self.panel == "audio":
            return mode_actions + [
                ("system", "P PC音声"),
                ("silence", "0 無音"),
                ("tone_100", "1 100 Hz"),
                ("tone_1000", "2 1 kHz"),
                ("tone_8000", "3 8 kHz"),
                ("wav", "W WAV再生"),
                ("open", "WAV選択"),
            ]
        if self.panel == "eq":
            return mode_actions + [
                ("vfd_eq_preset", "表示用プリセット"),
                ("vfd_eq_band", "帯域選択"),
                ("vfd_eq_less", "表示EQ −"),
                ("vfd_eq_more", "表示EQ ＋"),
                ("vfd_memory_1", "M1"),
                ("vfd_memory_2", "M2"),
                ("vfd_memory_3", "M3"),
                ("vfd_memory_save", f"表示EQをM{controller.display.memory_slot}へ保存"),
                ("vfd_parent", "本体EQ連動 ON" if s.parent_linked else "本体EQ連動 OFF"),
                ("vfd_dsp_previous", "DSP音場 ‹"),
                (
                    "vfd_dsp_preview",
                    f"DSP表示確認: {SOUND_FIELDS[controller.display.preview_field]}",
                ),
                ("vfd_dsp_next", "DSP音場 ›"),
                ("vfd_club", "Club Disco表示確認"),
                ("vfd_dsp_parent", "本体DSP表示連動 ON" if s.dsp_linked else "本体DSP表示連動 OFF"),
            ]
        return mode_actions + [
            ("vfd_src", "S SRC"),
            ("vfd_disp", "D DISP"),
            ("vfd_clock", "C 時計"),
            ("vfd_mode_previous", "スペアナ ‹"),
            ("vfd_mode_next", "M スペアナ ›"),
            ("vfd_red", "RED"),
            ("vfd_white", "WHT"),
            ("vfd_opening", "O 起動演出"),
            ("vfd_skip", "Enter 演出スキップ"),
            ("vfd_opening_setting", "起動時演出 ON" if s.opening_enabled else "起動時演出 OFF"),
            ("vfd_external", "Aux選択 ON" if s.external_sources else "Aux選択 OFF"),
            ("vfd_volume_less", "表示音量 −"),
            ("vfd_volume_more", "表示音量 ＋"),
            ("calibrate", "R 校正"),
        ]

    def draw(self, screen, controller):
        """Fit the photo above controls; character and audio clocks stay separate."""
        width, height = screen.get_size()
        actions = self.actions(controller) + [
            ("pause", "Space 表示再開" if controller.paused else "Space 表示停止"),
            ("quit", "Esc 終了"),
        ]
        # Measure wrapping before deciding the photo height so no controls are
        # silently clipped at 640px or after the user resizes the window.
        placements = []
        x, row = 14, 0
        for action, title in actions:
            w = self.font.size(title)[0] + 24
            if x + w > width - 12 and x > 14:
                x, row = 14, row + 1
            placements.append((action, title, x, row, w))
            x += w + 6
        footer = 136 + (row + 1) * 36
        photo_height = max(1, height - footer)
        screen.fill((0, 0, 0))
        screen.blit(
            self.renderer.fitted(
                controller.analyzer.heights,
                (width, photo_height),
                controller.calibration,
                controller.frame_step,
                controller.character_state,
                controller.visual,
            ),
            (0, 0),
        )
        flags = [
            "PC音声を表示中"
            if controller.mode == "system"
            else "解析のみ / 音声OFF"
            if controller.output.no_audio
            else "Windows既定出力",
            "表示停止中"
            if controller.paused
            else "再生終了"
            if controller.finished
            else "再生音に追従"
            if controller.mode == "system"
            else controller.mode,
            f"同期 {controller.sync_offset_ms:+g} ms  [ / ]: ±10 ms",
            controller.display.mode_label(),
            controller.visual.status if controller.visual else "表示準備中",
        ]
        s = controller.display.state
        flags.append(f"{s.source} / {s.page}")
        self.text(screen, "  ·  ".join(flags), (14, photo_height + 8), (110, 224, 215), width - 28)
        notice = controller.notice or controller.display.notice
        if controller.mode == "system" and controller.live_input is not None:
            notice = controller.live_input.status + " / " + controller.display.notice
        self.text(screen, notice, (14, photo_height + 32), (220, 229, 235), width - 28)
        self.buttons = []
        for index, (tab, title) in enumerate(
            (("display", "表示"), ("eq", "EQ・DSP・本体連動"), ("audio", "音声入力"))
        ):
            rect = pygame.Rect(14 + index * 192, photo_height + 58, 184, 30)
            pygame.draw.rect(
                screen, (39, 91, 100) if self.panel == tab else (30, 44, 58), rect, border_radius=4
            )
            self.text(screen, title, (rect.x + 10, rect.y + 4), (235, 240, 245))
            self.buttons.append((rect, "tab_" + tab))
        for action, title, x, row, w in placements:
            y = photo_height + 98 + row * 36
            rect = pygame.Rect(x, y, w, 32)
            selected = action == controller.mode or (
                action == "calibrate" and controller.calibration
            )
            pygame.draw.rect(
                screen, (39, 91, 100) if selected else (30, 44, 58), rect, border_radius=5
            )
            self.text(screen, title, (x + 12, y + 5), (235, 240, 245))
            self.buttons.append((rect, action))
        self.text(
            screen,
            "表示情報・表示用EQは試作用 / PC音声に追従する近似動作 / SRCで実際の出力先は変わりません。",
            (14, height - 24),
            (150, 162, 175),
            width - 28,
            small=True,
        )

    def text(self, surface, text, point, color, max_width=None, small=False):
        font = self.small if small else self.font
        key = text, color, max_width, small
        if key not in self.text_cache:
            if max_width:
                original = text
                while text and font.size(text)[0] > max_width:
                    text = text[:-1]
                if text != original:
                    text = text[:-1] + "…"
            self.text_cache[key] = font.render(text, True, color)
            if len(self.text_cache) > 128:
                self.text_cache.pop(next(iter(self.text_cache)))
        surface.blit(self.text_cache[key], point)

    def action_at(self, point):
        return next((action for rect, action in self.buttons if rect.collidepoint(point)), None)
