"""Etap 4: symulator kanału transmisyjnego.

Dwa niezależne modele degradacji sygnału:
  * błędy niezależne - binarny kanał symetryczny BSC (każdy bit odwracany z prawdop. p_b),
  * błędy wiązkowe - ciągły fragment L bitów przekłamany w losowym miejscu ramki.

Dodatkowo:
  * opcjonalny dwustanowy model Gilberta-Elliotta,
  * deterministyczne wstrzykiwanie błędów symbolowych do testów kontrolnych,
  * liczniki błędów bitowych (odległość Hamminga) i symbolowych.

Konwencja bitowa: MSB-first (bit o indeksie i to bit (7 - i % 8) w bajcie i // 8).
Wszystkie funkcje przyjmują generator `rng` (random.Random) dla powtarzalności eksperymentów.
"""

from __future__ import annotations

import random


_POPCOUNT = tuple(bin(i).count("1") for i in range(256))


def _validate_prob(value: float, name: str) -> None:
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} musi być w zakresie [0.0, 1.0], podano {value}")


def bsc_channel(data: bytes, p_b: float, rng: random.Random) -> bytes:
    """BSC: odwraca każdy bit `data` niezależnie z prawdopodobieństwem p_b."""
    _validate_prob(p_b, "p_b")
    raw = bytes(data)
    if not raw or p_b == 0.0:
        return raw
    if p_b == 1.0:
        return bytes(b ^ 0xFF for b in raw)

    out = bytearray(raw)
    for i in range(len(out)):
        byte = out[i]
        mask = 0
        for bit in [7, 6, 5, 4, 3, 2, 1, 0]:
            random_number = rng.random()
            if random_number < p_b:
                mask = mask | (1 << bit)
        if mask != 0:
            new_value = byte ^ mask
            out[i] = new_value
    return bytes(out)


def burst_channel(data: bytes, burst_len_bits: int, rng: random.Random) -> bytes:
    """Wiązka: odwraca `burst_len_bits` kolejnych bitów, począwszy od losowej pozycji bitowej."""
    raw = bytes(data)
    total_bits = len(raw) * 8
    if isinstance(burst_len_bits, bool) or not isinstance(burst_len_bits, int):
        raise ValueError(f"burst_len_bits musi być liczbą całkowitą, podano {burst_len_bits!r}")
    if not 0 <= burst_len_bits <= total_bits:
        raise ValueError(
            f"burst_len_bits musi być w zakresie 0..{total_bits}, podano {burst_len_bits}"
        )
    if burst_len_bits == 0:
        return raw

    start = rng.randint(0, total_bits - burst_len_bits)
    out = bytearray(raw)
    for bit_idx in range(start, start + burst_len_bits):
        byte_number = bit_idx // 8
        position_in_byte = bit_idx % 8
        shift = 7 - position_in_byte
        mask = 1 << shift
        out[byte_number] = out[byte_number] ^ mask
    return bytes(out)


def gilbert_elliott_channel(
    data: bytes,
    p_gb: float,
    p_bg: float,
    p_err_good: float,
    p_err_bad: float,
    rng: random.Random,
) -> bytes:
    """Model Gilberta-Elliotta: dwa stany (dobry/zły) o różnych prawdopodobieństwach błędu."""
    _validate_prob(p_gb, "p_gb")
    _validate_prob(p_bg, "p_bg")
    _validate_prob(p_err_good, "p_err_good")
    _validate_prob(p_err_bad, "p_err_bad")

    raw = bytes(data)
    if not raw:
        return raw

    # Stan początkowy z rozkładu stacjonarnego (lub stan dobry, gdy oba przejścia są zerowe).
    denom = p_gb + p_bg
    in_bad = rng.random() < (p_gb / denom) if denom > 0.0 else False

    out = bytearray(raw)
    for i, byte in enumerate(out):
        mask = 0
        for bit in range(7, -1, -1):
            p_err = p_err_bad if in_bad else p_err_good
            if p_err > 0.0 and (p_err == 1.0 or rng.random() < p_err):
                mask |= 1 << bit

            if in_bad:
                if p_bg > 0.0 and (p_bg == 1.0 or rng.random() < p_bg):
                    in_bad = False
            else:
                if p_gb > 0.0 and (p_gb == 1.0 or rng.random() < p_gb):
                    in_bad = True
        if mask:
            out[i] = byte ^ mask
    return bytes(out)


def inject_symbol_errors(data: bytes, positions: list[int], rng: random.Random) -> bytes:
    """Podmienia wskazane symbole (bajty) na losowe, różne od oryginału wartości.

    Służy do testów kontrolnych: dokładnie e błędnych symboli (1..t, t+1).
    """
    raw = bytes(data)
    n = len(raw)
    seen: set[int] = set()
    for pos in positions:
        if isinstance(pos, bool) or not isinstance(pos, int) or not 0 <= pos < n:
            raise ValueError(f"pozycja musi być liczbą całkowitą w zakresie 0..{n - 1}, podano {pos!r}")
        if pos in seen:
            raise ValueError(f"zduplikowana pozycja błędu: {pos}")
        seen.add(pos)

    out = bytearray(raw)
    for pos in positions:
        old_value = out[pos]
        random_number = rng.randrange(1, 256)
        new_value = old_value ^ random_number
        out[pos] = new_value
    return bytes(out)


def count_bit_errors(sent: bytes, received: bytes) -> int:
    """Liczba różniących się bitów (odległość Hamminga) - do BER."""
    if len(sent) != len(received):
        raise ValueError(f"różne długości buforów: {len(sent)} != {len(received)}")
    return sum(_POPCOUNT[a ^ b] for a, b in zip(sent, received))


def count_symbol_errors(sent: bytes, received: bytes) -> int:
    """Liczba różniących się symboli (bajtów)."""
    if len(sent) != len(received):
        raise ValueError(f"różne długości buforów: {len(sent)} != {len(received)}")
    return sum(a != b for a, b in zip(sent, received))
