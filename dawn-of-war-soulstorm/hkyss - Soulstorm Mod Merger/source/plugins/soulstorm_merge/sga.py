import argparse
import fnmatch
import os
import struct
import sys
import zlib


class SgaFile:
    def __init__(self, path, name, flags, offset, csize, usize):
        self.path = path
        self.name = name
        self.flags = flags
        self.offset = offset
        self.csize = csize
        self.usize = usize


class Sga:
    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            raw = f.read(180)
            if len(raw) == 180 and raw[:8] == b"_ARCHIVE":
                raw += f.read(max(struct.unpack_from("<I", raw, 172)[0], struct.unpack_from("<I", raw, 176)[0] - 180))
        self.raw = raw
        if raw[:8] != b"_ARCHIVE":
            raise ValueError("not an SGA archive")
        version = struct.unpack_from("<I", raw, 8)[0]
        if version != 2:
            raise ValueError("unsupported SGA version %d" % version)
        self.archive_name = raw[28:156].decode("utf-16-le").split("\0")[0]
        header_size, data_offset = struct.unpack_from("<II", raw, 172)
        base = 180
        self.data_offset = data_offset
        vo, vc, fo, fc, io, ic, so, sc = struct.unpack_from("<IHIHIHIH", raw, base)
        strings = base + so

        def string_at(off):
            start = strings + off
            end = raw.index(b"\0", start)
            return raw[start:end].decode("latin-1")

        folders = []
        for i in range(fc):
            name_off, sub_first, sub_last, file_first, file_last = struct.unpack_from("<IHHHH", raw, base + fo + i * 12)
            folders.append((string_at(name_off), file_first, file_last))
        entries = []
        for i in range(ic):
            entries.append(struct.unpack_from("<IIIII", raw, base + io + i * 20))
        self.drives = []
        for i in range(vc):
            off = base + vo + i * 138
            alias = raw[off:off + 64].split(b"\0")[0].decode("latin-1")
            self.drives.append(alias)
        self.files = []
        for folder_name, first, last in folders:
            for j in range(first, last):
                name_off, flags, offset, csize, usize = entries[j]
                name = string_at(name_off)
                full = (folder_name + "\\" + name) if folder_name else name
                self.files.append(SgaFile(full, name, flags, offset, csize, usize))

    def read(self, entry):
        with open(self.path, "rb") as f:
            f.seek(self.data_offset + entry.offset)
            blob = f.read(entry.csize)
        if entry.flags == 0:
            return bytes(blob)
        data = zlib.decompress(blob)
        if len(data) != entry.usize:
            raise ValueError("size mismatch for %s" % entry.path)
        return data


def main():
    ap = argparse.ArgumentParser(description="List or extract Dawn of War SGA v2 archives")
    ap.add_argument("archive")
    ap.add_argument("pattern", nargs="?", default="*")
    ap.add_argument("--out")
    args = ap.parse_args()
    sga = Sga(args.archive)
    pattern = args.pattern.replace("/", "\\").lower()
    count = 0
    for entry in sga.files:
        if not fnmatch.fnmatchcase(entry.path.lower(), pattern):
            continue
        count += 1
        if args.out:
            target = os.path.join(args.out, *entry.path.split("\\"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(sga.read(entry))
        else:
            print("%s\t%d\t%d\t%d" % (entry.path, entry.flags, entry.csize, entry.usize))
    print("%d files" % count, file=sys.stderr)


if __name__ == "__main__":
    main()
