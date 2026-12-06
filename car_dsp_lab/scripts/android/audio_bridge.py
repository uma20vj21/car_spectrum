"""Play the owned emulator's post-mix audio through a buffered Windows output.

Only the documented streamAudio SDK RPC is used. No microphone, recording,
guest audio rerouting, or disabling of DSP/Visualizer is involved.
"""

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SDK = Path(os.environ.get("ANDROID_HOME", str(Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")))


def protocol():
    import grpc_tools

    source = SDK / "emulator/lib/emulator_controller.proto"
    generated = ROOT / "vendor/android_setup/emulator_rpc"
    generated.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    stamp = generated / "sdk_proto.sha256"
    if not stamp.is_file() or stamp.read_text() != digest:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "grpc_tools.protoc",
                f"-I{source.parent}",
                f"-I{Path(grpc_tools.__file__).parent / '_proto'}",
                f"--python_out={generated}",
                f"--grpc_python_out={generated}",
                str(source),
            ],
            check=True,
        )
        stamp.write_text(digest)
    sys.path.insert(0, str(generated))
    return importlib.import_module("emulator_controller_pb2"), importlib.import_module(
        "emulator_controller_pb2_grpc"
    )


def discovery(system_dsp=False):
    avd, serial, port = ('car_dsp_system_api36', '5580', '8556') if system_dsp else ('car_dsp_phone_api36', '5556', '8554')
    folder = Path(os.environ["LOCALAPPDATA"]) / "Temp/avd/running"
    for file in sorted(
        folder.glob("pid_*.ini"), key=lambda item: item.stat().st_mtime, reverse=True
    ):
        values = {}
        for line in file.read_text().splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
        if (
            values.get("avd.name") == avd
            and values.get("port.serial") == serial
            and values.get("grpc.port") == port
            and values.get("grpc.token")
        ):
            return values
    raise RuntimeError(f"Start the owned {avd} emulator with -grpc {port} -grpc-use-token first")


def main():
    import grpc
    import sounddevice as sd

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--buffer-ms", type=int, default=400, choices=range(200, 801))
    parser.add_argument("--system-dsp", action="store_true")
    options = parser.parse_args()
    definitions, services = protocol()
    info = discovery(options.system_dsp)
    channel = grpc.insecure_channel("127.0.0.1:" + info['grpc.port'])
    # The SDK bearer token stays in memory; never log or persist it.
    metadata = [("authorization", "Bearer " + info["grpc.token"])]
    stream = services.EmulatorControllerStub(channel).streamAudio(
        definitions.AudioFormat(
            samplingRate=48000,
            channels=definitions.AudioFormat.Stereo,
            format=definitions.AudioFormat.AUD_FMT_S16,
        ),
        metadata=metadata,
    )
    lock = threading.Lock()
    chunks = deque()
    buffered = 0
    target = 48000 * options.buffer_ms // 1000 * 4
    started = False
    active = False
    received = 0
    emitted = 0
    underflows = 0
    overflows = 0
    host_underflows = 0
    last_packet = 0.0
    failure = []
    stopped = threading.Event()

    def receive():
        nonlocal buffered, received, overflows, last_packet
        try:
            for packet in stream:
                if stopped.is_set():
                    break
                data = packet.audio
                if len(data) % 4:
                    raise RuntimeError("Unexpected stereo PCM packet size")
                with lock:
                    chunks.append(memoryview(data))
                    buffered += len(data)
                    received += len(data) // 4
                    last_packet = time.monotonic()
                    while buffered > 48000 * 4 * 2 and len(chunks) > 1:
                        buffered -= len(chunks.popleft())
                        overflows += 1
        except (grpc.RpcError, RuntimeError) as error:
            normal_disconnect = isinstance(error, grpc.RpcError) and error.code() in (
                grpc.StatusCode.UNAVAILABLE,
                grpc.StatusCode.CANCELLED,
            )
            if not stopped.is_set() and not normal_disconnect:
                failure.append(type(error).__name__)
        finally:
            stopped.set()

    def output(outdata, frames, timing, status):
        nonlocal buffered, started, active, emitted, underflows, host_underflows
        if status.output_underflow:
            host_underflows += 1
        outdata[:] = bytes(len(outdata))
        with lock:
            if not started:
                if buffered < target:
                    return
                started = True
            count = min(len(outdata), buffered)
            offset = 0
            while offset < count:
                chunk = chunks.popleft()
                size = min(len(chunk), count - offset)
                outdata[offset : offset + size] = chunk[:size]
                offset += size
                if size < len(chunk):
                    chunks.appendleft(chunk[size:])
            buffered -= count
            emitted += count // 4
            if count:
                active = True
            if count < len(outdata):
                if active and time.monotonic() - last_packet < 0.2:
                    underflows += 1
                started = False  # Refill after silence; never busy-loop or replay stale PCM.

    api = next(api for api in sd.query_hostapis() if api["name"] == "Windows WASAPI")
    device = api["default_output_device"]
    print(
        json.dumps(
            {
                "output": sd.query_devices(device)["name"],
                "buffer_ms": options.buffer_ms,
                "recording": False,
            }
        ),
        flush=True,
    )
    threading.Thread(target=receive, daemon=True).start()
    try:
        with sd.RawOutputStream(
            device=device,
            samplerate=48000,
            channels=2,
            dtype="int16",
            blocksize=960,
            latency=0.12,
            callback=output,
        ):
            while not stopped.wait(5):
                report = {
                    "process_id": os.getpid(),
                    "updated_utc": datetime.now(UTC).isoformat(),
                    "received_frames": received,
                    "played_frames": emitted,
                    "buffered_ms": buffered / 192,
                    "underflows": underflows,
                    "overflows": overflows,
                    "host_underflows": host_underflows,
                    "recording": False,
                }
                status_name = 'system_audio_bridge_status.json' if options.system_dsp else 'audio_bridge_status.json'
                (ROOT / "reports/android" / status_name).write_text(
                    json.dumps(report, indent=2)
                )
    finally:
        stopped.set()
        stream.cancel()
        channel.close()
    if failure:
        raise RuntimeError("Emulator audio RPC stopped: " + failure[0])


if __name__ == "__main__":
    main()
