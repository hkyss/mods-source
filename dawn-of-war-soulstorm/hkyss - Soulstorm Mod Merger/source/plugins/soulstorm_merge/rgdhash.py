import sys

MASK = 0xFFFFFFFF


def _mix(a, b, c):
    a = (a - b - c) & MASK; a ^= c >> 13
    b = (b - c - a) & MASK; b ^= (a << 8) & MASK
    c = (c - a - b) & MASK; c ^= b >> 13
    a = (a - b - c) & MASK; a ^= c >> 12
    b = (b - c - a) & MASK; b ^= (a << 16) & MASK
    c = (c - a - b) & MASK; c ^= b >> 5
    a = (a - b - c) & MASK; a ^= c >> 3
    b = (b - c - a) & MASK; b ^= (a << 10) & MASK
    c = (c - a - b) & MASK; c ^= b >> 15
    return a, b, c


def lookup2(data, initval=0):
    if isinstance(data, str):
        data = data.encode("latin-1")
    length = len(data)
    a = b = 0x9E3779B9
    c = initval
    k = 0
    remaining = length
    while remaining >= 12:
        a = (a + int.from_bytes(data[k:k + 4], "little")) & MASK
        b = (b + int.from_bytes(data[k + 4:k + 8], "little")) & MASK
        c = (c + int.from_bytes(data[k + 8:k + 12], "little")) & MASK
        a, b, c = _mix(a, b, c)
        k += 12
        remaining -= 12
    c = (c + length) & MASK
    tail = data[k:]
    n = len(tail)
    if n >= 11: c = (c + (tail[10] << 24)) & MASK
    if n >= 10: c = (c + (tail[9] << 16)) & MASK
    if n >= 9: c = (c + (tail[8] << 8)) & MASK
    if n >= 8: b = (b + (tail[7] << 24)) & MASK
    if n >= 7: b = (b + (tail[6] << 16)) & MASK
    if n >= 6: b = (b + (tail[5] << 8)) & MASK
    if n >= 5: b = (b + tail[4]) & MASK
    if n >= 4: a = (a + (tail[3] << 24)) & MASK
    if n >= 3: a = (a + (tail[2] << 16)) & MASK
    if n >= 2: a = (a + (tail[1] << 8)) & MASK
    if n >= 1: a = (a + tail[0]) & MASK
    a, b, c = _mix(a, b, c)
    return c


if __name__ == "__main__":
    for word in sys.argv[1:]:
        print("%08x %s" % (lookup2(word), word))
