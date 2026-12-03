"""Read a Larian .loca file (or the .loca inside a localization .pak) into {handle: text}."""
import struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lspk


def parse_loca(b):
    assert b[:4] == b'LOCA'
    n, toff = struct.unpack_from('<II', b, 4)
    out, p, o = {}, 12, toff
    for _ in range(n):
        key = b[p:p + 64].split(b'\0')[0].decode()
        ver, ln = struct.unpack_from('<HI', b, p + 64)
        p += 70
        out[key] = b[o:o + ln].rstrip(b'\0').decode('utf-8', 'replace')
        o += ln
    return out


def load(path):
    if path.endswith('.loca'):
        return parse_loca(open(path, 'rb').read())
    f, entries = lspk.read_package(path)
    big = max(entries, key=lambda e: e['size'])
    f.seek(big['offset'])
    return parse_loca(lspk.decompress(f.read(big['size']), big['flags'] & 0x0f, big['usize']))


if __name__ == '__main__':
    d = load(sys.argv[1])
    print(len(d))
