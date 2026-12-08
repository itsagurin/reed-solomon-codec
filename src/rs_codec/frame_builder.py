"""Etap 2: budowa i rozbieranie ramki transmisyjnej.

Ramka (255 B) = [ nagłówek 4 B | payload 219 B | parzystość RS 32 B ].
Kod RS obejmuje nagłówek + payload (223 B), parzystość dopisuje enkoder.

Nagłówek (4 B):  [ preambuła 2 B | Seq_No 2 B, big-endian ]
"""

from __future__ import annotations

from typing import NamedTuple

from rs_codec.config import FIELD_SIZE, NSYM
from rs_codec.rs_encoder import encode

FRAME_LEN = FIELD_SIZE - 1                 # 255
DATA_LEN = FRAME_LEN - NSYM                # 223 = nagłówek + payload (to koduje RS)
HEADER_LEN = 4
PAYLOAD_LEN = DATA_LEN - HEADER_LEN        # 219

PREAMBLE = bytes([0x1A, 0xCF])             # stała preambuła synchronizacyjna (2 B)
MAX_SEQ_NO = 0xFFFF                        # Seq_No mieści się na 2 bajtach


class Frame(NamedTuple):
    seq_no: int
    payload: bytes                         # zawsze PAYLOAD_LEN bajtów (z dopełnieniem zerami)


def build_header(seq_no: int) -> bytes:
    """Nagłówek: preambuła + numer sekwencyjny (2 B, big-endian)."""
    if not 0 <= seq_no <= MAX_SEQ_NO:
        raise ValueError(f"seq_no musi być w zakresie 0..{MAX_SEQ_NO}, podano {seq_no}")
    return PREAMBLE + seq_no.to_bytes(2, "big")


def build_frame(seq_no: int, payload: bytes) -> bytes:
    """Składa ramkę 255 B: nagłówek + payload (dopełniony zerami do 219 B) + parzystość RS."""
    payload = bytes(payload)
    if len(payload) > PAYLOAD_LEN:
        raise ValueError(f"payload za długi: {len(payload)} B (maksimum {PAYLOAD_LEN} B)")
    padded = payload + bytes(PAYLOAD_LEN - len(payload))
    data = build_header(seq_no) + padded                 # 223 B
    return bytes(encode(data))                           # + 32 B parzystości = 255 B


def parse_frame(frame: bytes | list[int]) -> Frame:
    """Rozbiera ramkę 255 B (już po korekcji RS) na numer sekwencyjny i payload.

    Parzystość jest ignorowana - korekcją błędów zajmuje się dekoder RS.
    """
    frame = bytes(frame)
    if len(frame) != FRAME_LEN:
        raise ValueError(f"ramka ma {len(frame)} B, oczekiwano {FRAME_LEN} B")
    if frame[:len(PREAMBLE)] != PREAMBLE:
        raise ValueError("zła preambuła - to nie jest poprawna ramka")
    seq_no = int.from_bytes(frame[2:HEADER_LEN], "big")
    payload = frame[HEADER_LEN:DATA_LEN]
    return Frame(seq_no, payload)