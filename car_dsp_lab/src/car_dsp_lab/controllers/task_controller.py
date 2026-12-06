"""Tasks operations."""

from __future__ import annotations

import logging
import threading

from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.views.theme import MINT


class TaskController(BaseController):
    def _task(self, kind, action):
        if self.state.busy:
            return
        self.state.busy = True
        self.view.export_btn.config(state="disabled")
        self.view.status.config(text="音場を計算しています…", fg=MINT)

        def worker():
            try:
                result = action(lambda text: self.state.events.put(("progress", text)))
                self.state.events.put((kind, result))
            except Exception as error:
                logging.getLogger(__name__).exception("Background %s failed", kind)
                self.state.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()
