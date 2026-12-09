"""Etap 5: badania symulacyjne end-to-end. Wyniki zapisywane do results/*.csv i results/tables.md.

Uruchomienie (z katalogu głównego):  python simulations/run_experiments.py
Opcje:  --frames N (ramek na punkt, domyślnie 1000), --seed S, --only {symbol,bsc,burst}

Dekoder: prosty, z twardymi decyzjami (syndromy + Berlekamp-Massey + Chien + Forney), t = 16.

Definicje metryk (jedna transmisja = jedno użycie kanału, bez ARQ):
  * BER przed RS  - błędne bity / wszystkie bity ramki 255 B po przejściu przez kanał,
  * BER po RS     - błędne bity w części informacyjnej (nagłówek + payload, 223 B) po dekodowaniu;
                    gdy dekoder zgłasza błąd niekorygowalny, brana jest odebrana (nieskorygowana)
                    część informacyjna,
  * FER           - ramki, których dekoder nie odtworzył poprawnie (wykryty błąd + błędna korekcja)
                    / wszystkie ramki,
  * retransmisje  - z osobnego przebiegu Stop-and-Wait HARQ-I: retransmisje / ramki dostarczone,
  * transmisje    - średnia liczba wszystkich transmisji na ramkę (z retransmisjami i porzuconymi),
  * porzucone     - ramki odrzucone po przekroczeniu limitu retransmisji (ARQ_MAX_RETRIES).
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))   # pozwala uruchomić skrypt bez instalacji pakietu

from rs_codec.arq_protocol import run_stop_and_wait          # noqa: E402
from rs_codec.channel_sim import (                            # noqa: E402
    bsc_channel, burst_channel, count_bit_errors, count_symbol_errors, inject_symbol_errors,
)
from rs_codec.config import K, N, T                           # noqa: E402
from rs_codec.frame_builder import PAYLOAD_LEN, build_frame   # noqa: E402
from rs_codec.metrics import avg_retransmissions, fer         # noqa: E402
from rs_codec.rs_decoder import ReedSolomonError, decode      # noqa: E402

# Parametry z specyfikacji projektu.
BSC_P_B_VALUES = [1e-4, 3e-4, 1e-3, 3e-3, 1e-2, 3e-2, 1e-1]   # p_b z przedziału [1e-4, 1e-1]
BURST_LENGTHS_BITS = [8, 16, 32, 64, 128]                     # długości wiązek L
FRAMES_PER_POINT = 1000                                       # liczba ramek na punkt pomiarowy
SEED = 12345                                                  # powtarzalność eksperymentów
ARQ_MAX_RETRIES = 10                                          # limit retransmisji jednej ramki

RESULTS_DIR = ROOT / "results"


# ---------------------------------------------------------------------------
# Wspólne narzędzia
# ---------------------------------------------------------------------------

@dataclass
class Tally:
    """Zliczenia z serii pojedynczych transmisji (bez ARQ)."""
    frames: int = 0
    ok: int = 0                  # ramka odtworzona poprawnie
    detected: int = 0            # dekoder zgłosił błąd niekorygowalny (-> NACK)
    miscorrected: int = 0        # dekoder "poprawił" na inne słowo kodowe (błąd niewykryty)
    bit_errors_before: int = 0   # błędne bity ramki 255 B po kanale
    bit_errors_after: int = 0    # błędne bity części informacyjnej po dekodowaniu
    symbol_errors_before: int = 0

    @property
    def failed(self) -> int:
        return self.detected + self.miscorrected


def single_shot(channel_fn, n_frames: int, rng: random.Random) -> Tally:
    """Wysyła `n_frames` losowych ramek przez `channel_fn` (jedna transmisja każda, bez ARQ)."""
    tally = Tally()
    for i in range(n_frames):
        sent = build_frame(i % 65536, rng.randbytes(PAYLOAD_LEN))
        received = channel_fn(sent, rng)
        tally.frames += 1
        tally.bit_errors_before += count_bit_errors(sent, received)
        tally.symbol_errors_before += count_symbol_errors(sent, received)
        try:
            decoded = bytes(decode(received).codeword)
        except ReedSolomonError:
            tally.detected += 1
            decoded = received                      # niekorygowalna: przepuszczamy odebrane symbole
        else:
            if decoded == sent:
                tally.ok += 1
            else:
                tally.miscorrected += 1
        tally.bit_errors_after += count_bit_errors(sent[:K], decoded[:K])
    return tally


def arq_run(channel_fn, n_frames: int, rng: random.Random):
    """Stop-and-Wait HARQ-I dla `n_frames` losowych payloadów; zwraca ArqStats."""
    payloads = [rng.randbytes(PAYLOAD_LEN) for _ in range(n_frames)]
    return run_stop_and_wait(payloads, channel_fn, rng, max_retries=ARQ_MAX_RETRIES)


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def sci(x: float) -> str:
    return "0" if x == 0 else f"{x:.2e}"


def fmt_retx(x: float) -> str:
    """Formatuje średnią liczbę retransmisji; nan (żadna ramka nie dostarczona) -> myślnik."""
    return "—" if x != x else f"{x:.3f}"


def md_table(title: str, header: list[str], rows: list[list[str]]) -> str:
    lines = [f"### {title}", "", "| " + " | ".join(header) + " |",
             "|" + "|".join("---:" for _ in header) + "|"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def save_table(out_dir: Path, name: str, md: str) -> None:
    """Dopisuje sekcję tabeli do results/tables.md (każdy eksperyment ma własny plik cząstkowy)."""
    (out_dir / f"table_{name}.md").write_text(md, encoding="utf-8")


# ---------------------------------------------------------------------------
# Eksperymenty
# ---------------------------------------------------------------------------

def experiment_symbol_errors(rng: random.Random, n_frames: int = FRAMES_PER_POINT,
                             out_dir: Path = RESULTS_DIR) -> None:
    """Test kontrolny: dokładnie e = 1..t+1 błędnych symboli -> odsetek udanych korekcji.

    Wynik: results/symbol_errors.csv
    """
    header = ["e", "frames", "corrected", "detected_failure", "miscorrected", "success_rate"]
    rows, md_rows = [], []
    for e in range(1, T + 2):
        def channel(frame, r, e=e):
            return inject_symbol_errors(frame, r.sample(range(N), e), r)
        t = single_shot(channel, n_frames, rng)
        rate = t.ok / t.frames
        rows.append([e, t.frames, t.ok, t.detected, t.miscorrected, rate])
        md_rows.append([e, t.frames, t.ok, t.detected, t.miscorrected, f"{100 * rate:.1f}%"])
    write_csv(out_dir / "symbol_errors.csv", header, rows)
    save_table(out_dir, "symbol", md_table(
        f"Losowe błędy symbolowe (dokładnie e błędnych bajtów, t = {T})",
        ["e", "ramek", "poprawnie", "wykryty błąd (NACK)", "błędna korekcja", "skuteczność korekcji"],
        md_rows))


def experiment_bsc(rng: random.Random, n_frames: int = FRAMES_PER_POINT,
                   out_dir: Path = RESULTS_DIR) -> None:
    """Błędy niezależne (BSC): dla każdego p_b liczy BER przed/po RS, FER, śr. liczbę retransmisji.

    Wynik: results/bsc.csv
    """
    header = ["p_b", "frames", "ber_before", "ber_after", "fer", "mean_symbol_errors",
              "miscorrected", "avg_retransmissions", "mean_transmissions", "dropped_rate"]
    rows, md_rows = [], []
    for p_b in BSC_P_B_VALUES:
        def channel(frame, r, p_b=p_b):
            return bsc_channel(frame, p_b, r)
        t = single_shot(channel, n_frames, rng)
        stats = arq_run(channel, n_frames, rng)
        ber_before = t.bit_errors_before / (t.frames * N * 8)
        ber_after = t.bit_errors_after / (t.frames * K * 8)
        frame_er = fer(t.failed, t.frames)
        mean_sym = t.symbol_errors_before / t.frames
        avg_retx = avg_retransmissions(stats)
        dropped = stats.frames_dropped / n_frames
        mean_tx = stats.frames_sent / n_frames
        rows.append([p_b, t.frames, ber_before, ber_after, frame_er, mean_sym,
                     t.miscorrected, avg_retx, mean_tx, dropped])
        md_rows.append([f"{p_b:g}", sci(ber_before), sci(ber_after), f"{frame_er:.3f}",
                        f"{mean_sym:.1f}", fmt_retx(avg_retx), f"{mean_tx:.2f}",
                        f"{100 * dropped:.1f}%"])
    write_csv(out_dir / "bsc.csv", header, rows)
    save_table(out_dir, "bsc", md_table(
        "Błędy niezależne (BSC)",
        ["p_b", "BER przed RS", "BER po RS", "FER", "śr. błędnych bajtów/ramkę",
         "retransmisje/dostarczoną ramkę", "śr. transmisji/ramkę", "porzucone po ARQ"],
        md_rows))


def experiment_burst(rng: random.Random, n_frames: int = FRAMES_PER_POINT,
                     out_dir: Path = RESULTS_DIR) -> None:
    """Błędy wiązkowe: dla każdego L liczy FER po RS, śr. liczbę retransmisji ARQ.

    Wynik: results/burst.csv
    """
    header = ["burst_bits", "frames", "mean_symbol_errors", "ber_before", "ber_after", "fer",
              "miscorrected", "avg_retransmissions", "mean_transmissions", "dropped_rate"]
    rows, md_rows = [], []
    for length in BURST_LENGTHS_BITS:
        def channel(frame, r, length=length):
            return burst_channel(frame, length, r)
        t = single_shot(channel, n_frames, rng)
        stats = arq_run(channel, n_frames, rng)
        ber_before = t.bit_errors_before / (t.frames * N * 8)
        ber_after = t.bit_errors_after / (t.frames * K * 8)
        frame_er = fer(t.failed, t.frames)
        mean_sym = t.symbol_errors_before / t.frames
        avg_retx = avg_retransmissions(stats)
        dropped = stats.frames_dropped / n_frames
        mean_tx = stats.frames_sent / n_frames
        rows.append([length, t.frames, mean_sym, ber_before, ber_after, frame_er,
                     t.miscorrected, avg_retx, mean_tx, dropped])
        md_rows.append([length, f"{mean_sym:.2f}", sci(ber_before), sci(ber_after),
                        f"{frame_er:.3f}", fmt_retx(avg_retx), f"{mean_tx:.2f}",
                        f"{100 * dropped:.1f}%"])
    write_csv(out_dir / "burst.csv", header, rows)
    save_table(out_dir, "burst", md_table(
        "Błędy wiązkowe (burst)",
        ["L [bity]", "śr. uszkodzonych bajtów", "BER przed RS", "BER po RS", "FER",
         "retransmisje/dostarczoną ramkę", "śr. transmisji/ramkę", "porzucone po ARQ"],
        md_rows))


EXPERIMENTS = {
    "symbol": experiment_symbol_errors,
    "bsc": experiment_bsc,
    "burst": experiment_burst,
}


def combine_tables(out_dir: Path, n_frames: int, seed: int) -> None:
    """Składa results/tables.md z tabel cząstkowych (tych, które istnieją)."""
    parts = [f"# Wyniki symulacji - dekoder prosty (Berlekamp-Massey), RS(255, 223), t = {T}\n",
             f"Ramek na punkt: {n_frames}, seed: {seed}, limit retransmisji ARQ: {ARQ_MAX_RETRIES}.\n"]
    for name in EXPERIMENTS:
        part = out_dir / f"table_{name}.md"
        if part.exists():
            parts.append(part.read_text(encoding="utf-8"))
    (out_dir / "tables.md").write_text("\n".join(parts), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    """Uruchamia eksperymenty z jednym wspólnym generatorem losowym."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=FRAMES_PER_POINT, help="ramek na punkt pomiarowy")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--only", choices=sorted(EXPERIMENTS), help="uruchom tylko jeden eksperyment")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR, help="katalog wyników")
    args = parser.parse_args(argv)

    rng = random.Random(args.seed)
    for name, fn in EXPERIMENTS.items():
        if args.only and name != args.only:
            continue
        start = time.time()
        fn(rng, args.frames, args.out)
        print(f"[{name}] gotowe w {time.time() - start:.1f} s")
    combine_tables(args.out, args.frames, args.seed)
    print(f"Tabele: {args.out / 'tables.md'}")


if __name__ == "__main__":
    main()