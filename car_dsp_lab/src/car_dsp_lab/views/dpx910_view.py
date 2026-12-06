"""Non-technical controls kept outside the photographed 910MD display area."""

import pygame

from car_dsp_lab.models.dpx910 import MODE_NAMES


class View910:
    def __init__(self, skin):
        self.skin = skin
        self.font = pygame.font.SysFont("meiryo,yugothicui", 14)
        self.small = pygame.font.SysFont("meiryo,yugothicui", 12)
        self.buttons = []
        self._labels = {}
        self._layout_key = self._layout = None

    def actions(self, c):
        return [
            ("system", "P PC音声"),
            ("silence", "0 無音"),
            ("tone_100", "1 100Hz"),
            ("tone_1000", "2 1kHz"),
            ("tone_8000", "3 8kHz"),
            ("open", "WAV選択"),
            ("wav", "WAV再生"),
            ("display_pause", "Space 表示再開" if c.display_paused else "Space 表示停止"),
            ("quit", "終了"),
            ("source_CD", "CD"),
            ("source_MD", "MD"),
            ("source_TUNER", "TUNER"),
            ("power", "電源"),
            ("eq", "EQ"),
            ("disp", "DISP"),
            ("mode_prev", "◀ 表示"),
            ("mode_next", "表示 ▶"),
            ("demo", "DEMO：1秒長押し"),
            ("provider_procedural", "近似動作"),
            ("provider_manual", "公式静止例"),
            ("provider_observed", "実機資料"),
            ("panel_less", "パネル閉方向"),
            ("panel_more", "パネル開方向"),
            ("info_pause", "情報 再生/停止"),
            ("scroll", "SCRL"),
            ("auto_scroll", "自動SCRL"),
            ("info_sample", "タイトル例"),
            ("loading", "Loading例"),
            ("brand", "ブランド例"),
            ("volume_less", "音量表示 −"),
            ("volume_more", "音量表示 ＋"),
            ("eq_band", "EQ周波数"),
            ("eq_less", "EQ −"),
            ("eq_more", "EQ ＋"),
            ("traffic", "交通情報"),
            ("fm_multi", "FM文字"),
            ("calibrate", "R 校正"),
            ("overlay", "基準画像と重ねる"),
        ]

    def layout(self, c, width):
        key = width, c.display_paused
        if key == self._layout_key:
            return self._layout
        x, y = 12, 68
        result = []
        for action, title in self.actions(c):
            w = self.font.size(title)[0] + 20
            if x + w > width - 12:
                x = 12
                y += 34
            result.append((pygame.Rect(x, y, w, 28), action, title))
            x += w + 5
        self._layout_key, self._layout = key, (result, y + 42)
        return self._layout

    def text(self, screen, text, xy, width, color=(195, 214, 221), small=False):
        key = text, width, color, small
        if key not in self._labels:
            font = self.small if small else self.font
            while text and font.size(text)[0] > width:
                text = text[:-1]
            if len(self._labels) >= 128:
                self._labels.clear()
            self._labels[key] = font.render(text, True, color)
        screen.blit(self._labels[key], xy)

    def draw(self, screen, c):
        width, height = screen.get_size()
        layout, footer = self.layout(c, width)
        image_height = max(100, height - footer)
        screen.fill((0, 0, 0))
        screen.blit(
            self.skin.fitted(
                c.frame, (width, image_height), calibration=c.calibration, overlay=c.overlay
            ),
            (0, 0),
        )
        provider = {
            "manual": "公式静止例",
            "observed": "実機資料（不調個体）",
            "procedural": "近似動作",
        }[c.provider]
        input_name = {
            "system": "PC音声",
            "silence": "無音",
            "wav": "WAV",
            "tone_100": "100Hz",
            "tone_1000": "1kHz",
            "tone_8000": "8kHz",
        }[c.input_mode]
        flags = (
            f"{input_name} · {provider} · {MODE_NAMES[c.state.analyzer_mode]} · 表示情報：サンプル"
        )
        self.text(screen, flags, (12, image_height + 5), width - 24, (102, 230, 210))
        self.text(screen, c.notice, (12, image_height + 26), width - 24, small=True)
        page_name = {
            "A-TIME": "A-TIME（CD全体の経過時間）",
            "P-TIME": "P-TIME（曲の経過時間）",
        }.get(c.state.page, c.state.page)
        context = f"{'EQ調整中' if c.state.eq_adjust_active else c.state.source + ' / ' + page_name}  · パネル位置 {c.state.panel_position:.0%}"
        if c.state.demo_started is not None:
            context += " · デモ中：操作で元の表示へ戻る"
        self.text(screen, context, (12, image_height + 45), width - 24, (153, 174, 185), small=True)
        self.buttons = []
        for rectangle, action, title in layout:
            rectangle = rectangle.move(0, image_height)
            active = (
                action == c.input_mode
                or action == "provider_" + c.provider
                or action == "eq"
                and c.state.eq_adjust_active
                or action == "auto_scroll"
                and c.state.auto_scroll
                or action == "traffic"
                and c.state.traffic_info
                or action == "fm_multi"
                and c.state.fm_multi
            )
            pygame.draw.rect(
                screen, (32, 82, 81) if active else (26, 42, 49), rectangle, border_radius=4
            )
            self.text(
                screen,
                title,
                (rectangle.x + 10, rectangle.y + 4),
                rectangle.w - 15,
                (231, 239, 239),
            )
            self.buttons.append((rectangle, action))

    def action_at(self, point):
        return next((action for rect, action in self.buttons if rect.collidepoint(point)), None)
