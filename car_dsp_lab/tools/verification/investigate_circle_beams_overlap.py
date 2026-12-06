"""Measure Circle Beams where upper and lower white arcs meet in the two recordings."""

import argparse
import base64
import json
import subprocess
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pygame
from build_dpx9000_effects import coordinates
from compare_circle_beams import panel, start_worker
from prepare_dragon_x_reference import core_values, corrected, fit_grid
from review_dpx9000_revision import rendered_sites
from verify_dragon_x import to_rgb

from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.models.dpx9000 import Info9000, Visual9000
from car_dsp_lab.models.reference_config import load_reference
from car_dsp_lab.processing.dpx9000_geometry import WHITE, XX, YY
from car_dsp_lab.processing.dpx9000_modes import DotSequence
from car_dsp_lab.views.reference_view import ReferenceRenderer

OUT = PROJECT_ROOT / 'reports/reference_9000/circle_beams_overlap_20261130'
ASSET = 'src/car_dsp_lab/assets/dpx9000/circle_beams.json'
BEFORE = PROJECT_ROOT / 'backups/circle_beams_centerline_before_20261130.zip'
CENTRE = WHITE & (YY >= 14) & (YY <= 16)
WINDOWS = {'210930': (34, 282), '211635': (21, 266)}
HIGH_SEED = ((12, 1), (398, -2), (398, 198), (12, 200))
LOW_PLANE = ((3.0, -1.0), (157.0, -1.0), (157.0, 76.0), (3.0, 76.0))


def decode(path, size):
    """Read 30 Hz camera frames and stereo 48 kHz PCM from the same input file."""
    def samples(options, dtype):
        result = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(path),
                                 *options, 'pipe:1'], capture_output=True, check=True)
        return np.frombuffer(result.stdout, dtype)

    width, height = size
    rgb = samples(['-an', '-f', 'rawvideo', '-pix_fmt', 'rgb24'], 'u1')
    pcm = samples(['-vn', '-ac', '2', '-ar', '48000', '-f', 'f32le'], '<f4')
    return rgb.reshape(-1, height, width, 3), pcm.reshape(-1, 2)


def measure_camera(frames, name):
    """Find the display plane from optical peaks and retain bright white emitter cores."""
    quads = np.repeat(np.array(LOW_PLANE, float)[None], len(frames), axis=0)
    if name == '210930':
        anchor = 58
        key, _ = fit_grid(frames[anchor], HIGH_SEED)
        first, end = WINDOWS[name]
        for sequence in (range(anchor, first - 1, -1), range(anchor + 1, end)):
            plane = key
            for index in sequence:
                try:
                    plane, _ = fit_grid(frames[index], plane, multistart=False)
                except ValueError:
                    # In a nearly dark frame the preceding readable plane is sufficient.
                    pass
                quads[index] = plane
    white = np.zeros((len(frames), *WHITE.shape), bool)
    red = np.zeros_like(white)
    # Also retain the optical intensities to check sensitivity to camera thresholds.
    cores = np.zeros((*white.shape, 3), np.float32)
    visible = np.zeros_like(white)
    for i in range(*WINDOWS[name]):
        red[i], _, values = core_values(frames[i], quads[i])
        r, g, b = np.moveaxis(values, -1, 0)
        white[i] = (g > 155) & (b > 145) & (g > .8 * r) & WHITE
        cores[i] = values
        y, x = coordinates(quads[i], 64, 32)
        h, w = frames[i].shape[:2]
        visible[i] = WHITE & (x >= 0) & (x < w - 1) & (y >= 0) & (y < h - 1)
    return white, red, quads, cores, visible


def measure_app(pcm, length, previous):
    """Read the production renderer and record which attacks contributed to each frame."""
    engine, packet, now, origin = start_worker()
    controller = engine.controller
    player = controller.display.patterns.beams
    whites = np.zeros((length, *WHITE.shape), bool)
    reds = np.zeros_like(whites)
    primary = np.zeros_like(whites)
    shared = np.zeros_like(whites)
    groups = np.zeros((length, 4), int)
    echoes = set()
    try:
        for i in range(length):
            end = (i + 1) * 1600
            packet['pcm'] = base64.b64encode(pcm[max(0, end - 4096):end].tobytes()).decode()
            now[0] = origin + (i + 1) / 30
            engine.apply(packet)
            controller.tick()
            frame = controller.visual
            canvas = engine.renderer.canvas(controller.analyzer.heights, visual=frame)
            reds[i], whites[i] = rendered_sites(canvas, controller.config.center_roi)
            full = np.zeros_like(WHITE)
            halves = np.zeros((2, *WHITE.shape), bool)
            for corner, (dots, arcs) in enumerate(zip(player._tracks, player._arcs, strict=True)):
                for a, b in pairwise(arcs):
                    if abs(b.start - a.start - 0.14) < 1e-7 and a.rate == b.rate:
                        echoes.add((corner, b.start))
                for arc in arcs:
                    age = player._time - arc.start
                    if age < -1e-9:
                        continue
                    pose = dots.at(age * arc.rate, loop=False) == 2
                    full |= pose
                    halves[corner // 2] |= previous[corner].at(age * arc.rate, loop=False) == 2
                    groups[i, corner] += 1
                    if (corner, arc.start) not in echoes:
                        primary[i] |= pose
            np.testing.assert_array_equal(full, whites[i])
            shared[i] = whites[i] | (halves[0] & halves[1] & CENTRE)
    finally:
        controller.close()
    return whites, reds, primary, groups, shared


def first_pass(tracks):
    """Use the known timing of the four tracks during the original 66-frame passage."""
    phases = np.full((66, 4), -1, int)
    for i, (start, track) in enumerate(zip((0, 3, 3, 3), tracks, strict=True)):
        phases[start:start + len(track.frames), i] = np.arange(len(track.frames))
    return phases


def exterior_phases(hardware, visible, tracks):
    """Choose one pose per corner using only observable dots outside the centre rows."""
    phases = []
    for i, track in enumerate(tracks):
        side = (XX < 32) if i % 2 == 0 else (XX >= 32)
        side = side & ((YY < 14) if i < 2 else (YY > 16)) & WHITE
        # The empty first candidate represents a corner that is not emitting a ring.
        templates = (track.frames[:, side] == 2).astype(np.float32)
        templates = np.vstack([np.zeros_like(templates[:1]), templates])
        target = (hardware[:, side] & visible[:, side]).astype(np.float32)
        sizes = target.sum(1)[:, None] + visible[:, side].astype(np.float32) @ templates.T
        errors = sizes - 2 * (target @ templates.T)
        phases.append(errors.argmin(1) - 1)
    return np.column_stack(phases)


def layer_poses(tracks, phases):
    """Return the upper and lower groups separately at the prescribed corner positions."""
    halves = np.zeros((2, len(phases), *WHITE.shape), bool)
    for i, track in enumerate(tracks):
        lit = phases[:, i] >= 0
        halves[i // 2, lit] |= track.frames[phases[lit, i]] == 2
    return halves


def contact_region(hardware):
    """Select central columns using only arc dots immediately above and below them."""
    count = len(hardware)
    upper = hardware[:, 10:14].reshape(count, 4, 8, 8).sum((1, 3))
    lower = hardware[:, 17:21].reshape(count, 4, 8, 8).sum((1, 3))
    tiles = (upper >= 2) & (lower >= 2)
    return np.repeat(tiles, 8, axis=1)[:, None, :] & CENTRE


def score(actual, expected, region=WHITE):
    """Count exact common, missing and extra sites and their pooled F1."""
    a, b = actual & region, expected & region
    common = int((a & b).sum())
    missing = int(b.sum()) - common
    extra = int(a.sum()) - common
    return {'common': common, 'missing': missing, 'extra': extra,
            'f1': 2 * common / max(1, 2 * common + missing + extra),
            'recall': common / max(1, common + missing)}


def geometry_scores(hardware, visible, phases, previous, current):
    """Change the artwork while holding every corner's pose and entry time fixed."""
    old_upper, old_lower = layer_poses(previous, phases)
    shape = layer_poses(current, phases).any(axis=0)
    shared = shape | (old_upper & old_lower & CENTRE)
    regions = {'panel': WHITE, 'exterior': WHITE & ~CENTRE, 'middle': CENTRE,
               'contact': contact_region(hardware)}
    measured = {
        label: {area: score(pattern, hardware, mask & visible) for area, mask in regions.items()}
        for label, pattern in (('current', shape), ('before_centerline', old_upper | old_lower),
                               ('both_halves_agree', shared))
    }
    measured['contact_frames'] = int(regions['contact'].any((1, 2)).sum())
    return measured, shape


def wide_frames(frames):
    """Count central rows with at least 24 consecutive white sites out of 32."""
    rows = np.stack([frames[:, y, y % 2::2] for y in (14, 15, 16)], axis=1)
    spans = np.lib.stride_tricks.sliding_window_view(rows, 24, axis=2)
    return int(spans.all(axis=-1).any((1, 2)).sum())


def draw_panel(renderer, roi, red, white, size):
    """Draw through the real 9000MJ renderer and validate the two emitter layers."""
    visual = Visual9000(Info9000('text', 'Circle Beams'), red, white)
    canvas = renderer.canvas(np.zeros(11), visual=visual)
    red_pixels, white_pixels = rendered_sites(canvas, roi)
    np.testing.assert_array_equal(red, red_pixels)
    np.testing.assert_array_equal(white, white_pixels)
    return panel(canvas, roi, size)


def blit_image(surface, rgb, point, size):
    """Draw a registered panel into its labelled comparison column."""
    picture = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
    surface.blit(pygame.transform.smoothscale(picture, size), point)


def save_contact(path, camera, plane, red, hardware, shape, renderer, roi):
    """Show the same ring positions plus a colour-coded readout of the three centre rows."""
    hi_res = (1024, 512)
    optical = corrected(camera, plane, hi_res)
    app = draw_panel(renderer, roi, red, shape, hi_res)
    blend = ((optical.astype(np.uint16) + app) // 2).astype('u1')
    width, height = 352, 176
    sheet = pygame.Surface((3 * width, 368))
    sheet.fill((12, 16, 20))
    font = pygame.font.SysFont('meiryo', 16)
    text_colour = (234, 239, 241)
    for i, (rgb, title) in enumerate(zip((optical, app, blend),
            ('実機　2.43秒', 'アプリ　実機と同じ円弧の位置', '50% 重ね合わせ'), strict=True)):
        sheet.blit(font.render(title, True, text_colour), (i * width + 8, 3))
        blit_image(sheet, rgb, (i * width, 30), (width, height))
    sheet.blit(font.render('中央3行の白ドット', True, text_colour), (20, 219))
    colours = ((216, 237, 239), (255, 174, 51), (87, 170, 255))
    masks = (hardware & shape, hardware & ~shape, shape & ~hardware)
    for i, (colour, mask, title) in enumerate(zip(colours, masks,
            ('両方で点灯', '実機のみ', 'アプリのみ'), strict=True)):
        x = 260 + i * 245
        pygame.draw.circle(sheet, colour, (x, 232), 5)
        count = int((mask & CENTRE).sum())
        sheet.blit(font.render(f'{title}　{count}点', True, text_colour), (x + 13, 219))
    for y in (14, 15, 16):
        row = 270 + (y - 14) * 32
        for x in range(y % 2, 64, 2):
            position = (24 + x * 16, row)
            pygame.draw.circle(sheet, (52, 57, 63), position, 4, width=1)
            for colour, mask in zip(colours, masks, strict=True):
                if mask[y, x]:
                    pygame.draw.circle(sheet, colour, position, 6)
    pygame.image.save(sheet, path)


def save_playback(path, recording, frames, planes, red, white, renderer, roi):
    """Keep the same source clock and audio in a device / actual app comparison."""
    first, end = WINDOWS['210930']
    size = (480, 240)
    sheet = pygame.Surface((2 * size[0], size[1] + 32))
    font = pygame.font.SysFont('meiryo', 17)
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
               '-s', f'{sheet.get_width()}x{sheet.get_height()}', '-r', '30', '-i', 'pipe:0',
               '-ss', str(first / 30), '-i', str(recording), '-map', '0:v:0', '-map', '1:a:0',
               '-t', str((end - first) / 30), '-c:v', 'libx264', '-crf', '19', '-pix_fmt',
               'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        with encoder.stdin as pipe:
            for i in range(first, end):
                sheet.fill((12, 16, 20))
                for x, label in ((0, f'実機　元録画 {i / 30:.2f}秒'), (size[0], 'アプリ　同じ録画音声')):
                    sheet.blit(font.render(label, True, 'white'), (x + 8, 3))
                blit_image(sheet, corrected(frames[i], planes[i], size), (0, 32), size)
                app = draw_panel(renderer, roi, red[i], white[i], size)
                blit_image(sheet, app, (size[0], 32), size)
                pipe.write(to_rgb(sheet).tobytes())
        if encoder.wait():
            raise RuntimeError('Circle Beams comparison video encoding failed')


def main():
    """Measure both recordings and write only the results and presentation evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video-dir', type=Path, default=Path.home() / 'Videos')
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with ZipFile(BEFORE) as original:
        previous = [DotSequence(item) for item in json.loads(original.read(ASSET))['tracks']]
    asset = json.loads((PROJECT_ROOT / ASSET).read_text('utf-8'))
    current = [DotSequence(item) for item in asset['tracks']]
    pygame.font.init()
    config, photo = load_reference()
    renderer = ReferenceRenderer(config, photo)
    results = {}
    for name, size in (('210930', (400, 208)), ('211635', (166, 80))):
        source = args.video_dir / f'レコーディング 2026-11-29 {name}.mp4'
        frames, pcm = decode(source, size)
        hw, hw_red, planes, cores, visible = measure_camera(frames, name)
        app, app_red, primary, groups, shared = measure_app(pcm, len(frames), previous)
        first, end = WINDOWS[name]
        span = slice(first, end)
        rest = slice(100, 124) if name == '210930' else slice(86, 111)
        device_counts = hw[rest].sum((1, 2))
        app_counts = app[rest].sum((1, 2))
        group_counts = groups[rest].sum(1)
        audit = results[name] = {
            'window': [first, end], 'white_same_clock': score(app[span], hw[span], visible[span]),
            'primary_without_echo': score(primary[span], hw[span], visible[span]),
            'all_frames': len(frames), 'wide_frames': wide_frames(app),
            'wide_frames_when_both_halves_agree': wide_frames(shared),
            'rest_window': [rest.start, rest.stop],
            'rest_hardware_range': [int(device_counts.min()), int(device_counts.max())],
            'rest_app_range': [int(app_counts.min()), int(app_counts.max())],
            'rest_visible_groups_range': [int(group_counts.min()), int(group_counts.max())],
        }
        if name == '210930':
            first_wave = slice(34, 100)
            later = slice(124, 282)
            audit['first_pass'], shape = geometry_scores(hw[first_wave], visible[first_wave],
                                                        first_pass(current), previous, current)
            phases = exterior_phases(hw[later], visible[later], previous)
            audit['later_passes'], _ = geometry_scores(hw[later], visible[later], phases,
                                                       previous, current)
            held = slice(201, 282)
            audit['unused_by_contact_fit'], _ = geometry_scores(
                hw[held], visible[held], phases[held.start - later.start:], previous, current)
            r, g, b = np.moveaxis(cores[first_wave], -1, 0)
            sensitivity = {}
            for threshold in (140, 145, 155, 165, 170):
                lit = (g > threshold) & (b > threshold - 10) & (g > .8 * r) & WHITE
                sensitivity[threshold] = score(shape, lit, contact_region(lit) & visible[first_wave])
            audit['contact_threshold_sensitivity'] = sensitivity
            # Test whether a single audio / video offset could explain the timing error.
            offsets = {k: score(app[first+k:end+k], hw[span], visible[span])['f1']
                       for k in range(-15, 16)}
            best = max(offsets, key=offsets.get)
            audit['best_offset_within_half_second'] = {'frames': best, 'f1': offsets[best]}
            index = 73
            pose = shape[index - first_wave.start]
            audit['example_frame_73'] = score(pose, hw[index], CENTRE & visible[index])
            save_contact(args.out / 'overlap.png', frames[index], planes[index], hw_red[index],
                         hw[index], pose, renderer, config.center_roi)
            save_playback(args.out / 'same_audio.mp4', source, frames, planes, app_red, app,
                          renderer, config.center_roi)
        print(name, 'complete', flush=True)
    (args.out / 'measurements.json').write_text(json.dumps(results, indent=2) + '\n', 'utf-8')


if __name__ == '__main__':
    main()
