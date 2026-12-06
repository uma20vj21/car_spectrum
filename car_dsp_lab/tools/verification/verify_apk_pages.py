"""Check all bundled ELF PT_LOAD alignments and uncompressed ZIP offsets."""
import json
from pathlib import Path
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    result = []
    with zipfile.ZipFile(ROOT/'reports/android/car_dsp_lab.apk') as apk:
        for info in apk.infolist():
            if not info.filename.startswith('lib/') or not info.filename.endswith('.so'):
                continue
            data = apk.read(info)
            if data[:5] != b'\x7fELF\x02':
                raise RuntimeError('Expected supported 64-bit ELF')
            offset = struct.unpack_from('<Q',data,32)[0]
            size,count = struct.unpack_from('<HH',data,54)
            alignments = [struct.unpack_from('<Q',data,offset+i*size+48)[0]
                          for i in range(count) if struct.unpack_from('<I',data,offset+i*size)[0] == 1]
            with (ROOT/'reports/android/car_dsp_lab.apk').open('rb') as raw:
                raw.seek(info.header_offset+26)
                name,extra = struct.unpack('<HH',raw.read(4))
            zip_offset = info.header_offset+30+name+extra
            ok = bool(alignments and min(alignments)>=16384 and
                      (info.compress_type != zipfile.ZIP_STORED or zip_offset%16384==0))
            result.append({'library':info.filename,'load_alignments':alignments,'zip_offset':zip_offset,'ok':ok})
    output = {'libraries':result,'ok':bool(result) and all(x['ok'] for x in result),
              'scope':'Static ELF/ZIP compatibility only; not a 16-KiB runtime test.'}
    (ROOT/'reports/android/apk_pages_20261026.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    print(json.dumps(output))
    return 0 if output['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
