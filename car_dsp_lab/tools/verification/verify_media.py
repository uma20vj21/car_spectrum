"""Check real controls; track changes are opt-in and unavailable controls are skipped."""

import argparse
import json
import subprocess
import time

from car_dsp_lab.common.paths import PROJECT_ROOT, report_path
from car_dsp_lab.windows.media import MediaMonitor

EXE = PROJECT_ROOT / "bin/windows/media_watch.exe"


def command(action=None, value=None):
    args = [str(EXE), "--once"] if action is None else [str(EXE), "--command", action]
    if value is not None:
        args.append(str(value))
    result = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=8, check=False,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    data = json.loads(result.stdout)
    if action and not data.get("ok"):
        raise RuntimeError(data)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracks", action="store_true", help="Also change tracks; exact position may not be restorable")
    options = parser.parse_args()
    before = command()
    report = {"before": before, "checks": [], "limitations": []}
    monitor = MediaMonitor()
    started = time.monotonic()
    monitor.start()

    def wait(predicate):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            value = monitor.state()
            if predicate(value):
                return value
            time.sleep(0.05)
        raise RuntimeError(f"Media state did not update: {monitor.state()}")

    def action(name):
        clock = time.monotonic()
        monitor.request(name)
        latency = time.monotonic() - clock
        assert latency < 0.05  # Audio/UI work must not wait for a media command.
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if not monitor.pending.is_set():
                received, error = monitor.results.get(timeout=1)
                assert received == name and error is None, (received, error)
                report["checks"].append({"action": name, "dispatch_seconds": latency})
                return
            time.sleep(0.02)
        raise TimeoutError(name)

    try:
        wait(lambda s: s.get("volume_available"))
        action("volume_down")
        lowered = wait(lambda s: abs(s.get("volume", -1) - max(0, before["volume"] - 0.05)) < 0.002)
        report["lowered_volume"] = lowered["volume"]
        action("volume_up")
        wait(lambda s: s.get("volume", 0) >= lowered["volume"])
        if not before.get("available"):
            report["transport"] = "No Apple Music session"
            raise RuntimeError("Open Apple Music and play a track before this check.")
        wait(lambda s: s.get("can_toggle"))
        action("toggle")
        wait(lambda s: s.get("playing") != before["playing"])
        action("toggle")
        wait(lambda s: s.get("playing") == before["playing"])
        if not before.get("can_seek"):
            report["limitations"].append("Apple Music does not permit playback position changes.")
        if options.tracks:
            action("next")
            next_song = wait(lambda s: s.get("available") and s.get("title") != before["title"])
            report["next_track"] = next_song["title"]
            if next_song.get("can_previous"):
                action("previous")
                previous_song = wait(lambda s: s.get("title") == before["title"] or
                                     s.get("position", 10) < 2)
                # Apple Music may restart the current song instead of changing it.
                if previous_song.get("title") != before["title"]:
                    action("previous")
                    wait(lambda s: s.get("title") == before["title"])
                report["previous_track"] = "verified"
            else:
                report["previous_track"] = "unavailable"
                report["limitations"].append("Apple Music disables previous after next; track cannot be restored.")
        else:
            report["track_controls"] = "Not exercised; preserves the user's queue."
            if not before.get("can_previous"):
                report["limitations"].append("Apple Music disables previous; the app disables its button.")
        report["transport"] = "passed"
    except (RuntimeError, AssertionError, ValueError, OSError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    finally:
        restoration = {}
        try:
            current = command()
            if before.get("available") and current.get("title") == before["title"]:
                if before.get("can_seek"):
                    command("seek", min(before["duration"], before["position"] +
                                         (time.monotonic() - started if before["playing"] else 0)))
                restoration["track"] = True
                restoration["position"] = "restored" if before.get("can_seek") else "unsupported"
            if before.get("available") and current.get("playing") != before.get("playing"):
                command("play" if before["playing"] else "pause")
            restoration["playing"] = before.get("playing") == command().get("playing")
            command("volume_set", before["volume"])
            command("mute_set", int(before.get("muted", False)))
            restoration["volume"] = True
            report["after"] = command()
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
            restoration["error"] = str(error)
        monitor.close()
        report["restoration"] = restoration
        report["helper_closed"] = monitor.process is None and monitor.control_process is None
        report["passed"] = (report.get("transport") == "passed" and
                             restoration.get("playing") and restoration.get("volume") and
                             report["helper_closed"])
        folder = report_path("dpx770")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "media_control.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert report["passed"]


if __name__ == "__main__":
    main()
