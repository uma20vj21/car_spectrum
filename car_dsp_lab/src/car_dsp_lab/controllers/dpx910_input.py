"""Display shortcuts and held-button timing, independent of OS key repeat flags."""

import pygame as pg


class Input910:
    def __init__(self):
        self.down = set()
        self.demo_down = None
        self.mouse_down = None
        self.released = {}
        self.keys = {
            pg.K_ESCAPE: "quit",
            pg.K_p: "system",
            pg.K_0: "silence",
            pg.K_1: "tone_100",
            pg.K_2: "tone_1000",
            pg.K_3: "tone_8000",
            pg.K_KP0: "silence",
            pg.K_KP1: "tone_100",
            pg.K_KP2: "tone_1000",
            pg.K_KP3: "tone_8000",
            pg.K_w: "wav",
            pg.K_SPACE: "display_pause",
            pg.K_e: "eq",
            pg.K_d: "disp",
            pg.K_m: "mode_next",
            pg.K_r: "calibrate",
            pg.K_u: "overlay",
            pg.K_f: "provider_manual",
            pg.K_o: "provider_observed",
            pg.K_a: "provider_procedural",
            pg.K_s: "scroll",
        }
        self.text_keys = {pg.key.name(key): action for key, action in self.keys.items()}
        self.text_keys.update({" ": "display_pause", "b": "demo"})

    def handle(self, event, view, now):
        if event.type == pg.WINDOWFOCUSLOST:
            self.down.clear()
            self.released.clear()
            self.demo_down = self.mouse_down = None
        elif event.type == pg.TEXTINPUT:
            # Windows Unicode input (including accessibility tools) can deliver
            # TEXTINPUT without KEYDOWN. Normal physical typing must fire once.
            action = self.text_keys.get(event.text.lower())
            held = {self.keys.get(key) for key in self.down}
            if pg.K_b in self.down:
                held.add("demo")
            if action and action not in held and now - self.released.get(action, -1) > 0.1:
                return action, 0
        elif event.type == pg.KEYDOWN:
            if event.key in self.down:
                return None, 0
            self.down.add(event.key)
            if event.key == pg.K_b:
                self.demo_down = now
            else:
                return self.keys.get(event.key), 0
        elif event.type == pg.KEYUP:
            self.down.discard(event.key)
            action = "demo" if event.key == pg.K_b else self.keys.get(event.key)
            if action:
                self.released[action] = now
            if event.key == pg.K_b and self.demo_down is not None:
                duration = max(0, now - self.demo_down)
                self.demo_down = None
                return "demo", duration
        elif event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
            self.mouse_down = view.action_at(event.pos), now
        elif event.type == pg.MOUSEBUTTONUP and event.button == 1:
            pressed, self.mouse_down = self.mouse_down, None
            candidate = view.action_at(event.pos)
            if pressed and candidate == pressed[0]:
                return candidate, max(0, now - pressed[1])
        return None, 0
