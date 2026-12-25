import difflib


class Hunk:
    def __init__(self, start, end, lines):
        self.start = start
        self.end = end
        self.lines = lines
        self.keys = [key(line) for line in lines]

    def equals(self, other):
        return (self.start, self.end, self.keys) == (other.start, other.end, other.keys)

    def collides(self, other):
        if self.start == self.end and other.start == other.end:
            return False
        if self.start == self.end:
            return other.start < self.start < other.end
        if other.start == other.end:
            return self.start < other.start < self.end
        return max(self.start, other.start) < min(self.end, other.end)


def key(line):
    return line.rstrip()


def split(data):
    lines = data.decode("latin-1").split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.rstrip("\r") for line in lines]


def join(lines):
    return "".join(line + "\r\n" for line in lines).encode("latin-1")


def unique_positions(keys, lo, hi):
    found = {}
    for i in range(lo, hi):
        found[keys[i]] = -1 if keys[i] in found else i
    return {k: i for k, i in found.items() if i >= 0}


def anchors(a, alo, ahi, b, blo, bhi):
    in_b = unique_positions(b, blo, bhi)
    pairs = [(i, in_b[k]) for k, i in unique_positions(a, alo, ahi).items() if k in in_b]
    pairs.sort()
    piles = []
    for i, j in pairs:
        lo, hi = 0, len(piles)
        while lo < hi:
            mid = (lo + hi) // 2
            if piles[mid][1] < j:
                lo = mid + 1
            else:
                hi = mid
        node = (i, j, piles[lo - 1] if lo else None)
        if lo == len(piles):
            piles.append(node)
        else:
            piles[lo] = node
    chain = []
    node = piles[-1] if piles else None
    while node is not None:
        chain.append(node[:2])
        node = node[2]
    return chain[::-1]


def changes(a, alo, ahi, b, blo, bhi):
    while alo < ahi and blo < bhi and a[alo] == b[blo]:
        alo += 1
        blo += 1
    while alo < ahi and blo < bhi and a[ahi - 1] == b[bhi - 1]:
        ahi -= 1
        bhi -= 1
    if alo == ahi or blo == bhi:
        return [(alo, ahi, blo, bhi)] if alo < ahi or blo < bhi else []
    chain = anchors(a, alo, ahi, b, blo, bhi)
    if not chain:
        matcher = difflib.SequenceMatcher(None, a[alo:ahi], b[blo:bhi], autojunk=False)
        return [
            (alo + i1, alo + i2, blo + j1, blo + j2)
            for tag, i1, i2, j1, j2 in matcher.get_opcodes()
            if tag != "equal"
        ]
    found = []
    for i, j in chain:
        found += changes(a, alo, i, b, blo, j)
        alo, blo = i + 1, j + 1
    return found + changes(a, alo, ahi, b, blo, bhi)


def slide(start, lines, base, limit):
    while start < limit and key(lines[0]) == key(base[start]):
        lines = lines[1:] + [base[start]]
        start += 1
    return start, lines


def hunks(base, lines):
    a = [key(line) for line in base]
    b = [key(line) for line in lines]
    raw = changes(a, 0, len(a), b, 0, len(b))
    found = []
    for n, (i1, i2, j1, j2) in enumerate(raw):
        new = lines[j1:j2]
        if i1 == i2:
            limit = raw[n + 1][0] if n + 1 < len(raw) else len(base)
            i1, new = slide(i1, new, base, limit)
            i2 = i1
        found.append(Hunk(i1, i2, new))
    return found


def merge_text(base, layers):
    base = split(base)
    accepted = []
    left_out = []
    for mod, data in reversed(layers):
        own = hunks(base, split(data))
        clash = next(((h, o, k) for h in own for o, k in accepted if h.collides(k) and not h.equals(k)), None)
        if clash is not None:
            hunk, owner, kept = clash
            left_out.append((mod, owner, max(hunk.start, kept.start) + 1))
            continue
        accepted += [(mod, h) for h in own if not any(h.equals(k) for _, k in accepted)]
    order = {mod: n for n, (mod, _) in enumerate(layers)}
    accepted.sort(key=lambda item: (item[1].start, item[1].end, order[item[0]]))
    out = []
    at = 0
    for _, hunk in accepted:
        out += base[at:hunk.start] + hunk.lines
        at = hunk.end
    return join(out + base[at:]), left_out
