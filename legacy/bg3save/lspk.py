"""Minimal pure-Python reader for Larian LSPK v18 packages (BG3 .lsv/.pak)."""
import struct, sys, os, zlib, ctypes

_zstd = ctypes.CDLL('libzstd.so.1')
_zstd.ZSTD_decompress.restype = ctypes.c_size_t
_zstd.ZSTD_decompress.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
_zstd.ZSTD_isError.argtypes = [ctypes.c_size_t]
_lz4 = ctypes.CDLL('liblz4.so.1')
_lz4.LZ4_decompress_safe.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]


def zstd_decompress(data, usize):
    buf = ctypes.create_string_buffer(usize)
    r = _zstd.ZSTD_decompress(buf, usize, data, len(data))
    if _zstd.ZSTD_isError(r):
        raise ValueError('zstd error')
    return buf.raw[:r]


def lz4_fast(data, usize):
    buf = ctypes.create_string_buffer(usize)
    r = _lz4.LZ4_decompress_safe(data, buf, len(data), usize)
    if r < 0:
        raise ValueError('lz4 error')
    return buf.raw[:r]


def lz4_block_decompress(src, usize):
    dst = bytearray()
    i, n = 0, len(src)
    while i < n:
        tok = src[i]; i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1
                lit += b
                if b != 255:
                    break
        dst += src[i:i + lit]; i += lit
        if i >= n:
            break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1
                ml += b
                if b != 255:
                    break
        ml += 4
        start = len(dst) - off
        if off >= ml:
            dst += dst[start:start + ml]
        else:
            for k in range(ml):
                dst.append(dst[start + k])
    return bytes(dst)


def lz4_frame_decompress(src):
    assert src[:4] == b'\x04\x22\x4d\x18'
    flg = src[4]; bd = src[5]
    i = 6
    if flg & 0x08: i += 8  # content size
    if flg & 0x01: i += 4  # dict id
    i += 1  # header checksum
    out = bytearray()
    bchk = flg & 0x10
    while True:
        bs = struct.unpack_from('<I', src, i)[0]; i += 4
        if bs == 0:
            break
        unc = bs & 0x80000000; bs &= 0x7fffffff
        blk = src[i:i + bs]; i += bs
        if bchk: i += 4
        if unc:
            out += blk
        else:
            # linked blocks: decompress with history prefix
            out += lz4_block_decompress_hist(blk, out)
    return bytes(out)


def lz4_block_decompress_hist(src, hist):
    base = len(hist)
    dst = bytearray(hist)
    i, n = 0, len(src)
    while i < n:
        tok = src[i]; i += 1
        lit = tok >> 4
        if lit == 15:
            while True:
                b = src[i]; i += 1; lit += b
                if b != 255: break
        dst += src[i:i + lit]; i += lit
        if i >= n: break
        off = src[i] | (src[i + 1] << 8); i += 2
        ml = tok & 15
        if ml == 15:
            while True:
                b = src[i]; i += 1; ml += b
                if b != 255: break
        ml += 4
        start = len(dst) - off
        if off >= ml:
            dst += dst[start:start + ml]
        else:
            for k in range(ml): dst.append(dst[start + k])
    return bytes(dst[base:])


def decompress(data, method, usize):
    if method == 0:
        return data
    if method == 1:
        return zlib.decompress(data)
    if method == 2:
        if data[:4] == b'\x04\x22\x4d\x18':
            return lz4_frame_decompress(data)
        return lz4_fast(data, usize)
    if method == 3:
        return zstd_decompress(data, usize)
    raise ValueError('unsupported compression %d' % method)


def read_package(path):
    f = open(path, 'rb')
    hdr = f.read(40)
    assert hdr[:4] == b'LSPK'
    ver, flo, fls = struct.unpack_from('<IQI', hdr, 4)
    assert ver == 18, ver
    f.seek(flo)
    nfiles, csize = struct.unpack('<II', f.read(8))
    raw = lz4_block_decompress(f.read(csize), nfiles * 272)
    entries = []
    for k in range(nfiles):
        e = raw[k * 272:(k + 1) * 272]
        name = e[:256].split(b'\0')[0].decode('utf-8')
        o1, o2, part, flags, sod, us = struct.unpack_from('<IHBBII', e, 256)
        entries.append(dict(name=name, offset=o1 | (o2 << 32), part=part, flags=flags, size=sod, usize=us))
    return f, entries


def extract(path, outdir):
    f, entries = read_package(path)
    for e in entries:
        f.seek(e['offset'])
        data = f.read(e['size'])
        data = decompress(data, e['flags'] & 0x0f, e['usize'])
        out = os.path.join(outdir, e['name'])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, 'wb').write(data)
        print(e['name'], e['flags'], e['size'], len(data))


if __name__ == '__main__':
    extract(sys.argv[1], sys.argv[2])


def read_entry(f, e):
    """Return the decompressed bytes of one package entry."""
    assert e.get('part', 0) == 0, 'multi-part packages not supported'
    f.seek(e['offset'])
    return decompress(f.read(e['size']), e['flags'] & 0x0f, e['usize'] or e['size'])
