"""Demo całego łańcucha: build_frame -> uszkodzenie kanału -> decode -> parse_frame.

Uruchomienie:  python -m rs_codec demo --stage decoder
"""

import random

from rs_codec.frame_builder import build_frame, parse_frame
from rs_codec.rs_decoder import ReedSolomonError, compute_syndromes, decode


def damage(frame, n_errors, rng):
    """Zmienia n_errors losowych bajtów ramki; zwraca (uszkodzona ramka, pozycje)."""
    bad = list(frame)
    positions = sorted(rng.sample(range(len(frame)), n_errors))
    for p in positions:
        bad[p] ^= rng.randrange(1, 256)
    return bad, positions


def demo(seed: int = 1) -> None:
    """Pokazuje kolejne kroki: nadajnik, kanał (0/5/16/17 błędów), dekoder, ACK/NACK."""
    rng = random.Random(seed)

    frame = build_frame(seq_no=42, payload=b"Ala ma kota, a kot ma Ale.")
    print(f"1. Nadajnik zbudował ramkę: {len(frame)} B, nagłówek = {frame[:4].hex(' ').upper()}")

    for n_errors in (0, 5, 16, 17):
        print(f"\n--- kanał psuje {n_errors} bajtów ---")
        received, positions = damage(frame, n_errors, rng)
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


if __name__ == "__main__":
    demo()
