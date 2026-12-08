"""Testy Etapu 2: ramka transmisyjna."""

import pytest

from rs_codec.frame_builder import (
    DATA_LEN, FRAME_LEN, HEADER_LEN, MAX_SEQ_NO, PAYLOAD_LEN, PREAMBLE,
    Frame, build_frame, build_header, parse_frame,
)
from rs_codec.gf28_math import gf_pow, poly_eval


def test_sizes():
    assert (FRAME_LEN, DATA_LEN, HEADER_LEN, PAYLOAD_LEN) == (255, 223, 4, 219)


def test_header_layout():
    assert build_header(0x1234) == PREAMBLE + bytes([0x12, 0x34])
    assert len(build_header(0)) == HEADER_LEN


def test_build_frame_layout():
    frame = build_frame(7, b"hello")
    assert len(frame) == FRAME_LEN
    assert frame[:4] == build_header(7)
    assert frame[4:9] == b"hello"
    assert frame[9:DATA_LEN] == bytes(PAYLOAD_LEN - 5)      # dopełnienie zerami
    # ramka jest poprawnym słowem kodowym RS
    assert all(poly_eval(list(frame), gf_pow(2, i)) == 0 for i in range(32))


def test_roundtrip():
    payload = bytes(range(PAYLOAD_LEN))
    parsed = parse_frame(build_frame(MAX_SEQ_NO, payload))
    assert parsed == Frame(MAX_SEQ_NO, payload)


def test_short_payload_is_padded():
    parsed = parse_frame(build_frame(1, b"abc"))
    assert parsed.payload == b"abc" + bytes(PAYLOAD_LEN - 3)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        build_frame(0, bytes(PAYLOAD_LEN + 1))
    with pytest.raises(ValueError):
        build_header(-1)
    with pytest.raises(ValueError):
        build_header(MAX_SEQ_NO + 1)
    with pytest.raises(ValueError):
        parse_frame(bytes(100))
    bad = bytearray(build_frame(0, b"x"))
    bad[0] ^= 0xFF
    with pytest.raises(ValueError):
        parse_frame(bytes(bad))