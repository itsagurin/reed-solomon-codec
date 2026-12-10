"""Testy CLI (python -m rs_codec): polecenia demo, send, simulate."""

import subprocess
import sys
from pathlib import Path

import pytest

from rs_codec.__main__ import main


def test_send_delivers_with_correctable_errors(capsys):
    assert main(["send", "Ala ma kota", "--errors", "5"]) == 0
    out = capsys.readouterr().out
    assert "ACK" in out and "Ala ma kota" in out
    assert "NACK" not in out


def test_send_drops_frame_when_errors_exceed_t(capsys):
    assert main(["send", "Ala ma kota", "--errors", "40", "--max-retries", "2"]) == 1
    out = capsys.readouterr().out
    assert out.count("NACK") == 3          # 1 transmisja + 2 retransmisje
    assert "porzucona" in out


def test_send_rejects_too_long_text(capsys):
    assert main(["send", "x" * 220]) == 2
    assert "maksimum" in capsys.readouterr().err


def test_send_rejects_invalid_errors(capsys):
    assert main(["send", "abc", "--errors", "300"]) == 2


def test_demo_decoder_runs(capsys):
    assert main(["demo", "--stage", "decoder"]) == 0
    out = capsys.readouterr().out
    assert "ACK" in out and "NACK" in out


def test_demo_encoder_runs(capsys):
    assert main(["demo", "--stage", "encoder"]) == 0
    assert "Syndromy" in capsys.readouterr().out


def test_unknown_argument_is_rejected():
    with pytest.raises(SystemExit):
        main(["send", "abc", "--bogus"])


def test_simulate_forwards_options(tmp_path, capsys):
    assert main(["simulate", "--only", "symbol", "--frames", "5", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "symbol_errors.csv").exists()
    assert (tmp_path / "tables.md").exists()


def test_demo_modules_do_not_run_on_import():
    """Import modułów demo nie może nic wypisywać (wcześniej kod wykonywał się przy imporcie).

    Osobny proces, bo w bieżącym moduły są już zaimportowane przez rs_codec.__main__.
    """
    src = Path(__file__).resolve().parents[1] / "src"
    code = (f"import sys; sys.path.insert(0, {str(src)!r}); "
            "import rs_codec.demo_encoder, rs_codec.demo_decoder")
    result = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
