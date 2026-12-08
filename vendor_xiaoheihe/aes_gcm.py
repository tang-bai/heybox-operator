"""小黑盒网页写请求使用的精简 AES-256-GCM 实现。"""

from __future__ import annotations

import base64
import json
import secrets


def _gf_mul(left: int, right: int) -> int:
    result = 0
    for _ in range(8):
        if right & 1:
            result ^= left
        left = (((left << 1) ^ 0x11B) if left & 0x80 else (left << 1)) & 0xFF
        right >>= 1
    return result


def _gf_pow(value: int, exponent: int) -> int:
    result = 1
    while exponent:
        if exponent & 1:
            result = _gf_mul(result, value)
        value = _gf_mul(value, value)
        exponent >>= 1
    return result


def _rotl8(value: int, count: int) -> int:
    return ((value << count) | (value >> (8 - count))) & 0xFF


def _sbox_byte(value: int) -> int:
    inverse = 0 if value == 0 else _gf_pow(value, 254)
    return inverse ^ _rotl8(inverse, 1) ^ _rotl8(inverse, 2) ^ _rotl8(inverse, 3) ^ _rotl8(inverse, 4) ^ 0x63


_SBOX = tuple(_sbox_byte(value) for value in range(256))


def _xtime(value: int) -> int:
    return (((value << 1) ^ 0x11B) if value & 0x80 else value << 1) & 0xFF


def _round_keys(key: bytes) -> tuple[bytes, ...]:
    if len(key) != 32:
        raise ValueError("AES-256 key must be 32 bytes")
    words = [list(key[offset : offset + 4]) for offset in range(0, 32, 4)]
    rcon = 1
    for index in range(8, 60):
        word = words[index - 1][:]
        if index % 8 == 0:
            word = word[1:] + word[:1]
            word = [_SBOX[item] for item in word]
            word[0] ^= rcon
            rcon = _xtime(rcon)
        elif index % 8 == 4:
            word = [_SBOX[item] for item in word]
        words.append([words[index - 8][part] ^ word[part] for part in range(4)])
    return tuple(b"".join(bytes(word) for word in words[offset : offset + 4]) for offset in range(0, 60, 4))


def _encrypt_block(block: bytes, keys: tuple[bytes, ...]) -> bytes:
    if len(block) != 16:
        raise ValueError("AES block must be 16 bytes")
    state = list(block)

    def add_key(key: bytes) -> None:
        for position, value in enumerate(key):
            state[position] ^= value

    def sub_bytes() -> None:
        for position, value in enumerate(state):
            state[position] = _SBOX[value]

    def shift_rows() -> None:
        state[:] = [state[4 * ((column + row) % 4) + row] for column in range(4) for row in range(4)]

    def mix_columns() -> None:
        for column in range(4):
            offset = column * 4
            a0, a1, a2, a3 = state[offset : offset + 4]
            total = a0 ^ a1 ^ a2 ^ a3
            state[offset] = a0 ^ total ^ _xtime(a0 ^ a1)
            state[offset + 1] = a1 ^ total ^ _xtime(a1 ^ a2)
            state[offset + 2] = a2 ^ total ^ _xtime(a2 ^ a3)
            state[offset + 3] = a3 ^ total ^ _xtime(a3 ^ a0)

    add_key(keys[0])
    for key in keys[1:-1]:
        sub_bytes()
        shift_rows()
        mix_columns()
        add_key(key)
    sub_bytes()
    shift_rows()
    add_key(keys[-1])
    return bytes(state)


def _gcm_multiply(left: int, right: int) -> int:
    result = 0
    value = right
    reduction = 0xE1000000000000000000000000000000
    for bit in range(128):
        if left & (1 << (127 - bit)):
            result ^= value
        value = (value >> 1) ^ reduction if value & 1 else value >> 1
    return result


def _pad(data: bytes) -> bytes:
    return data + bytes((-len(data)) % 16)


def _ghash(hash_subkey: int, aad: bytes, ciphertext: bytes) -> bytes:
    blocks = _pad(aad) + _pad(ciphertext)
    blocks += (len(aad) * 8).to_bytes(8, "big")
    blocks += (len(ciphertext) * 8).to_bytes(8, "big")
    state = 0
    for offset in range(0, len(blocks), 16):
        block = int.from_bytes(blocks[offset : offset + 16], "big")
        state = _gcm_multiply(state ^ block, hash_subkey)
    return state.to_bytes(16, "big")


def _inc32(counter: bytes) -> bytes:
    value = (int.from_bytes(counter[-4:], "big") + 1) & 0xFFFFFFFF
    return counter[:-4] + value.to_bytes(4, "big")


def _pure_encrypt(key: bytes, iv: bytes, plaintext: bytes, aad: bytes) -> bytes:
    keys = _round_keys(key)
    encrypt = lambda block: _encrypt_block(block, keys)
    hash_subkey = int.from_bytes(encrypt(bytes(16)), "big")
    if len(iv) == 12:
        j0 = iv + bytes([0, 0, 0, 1])
    else:
        j0 = _ghash(hash_subkey, b"", iv)
    ciphertext = bytearray()
    counter = _inc32(j0)
    for offset in range(0, len(plaintext), 16):
        part = plaintext[offset : offset + 16]
        stream = encrypt(counter)
        ciphertext.extend(left ^ right for left, right in zip(part, stream))
        counter = _inc32(counter)
    encrypted = bytes(ciphertext)
    tag = bytes(left ^ right for left, right in zip(encrypt(j0), _ghash(hash_subkey, aad, encrypted)))
    return encrypted + tag


def build_write_rnd(nonce: str, timestamp: str, pathname: str = "") -> str:
    """构造网页写请求的 v16 AES-GCM rnd。"""
    key = base64.b64decode("HFFSTsqmvG3uGxPNXDQW+1VARfqgG4nT6LS1PX7F8NQ=")
    aad = b"heybox-rnd:v16"
    iv = secrets.token_bytes(12)
    path = pathname if pathname.endswith("/") else f"{pathname}/"
    plaintext = json.dumps([str(timestamp), str(nonce), path], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        encrypted = _pure_encrypt(key, iv, plaintext, aad)
    else:
        encrypted = AESGCM(key).encrypt(iv, plaintext, aad)
    return "16:" + base64.urlsafe_b64encode(iv + encrypted).decode("ascii").rstrip("=")
