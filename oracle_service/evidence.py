"""Stable versioned Keccak-256 audit hash for a complete Oracle NLP package.

The hash commits to the whole JSON package, not just the magnitude.
Do not change serialization without bumping the domain/version.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

_ROUNDS = (
  0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
  0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
  0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
  0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
  0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
  0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
_RHO = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)
_MASK = (1 << 64) - 1
_DOMAIN = b"MultiSourceOracle/evidence/v1\x00"


def _rot(v: int, n: int) -> int:
    return ((v << n) | (v >> (64 - n))) & _MASK if n else v


def _keccak_f(a: list[int]) -> None:
    for rc in _ROUNDS:
        c = [a[x] ^ a[x+5] ^ a[x+10] ^ a[x+15] ^ a[x+20] for x in range(5)]
        d = [c[(x-1) % 5] ^ _rot(c[(x+1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                a[x+5*y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5*((2*x+3*y) % 5)] = _rot(a[x+5*y], _RHO[x][y])
        for x in range(5):
            for y in range(5):
                a[x+5*y] = b[x+5*y] ^ ((~b[(x+1)%5+5*y]) & b[(x+2)%5+5*y])
        a[0] ^= rc
        for i in range(25):
            a[i] &= _MASK


def keccak256(message: bytes) -> bytes:
    """Keccak-256 (Ethereum padding), NOT hashlib.sha3_256."""
    rate = 136
    padded = bytearray(message)
    padded.append(0x01)
    padded.extend(b"\x00" * ((rate - (len(padded) % rate) - 1) % rate))
    padded.append(0x80)
    a = [0] * 25
    for offset in range(0, len(padded), rate):
        block = padded[offset:offset+rate]
        for i in range(rate // 8):
            a[i] ^= int.from_bytes(block[8*i:8*i+8], "little")
        _keccak_f(a)
    return b"".join(a[i].to_bytes(8, "little") for i in range(4))


def canonical_json(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def evidence_hash(package: dict) -> str:
    if not isinstance(package, dict):
        raise TypeError("Package must be a JSON object")
    return "0x" + keccak256(_DOMAIN + canonical_json(package)).hex()


def load_package(path: str | Path) -> dict:
    with Path(path).open("r", encoding="utf-8") as f:
        data = json.load(f, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"Invalid JSON numeric constant: {x}")))
    if not isinstance(data, dict):
        raise ValueError("Oracle package must contain a JSON object")
    return data
