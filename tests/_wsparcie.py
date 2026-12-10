"""Wspólne narzędzia pomocnicze dla testów jednostkowych.

Pozwala importować audio_engine w lekkim środowisku CI (bez TensorFlow/librosa/pydub),
a lokalnie w .venv używa rzeczywistych bibliotek projektu.
"""

import importlib
import importlib.util
import os
import sys
import types
from pathlib import Path

KATALOG_REPO = Path(__file__).resolve().parent.parent
if str(KATALOG_REPO) not in sys.path:
    sys.path.insert(0, str(KATALOG_REPO))


def _zainstaluj_atrapy_ciezkich_modulow():
    import numpy as np

    wymuszony_tryb_lekki = os.environ.get("EKSTRAKTOR_CI_LIGHT") == "1"

    def czy_brakuje(nazwa):
        if wymuszony_tryb_lekki:
            return True
        return importlib.util.find_spec(nazwa) is None

    if czy_brakuje("librosa"):
        librosa_mod = types.ModuleType("librosa")
        librosa_mod.note_to_hz = lambda _note: 65.40639132514966
        sys.modules["librosa"] = librosa_mod

    if czy_brakuje("scipy"):
        scipy_mod = types.ModuleType("scipy")
        fft_mod = types.ModuleType("scipy.fft")
        fft_mod.next_fast_len = lambda n: int(n)
        fft_mod.rfft = lambda a, n=None, axis=-1, **_kw: np.fft.rfft(a, n=n, axis=axis)
        fft_mod.irfft = lambda a, n=None, axis=-1, **_kw: np.fft.irfft(a, n=n, axis=axis)
        signal_mod = types.ModuleType("scipy.signal")

        def _fake_resample_poly(x, up, down):
            dlugosc = max(1, int(len(x) * up / down))
            return np.zeros(dlugosc, dtype=np.float32)

        signal_mod.resample_poly = _fake_resample_poly
        scipy_mod.fft = fft_mod
        scipy_mod.signal = signal_mod
        sys.modules["scipy"] = scipy_mod
        sys.modules["scipy.fft"] = fft_mod
        sys.modules["scipy.signal"] = signal_mod

    if czy_brakuje("inaSpeechSegmenter"):
        ina_mod = types.ModuleType("inaSpeechSegmenter")
        ina_seg_mod = types.ModuleType("inaSpeechSegmenter.segmenter")

        class _FakeSegmenter:
            def __init__(self, *args, **kwargs):
                pass

        ina_mod.Segmenter = _FakeSegmenter
        ina_mod.segmenter = ina_seg_mod
        sys.modules["inaSpeechSegmenter"] = ina_mod
        sys.modules["inaSpeechSegmenter.segmenter"] = ina_seg_mod

    if czy_brakuje("pydub"):
        pydub_mod = types.ModuleType("pydub")

        class _FakeAudioSegment:
            pass

        pydub_mod.AudioSegment = _FakeAudioSegment
        sys.modules["pydub"] = pydub_mod


def wczytaj_audio_engine():
    """Importuje audio_engine, bezpiecznie obsługując tryb lekki CI."""
    if "audio_engine" in sys.modules:
        return sys.modules["audio_engine"]
    _zainstaluj_atrapy_ciezkich_modulow()
    return importlib.import_module("audio_engine")


def czy_dostepne_pyside6():
    if os.environ.get("EKSTRAKTOR_CI_LIGHT") == "1":
        return False
    return (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("qfluentwidgets") is not None
    )


def czy_dostepne_dsp():
    if os.environ.get("EKSTRAKTOR_CI_LIGHT") == "1":
        return False
    return all(
        importlib.util.find_spec(mod) is not None
        for mod in ("librosa", "scipy", "soundfile")
    )
