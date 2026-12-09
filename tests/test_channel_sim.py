"""Testy Etapu 4: symulator kanału."""

import random

import pytest

from rs_codec.channel_sim import (
    bsc_channel,
    burst_channel,
    count_bit_errors,
    count_symbol_errors,
    gilbert_elliott_channel,
    inject_symbol_errors,
)
from rs_codec.frame_builder import build_frame, parse_frame
from rs_codec.rs_decoder import ReedSolomonError, decode


def _flipped_bit_indices(sent: bytes, received: bytes) -> list[int]:
    """Indeksy bitów (MSB-first), na których `sent` i `received` się różnią."""
    indices = []
    for byte_idx, (a, b) in enumerate(zip(sent, received)):
        diff = a ^ b
        if diff:
            for bit in range(7, -1, -1):
                if diff & (1 << bit):
                    indices.append(byte_idx * 8 + (7 - bit))
    return indices


def test_bsc_zero_probability_is_identity():
    """p_b = 0 -> dane bez zmian; p_b = 1 -> wszystkie bity odwrócone."""
    data = bytes(range(255))
    assert bsc_channel(data, 0.0, random.Random(1)) == data

    flipped = bsc_channel(data, 1.0, random.Random(1))
    assert flipped == bytes(b ^ 0xFF for b in data)
    assert count_bit_errors(data, flipped) == len(data) * 8
    assert count_symbol_errors(data, flipped) == len(data)


def test_bsc_error_rate_statistics():
    """Dla dużej próbki empiryczny BER ~ p_b (z tolerancją statystyczną)."""
    data = bytes(20_000)  # 160 000 bitów
    p_b = 0.05
    received = bsc_channel(data, p_b, random.Random(42))
    ber = count_bit_errors(data, received) / (len(data) * 8)
    assert abs(ber - p_b) < 0.005


@pytest.mark.parametrize("burst_len_bits", [0, 1, 7, 8, 16, 32, 64, 128, 255 * 8])
def test_burst_flips_exactly_L_consecutive_bits(burst_len_bits):
    """Odległość Hamminga == L, a przekłamane bity tworzą jeden ciągły obszar."""
    data = bytes(i % 256 for i in range(255))
    rng = random.Random(100 + burst_len_bits)
    for _ in range(10):
        received = burst_channel(data, burst_len_bits, rng)
        assert count_bit_errors(data, received) == burst_len_bits
        indices = _flipped_bit_indices(data, received)
        assert len(indices) == burst_len_bits
        if burst_len_bits > 0:
            assert indices[-1] - indices[0] + 1 == burst_len_bits


def test_inject_symbol_errors_exact_count():
    """Dokładnie |positions| symboli różni się od oryginału."""
    data = bytes(range(255))
    positions = [0, 5, 42, 127, 254]
    corrupted = inject_symbol_errors(data, positions, random.Random(7))

    assert count_symbol_errors(data, corrupted) == len(positions)
    changed = [i for i, (a, b) in enumerate(zip(data, corrupted)) if a != b]
    assert changed == positions


def test_reproducibility_with_seed():
    """Ten sam seed random.Random daje identyczny wynik."""
    data = bytes(i % 256 for i in range(255))

    assert bsc_channel(data, 0.03, random.Random(99)) == bsc_channel(data, 0.03, random.Random(99))
    assert burst_channel(data, 64, random.Random(99)) == burst_channel(data, 64, random.Random(99))
    assert inject_symbol_errors(data, [1, 10, 200], random.Random(99)) == inject_symbol_errors(
        data, [1, 10, 200], random.Random(99)
    )
    assert gilbert_elliott_channel(
        data, 0.01, 0.1, 0.001, 0.5, random.Random(99)
    ) == gilbert_elliott_channel(data, 0.01, 0.1, 0.001, 0.5, random.Random(99))


def test_counters_basic():
    a = bytes([0b0000_0000, 0b1111_0000, 0b1010_1010])
    b = bytes([0b0000_0001, 0b1111_0000, 0b0101_0101])
    assert count_bit_errors(a, b) == 9
    assert count_symbol_errors(a, b) == 2


def test_gilbert_elliott_extremes_and_statistics():
    data = bytes(10_000)
    assert gilbert_elliott_channel(data, 0.0, 0.0, 0.0, 1.0, random.Random(1)) == data
    all_flipped = gilbert_elliott_channel(data, 1.0, 0.0, 0.0, 1.0, random.Random(1))
    assert count_bit_errors(data, all_flipped) == len(data) * 8

    # Stacjonarny BER = P(Good)*p_err_good + P(Bad)*p_err_bad = 0.8*0.0 + 0.2*0.5 = 0.1
    received = gilbert_elliott_channel(data, 0.02, 0.08, 0.0, 0.5, random.Random(123))
    ber = count_bit_errors(data, received) / (len(data) * 8)
    assert abs(ber - 0.1) < 0.02


def test_validation_errors():
    data = bytes(10)
    rng = random.Random(1)

    with pytest.raises(ValueError):
        bsc_channel(data, -0.01, rng)
    with pytest.raises(ValueError):
        bsc_channel(data, 1.01, rng)

    with pytest.raises(ValueError):
        burst_channel(data, -1, rng)
    with pytest.raises(ValueError):
        burst_channel(data, len(data) * 8 + 1, rng)

    with pytest.raises(ValueError):
        inject_symbol_errors(data, [-1], rng)
    with pytest.raises(ValueError):
        inject_symbol_errors(data, [10], rng)
    with pytest.raises(ValueError):
        inject_symbol_errors(data, [2, 2], rng)

    with pytest.raises(ValueError):
        count_bit_errors(b"\x00", b"\x00\x01")
    with pytest.raises(ValueError):
        count_symbol_errors(b"\x00", b"\x00\x01")

    with pytest.raises(ValueError):
        gilbert_elliott_channel(data, -0.1, 0.1, 0.0, 0.5, rng)
    with pytest.raises(ValueError):
        gilbert_elliott_channel(data, 0.1, 1.5, 0.0, 0.5, rng)


def test_burst_integration_with_rs_decoder():
    """Wiązka 64 bity (<= 9 symboli) zawsze się koryguje; 128 bitów daje 16 (OK) lub 17 (NACK)."""
    frame = build_frame(seq_no=7, payload=b"test kanalowy RS(255,223)")
    rng = random.Random(2026)

    for _ in range(30):
        received = burst_channel(frame, 64, rng)
        assert count_symbol_errors(frame, received) <= 9
        res = decode(received)
        parsed = parse_frame(res.codeword)
        assert parsed.seq_no == 7
        assert parsed.payload.startswith(b"test kanalowy RS(255,223)")

    # Wiązka 128 bitów: sprawdź oba przypadki graniczne (16 i 17 uszkodzonych symboli).
    saw_16_corrected = False
    saw_17_uncorrectable = False
    for _ in range(100):
        received = burst_channel(frame, 128, rng)
        sym_err = count_symbol_errors(frame, received)
        assert sym_err in (16, 17)
        if sym_err == 16:
            assert bytes(decode(received).codeword) == frame
            saw_16_corrected = True
        else:
            with pytest.raises(ReedSolomonError):
                decode(received)
            saw_17_uncorrectable = True
        if saw_16_corrected and saw_17_uncorrectable:
            break
    assert saw_16_corrected and saw_17_uncorrectable
