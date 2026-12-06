"""Short, opt-in keyboard-event diagnostic for the prototype verification window."""

import json
import os
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame

from car_dsp_lab.common.paths import LOG_DIRECTORY


def main():
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((500, 140))
    pygame.display.set_caption("DPX-910MD input diagnostic")
    screen.fill((10, 30, 35))
    font = pygame.font.SysFont("meiryo", 20)
    screen.blit(font.render("入力確認中 / 自動終了", True, (150, 230, 220)), (20, 35))
    pygame.display.flip()
    started = time.monotonic()
    rows = []
    running = True
    while running and time.monotonic() - started < 45:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            if event.type in (pygame.KEYDOWN, pygame.KEYUP, pygame.TEXTINPUT):
                data = {"type": pygame.event.event_name(event.type)}
                for key in ("key", "scancode", "repeat"):
                    if hasattr(event, key):
                        data[key] = getattr(event, key)
                # Only classify known QA shortcut letters, rather than log arbitrary text.
                if hasattr(event, "text"):
                    data["shortcut"] = event.text if event.text in ("r", "2", "3") else "other"
                rows.append(data)
                (LOG_DIRECTORY / "dpx910_keys.json").write_text(
                    json.dumps(rows, indent=2), encoding="utf-8"
                )
        time.sleep(0.01)
    pygame.quit()


if __name__ == "__main__":
    main()
