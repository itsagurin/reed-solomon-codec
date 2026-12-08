"""Testy Etapu 3: dekoder Reeda-Solomona."""

import random

import pytest

from rs_codec.config import NSYM
from rs_codec.frame_builder import build_frame, parse_frame
from rs_codec.rs_decoder import ReedSolomonError, compute_syndromes, decode
from rs_codec.rs_encoder import encode


def random_codeword(rng, k=223, nsym=NSYM):
    return encode([rng.randrange(256) for _ in range(k)], nsym)


def corrupt(rng, word, positions):
    bad = list(word)
    for p in positions:
        bad[p] ^= rng.randrange(1, 256)       # niezerowy XOR = na pewno inny symbol
    return bad


def test_syndromes_zero_for_valid_word():
    cw = random_codeword(random.Random(1))
    assert not any(compute_syndromes(cw))


def test_syndromes_nonzero_after_error():
    rng = random.Random(2)
    cw = random_codeword(rng)
    assert any(compute_syndromes(corrupt(rng, cw, [5])))


def test_no_errors():
    cw = random_codeword(random.Random(3))
    res = decode(cw)
    assert res.codeword == cw and res.n_errors == 0 and res.positions == []


def test_single_error_everywhere():
    """Jeden błąd na każdej pozycji (dane i parzystość) jest poprawiany."""
    rng = random.Random(4)
    cw = random_codeword(rng)
    for pos in range(255):
        res = decode(corrupt(rng, cw, [pos]))
        assert res.codeword == cw
        assert res.n_errors == 1 and res.positions == [pos]


def test_up_to_t_random_errors():
    """1..16 błędów na losowych pozycjach: pełna korekcja, poprawna liczba i miejsca."""
    rng = random.Random(5)
    for trial in range(150):
        cw = random_codeword(rng)
        e = 1 + trial % 16
        pos = sorted(rng.sample(range(255), e))
        res = decode(corrupt(rng, cw, pos))
        assert res.codeword == cw
        assert res.n_errors == e and res.positions == pos


def test_exactly_t_errors_max():
    rng = random.Random(6)
    cw = random_codeword(rng)
    pos = list(range(100, 116))                       # 16 kolejnych symboli (burst)
    assert decode(corrupt(rng, cw, pos)).codeword == cw


def test_too_many_errors_not_silently_wrong():
    """17 błędów: dekoder zgłasza błąd (albo, bardzo rzadko, zwraca INNE poprawne słowo - nigdy oryginał)."""
    rng = random.Random(7)
    raised = 0
    for _ in range(60):
        cw = random_codeword(rng)
        bad = corrupt(rng, cw, rng.sample(range(255), 17))
        try:
            res = decode(bad)
        except ReedSolomonError:
            raised += 1
        else:
            assert res.codeword != cw
            assert not any(compute_syndromes(res.codeword))
    assert raised >= 59


def test_known_vector():
    """Wektor referencyjny (nsym=10) z jednym i trzema błędami."""
    cw = [0x40, 0xD2, 0x75, 0x47, 0x76, 0x17, 0x32, 0x06, 0x27, 0x26, 0x96, 0xC6, 0xC6, 0x96,
          0x70, 0xEC, 0xBC, 0x2A, 0x90, 0x13, 0x6B, 0xAF, 0xEF, 0xFD, 0x4B, 0xE0]
    bad = list(cw)
    bad[0] ^= 0x55
    bad[10] ^= 0x01
    bad[25] ^= 0xFF
    res = decode(bad, nsym=10)
    assert res.codeword == cw and res.positions == [0, 10, 25]


def test_shortened_code():
    rng = random.Random(8)
    cw = random_codeword(rng, k=40)
    pos = sorted(rng.sample(range(len(cw)), 16))
    assert decode(corrupt(rng, cw, pos)).codeword == cw


def test_bytes_input():
    rng = random.Random(9)
    cw = random_codeword(rng)
    bad = bytes(corrupt(rng, cw, [3, 200]))
    assert decode(bad).codeword == cw


def test_invalid_input():
    with pytest.raises(ReedSolomonError):
        decode([0] * 10)                  # krócej niż nsym + 1
    with pytest.raises(ReedSolomonError):
        decode([0] * 256)                 # dłużej niż 255
    with pytest.raises(ReedSolomonError):
        decode([0] * 254 + [300])


def test_frame_end_to_end():
    """build_frame -> uszkodzenie -> decode -> parse_frame."""
    rng = random.Random(10)
    frame = build_frame(42, b"Ala ma kota")
    pos = rng.sample(range(255), 12)
    res = decode(corrupt(rng, list(frame), pos))
    parsed = parse_frame(res.codeword)
    assert parsed.seq_no == 42 and parsed.payload.startswith(b"Ala ma kota")