"""Testy Etapu 5: end-to-end (ramka -> kanał -> dekoder -> payload) i metryki."""

import math
import random

import pytest

from rs_codec.arq_protocol import ArqStats
from rs_codec.channel_sim import inject_symbol_errors
from rs_codec.config import N, PAYLOAD_LEN, T
from rs_codec.frame_builder import build_frame, parse_frame
from rs_codec.metrics import avg_retransmissions, ber, fer
from rs_codec.rs_decoder import decode


def test_full_pipeline_recovers_payload():
    """build_frame -> kanał z <= t błędami -> decode -> parse_frame zwraca oryginalny payload."""
    rng = random.Random(5)
    for n_errors in (0, 1, 8, T):
        payload = rng.randbytes(PAYLOAD_LEN)
        frame = build_frame(123, payload)
        received = inject_symbol_errors(frame, rng.sample(range(N), n_errors), rng)
        parsed = parse_frame(decode(received).codeword)
        assert parsed.seq_no == 123
        assert parsed.payload == payload


def test_metrics_ber_fer():
    """ber / fer na małych, ręcznie policzonych przykładach."""
    assert ber(b"\x00\x00", b"\x00\x00") == 0.0
    assert ber(b"\x00", b"\xFF") == 1.0
    assert ber(bytes([0b00001111, 0]), bytes([0, 0])) == 4 / 16
    assert fer(0, 10) == 0.0
    assert fer(3, 12) == 0.25
    assert fer(5, 5) == 1.0

    with pytest.raises(ValueError):
        ber(b"\x00", b"\x00\x00")
    with pytest.raises(ValueError):
        ber(b"", b"")
    with pytest.raises(ValueError):
        fer(1, 0)
    with pytest.raises(ValueError):
        fer(11, 10)
    with pytest.raises(ValueError):
        fer(-1, 5)


def test_avg_retransmissions_formula():
    """avg_retransmissions == retransmisje / dostarczone ramki dla przykładowych ArqStats."""
    assert avg_retransmissions(ArqStats(frames_sent=15, frames_delivered=10, retransmissions=5)) == 0.5
    assert avg_retransmissions(ArqStats(frames_sent=4, frames_delivered=4)) == 0.0
    # żadna ramka nie dostarczona -> wartość nieokreślona
    assert math.isnan(avg_retransmissions(ArqStats(frames_sent=11, frames_dropped=1, retransmissions=10)))