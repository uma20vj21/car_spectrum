"""Compose the model, view and small controllers."""

from car_dsp_lab.models.application_state import ApplicationState
from car_dsp_lab.views.main_window import MainWindow
from car_dsp_lab.controllers.settings_controller import SettingsController
from car_dsp_lab.controllers.file_controller import FileController
from car_dsp_lab.controllers.playback_controller import PlaybackController
from car_dsp_lab.controllers.pc_audio_controller import PCAudioController
from car_dsp_lab.controllers.task_controller import TaskController
from car_dsp_lab.controllers.event_controller import EventController
from car_dsp_lab.controllers.spectrum_controller import SpectrumController


class ApplicationController:
    def __init__(self, root):
        self.root = root
        self.state = ApplicationState()
        self.settings = SettingsController(self)
        self.files = FileController(self)
        self.playback = PlaybackController(self)
        self.pc_audio = PCAudioController(self)
        self.tasks = TaskController(self)
        self.events = EventController(self)
        self.spectrum = SpectrumController(self)
        self.view = MainWindow(root, self.state.settings, self)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda event: self.files.open_file())
        root.bind("<Control-e>", lambda event: self.files.export())
        root.after(120, self.files.render_preview)
        root.after(50, self.events.poll)
        root.after(50, self.spectrum.draw_spectrum)

    def close(self):
        self.playback.stop()
        self.root.destroy()
