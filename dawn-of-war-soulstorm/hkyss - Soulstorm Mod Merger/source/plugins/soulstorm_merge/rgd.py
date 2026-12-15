import argparse
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rgdhash import lookup2

T_FLOAT = 0
T_INT = 1
T_BOOL = 2
T_STRING = 3
T_WSTRING = 4
T_TABLE = 100
T_TABLE_INT = 101

CHUNKY_MAGIC = b"Relic Chunky\r\n\x1a\x00"


class Table:
    def __init__(self, kind=T_TABLE):
        self.kind = kind
        self.entries = []
        self.layout = None

    def get(self, key):
        h = key if isinstance(key, int) else lookup2(key)
        for entry in self.entries:
            if entry[0] == h:
                return entry
        return None

    def value(self, key):
        entry = self.get(key)
        return None if entry is None else entry[2]

    def set(self, key, value):
        h = key if isinstance(key, int) else lookup2(key)
        for i, entry in enumerate(self.entries):
            if entry[0] == h:
                self.entries[i] = (h, entry[1], value)
                return
        raise KeyError(key)


def _decode_value(kind, buf, off, end):
    if kind == T_FLOAT:
        return struct.unpack_from("<f", buf, off)[0], 4
    if kind == T_INT:
        return struct.unpack_from("<I", buf, off)[0], 4
    if kind == T_BOOL:
        return buf[off] != 0, 1
    if kind == T_STRING:
        stop = buf.index(b"\0", off)
        return buf[off:stop].decode("latin-1"), stop + 1 - off
    if kind == T_WSTRING:
        pos = off
        while buf[pos:pos + 2] != b"\0\0":
            pos += 2
        return buf[off:pos].decode("utf-16-le"), pos + 2 - off
    if kind in (T_TABLE, T_TABLE_INT):
        table, size = _decode_table(kind, buf, off, end)
        return table, size
    raise ValueError("unknown type %d" % kind)


def _decode_table(kind, buf, off, end):
    count = struct.unpack_from("<I", buf, off)[0]
    raw_entries = [struct.unpack_from("<III", buf, off + 4 + i * 12) for i in range(count)]
    data_start = off + 4 + count * 12
    table = Table(kind)
    order = sorted(range(count), key=lambda i: raw_entries[i][2])
    values = {}
    sizes = {}
    for idx in order:
        h, k, o = raw_entries[idx]
        value, size = _decode_value(k, buf, data_start + o, end)
        values[idx] = value
        sizes[idx] = size
    layout = []
    pos = 0
    for idx in order:
        o = raw_entries[idx][2]
        if o < pos:
            raise ValueError("overlapping data")
        layout.append((idx, o - pos, bytes(buf[data_start + pos:data_start + o])))
        pos = o + sizes[idx]
    for idx in range(count):
        h, k, o = raw_entries[idx]
        table.entries.append((h, k, values[idx]))
    table.layout = (order, [gap for _, _, gap in layout])
    return table, pos + data_start - off


def _encode_value(kind, value):
    if kind == T_FLOAT:
        return struct.pack("<f", value)
    if kind == T_INT:
        return struct.pack("<I", value & 0xFFFFFFFF)
    if kind == T_BOOL:
        return b"\x01" if value else b"\x00"
    if kind == T_STRING:
        return value.encode("latin-1") + b"\0"
    if kind == T_WSTRING:
        return value.encode("utf-16-le") + b"\0\0"
    if kind in (T_TABLE, T_TABLE_INT):
        return _encode_table(value)
    raise ValueError("unknown type %d" % kind)


def _encode_table(table):
    count = len(table.entries)
    if table.layout is not None and len(table.layout[0]) == count:
        order, gaps = table.layout
    else:
        order, gaps = list(range(count)), [b""] * count
    offsets = [0] * count
    blob = bytearray()
    for idx, gap in zip(order, gaps):
        blob += gap
        offsets[idx] = len(blob)
        h, k, v = table.entries[idx]
        blob += _encode_value(k, v)
    head = bytearray(struct.pack("<I", count))
    for idx, (h, k, v) in enumerate(table.entries):
        head += struct.pack("<III", h, k, offsets[idx])
    return bytes(head + blob)


class Chunk:
    def __init__(self, ctype, cid, version, name, data):
        self.ctype = ctype
        self.cid = cid
        self.version = version
        self.name = name
        self.data = data


class Rgd:
    def __init__(self):
        self.header = b""
        self.chunks = []
        self.root = None
        self.unknown = 0
        self.tail = b""

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            return cls.parse(f.read())

    @classmethod
    def parse(cls, raw):
        if raw[:16] != CHUNKY_MAGIC:
            raise ValueError("not a Relic Chunky file")
        rgd = cls()
        rgd.header = raw[16:24]
        pos = 24
        while pos < len(raw):
            ctype = raw[pos:pos + 4].decode("latin-1")
            cid = raw[pos + 4:pos + 8].decode("latin-1")
            version, size, name_len = struct.unpack_from("<III", raw, pos + 8)
            name = raw[pos + 20:pos + 20 + name_len]
            start = pos + 20 + name_len
            data = raw[start:start + size]
            rgd.chunks.append(Chunk(ctype, cid, version, name, data))
            pos = start + size
        for chunk in rgd.chunks:
            if chunk.ctype == "DATA" and chunk.cid == "AEGD":
                crc, length = struct.unpack_from("<II", chunk.data, 0)
                body = chunk.data[8:8 + length]
                rgd.unknown = crc
                rgd.root, used = _decode_table(T_TABLE, body, 0, length)
                rgd.tail = bytes(body[used:]) + bytes(chunk.data[8 + length:])
                rgd.length_extra = len(body) - used
                chunk.data = None
        return rgd

    def dumps(self):
        out = bytearray(CHUNKY_MAGIC + self.header)
        for chunk in self.chunks:
            if chunk.data is None:
                body = _encode_table(self.root)
                extra = self.tail[:self.length_extra]
                after = self.tail[self.length_extra:]
                body = body + extra
                data = struct.pack("<II", zlib.crc32(body) & 0xFFFFFFFF if self.crc_mode == "crc32" else self.unknown, len(body)) + body + after
            else:
                data = chunk.data
            out += chunk.ctype.encode("latin-1") + chunk.cid.encode("latin-1")
            out += struct.pack("<III", chunk.version, len(data), len(chunk.name)) + chunk.name
            out += data
        return bytes(out)

    crc_mode = "keep"


class Names:
    def __init__(self, path=None):
        self.by_hash = {}
        if path and os.path.exists(path):
            with open(path, encoding="latin-1") as f:
                for line in f:
                    name = line.rstrip("\r\n")
                    if name:
                        self.by_hash[lookup2(name)] = name

    def name(self, h):
        return self.by_hash.get(h, "0x%08x" % h)


def _fmt(kind, value):
    if kind == T_FLOAT:
        return repr(round(value, 6))
    if kind == T_STRING:
        return '"%s"' % value
    if kind == T_WSTRING:
        return 'L"%s"' % value
    if kind == T_BOOL:
        return "true" if value else "false"
    return str(value)


def walk(table, names, prefix=""):
    for h, kind, value in table.entries:
        key = prefix + names.name(h)
        if kind in (T_TABLE, T_TABLE_INT):
            ref = value.value(0x49D60FAE)
            yield key, kind, ref if ref is not None else ""
            yield from walk(value, names, key + ".")
        else:
            yield key, kind, value


def dump(table, names, prefix=""):
    lines = []
    for key, kind, value in walk(table, names, prefix):
        if kind in (T_TABLE, T_TABLE_INT):
            lines.append("%s = {%s}" % (key, value))
        else:
            lines.append("%s = %s" % (key, _fmt(kind, value)))
    return lines


def main():
    ap = argparse.ArgumentParser(description="Read, dump and round trip Dawn of War RGD files")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("file")
    d.add_argument("--names")
    r = sub.add_parser("roundtrip")
    r.add_argument("root")
    args = ap.parse_args()
    if args.cmd == "dump":
        names = Names(args.names)
        rgd = Rgd.load(args.file)
        for line in dump(rgd.root, names):
            print(line)
    elif args.cmd == "roundtrip":
        ok = bad = 0
        crc_match = crc_other = 0
        for dirpath, _, files in os.walk(args.root):
            for fn in files:
                if not fn.lower().endswith(".rgd"):
                    continue
                path = os.path.join(dirpath, fn)
                with open(path, "rb") as f:
                    raw = f.read()
                try:
                    rgd = Rgd.parse(raw)
                    out = rgd.dumps()
                except Exception as exc:
                    bad += 1
                    print("FAIL %s %s" % (path, exc))
                    continue
                if out == raw:
                    ok += 1
                else:
                    bad += 1
                    print("DIFF %s" % path)
                body = _encode_table(rgd.root) + rgd.tail[:rgd.length_extra]
                if zlib.crc32(body) & 0xFFFFFFFF == rgd.unknown:
                    crc_match += 1
                else:
                    crc_other += 1
        print("identical %d, failed %d, crc32 of body matches header %d, does not %d" % (ok, bad, crc_match, crc_other))


if __name__ == "__main__":
    main()
