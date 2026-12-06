"""Files operations."""

from __future__ import annotations

from tkinter import filedialog, messagebox

from car_dsp_lab.audio.audio_files import read_source, source_info, write_wav
from car_dsp_lab.controllers.base_controller import BaseController
from car_dsp_lab.processing.file_renderer import render_audio
from car_dsp_lab.views.theme import AMBER, MINT


class FileController(BaseController):
    def open_file(self):
        if self.state.busy:
            return
        path = filedialog.askopenfilename(
            title="曲を選択",
            filetypes=[
                ("音声ファイル", "*.wav *.flac *.ogg *.mp3 *.aiff *.aif"),
                ("すべて", "*.*"),
            ],
        )
        if not path:
            return
        try:
            duration, rate, channels = source_info(path)
        except Exception as e:
            messagebox.showerror(
                "読み込みエラー",
                f"このファイルは読み込めません。\n{e}\n\nMP3の可否はインストールされたlibsndfileに依存します。WAVで試してください。",
            )
            return
        self.app.playback.stop()
        self.state.source_path, self.state.source_duration = path, duration
        self.view.file_label.config(
            text=f"{path.split('/')[-1].split(chr(92))[-1]}  ·  {duration:.1f}秒  ·  {rate} Hz / {channels}ch"
        )
        self.view.start.delete(0, "end")
        self.view.start.insert(0, "0")
        self.app.files.render_preview()

    def use_demo(self):
        if self.state.busy:
            return
        self.app.playback.stop()
        self.state.source_path, self.state.source_duration = None, 12.0
        self.view.file_label.config(text="内蔵デモ音 · 12秒")
        self.view.start.delete(0, "end")
        self.view.start.insert(0, "0")
        self.app.files.render_preview()

    def render_preview(self):
        if self.state.live is not None:
            if self.state.live.running:
                self.state.live.request_settings(self.app.settings.current_settings())
                self.view.status.config(text="新しい音場を準備中。再生は継続します。", fg=MINT)
            return
        if self.state.busy:
            self.state.preview_dirty = True
            return
        try:
            start = float(self.view.start.get())
            seconds = min(30, max(5, float(self.view.length.get())))
            if not 0 <= start < self.state.source_duration:
                raise ValueError("開始位置を曲の長さより前にしてください。")
            settings, path = self.app.settings.current_settings(), self.state.source_path
        except Exception as e:
            messagebox.showerror("開始位置", str(e))
            return

        self.state.preview_dirty = False

        def action(progress):
            samples = read_source(path, start, seconds)
            return render_audio(samples, settings, progress=progress)

        self.app.tasks._task("preview", action)

    def export(self):
        if self.state.live is not None:
            self.view.status.config(text="PC音声モードの音声保存には対応していません。", fg=AMBER)
            return
        if self.state.busy:
            return
        path = filedialog.asksaveasfilename(
            title="加工した曲をWAVに保存",
            defaultextension=".wav",
            filetypes=[("WAV", "*.wav")],
            initialfile="car_dsp_effect.wav",
        )
        if not path:
            return
        settings, source_path = self.app.settings.current_settings(), self.state.source_path

        def action(progress):
            progress("曲全体を読み込み中")
            samples = read_source(source_path, 0, None)
            _, effected = render_audio(samples, settings, progress=progress)
            write_wav(path, effected)
            return path

        self.app.tasks._task("export", action)
