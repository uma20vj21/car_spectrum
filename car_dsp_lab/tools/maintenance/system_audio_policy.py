"""Owned API-36 revision-7 x86_64 AVD only: raise the effect RAM budget.

The original AOSP function returns MAX_EFFECTS_MEMORY=512 KiB. No effect,
permission, SELinux, signature, DRM, or route checks are removed. A production
custom OS should change the corresponding source constant and rebuild instead.
Unknown images are rejected by a complete SHA-256 and exact instruction check.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'backups/android_system_dsp_api36/libaudiopolicycomponents.so'
OUTPUT = ROOT / 'reports/android/system_dsp/libaudiopolicycomponents.so'
EXPECTED = 'fae4d974dc5d37cdd8b116da1db20ca466880512c6fb3877876753f106986584'
OFFSET = 0x7C790
INLINE_OFFSET = 0x7C1DE


def main():
    original = SOURCE.read_bytes()
    if hashlib.sha256(original).hexdigest() != EXPECTED:
        raise RuntimeError('Unknown AVD policy library; source rebuild required.')
    if original[OFFSET:OFFSET + 6] != bytes.fromhex('b8 00 02 00 00 c3'):
        raise RuntimeError('Unexpected getMaxEffectsMemory instructions.')
    if original[INLINE_OFFSET:INLINE_OFFSET + 7] != bytes.fromhex('3d 01 02 00 00 72 2b'):
        raise RuntimeError('Unexpected inlined registerEffect budget comparison.')
    changed = bytearray(original)
    changed[OFFSET:OFFSET + 6] = bytes.fromhex('b8 ff ff 00 00 c3')
    changed[INLINE_OFFSET:INLINE_OFFSET + 5] = bytes.fromhex('3d 00 00 01 00')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(changed)
    (OUTPUT.parent / 'policy_budget.json').write_text(json.dumps({
        'avd': 'car_dsp_system_api36', 'image_revision': 7,
        'source_sha256': EXPECTED, 'sha256': hashlib.sha256(changed).hexdigest(),
        'symbol': 'android::EffectDescriptorCollection::getMaxEffectsMemory() const',
        'file_offset': OFFSET, 'original_kib': 512, 'new_kib': 65535,
        'inlined_comparison_offset': INLINE_OFFSET,
        'changed_bytes': sum(a != b for a, b in zip(original, changed)),
    }, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
