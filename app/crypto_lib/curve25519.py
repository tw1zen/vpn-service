# -*- coding: utf-8 -*-
"""
Pure-Python X25519 key exchange (RFC 7748).
Нужен для генерации ключей WireGuard без внешних зависимостей.

Реализация: Montgomery ladder, little-endian, P = 2**255 - 19.
"""

P = 2 ** 255 - 19
A24 = 121665


def _clamp(k: bytes) -> bytes:
    k = bytearray(k)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    return bytes(k)


def x25519(k: bytes, u: bytes) -> bytes:
    if len(k) != 32 or len(u) != 32:
        raise ValueError("k and u must be 32 bytes")

    k = _clamp(k)
    x1 = int.from_bytes(u, "little")
    x2, z2 = 1, 0
    x3, z3 = x1, 1
    swap = 0

    for t in range(254, -1, -1):
        k_t = (k[t >> 3] >> (t & 7)) & 1
        swap ^= k_t
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        swap = k_t

        A = (x2 + z2) % P
        AA = (A * A) % P
        B = (x2 - z2) % P
        BB = (B * B) % P
        E = (AA - BB) % P
        C = (x3 + z3) % P
        D = (x3 - z3) % P
        DA = (D * A) % P
        CB = (C * B) % P
        x3 = ((DA + CB) ** 2) % P
        z3 = (x1 * ((DA - CB) ** 2)) % P
        x2 = (AA * BB) % P
        z2 = (E * ((AA + (A24 * E) % P) % P)) % P

    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2

    z2_inv = pow(z2, P - 2, P)
    result = (x2 * z2_inv) % P
    return result.to_bytes(32, "little")


# ===== Ключи WireGuard =====

def generate_private_key() -> bytes:
    import secrets
    sk = secrets.token_bytes(32)
    return _clamp(sk)


def public_key(priv: bytes) -> bytes:
    BASE_POINT = b"\x09" + b"\x00" * 31
    return x25519(priv, BASE_POINT)


def generate_psk() -> bytes:
    import secrets
    return secrets.token_bytes(32)


def base64_std(b: bytes) -> str:
    import base64
    return base64.b64encode(b).decode().rstrip("=")
