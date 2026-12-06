"""One playback worker: new tuning cancels the old station before output opens."""

import logging
import threading
from itertools import chain

from car_dsp_lab.audio.radio_decoder import RadioDecoder
from car_dsp_lab.audio.radio_output import RadioOutput
from car_dsp_lab.audio.radio_stream import RadioError, Station, resolve

LOGGER = logging.getLogger(__name__)


class RadioController:
    def __init__(self, resolver=resolve, decoder=RadioDecoder, output=RadioOutput):
        self.resolver, self.decoder, self.output = resolver, decoder, output
        self.condition = threading.Condition()
        self.cancel = threading.Event()
        self.generation = 0
        self.closed = False
        self.station = None
        self.pending = None
        self.worker = None
        self.current_output = None
        self.values = {"status": "stopped", "playing": False, "error": None}

    def state(self):
        with self.condition:
            values = dict(self.values)
            active = self.current_output
            generation = self.generation
        if (active is not None and active[0] == generation and
                values['status'] in ('playing', 'buffering')):
            stats = active[1].state()
            buffering = stats.get('buffering', False)
            values.update(stats, status='buffering' if buffering else 'playing',
                          playing=not buffering)
        return values

    def play(self, value):
        station = Station.parse(value) if isinstance(value, dict) else value
        with self.condition:
            if self.closed:
                return
            self.cancel.set()
            self.generation += 1
            self.station = station
            self.pending = (self.generation, station)
            self.values = {"status": "connecting", "playing": False, "error": None,
                           "id": station.id, "name": station.name, "service": station.service}
            if self.worker is None:
                self.worker = threading.Thread(target=self._run, name="radio-playback", daemon=True)
                self.worker.start()
            self.condition.notify_all()

    def stop(self):
        with self.condition:
            self.cancel.set()
            self.generation += 1
            self.pending = None
            self.values.update(status="stopped", playing=False, error=None)
            self.condition.notify_all()

    def toggle(self):
        if self.state()["status"] in ("connecting", "buffering", "playing", "retrying"):
            self.stop()
        elif self.station:
            self.play(self.station)

    def _publish(self, generation, **values):
        with self.condition:
            if generation == self.generation and not self.closed:
                self.values.update(values)

    def _run(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.pending is not None or self.closed)
                if self.closed:
                    return
                generation, station = self.pending
                self.pending = None
                cancel = self.cancel = threading.Event()
            for attempt in range(3):
                if cancel.is_set():
                    break
                try:
                    stream = self.resolver(station)
                    if cancel.is_set():
                        break
                    self._publish(generation, status="buffering", area=stream.area)
                    with self.decoder(stream, cancel) as decoder:
                        blocks = decoder.blocks()
                        first = next(blocks, None)
                        if first is None or cancel.is_set():
                            break
                        with self.output() as output:
                            output.cancel = cancel
                            if cancel.is_set():
                                break
                            with self.condition:
                                if hasattr(output, 'state'):
                                    self.current_output = (generation, output)
                            try:
                                for block in chain((first,), blocks):
                                    if cancel.is_set():
                                        break
                                    output.play(block)
                                    stats = output.state() if hasattr(output, "state") else {}
                                    buffering = stats.get("buffering", False)
                                    self._publish(generation, status="buffering" if buffering else
                                                  "playing", playing=not buffering, error=None, **stats)
                            finally:
                                with self.condition:
                                    self.current_output = None
                    if not cancel.is_set():
                        raise RadioError("配信が終了しました。")
                    break
                except Exception as exception:  # noqa: BLE001 -- worker boundary; redact sessions
                    if cancel.is_set():
                        break
                    message = str(exception) if isinstance(exception, RadioError) else (
                        "ラジオを再生できません。ネット接続とWindows出力を確認してください。")
                    # Never log signed URLs, session tokens or subprocess arguments.
                    LOGGER.warning("Radio %s/%s attempt %d: %s (%s)", station.service,
                                   station.id, attempt + 1, message, type(exception).__name__)
                    final = attempt == 2 or "エリア" in message or "FFmpeg" in message
                    self._publish(generation, status="error" if final else "retrying",
                                  playing=False, error=message if final else None)
                    if final or cancel.wait(1 + attempt):
                        break

    def close(self):
        self.stop()
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        if self.worker:
            self.worker.join(timeout=3)
