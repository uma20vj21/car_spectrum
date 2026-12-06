"""Legacy process blocks; separate endpoints only."""

import numpy as np
import time
from car_dsp_lab.common.audio_constants import BLOCK
from car_dsp_lab.processing.crossfade import Crossfade


def process_blocks(session, processor):
    replacement = transition = None
    primed = False
    while not session.stop_requested.is_set():
        goal = max(8192, session.max_callback_frames + BLOCK)
        session.renderer.prefill = goal
        session.clock.target = 4096 + goal
        if not primed:
            if session.raw.available < session.clock.target:
                session.stop_requested.wait(0.002)
                continue
            primed = True
        if session.ready.available >= goal or session.ready.free < BLOCK:
            session.stop_requested.wait(0.002)
            continue
        block = session.clock.pull(session.raw, buffered_frames=session.ready.available)
        if block is None:
            session.stop_requested.wait(0.002)
            continue
        begin = time.perf_counter()
        with session.lock:
            if session.pending is not None and replacement is None:
                replacement, session.pending = session.pending, None
                transition = Crossfade(False, frames=4800)
                transition.set_wet(True)
        dry, wet = processor.process(block)
        if replacement is not None:
            new_dry, new_wet = replacement.process(block)
            # Both paths must update: stale dry gain caused A/B jumps.
            wet = transition.mix(wet, new_wet)
            gains = transition.last_gains
            dry = dry * (1 - gains[:, None]) + new_dry * gains[:, None]
            if transition.amount == 1:
                processor, replacement, transition = replacement, None, None
                session.report("updated", "PC音声へ新しい音場を反映しました")
        processed = session.limiter.process(session.compare.mix(dry, wet))
        session.max_output_peak = max(session.max_output_peak, float(np.max(abs(processed))))
        session.max_limiter_reduction_db = max(
            session.max_limiter_reduction_db, session.limiter.last_reduction_db
        )
        session.ready.write(processed)
        session.processed_frames += BLOCK
        session.last_block = processed
        session.max_process_ms = max(session.max_process_ms, (time.perf_counter() - begin) * 1000)
