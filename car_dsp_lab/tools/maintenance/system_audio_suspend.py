"""Selective suspension exemption for the owned API36 revision7 x86_64 AVD.

Equivalent to the authored-type exception in 0001-car-dsp-output-policy.patch.
The release compiler inlines the predicate twice. Preserve all existing UUID,
permission and CFI checks; extend only the two final predicate branches.
Unknown binaries are rejected. Never use this for a phone or another OS image.
"""
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'backups/android_system_dsp_api36/audioserver'
OUTPUT = ROOT/'reports/android/system_dsp/framework/audioserver'
EXPECTED = 'f2f9fe76a7c33644d5d62669ad0cdd49a6d220b25edd0fd3d061e0792a13dd02'
UUID = struct.pack('<IHHH6B',0x6d681b02,0x1074,0x4b54,0xa6f3,0x62,0x52,0x29,0x05,0x70,0x01)
SITES = [(0x14636e,0x146178,0x146284,bytes.fromhex('0f 85 10 ff ff ff')),
         (0x143189,0x143283,0x142f06,bytes.fromhex('0f 85 77 fd ff ff'))]
STUBS = [0x269e80,0x269eb0]
CONSTANT = 0x269ee0


def branch(opcode, address, target):
    return opcode+struct.pack('<i',target-address-len(opcode)-4)


def main():
    original = SOURCE.read_bytes()
    if hashlib.sha256(original).hexdigest() != EXPECTED:
        raise RuntimeError('Unknown audioserver; a source rebuild is required')
    if any(original[0x269e70:0x26c000]):
        raise RuntimeError('Expected unused executable-segment padding')
    phoff = struct.unpack_from('<Q',original,32)[0]
    phsize = struct.unpack_from('<H',original,54)[0]
    header = phoff+3*phsize
    if struct.unpack_from('<IIQQQQQQ',original,header)[:7] != (1,5,0x70000,0x70000,0x70000,0x1f9e70,0x1f9e70):
        raise RuntimeError('Unexpected executable segment layout')
    result = bytearray(original)
    for (site,excluded,eligible,expected),stub in zip(SITES,STUBS):
        if original[site:site+6] != expected:
            raise RuntimeError('Unexpected suspension predicate branch')
        # Original ZF=1 means a pre-existing exemption (DynamicsProcessing).
        code = branch(b'\x0f\x84',stub,excluded)
        code += bytes.fromhex('f3 0f 6f 00') # movdqu (%rax), %xmm0; descriptor type
        code += branch(bytes.fromhex('66 0f ef 05'),stub+len(code),CONSTANT)
        code += bytes.fromhex('66 0f 38 17 c0') # ptest xmm0,xmm0
        code += branch(b'\x0f\x84',stub+len(code),excluded)
        code += branch(b'\xe9',stub+len(code),eligible)
        assert len(code)==34
        result[stub:stub+len(code)] = code
        result[site:site+6] = branch(b'\xe9',site,stub)+b'\x90'
    result[CONSTANT:CONSTANT+16] = UUID
    # Extend the existing RX LOAD by 128 bytes into verified zero padding;
    # no new writable executable segment, relocations or symbol addresses.
    struct.pack_into('<QQ',result,header+32,0x1f9ef0,0x1f9ef0)
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_bytes(result)
    (OUTPUT.parent/'suspension_policy.json').write_text(json.dumps({
        'avd':'car_dsp_system_api36','source_sha256':EXPECTED,
        'sha256':hashlib.sha256(result).hexdigest(),'sites':[hex(s[0]) for s in SITES],
        'exempt_type':'6d681b02-1074-4b54-a6f3-625229057001',
        'preserves_other_exemptions':True,'source_equivalent':'tools/android_system/patches/0001-car-dsp-output-policy.patch',
    },indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
