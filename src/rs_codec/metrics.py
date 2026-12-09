"""Etap 5: metryki efektywności kodu i protokołu.

  * BER przed i po dekodowaniu RS,
  * FER / PER (odsetek ramek niepoprawnie odebranych),
  * średnia liczba retransmisji ARQ na jedną pomyślnie dostarczoną ramkę.
"""

from rs_codec.arq_protocol import ArqStats
from rs_codec.channel_sim import count_bit_errors


def ber(sent: bytes, received: bytes) -> float:
    """Bitowa stopa błędów dla pary (wysłane, odebrane): błędne bity / wszystkie bity."""
    if len(sent) != len(received):
        raise ValueError(f"różne długości buforów: {len(sent)} != {len(received)}")
    if not sent:
        raise ValueError("puste bufory - BER nie jest określony")
    return count_bit_errors(sent, received) / (len(sent) * 8)


def fer(num_failed_frames: int, num_frames: int) -> float:
    """Stopa błędów ramek (PER): ramki niepoprawne / wszystkie ramki."""
    if num_frames <= 0:
        raise ValueError(f"num_frames musi być dodatnie, podano {num_frames}")
    if not 0 <= num_failed_frames <= num_frames:
        raise ValueError(
            f"num_failed_frames musi być w zakresie 0..{num_frames}, podano {num_failed_frames}"
        )
    return num_failed_frames / num_frames


def avg_retransmissions(stats: ArqStats) -> float:
    """Średnia liczba retransmisji przypadająca na jedną dostarczoną ramkę.

    Liczy wszystkie retransmisje (także te ramek porzuconych) podzielone przez liczbę ramek
    dostarczonych poprawnie. Gdy żadna ramka nie została dostarczona, zwraca nan.
    """
    if stats.frames_delivered == 0:
        return float("nan")
    return stats.retransmissions / stats.frames_delivered