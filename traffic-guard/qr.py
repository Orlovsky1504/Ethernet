"""A small QR code encoder: bytes, versions 1-10, correction M or L.

Enough for the text a phone needs to join a Wi-Fi network; no packages needed.
"""

# Index 0 is version 1: (error correction bytes per block, number of blocks).
BLOCKS = {
    "M": ((10, 1), (16, 1), (26, 1), (18, 2), (24, 2),
          (16, 4), (18, 4), (22, 4), (22, 5), (26, 5)),
    "L": ((7, 1), (10, 1), (15, 1), (20, 1), (26, 1),
          (18, 2), (20, 2), (24, 2), (30, 2), (18, 4)),
}
LEVEL_BITS = {"M": 0, "L": 1}
TOTAL = (26, 44, 70, 100, 134, 172, 196, 242, 292, 346)  # bytes of a symbol
ALIGN = ((), (6, 18), (6, 22), (6, 26), (6, 30), (6, 34),
         (6, 22, 38), (6, 24, 42), (6, 26, 46), (6, 28, 50))

MASKS = (
    lambda x, y: (x + y) % 2 == 0,
    lambda x, y: y % 2 == 0,
    lambda x, y: x % 3 == 0,
    lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0,
    lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
    lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
)


def _multiply(a, b):
    """In GF(256) with the polynomial of QR codes."""
    product = 0
    for bit in range(7, -1, -1):
        product = (product << 1) ^ ((product >> 7) * 0x11D)
        product ^= ((b >> bit) & 1) * a
    return product


def _correction(data, length):
    """Reed-Solomon remainder of the data."""
    divisor = [0] * (length - 1) + [1]
    root = 1
    for _ in range(length):
        for i in range(length):
            divisor[i] = _multiply(divisor[i], root)
            if i + 1 < length:
                divisor[i] ^= divisor[i + 1]
        root = _multiply(root, 2)
    remainder = [0] * length
    for byte in data:
        factor = byte ^ remainder.pop(0)
        remainder.append(0)
        for i, coefficient in enumerate(divisor):
            remainder[i] ^= _multiply(coefficient, factor)
    return remainder


# "The bytes that follow are UTF-8" (ECI 26). Without it a scanner guesses, and
# may show Russian letters as Japanese ones. Plain ASCII needs no mark.
UTF8_MARK = "0111" + "00011010"


def _header(payload, version):
    """The bits in front of the bytes of the text."""
    mark = "" if payload.isascii() else UTF8_MARK
    return mark + "0100" + format(len(payload),
                                  "016b" if version >= 10 else "08b")


def _codewords(payload, version, level):
    """Data and correction bytes, interleaved as they are placed."""
    ecc, blocks = BLOCKS[level][version - 1]
    room = TOTAL[version - 1] - ecc * blocks
    bits = _header(payload, version)
    bits += "".join(format(byte, "08b") for byte in payload)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    short, longer = divmod(room, blocks)
    parts, at = [], 0
    for i in range(blocks):
        size = short + (i >= blocks - longer)  # longer blocks come last
        parts.append(data[at:at + size])
        at += size
    checks = [_correction(part, ecc) for part in parts]
    result = [part[i] for i in range(short + 1)
              for part in parts if i < len(part)]
    return result + [check[i] for i in range(ecc) for check in checks]


def capacity(version, level, ascii_only=True):
    """Bytes of text that fit."""
    ecc, blocks = BLOCKS[level][version - 1]
    header = 4 + (16 if version >= 10 else 8)
    if not ascii_only:
        header += len(UTF8_MARK)
    return ((TOTAL[version - 1] - ecc * blocks) * 8 - header) // 8


def _penalty(grid):
    size = len(grid)
    score = 0
    lines = ["".join("1" if dot else "0" for dot in row) for row in grid]
    lines += ["".join(column) for column in zip(*lines)]
    for line in lines:
        run = 1
        for i in range(1, size + 1):
            if i < size and line[i] == line[i - 1]:
                run += 1
                continue
            if run >= 5:
                score += run - 2
            run = 1
        for pattern in ("10111010000", "00001011101"):
            at = line.find(pattern)
            while at >= 0:
                score += 40
                at = line.find(pattern, at + 1)
    for y in range(size - 1):
        for x in range(size - 1):
            if grid[y][x] == grid[y][x + 1] == grid[y + 1][x] == grid[y + 1][x + 1]:
                score += 3
    dark = sum(map(sum, grid))
    score += abs(dark * 20 - size * size * 10) // (size * size) * 10
    return score


def encode(text):
    """Rows of booleans, True is a dark module, without the quiet zone.

    ValueError if the text does not fit into version 10.
    """
    payload = text.encode("utf-8")
    fits = next(((v, level) for level in ("M", "L") for v in range(1, 11)
                 if len(payload) <= capacity(v, level, payload.isascii())), None)
    if not fits:
        raise ValueError("текст слишком длинный для QR-кода")
    version, level = fits
    size = 17 + 4 * version
    grid = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x, y, dark):
        grid[y][x], fixed[y][x] = bool(dark), True

    for i in range(size):  # timing lines
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    places = ALIGN[version - 1]
    for cx in places:
        for cy in places:
            if (cx, cy) in ((6, 6), (6, places[-1]), (places[-1], 6)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)
    if version >= 7:
        rest = version
        for _ in range(12):
            rest = (rest << 1) ^ ((rest >> 11) * 0x1F25)
        bits = version << 12 | rest
        for i in range(18):
            dark = bits >> i & 1
            put(size - 11 + i % 3, i // 3, dark)
            put(i // 3, size - 11 + i % 3, dark)

    def format_bits(mask):
        data = LEVEL_BITS[level] << 3 | mask
        rest = data
        for _ in range(10):
            rest = (rest << 1) ^ ((rest >> 9) * 0x537)
        bits = (data << 10 | rest) ^ 0x5412
        first = ([(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
                 + [(14 - i, 8) for i in range(9, 15)])
        second = ([(size - 1 - i, 8) for i in range(8)]
                  + [(8, size - 15 + i) for i in range(8, 15)])
        for places_ in (first, second):
            for i, (x, y) in enumerate(places_):
                put(x, y, bits >> i & 1)
        put(8, size - 8, True)

    format_bits(0)  # reserves the modules before the data is placed
    words = _codewords(payload, version, level)
    bit = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for step in range(size):
            for x in (right, right - 1):
                upward = (right + 1) & 2 == 0
                y = size - 1 - step if upward else step
                if not fixed[y][x] and bit < len(words) * 8:
                    grid[y][x] = bool(words[bit // 8] >> (7 - bit % 8) & 1)
                    bit += 1
        right -= 2

    def masked(mask):
        format_bits(mask)
        return [[dot != (not fixed[y][x] and MASKS[mask](x, y))
                 for x, dot in enumerate(row)] for y, row in enumerate(grid)]

    return min((masked(mask) for mask in range(8)), key=_penalty)
