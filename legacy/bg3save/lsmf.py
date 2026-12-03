"""Reader for the LSMF block ("NewAge") in BG3 saves: the serialized ECS world.
Layout (after LennardF1989/BG3-ImHex-Patterns lsmf.pat, adjusted by inspection):
  header 48 bytes: magic 'LSMF', u32 version, u64 hash, u64 blockOffset, u64 blockSize,
                   u32 nameBlockSize, u16 numComponents, u16 ?, u64 ?
  all offsets below are relative to BASE = 48
  names block at blockOffset (concatenated, no separators)
  component table at blockOffset + nameBlockSize, 48 bytes each:
      u64 nameOffset, u32 nameSize, u32 ?, u64 hash, u32 structSize, u32 version,
      u64 numElements, u64 dataOffset
  component data: numElements * structSize bytes at dataOffset (fixed part; variable
  data such as strings and arrays lives elsewhere and is referenced by u64 offsets).
"""
import struct, sys, json, uuid

BASE = 48


class LSMF:
    def __init__(self, b):
        self.b = b
        (mag, self.version, self.hash, self.bo, self.bs, self.nbs, self.nc, _, _) = \
            struct.unpack_from('<4sIQQQIHHQ', b, 0)
        assert mag == b'LSMF', mag
        self.comps = {}
        self.order = []
        t = BASE + self.bo + self.nbs
        for i in range(self.nc):
            no, ns, unk, h, ss, ver, ne, do = struct.unpack_from('<QIIQIIQQ', b, t + i * 48)
            name = b[BASE + self.bo + no:BASE + self.bo + no + ns].decode('ascii', 'replace')
            c = dict(name=name, size=ss, version=ver, count=ne, offset=do, unk=unk, index=i)
            self.comps[name] = c
            self.order.append(c)

    def rows(self, name):
        c = self.comps[name]
        for k in range(c['count']):
            o = BASE + c['offset'] + k * c['size']
            yield self.b[o:o + c['size']]

    def at(self, off, n):
        return self.b[BASE + off:BASE + off + n]

    def guid(self, raw):
        bb = bytearray(raw)
        for k in range(8, 16, 2):
            bb[k], bb[k + 1] = bb[k + 1], bb[k]
        return str(uuid.UUID(bytes_le=bytes(bb)))

    def string(self, row, pos):
        """core TranslatedString_Entry / string view: u64 offset, u32 size, u32 ?"""
        off, n, _ = struct.unpack_from('<QII', row, pos)
        if off == 0xffffffffffffffff or n == 0 or n > 4096:
            return None
        return self.at(off, n).split(b'\0')[0].decode('utf-8', 'replace')

    def entities(self):
        return [self.guid(r) for r in self.rows('core.v0.EntityId')]


def summary(path):
    import os
    b = open(path, 'rb').read()
    m = LSMF(b)
    out = [dict(name=c['name'], size=c['size'], version=c['version'], count=c['count'], offset=c['offset'])
           for c in m.order]
    return m, out


if __name__ == '__main__':
    m, s = summary(sys.argv[1])
    for c in s:
        print('%-70s v%-2d size=%-5d count=%-6d off=%d' % (c['name'], c['version'], c['size'], c['count'], c['offset']))
