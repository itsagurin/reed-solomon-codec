"""Punkt wejścia projektu:  python -m rs_codec <polecenie>

Cienka warstwa CLI - cała logika siedzi w pozostałych modułach pakietu:

  demo      pokazuje krok po kroku kodowanie / kanał / dekodowanie (demo_encoder, demo_decoder),
  send      wysyła tekst protokołem Stop-and-Wait HARQ-I przez kanał z zadaną liczbą błędów,
  simulate  uruchamia badania symulacyjne (simulations/run_experiments.py).

Przykłady (z katalogu głównego, z PYTHONPATH=src albo po `pip install -e .`):
  python -m rs_codec demo
  python -m rs_codec demo --stage encoder
  python -m rs_codec send "Ala ma kota" --errors 5
  python -m rs_codec send "Ala ma kota" --errors 17 --max-retries 2
  python -m rs_codec simulate --only bsc --frames 200
"""

from __future__ import annotations

import argparse
import importlib.util
import random
import sys
from pathlib import Path

from rs_codec import demo_decoder, demo_encoder
from rs_codec.arq_protocol import Receiver, Sender
from rs_codec.channel_sim import inject_symbol_errors
from rs_codec.config import N, PAYLOAD_LEN, T

_EXPERIMENTS_FILE = Path(__file__).resolve().parents[2] / "simulations" / "run_experiments.py"
_MAX_SHOWN_POSITIONS = 20


# ---------------------------------------------------------------------------
# Polecenia
# ---------------------------------------------------------------------------

def cmd_demo(args: argparse.Namespace) -> int:
    """Uruchamia demo enkodera i/lub dekodera."""
    if args.stage in ("encoder", "all"):
        print("=" * 20, "ETAP 1: ENKODER", "=" * 20)
        demo_encoder.demo()
    if args.stage in ("decoder", "all"):
        if args.stage == "all":
            print()
        print("=" * 20, "ETAP 2-3: KANAŁ + DEKODER", "=" * 20)
        demo_decoder.demo(seed=args.seed)
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    """Wysyła jedną wiadomość protokołem Stop-and-Wait, wypisując każdą transmisję."""
    payload = args.text.encode("utf-8")
    if len(payload) > PAYLOAD_LEN:
        print(f"Błąd: tekst ma {len(payload)} B, maksimum to {PAYLOAD_LEN} B.", file=sys.stderr)
        return 2
    if not 0 <= args.errors <= N:
        print(f"Błąd: --errors musi być w zakresie 0..{N}.", file=sys.stderr)
        return 2
    if args.max_retries < 0:
        print("Błąd: --max-retries nie może być ujemne.", file=sys.stderr)
        return 2

    rng = random.Random(args.seed)
    sender, receiver = Sender(), Receiver()

    frame = sender.next_frame(payload)
    print(f"Nadajnik: ramka Seq_No={sender.last_seq_no}, {len(frame)} B "
          f"(nagłówek {frame[:4].hex(' ').upper()})")
    print(f"Kanał: {args.errors} błędnych bajtów na transmisję (t = {T}).")

    for attempt in range(args.max_retries + 1):
        positions = sorted(rng.sample(range(N), args.errors))
        received = inject_symbol_errors(frame, positions, rng)
        shown = ", ".join(map(str, positions[:_MAX_SHOWN_POSITIONS]))
        if len(positions) > _MAX_SHOWN_POSITIONS:
            shown += ", ..."
        label = "transmisja" if attempt == 0 else f"retransmisja {attempt}"
        print(f"\n[{label}] uszkodzone pozycje: [{shown}]")

        ack, seq_no, got = receiver.receive(received)
        if ack:
            text = got.rstrip(b"\x00").decode("utf-8", errors="replace")
            print(f"  odbiornik: ACK  Seq_No={seq_no}  payload={text!r}")
            if seq_no != sender.last_seq_no or got != payload.ljust(PAYLOAD_LEN, b"\x00"):
                print("  UWAGA: błędna korekcja - odbiornik przyjął inne dane niż wysłano.")
                return 1
            print(f"\nDostarczono po {attempt + 1} transmisji(ach), retransmisji: {attempt}.")
            return 0
        print("  odbiornik: NACK (błąd niekorygowalny) -> nadajnik powtarza ramkę")
        if attempt < args.max_retries:
            frame = sender.retransmit()

    print(f"\nRamka porzucona po {args.max_retries + 1} transmisjach (limit retransmisji).")
    return 1


def cmd_simulate(args: argparse.Namespace) -> int:
    """Przekazuje argumenty do simulations/run_experiments.py (--frames, --seed, --only, --out)."""
    if not _EXPERIMENTS_FILE.exists():
        print(f"Nie znaleziono {_EXPERIMENTS_FILE}. Uruchom polecenie z drzewa repozytorium.",
              file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location("run_experiments", _EXPERIMENTS_FILE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module      # @dataclass w run_experiments.py szuka modułu w sys.modules
    spec.loader.exec_module(module)
    module.main(args.sim_args)
    return 0


# ---------------------------------------------------------------------------
# Parser argumentów
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m rs_codec",
        description="Koder i dekoder RS(255, 223) z protokołem HARQ-I Stop-and-Wait.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="pokaz krok po kroku: koder, kanał, dekoder")
    p_demo.add_argument("--stage", choices=["encoder", "decoder", "all"], default="all",
                        help="który etap pokazać (domyślnie all)")
    p_demo.add_argument("--seed", type=int, default=1, help="ziarno losowania uszkodzeń")
    p_demo.set_defaults(func=cmd_demo)

    p_send = sub.add_parser("send", help="wyślij tekst protokołem Stop-and-Wait przez kanał z błędami")
    p_send.add_argument("text", help=f"wiadomość (maks. {PAYLOAD_LEN} B w UTF-8)")
    p_send.add_argument("--errors", type=int, default=0,
                        help=f"liczba błędnych bajtów w każdej transmisji (0..{N}, korekcja do {T})")
    p_send.add_argument("--max-retries", type=int, default=10, help="limit retransmisji (domyślnie 10)")
    p_send.add_argument("--seed", type=int, default=1, help="ziarno losowania uszkodzeń")
    p_send.set_defaults(func=cmd_send)

    p_sim = sub.add_parser(
        "simulate", help="badania symulacyjne (BER, FER, retransmisje)",
        description="Opcje po 'simulate' trafiają do simulations/run_experiments.py: "
                    "--frames N --seed S --only {symbol,bsc,burst} --out DIR")
    p_sim.set_defaults(func=cmd_simulate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    # parse_known_args: opcje nieznane parserowi (np. --only) wędrują do run_experiments.py.
    args, extra = parser.parse_known_args(argv)
    if args.command == "simulate":
        args.sim_args = extra
    elif extra:
        parser.error(f"nierozpoznane argumenty: {' '.join(extra)}")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
