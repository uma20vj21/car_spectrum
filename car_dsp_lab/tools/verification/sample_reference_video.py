"""Extract a complete, timestamped 0.1-second reference without temporal blending.

Example: python tools/verification/sample_reference_video.py SOURCE --output REPORT
The originals are lossless PNGs. Camera correction belongs in separate outputs.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess


def digest(path):
    """Hash a source incrementally without loading a whole movie into memory."""
    result = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def main():
    """Save every requested frame plus its actual decoded source timestamp."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=0.1)
    args = parser.parse_args()
    if not 0.01 <= args.interval <= 10:
        parser.error("interval must be between 0.01 and 10 seconds")
    source, out = args.source.resolve(strict=True), args.output.resolve()
    frames = out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    if any(frames.iterdir()):
        raise RuntimeError("The frame directory is not empty; existing evidence will not be overwritten")
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate,duration",
        "-of", "json", str(source),
    ]))
    video = next(s for s in metadata["streams"] if s["codec_type"] == "video")
    numerator, denominator = map(float, video["avg_frame_rate"].split("/"))
    rate = numerator / denominator
    # Select the first real source frame at/after each requested time. showinfo
    # retains actual PTS; fps filters can hide which source exposure was chosen.
    expression = f"select=gte(t\\,selected_n*{args.interval}-0.000001),showinfo"
    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(source), "-map", "0:v:0",
        "-an", "-vf", expression, "-fps_mode", "vfr", "-start_number", "0",
        "-compression_level", "5", "-threads", "2", str(frames / "%06d.png"),
    ]
    pattern = re.compile(r"\bn:\s*(\d+).*?\bpts_time:([0-9.e+-]+)")
    records = []
    with (out / "extraction.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   text=True, encoding="utf-8", errors="replace")
        for line in process.stderr:
            log.write(line)
            match = pattern.search(line)
            if match:
                number, actual = int(match[1]), float(match[2])
                records.append({"index": number, "requested_s": round(number * args.interval, 6),
                                "source_pts_s": actual, "file": f"frames/{number:06d}.png"})
                if number % 500 == 0:
                    print(f"Captured {number + 1} frames through {actual:.3f}s", flush=True)
        if process.wait() != 0:
            raise RuntimeError("Frame extraction failed; retained extraction.log describes the error")
    files = sorted(frames.glob("*.png"))
    if len(records) != len(files) or not records:
        raise RuntimeError("Frame files and decoded timestamps do not agree")
    for index, (record, file) in enumerate(zip(records, files)):
        if record["index"] != index or file.name != f"{index:06d}.png":
            raise RuntimeError("A frame is missing or duplicated")
        if index and record["source_pts_s"] <= records[index - 1]["source_pts_s"]:
            raise RuntimeError("Source timestamps are not strictly increasing")
    errors = [abs(r["source_pts_s"] - r["requested_s"]) for r in records]
    manifest = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source": str(source), "source_sha256": digest(source), "metadata": metadata,
        "interval_s": args.interval, "frame_count": len(files),
        "frame_bytes": sum(p.stat().st_size for p in files),
        "sampling": "First source exposure at/after each requested time; no frame interpolation",
        "max_timestamp_error_s": max(errors), "nominal_source_frame_s": 1 / rate,
        "complete_sequence": True, "frames": records,
    }
    (out / "frames.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k not in ("frames", "metadata")}))


if __name__ == "__main__":
    main()
