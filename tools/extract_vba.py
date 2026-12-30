"""Извлечение исходников VBA из vbaProject.bin (CFB + MS-OVBA) без внешних библиотек."""
import struct, sys, os, math

def read_cfb(data):
    assert data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
    ss = 1 << struct.unpack_from('<H', data, 30)[0]
    mss = 1 << struct.unpack_from('<H', data, 32)[0]
    nfat, dir_start, _, cutoff, minifat_start, nminifat, difat_start, ndifat = struct.unpack_from('<IIIIIIII', data, 44)
    sect = lambda i: data[(i + 1) * ss:(i + 2) * ss]
    difat = list(struct.unpack_from('<109I', data, 76))
    s = difat_start
    while s not in (0xFFFFFFFE, 0xFFFFFFFF) and ndifat > 0:
        d = struct.unpack('<%dI' % (ss // 4), sect(s))
        difat += d[:-1]; s = d[-1]; ndifat -= 1
    fat = []
    for s in difat:
        if s in (0xFFFFFFFF, 0xFFFFFFFE): continue
        fat += struct.unpack('<%dI' % (ss // 4), sect(s))
    def chain(start):
        out = bytearray(); s = start; n = 0
        while s < 0xFFFFFFFA and n < len(fat) + 5:
            out += sect(s); s = fat[s]; n += 1
        return bytes(out)
    dirdata = chain(dir_start)
    ents = []
    for i in range(0, len(dirdata), 128):
        e = dirdata[i:i + 128]
        nl = struct.unpack_from('<H', e, 64)[0]
        name = e[:max(0, nl - 2)].decode('utf-16le', 'replace')
        typ = e[66]
        left, right, child = struct.unpack_from('<III', e, 68)
        start = struct.unpack_from('<I', e, 116)[0]
        size = struct.unpack_from('<Q', e, 120)[0] & 0xFFFFFFFF
        ents.append(dict(name=name, typ=typ, left=left, right=right, child=child, start=start, size=size))
    minifat = struct.unpack('<%dI' % (len(chain(minifat_start)) // 4), chain(minifat_start)) if nminifat else ()
    ministream = chain(ents[0]['start'])
    def mini(start, size):
        out = bytearray(); s = start; n = 0
        while s < 0xFFFFFFFA and n < len(minifat) + 5:
            out += ministream[s * mss:(s + 1) * mss]; s = minifat[s]; n += 1
        return bytes(out[:size])
    streams = {}
    def walk(idx, path):
        if idx == 0xFFFFFFFF or idx >= len(ents): return
        e = ents[idx]
        walk(e['left'], path); walk(e['right'], path)
        p = path + [e['name']]
        if e['typ'] == 2:
            streams['/'.join(p)] = mini(e['start'], e['size']) if e['size'] < cutoff else chain(e['start'])[:e['size']]
        elif e['typ'] == 1:
            walk(e['child'], p)
    walk(ents[0]['child'], [])
    return streams

def decompress(buf):
    assert buf[0] == 1, 'bad signature'
    out = bytearray(); pos = 1
    while pos < len(buf):
        h = struct.unpack_from('<H', buf, pos)[0]
        size = (h & 0x0FFF) + 3; comp = h & 0x8000
        end = min(pos + size, len(buf)); pos += 2
        cstart = len(out)
        if not comp:
            out += buf[pos:pos + 4096]; pos += 4096; continue
        while pos < end:
            flags = buf[pos]; pos += 1
            for bit in range(8):
                if pos >= end: break
                if flags & (1 << bit):
                    tok = struct.unpack_from('<H', buf, pos)[0]; pos += 2
                    diff = len(out) - cstart
                    bc = max(4, math.ceil(math.log2(diff))) if diff > 1 else 4
                    lmask = 0xFFFF >> bc
                    length = (tok & lmask) + 3
                    off = ((tok & ~lmask & 0xFFFF) >> (16 - bc)) + 1
                    for _ in range(length): out.append(out[-off])
                else:
                    out.append(buf[pos]); pos += 1
    return bytes(out)

def parse_dir(d):
    pos = 0; mods = []; cur = None; codepage = 1251
    while pos + 6 <= len(d):
        rid, size = struct.unpack_from('<HI', d, pos); pos += 6
        if rid == 0x0009: size = 6           # PROJECTVERSION: поле размера врет
        body = d[pos:pos + size]; pos += size
        if rid == 0x0003: codepage = struct.unpack('<H', body)[0]
        elif rid == 0x0019: cur = dict(name=body.decode('cp%d' % codepage, 'replace')); mods.append(cur)
        elif rid == 0x001A and cur is not None: cur['stream'] = body.decode('cp%d' % codepage, 'replace')
        elif rid == 0x0032 and cur is not None: cur['stream_u'] = body.decode('utf-16le', 'replace')
        elif rid == 0x0031 and cur is not None: cur['offset'] = struct.unpack('<I', body)[0]
        elif rid == 0x0021 and cur is not None: cur['kind'] = 'std'
        elif rid == 0x0022 and cur is not None: cur['kind'] = 'cls'
        elif rid == 0x0010: break
    return codepage, mods

data = open(sys.argv[1], 'rb').read()
st = read_cfb(data)
dkey = [k for k in st if k.lower().endswith('vba/dir')][0]
root = dkey[:-3]
codepage, mods = parse_dir(decompress(st[dkey]))
print('codepage', codepage, 'modules', len(mods))
outdir = sys.argv[2]
for m in mods:
    key = root + m.get('stream_u', m.get('stream'))
    if key not in st:
        key = root + m['stream']
    src = decompress(st[key][m['offset']:]).decode('cp%d' % codepage, 'replace')
    open(os.path.join(outdir, m['name'] + '.txt'), 'w', encoding='utf-8').write(src)
    print(f"{m['name']:34s} {m.get('kind','?'):4s} {len(src):8d} симв.")
