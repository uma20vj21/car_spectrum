"""Compare two JCBA transports in memory; save measurements, never radio audio."""

import argparse
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from car_dsp_lab.audio.radio_decoder import ffmpeg_path
from car_dsp_lab.audio.radio_level import RadioLeveler
from car_dsp_lab.audio.radio_stream import Station, resolve
from car_dsp_lab.common.paths import PROJECT_ROOT


def opus_bandwidths(encoded):
    counts, packet, offset = {}, bytearray(), 0
    while offset + 27 <= len(encoded):
        if encoded[offset:offset + 4] != b'OggS':
            raise ValueError('Invalid Ogg page')
        segments = encoded[offset + 26]
        table = encoded[offset + 27:offset + 27 + segments]
        payload = offset + 27 + segments
        for size in table:
            packet.extend(encoded[payload:payload + size])
            payload += size
            if size == 255:
                continue
            if packet and not packet.startswith((b'OpusHead', b'OpusTags')):
                config = packet[0] >> 3
                bandwidth = (
                    ['NB', 'MB', 'WB'][config // 4] if config < 12 else
                    'SWB' if config < 14 else 'FB' if config < 16 else
                    ['NB', 'WB', 'SWB', 'FB'][(config - 16) // 4]
                )
                counts[bandwidth] = counts.get(bandwidth, 0) + 1
            packet.clear()
        offset = payload
    return counts


def command(binary, args, data):
    result = subprocess.run(
        [binary, '-hide_banner', *args], input=data, capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=20, check=False,
    )
    if result.returncode:
        raise RuntimeError('Audio analysis failed')
    return result


def measure(identifier, normalize=False):
    from websockets.sync.client import connect

    stream = resolve(Station('jcba', identifier, identifier))
    chunks = []
    start = time.monotonic()
    with connect(stream.url, origin='https://www.jcbasimul.com',
                 subprotocols=['listener.fmplapla.com'], open_timeout=10,
                 close_timeout=.5, max_size=2_000_000, max_queue=8) as ws:
        ws.send(stream.token)
        while time.monotonic() - start < 35:
            message = ws.recv(timeout=10)
            if not isinstance(message, bytes):
                raise TypeError('No encoded audio')
            chunks.append(message)
            if sum(map(len, chunks)) > 4_000_000:
                raise RuntimeError('Audio sample exceeds memory limit')
    encoded = b''.join(chunks)
    ffmpeg = ffmpeg_path()
    probe = str(Path(ffmpeg).with_name('ffprobe.exe'))
    meta = json.loads(command(probe, [
        '-loglevel', 'error', '-show_entries',
        'stream=codec_name,sample_rate,channels,bit_rate:stream_tags=encoder',
        '-of', 'json', '-i', 'pipe:0',
    ], encoded).stdout)['streams'][0]
    raw = command(ffmpeg, ['-loglevel', 'error', '-i', 'pipe:0', '-vn',
                           '-f', 'f32le', '-ac', '2', '-ar', '48000', 'pipe:1'], encoded).stdout
    pcm = np.frombuffer(raw, dtype='<f4').reshape(-1, 2)
    seconds = len(pcm) / 48000
    rms = float(np.sqrt(np.mean(pcm.astype(np.float64) ** 2)))
    peak = float(abs(pcm).max())
    result = {
        'station': identifier, 'quality_requested': 'high', 'audio_saved': False,
        'wall_seconds': round(time.monotonic() - start, 2),
        'audio_seconds': round(seconds, 2), 'format': meta,
        'encoded_kbps': round(len(encoded) * 8 / seconds / 1000, 2),
        'peak_dbfs': round(20 * np.log10(max(peak, 1e-12)), 2),
        'rms_dbfs': round(20 * np.log10(max(rms, 1e-12)), 2),
        'samples_over_full_scale_pct': round(float(np.mean(abs(pcm) > 1)) * 100, 6),
        'channel_correlation': round(float(np.corrcoef(pcm.T)[0, 1]), 4),
        'opus_packet_bandwidths': opus_bandwidths(encoded),
    }
    from scipy.signal import welch

    frequencies, density = welch(pcm, fs=48000, nperseg=4096, axis=0)
    power = density.mean(axis=1)
    total = power.sum()
    result['spectral_energy_pct'] = {
        f'{low}-{high}Hz': round(float(power[(frequencies >= low) &
                                           (frequencies < high)].sum() / total * 100), 3)
        for low, high in [(0, 300), (300, 3000), (3000, 8000), (8000, 24000)]
    }
    # loudnorm measures integrated loudness and true peak without saving audio.
    loudness = command(ffmpeg, ['-loglevel', 'info', '-i', 'pipe:0', '-vn',
                                '-af', 'loudnorm=print_format=json', '-f', 'null', '-'], encoded)
    match = re.search(r'\{\s*"input_i"[\s\S]+?\}', loudness.stderr.decode('utf-8', errors='replace'))
    if match:
        values = json.loads(match.group())
        result['integrated_lufs'] = float(values['input_i'])
        result['true_peak_dbtp'] = float(values['input_tp'])
        result['loudness_range_lu'] = float(values['input_lra'])
    if normalize:
        leveler = RadioLeveler()
        started = time.monotonic()
        output = np.concatenate([
            leveler.process(pcm[i:i + 1024]) for i in range(0, len(pcm), 1024)
        ] + [leveler.process(np.zeros((4800, 2), np.float32))])
        elapsed = time.monotonic() - started
        analysis = command(ffmpeg, [
            '-loglevel', 'info', '-f', 'f32le', '-ac', '2', '-ar', '48000', '-i', 'pipe:0',
            '-af', 'loudnorm=print_format=json', '-f', 'null', '-',
        ], output.astype('<f4').tobytes())
        stats = json.loads(re.search(
            r'\{\s*"input_i"[\s\S]+?\}', analysis.stderr.decode('utf-8', errors='replace'),
        ).group())
        result['normalized'] = {
            **leveler.state(), 'output_lufs': float(stats['input_i']),
            'output_true_peak_dbtp': float(stats['input_tp']),
            'processing_seconds': round(elapsed, 3),
            'sample_peak': float(abs(output).max()),
        }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--sample', choices=['1', '2', '3'], default='1')
    parser.add_argument('--normalize', action='store_true')
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(partial(measure, normalize=args.normalize),
                                ['fmyamato', 'fmodawara']))
    suffix = '' if args.sample == '1' else f'_{args.sample}'
    name = 'radio_normalization' if args.normalize else 'jcba_comparison'
    report = PROJECT_ROOT / f'reports/native_radio/{name}_20261014{suffix}.json'
    report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    for result in results:
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
