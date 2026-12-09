"""Testy Etapu 4: protokół Stop-and-Wait HARQ-I."""

import random

import pytest

from rs_codec.arq_protocol import ArqStats, Receiver, Sender, run_stop_and_wait
from rs_codec.channel_sim import inject_symbol_errors
from rs_codec.config import N, T

PAYLOADS = [bytes([i]) * 20 for i in range(10)]


def clean_channel(frame, rng):
    return frame


def corrupt_symbols(n_errors):
    """Kanał uszkadzający dokładnie `n_errors` losowych bajtów każdej ramki."""
    def channel(frame, rng):
        return inject_symbol_errors(frame, rng.sample(range(N), n_errors), rng)
    return channel


def test_clean_channel_no_retransmissions():
    """Kanał idealny: wszystkie ramki dostarczone, 0 retransmisji."""
    stats = run_stop_and_wait(PAYLOADS, clean_channel, random.Random(1))
    assert stats == ArqStats(frames_sent=10, frames_delivered=10)


def test_correctable_errors_no_retransmissions():
    """Błędy <= t: FEC je koryguje, odbiornik odsyła ACK bez retransmisji."""
    stats = run_stop_and_wait(PAYLOADS, corrupt_symbols(T), random.Random(2))
    assert stats.frames_delivered == 10
    assert stats.frames_sent == 10
    assert stats.retransmissions == 0
    assert stats.frames_dropped == 0 and stats.undetected_errors == 0


def test_uncorrectable_errors_trigger_nack_and_retransmission():
    """Pierwsza transmisja z e > t -> NACK -> retransmisja tej samej ramki (ten sam Seq_No)."""
    sent_frames = []
    bad = corrupt_symbols(T + 1)

    def channel(frame, rng):
        sent_frames.append(frame)
        return bad(frame, rng) if len(sent_frames) == 1 else frame

    stats = run_stop_and_wait([b"abc"], channel, random.Random(3))
    assert stats.frames_sent == 2
    assert stats.retransmissions == 1
    assert stats.frames_delivered == 1
    assert sent_frames[0] == sent_frames[1]          # ta sama ramka, więc ten sam Seq_No


def test_max_retries_drops_frame():
    """Kanał zawsze uszkadzający ponad t symboli -> ramka porzucona po max_retries."""
    stats = run_stop_and_wait([b"abc"], corrupt_symbols(T + 1), random.Random(4), max_retries=3)
    assert stats.frames_sent == 4                    # 1 transmisja + 3 retransmisje
    assert stats.retransmissions == 3
    assert stats.frames_dropped == 1
    assert stats.frames_delivered == 0


def test_sender_numbers_frames_and_retransmits_same_frame():
    sender = Sender()
    frame0 = sender.next_frame(b"a")
    frame1 = sender.next_frame(b"b")
    assert Receiver().receive(frame0)[1] == 0
    assert Receiver().receive(frame1)[1] == 1
    assert sender.retransmit() == frame1


def test_retransmit_without_frame_raises():
    with pytest.raises(RuntimeError):
        Sender().retransmit()


def test_receiver_ack_and_nack():
    frame = Sender().next_frame(b"hello")
    ack, seq_no, payload = Receiver().receive(frame)
    assert ack and seq_no == 0 and payload.startswith(b"hello")

    bad = inject_symbol_errors(frame, random.Random(5).sample(range(N), T + 1), random.Random(5))
    assert Receiver().receive(bad) == (False, None, None)


def test_negative_max_retries_rejected():
    with pytest.raises(ValueError):
        run_stop_and_wait([b"a"], clean_channel, random.Random(1), max_retries=-1)