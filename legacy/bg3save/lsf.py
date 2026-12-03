"""Minimal pure-Python LSF (Larian binary resource) reader, v6/v7, V2 node/attr metadata.
Outputs a nested dict tree: {'name':..., 'attrs':{...}, 'children':[...]}"""
import struct, sys, json, ctypes, uuid, zlib
sys.path.insert(0, __file__.rsplit('/', 1)[0])
import lspk

_lz4 = lspk._lz4
_lz4.LZ4_decompress_safe_usingDict.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_int,
                                                ctypes.c_char_p, ctypes.c_int]


def lz4_frame(src):
    assert src[:4] == b'\x04\x22\x4d\x18', src[:4]
    flg = src[4]; bd = src[5]
    maxbs = {4: 64 << 10, 5: 256 << 10, 6: 1 << 20, 7: 4 << 20}[(bd >> 4) & 7]
    i = 6
    if flg & 0x08: i += 8
    if flg & 0x01: i += 4
    i += 1
    out = bytearray()
    while True:
        bs = struct.unpack_from('<I', src, i)[0]; i += 4
        if bs == 0: break
        unc = bs & 0x80000000; bs &= 0x7fffffff
        blk = bytes(src[i:i + bs]); i += bs
        if flg & 0x10: i += 4
        if unc:
            out += blk; continue
        d = bytes(out[-65536:])
        buf = ctypes.create_string_buffer(maxbs)
        r = _lz4.LZ4_decompress_safe_usingDict(blk, buf, len(blk), maxbs, d, len(d))
        if r < 0: raise ValueError('lz4 frame block error')
        out += buf.raw[:r]
    return bytes(out)


def section(f, usize, csize, method):
    if usize == 0: return b''
    if csize == 0: return f.read(usize)
    data = f.read(csize)
    if method == 2:
        if data[:4] == b'\x04\x22\x4d\x18': return lz4_frame(data)
        return lspk.lz4_fast(data, usize)
    if method == 3: return lspk.zstd_decompress(data, usize)
    if method == 1: return zlib.decompress(data)
    raise ValueError(method)


def read_str(b):
    return b.split(b'\0')[0].decode('utf-8', 'replace')


def parse_value(t, b):
    if t == 1: return b[0]
    if t == 2: return struct.unpack('<h', b)[0]
    if t == 3: return struct.unpack('<H', b)[0]
    if t == 4: return struct.unpack('<i', b)[0]
    if t == 5: return struct.unpack('<I', b)[0]
    if t == 6: return round(struct.unpack('<f', b)[0], 4)
    if t == 7: return struct.unpack('<d', b)[0]
    if t in (8, 9, 10): return list(struct.unpack('<%di' % (len(b) // 4), b))
    if 11 <= t <= 18: return [round(x, 4) for x in struct.unpack('<%df' % (len(b) // 4), b)]
    if t == 19: return bool(b[0])
    if t in (20, 21, 22, 23, 29, 30): return read_str(b)
    if t in (24, 32): return struct.unpack('<Q', b)[0]
    if t == 26: return struct.unpack('<q', b)[0]
    if t == 27: return struct.unpack('<b', b)[0]
    if t == 25: return b.hex()
    if t == 31:
        # Larian byte order for UUIDs
        bb = bytearray(b)
        for k in range(8, 16, 2): bb[k], bb[k + 1] = bb[k + 1], bb[k]
        return str(uuid.UUID(bytes_le=bytes(bb)))
    if t in (28, 33):
        ver = struct.unpack_from('<H', b, 0)[0]
        n = struct.unpack_from('<i', b, 2)[0]
        handle = read_str(b[6:6 + n])
        return {'handle': handle, 'version': ver}
    return b.hex()


def read_lsf(path):
    import io
    f = io.BytesIO(path) if isinstance(path, (bytes, bytearray)) else open(path, 'rb')
    magic, ver, eng = struct.unpack('<4sIQ', f.read(16))
    assert magic == b'LSOF' and ver >= 5, (magic, ver)
    if ver >= 6:
        su, sc, ku, kc, nu, nc, au, ac, vu, vc, cflags, _, _, fmt = struct.unpack('<10IBBHI', f.read(48))
    else:
        su, sc, nu, nc, au, ac, vu, vc, cflags, _, _, fmt = struct.unpack('<8IBBHI', f.read(40))
    method = cflags & 0x0f
    names_b = section(f, su, sc, method)
    nodes_b = section(f, nu, nc, method)
    attrs_b = section(f, au, ac, method)
    vals_b = section(f, vu, vc, method)
    # names
    names = []
    p = 0
    nh = struct.unpack_from('<I', names_b, p)[0]; p += 4
    for _ in range(nh):
        cnt = struct.unpack_from('<H', names_b, p)[0]; p += 2
        bucket = []
        for _ in range(cnt):
            l = struct.unpack_from('<H', names_b, p)[0]; p += 2
            bucket.append(names_b[p:p + l].decode('utf-8')); p += l
        names.append(bucket)
    nm = lambda h: names[h >> 16][h & 0xffff]
    ext = (fmt == 1)
    nodes = []
    if ext:
        for k in range(0, len(nodes_b), 16):
            h, parent, nxt, fa = struct.unpack_from('<IiiI', nodes_b, k)
            nodes.append({'name': nm(h), 'parent': parent, 'fa': fa})
    else:
        for k in range(0, len(nodes_b), 12):
            h, fa, parent = struct.unpack_from('<Iii', nodes_b, k)
            nodes.append({'name': nm(h), 'parent': parent, 'fa': fa})
    for n in nodes:
        n['attrs'] = {}; n['children'] = []
    if ext:
        al = [struct.unpack_from('<IIiI', attrs_b, k) for k in range(0, len(attrs_b), 16)]
        for n in nodes:
            a = n['fa']
            while a >= 0 and a < len(al):
                h, tl, nxt, off = al[a]
                t, ln = tl & 0x3f, tl >> 6
                n['attrs'][nm(h)] = parse_value(t, vals_b[off:off + ln])
                a = nxt
    else:
        off = 0
        for k in range(0, len(attrs_b), 12):
            h, tl, ni = struct.unpack_from('<IIi', attrs_b, k)
            t, ln = tl & 0x3f, tl >> 6
            nodes[ni]['attrs'][nm(h)] = parse_value(t, vals_b[off:off + ln])
            off += ln
    roots = []
    for n in nodes:
        (nodes[n['parent']]['children'] if n['parent'] >= 0 else roots).append(n)
    for n in nodes:
        del n['parent'], n['fa']
        if not n['children']: del n['children']
        if not n['attrs']: del n['attrs']
    return roots


if __name__ == '__main__':
    tree = read_lsf(sys.argv[1])
    json.dump(tree, open(sys.argv[2], 'w'), indent=1, ensure_ascii=False)
