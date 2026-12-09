"""Testy skryptu simulations/run_experiments.py (mały przebieg, kilkanaście ramek na punkt)."""

import csv
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "run_experiments", ROOT / "simulations" / "run_experiments.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module      # wymagane przez @dataclass przy `from __future__ import annotations`
    spec.loader.exec_module(module)
    return module


def _read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_small_run_produces_expected_results(tmp_path):
    _load_module().main(["--frames", "20", "--out", str(tmp_path)])

    # Błędy losowe: e = 1..t poprawiane zawsze, e = t+1 nigdy.
    symbol = _read(tmp_path / "symbol_errors.csv")
    assert len(symbol) == 17
    assert all(float(r["success_rate"]) == 1.0 for r in symbol[:16])
    assert float(symbol[16]["success_rate"]) == 0.0
    assert int(symbol[16]["detected_failure"]) == 20

    # BSC: dla najmniejszego p_b brak błędów ramek, dla największego wszystkie ramki tracone.
    bsc = _read(tmp_path / "bsc.csv")
    assert len(bsc) == 7
    assert float(bsc[0]["fer"]) == 0.0
    assert float(bsc[-1]["fer"]) == 1.0
    assert float(bsc[-1]["dropped_rate"]) == 1.0

    # Wiązki: do 64 bitów (<= 9 bajtów) zawsze korygowane; 128 bitów to 16 lub 17 bajtów.
    burst = _read(tmp_path / "burst.csv")
    assert [int(r["burst_bits"]) for r in burst] == [8, 16, 32, 64, 128]
    assert all(float(r["fer"]) == 0.0 for r in burst[:4])
    assert all(float(r["avg_retransmissions"]) == 0.0 for r in burst[:4])
    assert 16.0 <= float(burst[4]["mean_symbol_errors"]) <= 17.0

    assert (tmp_path / "tables.md").read_text(encoding="utf-8").count("###") == 3


def test_same_seed_gives_identical_results(tmp_path):
    module = _load_module()
    out_a, out_b = tmp_path / "a", tmp_path / "b"
    module.main(["--frames", "10", "--only", "symbol", "--out", str(out_a)])
    module.main(["--frames", "10", "--only", "symbol", "--out", str(out_b)])
    assert (out_a / "symbol_errors.csv").read_text() == (out_b / "symbol_errors.csv").read_text()