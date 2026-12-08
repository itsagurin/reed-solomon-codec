"""Etap 3: dekoder Reeda-Solomona (syndromy, Berlekamp-Massey, Chien, Forney).

Konwencje (jak w enkoderze): pierwszy pierwiastek generatora to alfa^0, alfa = 2.
Odebrany wektor to lista symboli, NAJWYŻSZA potęga na początku, więc symbol na
indeksie j stoi przy potędze x^(len-1-j).

Wewnętrznie wielomiany Lambda i Omega są trzymane w kolejności ROSNĄCEJ potęg
(wyraz wolny na indeksie 0), bo tak zapisuje się standardowo algorytm B-M.
"""

from __future__ import annotations

from typing import NamedTuple

from rs_codec.config import FIELD_SIZE, NSYM
from rs_codec.gf28_math import gf_div, gf_mul, gf_pow, poly_eval

_MAX_BLOCK = FIELD_SIZE - 1
_ALPHA = 2


class ReedSolomonError(ValueError):
    """Błąd niekorygowalny (zbyt wiele błędów) albo niepoprawne dane wejściowe."""


class DecodeResult(NamedTuple):
    codeword: list[int]        # poprawione słowo kodowe (dane + parzystość)
    n_errors: int              # liczba poprawionych symboli
    positions: list[int]       # indeksy poprawionych symboli w słowie (rosnąco)


# ---------------------------------------------------------------------------
# 1. Syndromy
# ---------------------------------------------------------------------------

def compute_syndromes(received: list[int] | bytes, nsym: int = NSYM) -> list[int]:
    """S_i = R(alfa^i) dla i = 0..nsym-1. Same zera = słowo poprawne."""
    word = list(received)
    return [poly_eval(word, gf_pow(_ALPHA, i)) for i in range(nsym)]


# ---------------------------------------------------------------------------
# 2. Berlekamp-Massey -> wielomian lokalizacji błędów Lambda(x)
# ---------------------------------------------------------------------------

def _berlekamp_massey(synd: list[int]) -> tuple[list[int], int]:
    """Zwraca (Lambda rosnąco, L), gdzie L to liczba wykrytych błędów."""
    C = [1]          # bieżący Lambda(x)
    B = [1]          # Lambda sprzed ostatniej zmiany długości
    L = 0            # aktualna długość rejestru = liczba błędów
    m = 1            # ile kroków minęło od ostatniej zmiany długości
    b = 1            # ostatnia niezerowa rozbieżność
    for n in range(len(synd)):
        # rozbieżność d: czy obecny Lambda przewiduje poprawnie syndrom S_n?
        d = synd[n]
        for i in range(1, min(L, len(C) - 1) + 1):
            d ^= gf_mul(C[i], synd[n - i])
        if d == 0:
            m += 1
            continue
        coef = gf_div(d, b)
        shifted = [0] * m + [gf_mul(coef, x) for x in B]      # coef * x^m * B(x)
        size = max(len(C), len(shifted))
        new_C = [(C[i] if i < len(C) else 0) ^ (shifted[i] if i < len(shifted) else 0)
                 for i in range(size)]
        if 2 * L <= n:
            B, L, b, m = C, n + 1 - L, d, 1
        else:
            m += 1
        C = new_C
    return C, L


# ---------------------------------------------------------------------------
# 3. Wyszukiwanie Chiena -> pozycje błędów
# ---------------------------------------------------------------------------

def _eval_ascending(poly: list[int], x: int) -> int:
    """Wartość wielomianu zapisanego rosnąco (wyraz wolny pierwszy) w punkcie x."""
    result, power = 0, 1
    for c in poly:
        result ^= gf_mul(c, power)
        power = gf_mul(power, x)
    return result


def _chien_search(locator: list[int], length: int) -> list[int]:
    """Potęgi p (0..length-1), dla których Lambda(alfa^-p) = 0, czyli symbol przy x^p jest błędny."""
    return [p for p in range(length)
            if _eval_ascending(locator, gf_pow(_ALPHA, -p)) == 0]


# ---------------------------------------------------------------------------
# 4. Forney -> wartości błędów
# ---------------------------------------------------------------------------

def _error_evaluator(synd: list[int], locator: list[int], nsym: int) -> list[int]:
    """Omega(x) = S(x) * Lambda(x) mod x^nsym (rosnąco)."""
    omega = [0] * nsym
    for i, s in enumerate(synd):
        for j, c in enumerate(locator):
            if i + j < nsym:
                omega[i + j] ^= gf_mul(s, c)
    return omega


def _forney(synd: list[int], locator: list[int], powers: list[int], nsym: int) -> list[int]:
    """Wartość błędu dla każdej potęgi z `powers` (pierwszy pierwiastek alfa^0)."""
    omega = _error_evaluator(synd, locator, nsym)
    values = []
    for p in powers:
        x_inv = gf_pow(_ALPHA, -p)
        # pochodna formalna w ciele charakterystyki 2: zostają tylko nieparzyste potęgi
        deriv = 0
        for i in range(1, len(locator), 2):
            deriv ^= gf_mul(locator[i], gf_pow(x_inv, i - 1))
        if deriv == 0:
            raise ReedSolomonError("błąd niekorygowalny (zerowa pochodna Lambda)")
        values.append(gf_mul(gf_pow(_ALPHA, p), gf_div(_eval_ascending(omega, x_inv), deriv)))
    return values


# ---------------------------------------------------------------------------
# Całość
# ---------------------------------------------------------------------------

def decode(received: list[int] | bytes, nsym: int = NSYM) -> DecodeResult:
    """Poprawia do nsym // 2 błędnych symboli. Zgłasza ReedSolomonError, gdy się nie da."""
    word = list(received)
    length = len(word)
    if not 1 <= nsym < _MAX_BLOCK:
        raise ReedSolomonError(f"nsym musi być w zakresie 1..{_MAX_BLOCK - 1}, podano {nsym}")
    if not nsym < length <= _MAX_BLOCK:
        raise ReedSolomonError(f"długość słowa musi być w zakresie {nsym + 1}..{_MAX_BLOCK}, podano {length}")
    if any(not isinstance(s, int) or not 0 <= s < FIELD_SIZE for s in word):
        raise ReedSolomonError(f"symbole muszą być liczbami całkowitymi 0..{FIELD_SIZE - 1}")

    synd = compute_syndromes(word, nsym)
    if not any(synd):
        return DecodeResult(word, 0, [])                 # brak błędów

    locator, n_err = _berlekamp_massey(synd)
    if n_err == 0 or n_err > nsym // 2:
        raise ReedSolomonError(f"błąd niekorygowalny (B-M: {n_err} błędów, limit {nsym // 2})")

    powers = _chien_search(locator, length)
    if len(powers) != n_err:
        raise ReedSolomonError("błąd niekorygowalny (liczba pierwiastków Lambda ≠ liczba błędów)")

    values = _forney(synd, locator, powers, nsym)
    for p, y in zip(powers, values):
        word[length - 1 - p] ^= y

    # Kontrola końcowa: poprawione słowo musi mieć zerowe syndromy.
    if any(compute_syndromes(word, nsym)):
        raise ReedSolomonError("błąd niekorygowalny (po korekcji syndromy nie są zerowe)")

    return DecodeResult(word, n_err, sorted(length - 1 - p for p in powers))