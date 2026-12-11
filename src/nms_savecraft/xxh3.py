"""XXH3-64 (xxHash 0.8, seed 0, the default secret) for short inputs, in pure Python.

The game rolls a companion's Xeno Arena classes with it (inputs of 24, 25 and 45
bytes); Savecraft carries no xxhash package, so this is the algorithm's short-input part
only: 0 to 128 bytes. Checked against the published values and the game's own outputs
(tests/test_xenoarena.py).
"""
from __future__ import annotations

M64 = (1 << 64) - 1
PRIME32_1 = 0x9E3779B1
PRIME64_1 = 0x9E3779B185EBCA87
PRIME64_2 = 0xC2B2AE3D27D4EB4F
PRIME64_3 = 0x165667B19E3779F9
PRIME_MX1 = 0x165667919E3779F9
PRIME_MX2 = 0x9FB21C651E98DF25
#: The longest input this port takes (XXH3's 17-128 byte path).
LONGEST = 128

#: XXH3's default secret (kSecret, 192 bytes; the game's copy is byte for byte
#: the same).
SECRET = bytes.fromhex(
    "b8fe6c3923a44bbe7c01812cf721ad1cded46de9839097db7240a4a4b7b3671f"
    "cb79e64eccc0e578825ad07dccff7221b8084674f743248ee03590e6813a264c"
    "3c2852bb91c300cb88d0658b1b532ea371644897a20df94e3819ef46a9deacd8"
    "a8fa763fe39c343ff9dcbbc7c70b4f1d8a51e04bcdb45931c89f7ec9d9787364"
    "eac5ac8334d3ebc3c581a0fffa1363eb170ddd51b7f0da49d316552629d4689e"
    "2b16be587d47a1fc8ff8b8d17ad031ce45cb3a8f95160428afd7fbcabb4b407e")


def _le32(b: bytes, at: int = 0) -> int:
    return int.from_bytes(b[at:at + 4], "little")


def _le64(b: bytes, at: int = 0) -> int:
    return int.from_bytes(b[at:at + 8], "little")


def _rotl64(x: int, r: int) -> int:
    return ((x << r) | (x >> (64 - r))) & M64


def _swap64(x: int) -> int:
    return int.from_bytes(x.to_bytes(8, "little"), "big")


def _fold(a: int, b: int) -> int:
    """The 128-bit product of ``a`` and ``b``, its halves XORed."""
    p = a * b
    return (p & M64) ^ (p >> 64)


def _xxh64_avalanche(h: int) -> int:
    h ^= h >> 33
    h = (h * PRIME64_2) & M64
    h ^= h >> 29
    h = (h * PRIME64_3) & M64
    return h ^ (h >> 32)


def _avalanche(h: int) -> int:
    h ^= h >> 37
    h = (h * PRIME_MX1) & M64
    return h ^ (h >> 32)


def _rrmxmx(h: int, n: int) -> int:
    h ^= _rotl64(h, 49) ^ _rotl64(h, 24)
    h = (h * PRIME_MX2) & M64
    h ^= ((h >> 35) + n) & M64
    h = (h * PRIME_MX2) & M64
    return h ^ (h >> 28)


def _mix16(data: bytes, at: int, s: int) -> int:
    return _fold(_le64(data, at) ^ _le64(SECRET, s), _le64(data, at + 8) ^ _le64(SECRET, s + 8))


def xxh3_64(data: bytes) -> int:
    """XXH3-64 of ``data`` (seed 0, the default secret), as ``xxhash.xxh3_64(data)
    .intdigest()`` gives it. Raises ``ValueError`` past :data:`LONGEST` bytes."""
    data = bytes(data)
    n = len(data)
    if n > LONGEST:
        raise ValueError(f"this XXH3 takes up to {LONGEST} bytes")
    if n == 0:
        return _xxh64_avalanche(_le64(SECRET, 56) ^ _le64(SECRET, 64))
    if n <= 3:
        combined = (data[0] << 16) | (data[n >> 1] << 24) | data[n - 1] | (n << 8)
        return _xxh64_avalanche(combined ^ (_le32(SECRET) ^ _le32(SECRET, 4)))
    if n <= 8:
        flip = _le64(SECRET, 8) ^ _le64(SECRET, 16)
        keyed = (_le32(data, n - 4) + (_le32(data) << 32)) ^ flip
        return _rrmxmx(keyed, n)
    if n <= 16:
        lo = _le64(data) ^ (_le64(SECRET, 24) ^ _le64(SECRET, 32))
        hi = _le64(data, n - 8) ^ (_le64(SECRET, 40) ^ _le64(SECRET, 48))
        return _avalanche((n + _swap64(lo) + hi + _fold(lo, hi)) & M64)
    acc = (n * PRIME64_1) & M64
    if n > 32:
        if n > 64:
            if n > 96:
                acc += _mix16(data, 48, 96) + _mix16(data, n - 64, 112)
            acc += _mix16(data, 32, 64) + _mix16(data, n - 48, 80)
        acc += _mix16(data, 16, 32) + _mix16(data, n - 32, 48)
    acc += _mix16(data, 0, 0) + _mix16(data, n - 16, 16)
    return _avalanche(acc & M64)
