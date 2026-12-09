"""Etap 4: Hybrid ARQ typu I (FEC RS + Stop-and-Wait ARQ).

Przebieg dla jednej ramki:
  nadajnik: build_frame -> kanał -> odbiornik: decode RS
     * sukces (S_i = 0 lub e <= t)  -> ACK z numerem ramki, payload zaakceptowany,
     * błąd niekorygowalny          -> NACK, nadajnik retransmituje tę samą ramkę
       (również po przekroczeniu timeoutu - w symulacji: utracona odpowiedź).

Uproszczenie symulacji: kanał zwrotny (ACK / NACK) jest idealny - zakłócany jest tylko kanał
danych, więc timeout nie występuje, a nadajnik zawsze wie, czy ramka została przyjęta.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from rs_codec.frame_builder import MAX_SEQ_NO, PAYLOAD_LEN, build_frame, parse_frame
from rs_codec.rs_decoder import ReedSolomonError, decode


@dataclass
class ArqStats:
    """Statystyki z przebiegu symulacji ARQ."""
    frames_sent: int = 0          # liczba wszystkich transmisji (z retransmisjami)
    frames_delivered: int = 0     # liczba ramek dostarczonych poprawnie
    frames_dropped: int = 0       # ramki porzucone po przekroczeniu max_retries
    retransmissions: int = 0      # łączna liczba retransmisji
    undetected_errors: int = 0    # zaakceptowane ramki z błędnym payloadem (błędna korekcja)


class Sender:
    """Nadajnik Stop-and-Wait: numeruje ramki, trzyma ostatnią ramkę do retransmisji."""

    def __init__(self) -> None:
        self._next_seq = 0
        self._last_frame: bytes | None = None

    @property
    def last_seq_no(self) -> int:
        """Seq_No ostatnio zbudowanej ramki."""
        return (self._next_seq - 1) % (MAX_SEQ_NO + 1)

    def next_frame(self, payload: bytes) -> bytes:
        """Buduje nową ramkę DATA z kolejnym Seq_No."""
        frame = build_frame(self._next_seq, payload)
        self._last_frame = frame
        self._next_seq = (self._next_seq + 1) % (MAX_SEQ_NO + 1)
        return frame

    def retransmit(self) -> bytes:
        """Zwraca ponownie tę samą ramkę (po NACK lub przekroczeniu limitu czasu)."""
        if self._last_frame is None:
            raise RuntimeError("brak ramki do retransmisji - najpierw wywołaj next_frame()")
        return self._last_frame


class Receiver:
    """Odbiornik: dekoduje RS i decyduje o ACK / NACK."""

    def receive(self, received_frame: bytes) -> tuple[bool, int | None, bytes | None]:
        """Zwraca (ack, seq_no, payload). ack=False -> NACK, wtedy seq_no/payload mogą być None."""
        try:
            result = decode(received_frame)
            parsed = parse_frame(result.codeword)
        except ValueError:                      # ReedSolomonError też jest ValueError
            return False, None, None            # błąd niekorygowalny albo zła preambuła
        return True, parsed.seq_no, parsed.payload


def run_stop_and_wait(payloads: list[bytes],
                      channel_fn: Callable[[bytes, random.Random], bytes],
                      rng: random.Random,
                      max_retries: int = 10) -> ArqStats:
    """Symuluje wysłanie wszystkich `payloads` protokołem Stop-and-Wait przez kanał `channel_fn`.

    `max_retries` to maksymalna liczba retransmisji jednej ramki (czyli co najwyżej
    max_retries + 1 transmisji); potem ramka jest porzucana.
    Zwraca ArqStats; na tej podstawie metrics.py liczy średnią liczbę retransmisji na ramkę.
    """
    if max_retries < 0:
        raise ValueError(f"max_retries nie może być ujemne, podano {max_retries}")

    stats = ArqStats()
    sender = Sender()
    receiver = Receiver()

    for payload in payloads:
        expected_payload = bytes(payload).ljust(PAYLOAD_LEN, b"\x00")
        frame = sender.next_frame(payload)
        expected_seq = sender.last_seq_no
        retries = 0
        while True:
            stats.frames_sent += 1
            ack, seq_no, got = receiver.receive(channel_fn(frame, rng))
            if ack:
                if seq_no == expected_seq and got == expected_payload:
                    stats.frames_delivered += 1
                else:
                    stats.undetected_errors += 1        # odbiornik przyjął błędną ramkę
                break
            if retries >= max_retries:
                stats.frames_dropped += 1
                break
            retries += 1
            stats.retransmissions += 1
            frame = sender.retransmit()
    return stats