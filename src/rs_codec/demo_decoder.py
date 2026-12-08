"""Demo całego łańcucha: build_frame -> uszkodzenie kanału -> decode -> parse_frame."""

import random

from rs_codec.frame_builder import build_frame, parse_frame
from rs_codec.rs_decoder import ReedSolomonError, compute_syndromes, decode

rng = random.Random(1)


def damage(frame, n_errors):
    """Zmienia n_errors losowych bajtów ramki; zwraca (uszkodzona ramka, pozycje)."""
    bad = list(frame)
    positions = sorted(rng.sample(range(len(frame)), n_errors))
    for p in positions:
        bad[p] ^= rng.randrange(1, 256)
    return bad, positions


frame = build_frame(seq_no=42, payload=b"Ala ma kota, a kot ma Ale.")
print(f"1. Nadajnik zbudował ramkę: {len(frame)} B, nagłówek = {frame[:4].hex(' ').upper()}")

for n_errors in (0, 5, 16, 17):
    print(f"\n--- kanał psuje {n_errors} bajtów ---")
    received, positions = damage(frame, n_errors)
    print("   uszkodzone pozycje:", positions)
    print("   syndromy zerowe?  ", not any(compute_syndromes(received)))
    try:
        result = decode(received)
    except ReedSolomonError as err:
        print("   dekoder: BŁĄD NIEKOREGOWALNY ->", err, "(odbiornik wysyła NACK)")
        continue
    parsed = parse_frame(result.codeword)
    print("   dekoder poprawił pozycje:", result.positions)
    print("   odzyskany Seq_No =", parsed.seq_no, "| payload =", parsed.payload.rstrip(b"\x00").decode())
    print("   ramka identyczna z wysłaną?", bytes(result.codeword) == frame, "(odbiornik wysyła ACK)")