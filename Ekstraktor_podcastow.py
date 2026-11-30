import os
import re
import sys
import json
import math
import time
import uuid
import shutil
import zipfile
import tempfile
import subprocess
import threading
import multiprocessing
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

# Zabezpieczenie strumieni przed brakiem konsoli w trybie portable (--windowed)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if getattr(sys, "frozen", False):
    KATALOG_SKRYPTU = os.path.dirname(os.path.abspath(sys.executable))
else:
    KATALOG_SKRYPTU = os.path.dirname(os.path.abspath(__file__))

# Jeśli w paczce portable dostarczono lokalny katalog modeli Keras, użyj go przed importem TF/Keras
_KATALOG_MODELI_PORTABLE = os.path.join(KATALOG_SKRYPTU, "models")
if os.path.isdir(os.path.join(_KATALOG_MODELI_PORTABLE, "inaSpeechSegmenter")):
    os.environ.setdefault("KERAS_HOME", _KATALOG_MODELI_PORTABLE)

import numpy as np
import librosa
from scipy.fft import next_fast_len
from scipy.signal import resample_poly
from inaSpeechSegmenter import Segmenter
from pydub import AudioSegment

# Domyślne bedy: nazwa -> {"plik": nazwa_lub_sciezka, "sufiks": sufiks, "domyslne": True}
DOMYSLNY_BED = "Pasmo popołudniowe"
DOMYSLNE_BEDY = {
    "Pasmo poranne": {"plik": "BED Poranek.mp3", "sufiks": "_POR", "domyslne": True},
    DOMYSLNY_BED: {"plik": "BED Livingroom.mp3", "sufiks": "_POP", "domyslne": True},
}

SR = 22050
HOP_LENGTH = 512
CQT_N_BINS = 60
CQT_BINS_PER_OCTAVE = 12
CQT_FMIN = librosa.note_to_hz("C2")
MIN_RAMEK_BEDA = 5
MIN_DLUGOSC_SEK = 0.6
MIN_DLUGOSC_BEZ_BEDA_SEK = 1.5
MIN_OKNO_ANALIZY_SEK = 2.0
MAX_POJEDYNCZE_OKNO_SEK = 25.0
OKNO_DLUGIEGO_FRAGMENTU_SEK = 15.0
MAX_LUKA_SCALANIA_SEK = 4.0
MAX_LUKA_SCALANIA_BEZ_BEDA_SEK = 3.0
TOLERANCJA_SYNCHRO_BEDA_SEK = 0.6
MARGINES_KRAWEDZI_SEK = 0.15
FADE_KRAWEDZI_MS = 25
ODSTEP_CISZY_MS = 300
DOMYSLNY_PROG = 0.35
DOMYSLNY_SIDE = True
DOMYSLNE_SCALANIE_PRZERW = True
DOMYSLNY_SUFIKS_BRAK_BEDA = "_MOWA"
ROZSZERZENIA_AUDIO = (".mp3", ".wav", ".flac", ".ogg", ".m4a")
ROZSZERZENIA_WEJSCIOWE = ROZSZERZENIA_AUDIO + (".zip",)
FILTRY_PLIKOW_AUDIO = [
    ("Pliki audio", " ".join(f"*{ext}" for ext in ROZSZERZENIA_AUDIO)),
    ("Wszystkie pliki", "*.*"),
]
FILTRY_PLIKOW_WEJSCIOWYCH = [
    ("Pliki audio i archiwa ZIP", " ".join(f"*{ext}" for ext in ROZSZERZENIA_WEJSCIOWE)),
    ("Pliki audio", " ".join(f"*{ext}" for ext in ROZSZERZENIA_AUDIO)),
    ("Archiwa ZIP", "*.zip"),
    ("Wszystkie pliki", "*.*"),
]
ZNAKI_NIEDOZWOLONE_PLIKU = re.compile(r'[\\/:*?"<>|]')
DOMYSLNY_FOLDER_WEJSCIOWY = os.path.join(KATALOG_SKRYPTU, "nagrania")
DOMYSLNY_FOLDER_WYJSCIOWY = os.path.join(KATALOG_SKRYPTU, "wyniki")
PLIK_KONFIGURACJI = os.path.join(KATALOG_SKRYPTU, "bedy_uzytkownika.json")


def _skonfiguruj_srodowisko_portable():
    katalogi_bin = [os.path.join(KATALOG_SKRYPTU, "bin")]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        katalogi_bin.append(os.path.join(meipass, "bin"))
        katalogi_bin.append(meipass)

    for katalog in katalogi_bin:
        ffmpeg_exe = os.path.join(katalog, "ffmpeg.exe")
        if os.path.isfile(ffmpeg_exe):
            os.environ["PATH"] = katalog + os.pathsep + os.environ.get("PATH", "")
            AudioSegment.converter = ffmpeg_exe
            ffprobe_exe = os.path.join(katalog, "ffprobe.exe")
            if os.path.isfile(ffprobe_exe):
                AudioSegment.ffprobe = ffprobe_exe
            break


_skonfiguruj_srodowisko_portable()


# --- Pomocnicze funkcje DSP i plików ---


def waliduj_sufiks(sufiks):
    if not sufiks:
        return True, None
    if ".." in sufiks or ZNAKI_NIEDOZWOLONE_PLIKU.search(sufiks):
        return (
            False,
            "Sufiks zawiera niedozwolone znaki nazwy pliku (\\ / : * ? \" < > | lub ..).",
        )
    return True, None


def wyciagnij_sygnal(sciezka, sr=SR, side=True):
    y, _ = librosa.load(sciezka, sr=sr, mono=False)
    if side and y.ndim == 2:
        return (y[0] - y[1]).astype(np.float32)
    if y.ndim == 2:
        return librosa.to_mono(y).astype(np.float32)
    return y.astype(np.float32)


def _dekoduj_pcm_16bit(audio):
    audio_16 = audio if audio.sample_width == 2 else audio.set_sample_width(2)
    probki = np.frombuffer(audio_16.raw_data, dtype=np.int16).astype(np.float32) / 32768.0
    if audio_16.channels >= 2:
        probki = probki.reshape(-1, audio_16.channels)
    return probki, audio_16.channels, audio_16.frame_rate


def _resampluj_sygnal(sygnal, sr_zrodlo, sr_cel):
    if sr_zrodlo == sr_cel or len(sygnal) == 0:
        return sygnal.astype(np.float32, copy=False)
    dzielnik = math.gcd(sr_zrodlo, sr_cel)
    return resample_poly(sygnal, sr_cel // dzielnik, sr_zrodlo // dzielnik).astype(np.float32)


def sygnal_z_audiosegment(audio, sr=SR, side=True):
    probki, kanaly, sr_zrodlo = _dekoduj_pcm_16bit(audio)
    if kanaly >= 2:
        sygnal = (probki[:, 0] - probki[:, 1]) if side else np.mean(probki, axis=1)
    else:
        sygnal = probki
    return _resampluj_sygnal(sygnal, sr_zrodlo, sr)


def sygnaly_mid_side_z_audiosegment(audio, sr=SR):
    probki, kanaly, sr_zrodlo = _dekoduj_pcm_16bit(audio)
    if kanaly >= 2:
        mid = _resampluj_sygnal(0.5 * (probki[:, 0] + probki[:, 1]), sr_zrodlo, sr)
        side = _resampluj_sygnal(0.5 * (probki[:, 0] - probki[:, 1]), sr_zrodlo, sr)
        return mid, side, True

    mid = _resampluj_sygnal(probki, sr_zrodlo, sr)
    return mid, None, False


def _normalizuj_ramki(macierz):
    macierz = macierz - np.mean(macierz, axis=0, keepdims=True)
    normy = np.linalg.norm(macierz, axis=0, keepdims=True) + 1e-8
    return macierz / normy


def oblicz_cechy_audio(y, sr=SR):
    # Log-CQT (5 oktaw od C2 do C7) + Delta czasowa: zachowuje harmonię, barwę oktaw i rytmikę beda
    cqt = np.abs(
        librosa.cqt(
            y=y,
            sr=sr,
            hop_length=HOP_LENGTH,
            n_bins=CQT_N_BINS,
            bins_per_octave=CQT_BINS_PER_OCTAVE,
            fmin=CQT_FMIN,
        )
    )
    log_cqt = np.log1p(10.0 * cqt)
    cechy_statyczne = _normalizuj_ramki(log_cqt)

    liczba_ramek = log_cqt.shape[1]
    szerokosc_delta = min(5, liczba_ramek if liczba_ramek % 2 == 1 else liczba_ramek - 1)
    if szerokosc_delta < 3:
        return cechy_statyczne.astype(np.float32)

    delta = librosa.feature.delta(log_cqt, width=szerokosc_delta)
    cechy_dynamiczne = _normalizuj_ramki(delta)
    polaczone = np.vstack([cechy_statyczne, cechy_dynamiczne]).astype(np.float32)
    return polaczone / np.float32(np.sqrt(2.0))


def przygotuj_wzorzec_beda(y_podklad, sr=SR):
    if len(y_podklad) < int(MIN_DLUGOSC_SEK * sr):
        raise ValueError("Plik beda jest zbyt krótki lub pusty.")

    cechy_beda = oblicz_cechy_audio(y_podklad, sr=sr)
    n_bed = cechy_beda.shape[1]
    if n_bed < MIN_RAMEK_BEDA:
        raise ValueError("Plik beda nie zawiera wystarczającej ilości danych audio.")

    # Podwojenie beda umożliwia wykrywanie wejść przechodzących przez punkt zapętlenia
    bed_podwojony = np.concatenate([cechy_beda, cechy_beda], axis=1)
    n_fft = next_fast_len(bed_podwojony.shape[1])
    fft_bed = np.fft.rfft(bed_podwojony, n=n_fft, axis=1)
    return {
        "n_bed": n_bed,
        "dlugosc_sek": n_bed * HOP_LENGTH / sr,
        "n_fft": n_fft,
        "fft_bed": fft_bed,
    }


def _korelacja_okna_fft(cechy_frag, wzorzec_beda):
    n_bed = wzorzec_beda["n_bed"]
    n_fft = wzorzec_beda["n_fft"]
    fft_bed = wzorzec_beda["fft_bed"]
    n_frag = cechy_frag.shape[1]

    fft_frag = np.fft.rfft(cechy_frag, n=n_fft, axis=1)
    korelacja = (
        np.fft.irfft(np.sum(fft_bed * np.conj(fft_frag), axis=0), n=n_fft)[:n_bed] / n_frag
    )
    najlepszy_indeks = int(np.argmax(korelacja))
    return float(korelacja[najlepszy_indeks]), najlepszy_indeks


def czy_gra_podklad(y_fragment, wzorzec_beda, sr=SR, prog=DOMYSLNY_PROG):
    if len(y_fragment) < int(MIN_DLUGOSC_SEK * sr):
        return False, 0.0, 0.0

    cechy_frag = oblicz_cechy_audio(y_fragment, sr=sr)
    n_frag = cechy_frag.shape[1]
    n_bed = wzorzec_beda["n_bed"]
    if n_frag == 0 or n_bed == 0 or cechy_frag.shape[0] != wzorzec_beda["fft_bed"].shape[0]:
        return False, 0.0, 0.0

    max_pojedyncze_ramki = min(n_bed, int(MAX_POJEDYNCZE_OKNO_SEK * sr / HOP_LENGTH))
    if n_frag <= max_pojedyncze_ramki:
        wynik, indeks = _korelacja_okna_fft(cechy_frag, wzorzec_beda)
        pozycja_beda_sek = indeks * HOP_LENGTH / sr
        return wynik >= prog, wynik, pozycja_beda_sek

    # Dla długich wejść (np. >25 s, dłuższych niż bed lub z opóźnionym wejściem beda)
    # analizuj nakładające się okna 15-sekundowe
    okno = min(n_bed, int(OKNO_DLUGIEGO_FRAGMENTU_SEK * sr / HOP_LENGTH))
    krok = max(1, okno // 2)
    pozycje_start = list(range(0, max(1, n_frag - okno + 1), krok))
    if pozycje_start[-1] + okno < n_frag:
        pozycje_start.append(n_frag - okno)

    najlepszy_wynik = -1.0
    najlepsza_pozycja_sek = 0.0
    for st in pozycje_start:
        wynik, indeks = _korelacja_okna_fft(cechy_frag[:, st:st + okno], wzorzec_beda)
        if wynik > najlepszy_wynik:
            najlepszy_wynik = wynik
            ramka_startu = (indeks - st) % n_bed
            najlepsza_pozycja_sek = ramka_startu * HOP_LENGTH / sr

    return najlepszy_wynik >= prog, najlepszy_wynik, najlepsza_pozycja_sek


def scal_fragmenty_na_bedzie(dopasowane_fragmenty, dlugosc_beda_sek):
    """Łączy kolejne fragmenty mowy rozdzielone krótką przerwą, jeśli bed grał nieprzerwanie."""
    if not dopasowane_fragmenty:
        return []

    scalone = [list(dopasowane_fragmenty[0])]
    for start, stop, poz_beda in dopasowane_fragmenty[1:]:
        poprz_start, poprz_stop, poprz_poz_beda = scalone[-1]
        luka = start - poprz_stop
        if 0.0 <= luka <= MAX_LUKA_SCALANIA_SEK and dlugosc_beda_sek > 0:
            delta_nagranie = (start - poprz_start) % dlugosc_beda_sek
            delta_bed = (poz_beda - poprz_poz_beda) % dlugosc_beda_sek
            roznica = abs(delta_bed - delta_nagranie)
            roznica = min(roznica, dlugosc_beda_sek - roznica)
            if roznica <= TOLERANCJA_SYNCHRO_BEDA_SEK:
                scalone[-1][1] = max(poprz_stop, stop)
                continue
        scalone.append([start, stop, poz_beda])

    return [(s, e) for s, e, _ in scalone]


def ocen_mowe_bez_beda(y_mid, y_side=None, sr=SR, uzyj_side=True, prog=DOMYSLNY_PROG):
    """Ocenia, czy fragment oznaczony jako mowa to faktyczna mowa mówiona (np. wejście na nieznanym bedzie)."""
    if len(y_mid) < int(MIN_DLUGOSC_BEZ_BEDA_SEK * sr):
        return False, 0.0

    widmo = np.abs(librosa.stft(y_mid, n_fft=2048, hop_length=HOP_LENGTH)) ** 2
    czestotliwosci = librosa.fft_frequencies(sr=sr, n_fft=2048)
    energia_cal = float(np.sum(widmo) + 1e-12)

    udzial_mowy = float(np.sum(widmo[(czestotliwosci >= 150) & (czestotliwosci < 3500)]) / energia_cal)
    udzial_subbasu = float(np.sum(widmo[(czestotliwosci >= 25) & (czestotliwosci < 100)]) / energia_cal)

    energia_ramek = np.sum(widmo, axis=0)
    poziom_db = 10.0 * np.log10(energia_ramek + 1e-12)
    dynamika_db = float(np.percentile(poziom_db, 90) - np.percentile(poziom_db, 10))

    ocena_pasma_mowy = float(np.clip((udzial_mowy - 0.45) / 0.45, 0.0, 1.0))
    kara_subbasu = float(np.clip((udzial_subbasu - 0.18) / 0.25, 0.0, 1.0))
    ocena_dynamiki = float(np.clip((dynamika_db - 5.0) / 10.0, 0.0, 1.0))

    if uzyj_side and y_side is not None and len(y_side) == len(y_mid):
        rms_mid = float(np.sqrt(np.mean(y_mid ** 2)) + 1e-8)
        rms_side = float(np.sqrt(np.mean(y_side ** 2)))
        stosunek_side_mid = rms_side / rms_mid
        ocena_centrum = float(np.clip(1.0 - (stosunek_side_mid - 0.08) / 0.30, 0.0, 1.0))
        wynik = (
            0.50 * ocena_centrum
            + 0.30 * ocena_pasma_mowy
            + 0.20 * ocena_dynamiki
            - 0.15 * kara_subbasu
        )
    else:
        wynik = 0.55 * ocena_pasma_mowy + 0.45 * ocena_dynamiki - 0.20 * kara_subbasu

    wynik = float(np.clip(wynik, 0.0, 1.0))
    return wynik >= prog, wynik


def scal_fragmenty_bez_beda(dopasowane_fragmenty):
    """Łączy kolejne fragmenty mowy rozdzielone krótką przerwą (do 3 s) w trybie bez beda."""
    if not dopasowane_fragmenty:
        return []

    scalone = [[dopasowane_fragmenty[0][0], dopasowane_fragmenty[0][1]]]
    for start, stop, _ in dopasowane_fragmenty[1:]:
        luka = start - scalone[-1][1]
        if 0.0 <= luka <= MAX_LUKA_SCALANIA_BEZ_BEDA_SEK:
            scalone[-1][1] = max(scalone[-1][1], stop)
        else:
            scalone.append([start, stop])

    return [(s, e) for s, e in scalone]


def otworz_folder(sciezka):
    if sys.platform == "win32":
        os.startfile(sciezka)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", sciezka])
    else:
        subprocess.Popen(["xdg-open", sciezka])


def znajdz_reapera():
    w_path = shutil.which("reaper")
    if w_path:
        return w_path

    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        kandydaci = [
            os.path.join(pf, "REAPER (x64)", "reaper.exe"),
            os.path.join(pf, "REAPER", "reaper.exe"),
            os.path.join(pf86, "REAPER", "reaper.exe"),
        ]
    elif sys.platform == "darwin":
        kandydaci = [
            "/Applications/REAPER.app/Contents/MacOS/REAPER",
            "/Applications/REAPER64.app/Contents/MacOS/REAPER",
        ]
    else:
        kandydaci = [
            "/usr/local/bin/reaper",
            "/usr/bin/reaper",
            os.path.expanduser("~/opt/REAPER/reaper"),
        ]

    for sciezka in kandydaci:
        if os.path.isfile(sciezka):
            return sciezka

    return None


def odmien_pliki(liczba):
    if liczba == 1:
        return "1 plik"
    if 2 <= liczba % 10 <= 4 and not (12 <= liczba % 100 <= 14):
        return f"{liczba} pliki"
    return f"{liczba} plików"


def formatuj_wybrane_pliki(pliki):
    if not pliki:
        return ""
    if len(pliki) == 1:
        return os.path.basename(pliki[0])
    nazwy = ", ".join(os.path.basename(p) for p in pliki)
    return f"({odmien_pliki(len(pliki))}) {nazwy}"


def unikalna_sciezka_wyjsciowa(folder_wy, data_pliku, sufiks, zajete_sciezki):
    podstawa = f"{data_pliku}{sufiks}"
    sciezka = os.path.join(folder_wy, f"{podstawa}.mp3")
    if os.path.abspath(sciezka) not in zajete_sciezki:
        return sciezka

    licznik = 2
    while True:
        kandydat = os.path.join(folder_wy, f"{podstawa}_{licznik}.mp3")
        if os.path.abspath(kandydat) not in zajete_sciezki:
            return kandydat
        licznik += 1


def _czy_wpis_audio_w_zip(info):
    if info.is_dir():
        return False
    czesci = info.filename.replace("\\", "/").split("/")
    if any(c == "__MACOSX" for c in czesci):
        return False
    nazwa = czesci[-1]
    if not nazwa or nazwa.startswith("._"):
        return False
    return nazwa.lower().endswith(ROZSZERZENIA_AUDIO)


def policz_pliki_audio_w_zrodle(sciezki):
    suma = 0
    for sciezka in sciezki:
        if sciezka.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(sciezka, "r") as zf:
                    ile = sum(1 for info in zf.infolist() if _czy_wpis_audio_w_zip(info))
                suma += max(ile, 1)
            except Exception:
                suma += 1
        else:
            suma += 1
    return suma


def wypakuj_pliki_z_zip(sciezka_zip, katalog_docelowy):
    os.makedirs(katalog_docelowy, exist_ok=True)
    try:
        with zipfile.ZipFile(sciezka_zip, "r") as zf:
            wpisy = sorted(
                (info for info in zf.infolist() if _czy_wpis_audio_w_zip(info)),
                key=lambda info: info.filename.replace("\\", "/"),
            )
            if not wpisy:
                raise ValueError(
                    f"Archiwum '{os.path.basename(sciezka_zip)}' nie zawiera obsługiwanych plików audio."
                )

            wypakowane = []
            uzyte_nazwy = set()
            czas_zapasowy = os.path.getmtime(sciezka_zip)

            for idx, info in enumerate(wpisy):
                nazwa_pliku = os.path.basename(info.filename.replace("\\", "/"))
                bezpieczna_nazwa = ZNAKI_NIEDOZWOLONE_PLIKU.sub("_", nazwa_pliku)
                if bezpieczna_nazwa.lower() in uzyte_nazwy:
                    bezpieczna_nazwa = f"{idx:04d}_{bezpieczna_nazwa}"
                uzyte_nazwy.add(bezpieczna_nazwa.lower())

                sciezka_cel = os.path.join(katalog_docelowy, bezpieczna_nazwa)
                with zf.open(info, "r") as zrodlo, open(sciezka_cel, "wb") as wyjscie:
                    shutil.copyfileobj(zrodlo, wyjscie)

                try:
                    czas_pliku = datetime(*info.date_time).timestamp()
                except (ValueError, OSError):
                    czas_pliku = czas_zapasowy
                try:
                    os.utime(sciezka_cel, (czas_pliku, czas_pliku))
                except OSError:
                    pass

                wypakowane.append(
                    {
                        "sciezka": sciezka_cel,
                        "nazwa": info.filename,
                        "zip_zrodlo": os.path.abspath(sciezka_zip),
                        "zip_wpis": info.filename,
                    }
                )
            return wypakowane
    except zipfile.BadZipFile as e:
        raise ValueError(
            f"Plik '{os.path.basename(sciezka_zip)}' nie jest poprawnym archiwum ZIP."
        ) from e


def przygotuj_pliki_do_analizy(sciezki_wejsciowe, katalog_tymczasowy, loguj_fn=None):
    posortowane = sorted(sciezki_wejsciowe, key=lambda p: os.path.basename(p))
    wynik = []
    nr_zip = 0

    for sciezka in posortowane:
        if sciezka.lower().endswith(".zip"):
            if loguj_fn is not None:
                loguj_fn(f"  Rozpakowywanie archiwum: {os.path.basename(sciezka)}...")
            podkatalog = os.path.join(katalog_tymczasowy, f"arch_{nr_zip:03d}")
            nr_zip += 1
            wynik.extend(wypakuj_pliki_z_zip(sciezka, podkatalog))
        else:
            wynik.append(
                {
                    "sciezka": os.path.abspath(sciezka),
                    "nazwa": os.path.basename(sciezka),
                    "zip_zrodlo": None,
                    "zip_wpis": None,
                }
            )

    return wynik


def _rpp_guid():
    return "{" + str(uuid.uuid4()).upper() + "}"


def _rpp_cytuj(tekst):
    bezpieczny = str(tekst).replace('"', "'")
    return f'"{bezpieczny}"'


def _rpp_typ_zrodla(sciezka):
    ext = os.path.splitext(sciezka)[1].lower()
    mapa = {
        ".mp3": "MP3",
        ".wav": "WAVE",
        ".flac": "FLAC",
        ".ogg": "VORBIS",
        ".m4a": "VIDEO",
    }
    return mapa.get(ext, "MP3")


def _formatuj_czas_mmss(sekundy):
    calosc = max(0, int(round(sekundy)))
    godz, reszta = divmod(calosc, 3600)
    minuty, sek = divmod(reszta, 60)
    if godz > 0:
        return f"{godz}:{minuty:02d}:{sek:02d}"
    return f"{minuty:02d}:{sek:02d}"


def _wypakuj_pojedynczy_wpis_zip(sciezka_zip, nazwa_wpisu, katalog_docelowy, uzyte_nazwy):
    if not os.path.isfile(sciezka_zip):
        raise FileNotFoundError(f"Nie znaleziono archiwum źródłowego:\n{sciezka_zip}")

    os.makedirs(katalog_docelowy, exist_ok=True)
    nazwa_bazowa = os.path.basename(nazwa_wpisu.replace("\\", "/"))
    bezpieczna = ZNAKI_NIEDOZWOLONE_PLIKU.sub("_", nazwa_bazowa)
    if bezpieczna.lower() in uzyte_nazwy:
        bezpieczna = f"{len(uzyte_nazwy):03d}_{bezpieczna}"
    uzyte_nazwy.add(bezpieczna.lower())
    cel = os.path.join(katalog_docelowy, bezpieczna)

    with zipfile.ZipFile(sciezka_zip, "r") as zf:
        with zf.open(nazwa_wpisu, "r") as zrodlo, open(cel, "wb") as wyjscie:
            shutil.copyfileobj(zrodlo, wyjscie)

    return os.path.abspath(cel)


def utworz_projekt_reaper(projekt):
    """Generuje plik projektu REAPER (.rpp) odwołujący się do oryginalnych plików źródłowych."""
    sciezka_wyjsciowa = projekt["sciezka_wyjsciowa"]
    wycinki = projekt.get("wycinki") or []
    if not wycinki:
        raise ValueError("Brak danych czasowych wycinków do wygenerowania projektu REAPER.")

    sciezka_rpp = os.path.splitext(sciezka_wyjsciowa)[0] + ".rpp"
    nazwa_projektu = os.path.splitext(os.path.basename(sciezka_wyjsciowa))[0]
    katalog_mediow_zip = os.path.splitext(sciezka_wyjsciowa)[0] + "_zrodla"

    cache_zip = {}
    uzyte_nazwy_zip = set()
    rozwiazane_wycinki = []

    for wycinek in wycinki:
        zip_zrodlo = wycinek.get("zip_zrodlo")
        zip_wpis = wycinek.get("zip_wpis")
        if zip_zrodlo and zip_wpis:
            klucz = (os.path.abspath(zip_zrodlo), zip_wpis)
            if klucz not in cache_zip:
                cache_zip[klucz] = _wypakuj_pojedynczy_wpis_zip(
                    zip_zrodlo, zip_wpis, katalog_mediow_zip, uzyte_nazwy_zip
                )
            sciezka_media = cache_zip[klucz]
        else:
            sciezka_media = wycinek.get("sciezka_zrodlowa")
            if not sciezka_media or not os.path.isfile(sciezka_media):
                raise FileNotFoundError(
                    f"Nie znaleziono oryginalnego pliku źródłowego:\n{sciezka_media}"
                )
            sciezka_media = os.path.abspath(sciezka_media)

        rozwiazane_wycinki.append((wycinek, sciezka_media))

    sample_rate = wycinki[0].get("sample_rate") or 44100
    znaczek_czasu = int(time.time())
    track_guid = _rpp_guid()

    linie = [
        f'<REAPER_PROJECT 0.1 "7.0" {znaczek_czasu}',
        "  RIPPLE 0",
        "  GROUPOVERRIDE 0 0 0",
        "  AUTOXFADE 129",
        "  ENVATTACH 3",
        "  MIXERUIFLAGS 11 48",
        "  PEAKGAIN 1",
        "  FEEDBACK 0",
        "  PANLAW 1",
        "  PROJOFFS 0 0 0",
        "  MAXPROJLEN 0 600",
        "  GRID 3199 8 1 8 1 0 0 0",
        "  TIMEMODE 1 5 -1 30 0 0 -1",
        "  VIDEO_CONFIG 0 0 256",
        "  PANMODE 3",
        "  CURSOR 0",
        "  ZOOM 10 0 0",
        "  VZOOMEX 6 0",
        "  USE_REC_CFG 0",
        "  RECMODE 1",
        "  SMPTESYNC 0 30 100 40 1000 300 0 0 1 0 0",
        "  LOOP 0",
        "  LOOPGRAN 0 4",
        '  RECORD_PATH "" ""',
        "  <RECORD_CFG",
        "  >",
        "  <APPLYFX_CFG",
        "  >",
        f"  RENDER_FILE {_rpp_cytuj(os.path.dirname(os.path.abspath(sciezka_wyjsciowa)))}",
        f"  RENDER_PATTERN {_rpp_cytuj(nazwa_projektu)}",
        f"  RENDER_FMT 0 2 {sample_rate}",
        "  RENDER_1X 0",
        "  RENDER_RANGE 1 0 0 18 1000",
        "  RENDER_RESAMPLE 3 0 1",
        "  RENDER_ADDTOPROJ 0",
        "  RENDER_STEMS 0",
        "  RENDER_DITHER 0",
        "  TIMELOCKMODE 0",
        "  TEMPOENVLOCKMODE 0",
        "  ITEMMIX 1",
        "  DEFPITCHMODE 589824 0",
        "  TAKELANE 1",
        f"  SAMPLERATE {sample_rate} 0 0",
        "  TEMPO 120 4 4",
        "  PLAYRATE 1 0 0.25 4",
        "  SELECTION 0 0",
        "  SELECTION2 0 0",
        "  MASTERAUTOMODE 0",
        "  MASTERTRACKHEIGHT 0 0",
        "  MASTERPEAKCOL 16576",
        "  MASTERMUTESOLO 0",
        "  MASTERTRACKVIEW 0 0.6667 0.5 0.5 0 0 0 0 0 0 0 0 0 0",
        "  MASTERHWOUT 0 0 1 0 0 0 0 -1",
        "  MASTER_NCH 2 2",
        "  MASTER_VOLUME 1 0 -1 -1 1",
        "  MASTER_PANMODE 3",
        "  MASTER_FX 1",
        "  MASTER_SEL 0",
    ]

    # Znaczniki czasowe na osi projektu REAPER
    for idx, (wycinek, _sciezka_media) in enumerate(rozwiazane_wycinki, start=1):
        nazwa_pliku = os.path.basename(wycinek["nazwa_zrodla"].replace("\\", "/"))
        start_opis = _formatuj_czas_mmss(wycinek["start_sek"])
        etykieta_markera = f"Wejście {idx} - {nazwa_pliku} ({start_opis})"
        linie.append(
            f"  MARKER {idx} {wycinek['pozycja_sek']:.6f} {_rpp_cytuj(etykieta_markera)} 0 0 1 B {_rpp_guid()} 0"
        )

    # Ścieżka z nieniszczącymi wycinkami z pełnych nagrań źródłowych
    linie.extend(
        [
            f"  <TRACK {track_guid}",
            f"    NAME {_rpp_cytuj(nazwa_projektu)}",
            "    PEAKCOL 16576",
            "    BEAT -1",
            "    AUTOMODE 0",
            "    VOLPAN 1 0 -1 -1 1",
            "    MUTESOLO 0 0 0",
            "    IPHASE 0",
            "    PLAYOFFS 0 1",
            "    ISBUS 0 0",
            "    BUSCOMP 0 0 0 0 0",
            "    SHOWINMIX 1 0.6667 0.5 1 0.5 0 0 0",
            "    FREEMODE 0",
            "    SEL 1",
            "    REC 0 0 1 0 0 0 0 0",
            "    VU 2",
            "    TRACKHEIGHT 0 0 0 0 0 0 0",
            "    INQ 0 0 0 0.5 100 0 0 100",
            "    NCHAN 2",
            "    FX 1",
            f"    TRACKID {track_guid}",
            "    PERF 0",
            "    MIDIOUT -1",
            "    MAINSEND 1 0",
        ]
    )

    for idx, (wycinek, sciezka_media) in enumerate(rozwiazane_wycinki, start=1):
        nazwa_pliku = os.path.basename(wycinek["nazwa_zrodla"].replace("\\", "/"))
        start_sek = wycinek["start_sek"]
        dlugosc_sek = wycinek["dlugosc_sek"]
        stop_sek = start_sek + dlugosc_sek
        fade_sek = wycinek.get("fade_sek", 0.0)
        etykieta_itemu = (
            f"Wejście {idx} - {nazwa_pliku} "
            f"({_formatuj_czas_mmss(start_sek)} - {_formatuj_czas_mmss(stop_sek)})"
        )
        typ_zrodla = _rpp_typ_zrodla(sciezka_media)

        linie.extend(
            [
                "    <ITEM",
                f"      POSITION {wycinek['pozycja_sek']:.6f}",
                "      SNAPOFFS 0",
                f"      LENGTH {dlugosc_sek:.6f}",
                "      LOOP 0",
                "      ALLTAKES 0",
                "      FSEL 0",
                f"      FADEIN 1 {fade_sek:.6f} 0 1 0 0 0",
                f"      FADEOUT 1 {fade_sek:.6f} 0 1 0 0 0",
                "      MUTE 0 0",
                "      SEL 0",
                f"      IGUID {_rpp_guid()}",
                f"      IID {idx}",
                f"      NAME {_rpp_cytuj(etykieta_itemu)}",
                "      VOLPAN 1 0 1 -1",
                f"      SOFFS {start_sek:.6f}",
                "      PLAYRATE 1 1 0 -1 0 0.0025",
                "      CHANMODE 0",
                f"      GUID {_rpp_guid()}",
                f"      <SOURCE {typ_zrodla}",
                f"        FILE {_rpp_cytuj(sciezka_media)}",
                "      >",
                "    >",
            ]
        )

    linie.extend(["  >", ">", ""])

    with open(sciezka_rpp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linie))

    return sciezka_rpp


class PoleZPlaceholderem(tk.Entry):
    """Pole tekstowe z szarym placeholderem nietraktowanym jako rzeczywista wartość."""

    def __init__(self, master, placeholder, on_focus_in=None, **kwargs):
        super().__init__(master, fg="gray", **kwargs)
        self._placeholder = placeholder
        self._on_focus_in = on_focus_in
        self._aktywny = True
        self.insert(0, placeholder)
        self.bind("<FocusIn>", self._przy_fokusie)
        self.bind("<FocusOut>", self._przy_opuszczeniu)

    def _przy_fokusie(self, _event):
        if self._on_focus_in is not None:
            self._on_focus_in()
        if self._aktywny:
            self.delete(0, tk.END)
            self.configure(fg="black")
            self._aktywny = False

    def _przy_opuszczeniu(self, _event):
        if not self.get().strip():
            self.resetuj()

    def pobierz_wartosc(self):
        return "" if self._aktywny else self.get().strip()

    def resetuj(self):
        self.delete(0, tk.END)
        self.insert(0, self._placeholder)
        self.configure(fg="gray")
        self._aktywny = True


# --- Główna aplikacja GUI ---


class AplikacjaAudio:
    def __init__(self, root):
        self.root = root
        self.root.title("Ekstraktor podcastów")
        self.root.geometry("800x430")
        self.root.minsize(780, 410)
        self.root.resizable(True, True)
        self.root.protocol("WM_DELETE_WINDOW", self.zamknij_aplikacje)

        self.seg = None
        self.przetwarzanie_aktywne = False
        self.logi_widoczne = False
        self._interfejs_gotowy = False
        self._blad_konfiguracji = None

        self.bedy = self.wczytaj_bedy()
        self.kolejka = []
        self.ostatni_katalog_kolejki = (
            DOMYSLNY_FOLDER_WEJSCIOWY
            if os.path.isdir(DOMYSLNY_FOLDER_WEJSCIOWY)
            else KATALOG_SKRYPTU
        )

        # Zmienne trybu standardowego i wspólne
        self.standard_tryb_zrodla = tk.StringVar(value="folder")
        self.folder_wejsciowy = tk.StringVar(value=DOMYSLNY_FOLDER_WEJSCIOWY)
        self.standard_wybrane_pliki = []
        self.standard_pliki_opis_var = tk.StringVar()
        self.folder_wyjsciowy = tk.StringVar(value=DOMYSLNY_FOLDER_WYJSCIOWY)
        self.wybrany_bed = tk.StringVar(value=DOMYSLNY_BED)
        self.custom_bed_sciezka = tk.StringVar()
        self.custom_bed_sufiks = tk.StringVar(value="_CUSTOM")
        self.brak_beda_sufiks = tk.StringVar(value=DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.prog_var = tk.DoubleVar(value=DOMYSLNY_PROG)
        self.side_var = tk.BooleanVar(value=DOMYSLNY_SIDE)
        self.scalaj_przerwy_var = tk.BooleanVar(value=DOMYSLNE_SCALANIE_PRZERW)

        # Zmienne formularza kolejki
        self.kolejka_wybrane_pliki = []
        self.kolejka_pliki_opis_var = tk.StringVar()
        self.kolejka_typ_beda_var = tk.StringVar(value="zapisany")
        self.kolejka_wybrany_bed_var = tk.StringVar(value=DOMYSLNY_BED)
        self.kolejka_bed_sufiks_podglad_var = tk.StringVar()
        self.kolejka_custom_bed_var = tk.StringVar()
        self.kolejka_brak_sufiks_var = tk.StringVar(value=DOMYSLNY_SUFIKS_BRAK_BEDA)

        self.zbuduj_menu()
        self.zbuduj_interfejs()

        if self._blad_konfiguracji:
            self.loguj(f"OSTRZEŻENIE: Nie udało się wczytać {PLIK_KONFIGURACJI}: {self._blad_konfiguracji}")
            self.root.after(
                100,
                lambda: messagebox.showwarning(
                    "Błąd pliku konfiguracji",
                    f"Nie udało się odczytać pliku z własnymi bedami:\n{PLIK_KONFIGURACJI}\n\n"
                    f"Szczegóły: {self._blad_konfiguracji}\n"
                    "Załadowano tylko bedy domyślne.",
                    parent=self.root,
                ),
            )

    def wczytaj_bedy(self):
        bedy = {k: dict(v) for k, v in DOMYSLNE_BEDY.items()}
        if not os.path.isfile(PLIK_KONFIGURACJI):
            return bedy

        try:
            with open(PLIK_KONFIGURACJI, "r", encoding="utf-8") as f:
                dane = json.load(f)
            if not isinstance(dane, dict):
                raise ValueError("Nieprawidłowa struktura JSON (oczekiwano słownika).")
        except Exception as e:
            self._blad_konfiguracji = str(e)
            return bedy

        for nazwa, info in dane.items():
            if not isinstance(info, dict) or "plik" not in info:
                continue
            # Obsługa nowego klucza 'sufiks' oraz starszego 'dopisek'
            if "sufiks" in info:
                sufiks = info["sufiks"]
            elif "dopisek" in info:
                sufiks = f"_{info['dopisek']}"
            else:
                sufiks = ""
            bedy[nazwa] = {
                "plik": info["plik"],
                "sufiks": sufiks,
                "domyslne": False,
            }
        return bedy

    def zapisz_bedy_uzytkownika(self):
        if self._blad_konfiguracji and os.path.isfile(PLIK_KONFIGURACJI):
            potwierdzenie = messagebox.askyesno(
                "Uszkodzony plik konfiguracji",
                f"Poprzedni plik konfiguracji ({os.path.basename(PLIK_KONFIGURACJI)}) był uszkodzony.\n"
                "Czy chcesz go nadpisać nowymi ustawieniami?",
                parent=self.root,
            )
            if not potwierdzenie:
                return False
            self._blad_konfiguracji = None

        do_zapisu = {
            nazwa: {"plik": info["plik"], "sufiks": info["sufiks"]}
            for nazwa, info in self.bedy.items()
            if not info.get("domyslne", False)
        }
        with open(PLIK_KONFIGURACJI, "w", encoding="utf-8") as f:
            json.dump(do_zapisu, f, ensure_ascii=False, indent=2)
        return True

    def sciezka_zapisanego_beda(self, nazwa_beda):
        info = self.bedy[nazwa_beda]
        if info.get("domyslne", False):
            return os.path.join(KATALOG_SKRYPTU, info["plik"])
        return info["plik"]

    def _sprawdz_czy_wolno_edytowac(self, akcja):
        if not self.przetwarzanie_aktywne:
            return True
        messagebox.showwarning(
            "Analiza w toku",
            f"Poczekaj na zakończenie aktualnej analizy przed {akcja}.",
            parent=self.root,
        )
        return False

    def zamknij_aplikacje(self):
        if self.przetwarzanie_aktywne:
            potwierdzenie = messagebox.askyesno(
                "Analiza w toku",
                "Przetwarzanie nadal trwa. Zamknięcie programu przerwie zapis plików.\n"
                "Czy na pewno chcesz zamknąć aplikację?",
                parent=self.root,
            )
            if not potwierdzenie:
                return
        self.root.destroy()

    def zbuduj_menu(self):
        pasek_menu = tk.Menu(self.root)

        menu_opcje = tk.Menu(pasek_menu, tearoff=0)
        menu_opcje.add_command(label="Dodaj własnego beda...", command=self.otworz_okno_dodawania_beda)
        menu_opcje.add_command(label="Usuń własnego beda...", command=self.otworz_okno_usuwania_beda)
        menu_opcje.add_command(label="Resetuj do ustawień fabrycznych...", command=self.resetuj_ustawienia)
        menu_opcje.add_separator()
        menu_opcje.add_command(label="Zamknij", command=self.zamknij_aplikacje)
        pasek_menu.add_cascade(label="Opcje", menu=menu_opcje)

        menu_info = tk.Menu(pasek_menu, tearoff=0)
        menu_info.add_command(label="Parametry detekcji", command=self.pokaz_info_parametry)
        pasek_menu.add_cascade(label="Informacje", menu=menu_info)

        self.root.config(menu=pasek_menu)

    def zbuduj_interfejs(self):
        pad = {"padx": 10, "pady": 5}

        # Zakładki trybów pracy
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="x", expand=False, padx=10, pady=(8, 4))

        self.zakladka_standard = ttk.Frame(self.notebook, padding=8)
        self.zakladka_kolejka = ttk.Frame(self.notebook, padding=8)

        self.zawartosc_standard = ttk.Frame(self.zakladka_standard)
        self.pusty_wypelniacz_standard = ttk.Frame(self.zakladka_standard, height=1)

        self.zawartosc_kolejka = ttk.Frame(self.zakladka_kolejka)
        self.pusty_wypelniacz_kolejka = ttk.Frame(self.zakladka_kolejka, height=1)

        self.notebook.add(self.zakladka_standard, text="Tryb standardowy")
        self.notebook.add(self.zakladka_kolejka, text="Tryb kolejki")
        self.notebook.bind("<<NotebookTabChanged>>", self.przy_zmianie_zakladki)

        self._zbuduj_zakladke_standard()
        self._zbuduj_zakladke_kolejka()

        # Wspólny folder wyjściowy
        ramka_wyjscie = ttk.LabelFrame(self.root, text="Folder wyjściowy", padding=8)
        ramka_wyjscie.pack(fill="x", **pad)
        ramka_wyjscie.columnconfigure(1, weight=1)

        ttk.Label(ramka_wyjscie, text="Zapisz wyniki w:").grid(row=0, column=0, sticky="w")
        ttk.Entry(ramka_wyjscie, textvariable=self.folder_wyjsciowy).grid(
            row=0, column=1, sticky="ew", padx=6
        )
        ttk.Button(
            ramka_wyjscie, text="Wybierz...", command=self.wybierz_folder_wyjsciowy
        ).grid(row=0, column=2)

        # Wspólna sekcja parametrów
        ramka_parametry = ttk.LabelFrame(self.root, text="Parametry detekcji", padding=8)
        ramka_parametry.pack(fill="x", **pad)

        ttk.Label(ramka_parametry, text="Próg podobieństwa:").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(
            ramka_parametry,
            from_=0.05,
            to=0.95,
            increment=0.05,
            textvariable=self.prog_var,
            width=8,
            format="%.2f",
        ).grid(row=0, column=1, padx=(5, 25), sticky="w")

        ttk.Checkbutton(
            ramka_parametry,
            text="Użyj kanału Side (L - R, wycina głos mono ze środka)",
            variable=self.side_var,
        ).grid(row=0, column=2, sticky="w")

        ttk.Checkbutton(
            ramka_parametry,
            text="Scalaj krótkie przerwy na tym samym bedzie (płynniejsze wejścia bez sztucznych cięć)",
            variable=self.scalaj_przerwy_var,
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(5, 0))

        # Przycisk startu, pasek postępu i przycisk rozwijania logów
        ramka_akcje = ttk.Frame(self.root)
        ramka_akcje.pack(fill="x", **pad)

        self.przycisk_start = ttk.Button(
            ramka_akcje, text="Rozpocznij analizę", command=self.uruchom_akcje_glowna, width=20
        )
        self.przycisk_start.pack(side="left")

        self.pasek_postepu = ttk.Progressbar(ramka_akcje, mode="determinate")
        self.pasek_postepu.pack(side="left", fill="x", expand=True, padx=15)

        self.przycisk_logi = ttk.Button(
            ramka_akcje, text="Pokaż logi ▼", command=self.przelacz_logi, width=14
        )
        self.przycisk_logi.pack(side="right")

        # Okno logów (domyślnie zwinięte)
        self.ramka_logi = ttk.LabelFrame(self.root, text="Logi", padding=5)
        self.pole_logow = scrolledtext.ScrolledText(self.ramka_logi, state="disabled", height=10)
        self.pole_logow.pack(fill="both", expand=True)

        self.odswiez_liste_bedow()
        self._interfejs_gotowy = True
        self.przy_zmianie_zakladki()

    def _zbuduj_zakladke_standard(self):
        ramka_zrodlo = ttk.LabelFrame(self.zawartosc_standard, text="Nagrania wejściowe", padding=10)
        ramka_zrodlo.pack(fill="x", pady=(0, 8))
        ramka_zrodlo.columnconfigure(1, weight=1)

        ttk.Radiobutton(
            ramka_zrodlo,
            text="Folder z nagraniami:",
            variable=self.standard_tryb_zrodla,
            value="folder",
        ).grid(row=0, column=0, sticky="w", pady=2)

        entry_folder_we = ttk.Entry(ramka_zrodlo, textvariable=self.folder_wejsciowy)
        entry_folder_we.grid(row=0, column=1, sticky="ew", padx=6, pady=2)
        entry_folder_we.bind("<FocusIn>", lambda _e: self.standard_tryb_zrodla.set("folder"))

        self.przycisk_std_folder = ttk.Button(
            ramka_zrodlo, text="Wybierz...", command=self.wybierz_folder_wejsciowy, width=15
        )
        self.przycisk_std_folder.grid(row=0, column=2, pady=2)

        ttk.Radiobutton(
            ramka_zrodlo,
            text="Wybrane pliki:",
            variable=self.standard_tryb_zrodla,
            value="pliki",
        ).grid(row=1, column=0, sticky="w", pady=(6, 2))

        entry_std_pliki = ttk.Entry(
            ramka_zrodlo, textvariable=self.standard_pliki_opis_var, state="readonly"
        )
        entry_std_pliki.grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 2))
        entry_std_pliki.bind("<Button-1>", lambda _e: self.standard_tryb_zrodla.set("pliki"))

        self.przycisk_std_pliki = ttk.Button(
            ramka_zrodlo,
            text="Wybierz pliki...",
            command=self.wybierz_pliki_standard,
            width=15,
        )
        self.przycisk_std_pliki.grid(row=1, column=2, pady=(6, 2))

        ramka_bedy = ttk.LabelFrame(self.zawartosc_standard, text="Wybór beda", padding=10)
        ramka_bedy.pack(fill="x")

        self.ramka_lista_bedow = ttk.Frame(ramka_bedy)
        self.ramka_lista_bedow.pack(fill="x")

        ramka_custom = ttk.Frame(ramka_bedy)
        ramka_custom.pack(fill="x", pady=(10, 0))
        ramka_custom.columnconfigure(1, weight=1)

        ttk.Radiobutton(
            ramka_custom,
            text="Jednorazowy customowy bed:",
            variable=self.wybrany_bed,
            value="Custom",
        ).grid(row=0, column=0, sticky="w")

        ttk.Entry(ramka_custom, textvariable=self.custom_bed_sciezka).grid(
            row=0, column=1, sticky="ew", padx=6
        )
        ttk.Button(
            ramka_custom, text="Wybierz plik...", command=self.wybierz_customowy_bed
        ).grid(row=0, column=2)

        ttk.Label(ramka_custom, text="Sufiks:").grid(row=0, column=3, sticky="w", padx=(10, 4))
        entry_custom_sufiks = ttk.Entry(ramka_custom, textvariable=self.custom_bed_sufiks, width=12)
        entry_custom_sufiks.grid(row=0, column=4, sticky="w")
        entry_custom_sufiks.bind("<FocusIn>", lambda _e: self.wybrany_bed.set("Custom"))

        ramka_brak_beda = ttk.Frame(ramka_bedy)
        ramka_brak_beda.pack(fill="x", pady=(6, 0))
        ramka_brak_beda.columnconfigure(1, weight=1)

        ttk.Radiobutton(
            ramka_brak_beda,
            text="Brak beda (wykrywanie samej mowy mówionej)",
            variable=self.wybrany_bed,
            value="Brak",
        ).grid(row=0, column=0, sticky="w")

        ttk.Label(ramka_brak_beda, text="Sufiks:").grid(row=0, column=2, sticky="w", padx=(10, 4))
        entry_brak_sufiks = ttk.Entry(ramka_brak_beda, textvariable=self.brak_beda_sufiks, width=12)
        entry_brak_sufiks.grid(row=0, column=3, sticky="w")
        entry_brak_sufiks.bind("<FocusIn>", lambda _e: self.wybrany_bed.set("Brak"))

    def _zbuduj_zakladke_kolejka(self):
        ramka_formularz = ttk.LabelFrame(
            self.zawartosc_kolejka,
            text="Dodaj nagranie do kolejki (wybrane pliki -> 1 nagranie wyjściowe)",
            padding=8,
        )
        ramka_formularz.pack(fill="x", pady=(0, 8))
        ramka_formularz.columnconfigure(1, weight=1)

        ttk.Label(ramka_formularz, text="Pliki audio:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Entry(
            ramka_formularz, textvariable=self.kolejka_pliki_opis_var, state="readonly"
        ).grid(row=0, column=1, sticky="ew", padx=5, pady=2)

        self.przycisk_kol_pliki = ttk.Button(
            ramka_formularz, text="Wybierz pliki...", command=self.wybierz_pliki_kolejki, width=15
        )
        self.przycisk_kol_pliki.grid(row=0, column=2, pady=2)

        self.przycisk_kol_wyczysc_pliki = ttk.Button(
            ramka_formularz, text="Wyczyść", command=self.wyczysc_pliki_kolejki, width=10
        )
        self.przycisk_kol_wyczysc_pliki.grid(row=0, column=3, padx=(6, 0), pady=2)

        ramka_bed_zapisany = ttk.Frame(ramka_formularz)
        ramka_bed_zapisany.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(6, 2))

        ttk.Radiobutton(
            ramka_bed_zapisany,
            text="Zapisany bed:",
            variable=self.kolejka_typ_beda_var,
            value="zapisany",
        ).pack(side="left")

        self.kolejka_bed_combo = ttk.Combobox(
            ramka_bed_zapisany,
            textvariable=self.kolejka_wybrany_bed_var,
            state="readonly",
            width=30,
        )
        self.kolejka_bed_combo.pack(side="left", padx=(8, 10))
        self.kolejka_bed_combo.bind("<<ComboboxSelected>>", self._przy_wyborze_beda_kolejki)

        ttk.Label(
            ramka_bed_zapisany,
            textvariable=self.kolejka_bed_sufiks_podglad_var,
            foreground="#555555",
        ).pack(side="left")

        ramka_bed_custom = ttk.Frame(ramka_formularz)
        ramka_bed_custom.grid(row=2, column=0, columnspan=4, sticky="ew", pady=2)
        ramka_bed_custom.columnconfigure(1, weight=1)

        ttk.Radiobutton(
            ramka_bed_custom,
            text="Customowy bed:",
            variable=self.kolejka_typ_beda_var,
            value="custom",
        ).grid(row=0, column=0, sticky="w")

        entry_kol_custom_bed = ttk.Entry(ramka_bed_custom, textvariable=self.kolejka_custom_bed_var)
        entry_kol_custom_bed.grid(row=0, column=1, sticky="ew", padx=(6, 5))
        entry_kol_custom_bed.bind("<FocusIn>", lambda _e: self.kolejka_typ_beda_var.set("custom"))

        self.przycisk_kol_custom_bed = ttk.Button(
            ramka_bed_custom, text="Wybierz plik...", command=self.wybierz_custom_bed_kolejki
        )
        self.przycisk_kol_custom_bed.grid(row=0, column=2, padx=(0, 10))

        ttk.Label(ramka_bed_custom, text="Sufiks:").grid(row=0, column=3, sticky="w", padx=(0, 4))

        self.pole_kol_custom_sufiks = PoleZPlaceholderem(
            ramka_bed_custom,
            placeholder="_CUSTOM",
            on_focus_in=lambda: self.kolejka_typ_beda_var.set("custom"),
            width=14,
        )
        self.pole_kol_custom_sufiks.grid(row=0, column=4, sticky="w")

        ramka_bed_brak = ttk.Frame(ramka_formularz)
        ramka_bed_brak.grid(row=3, column=0, columnspan=4, sticky="ew", pady=2)
        ramka_bed_brak.columnconfigure(1, weight=1)

        ttk.Radiobutton(
            ramka_bed_brak,
            text="Brak beda (wykrywanie samej mowy mówionej)",
            variable=self.kolejka_typ_beda_var,
            value="brak",
        ).grid(row=0, column=0, sticky="w")

        ttk.Label(ramka_bed_brak, text="Sufiks:").grid(row=0, column=2, sticky="w", padx=(10, 4))
        entry_kol_brak_sufiks = ttk.Entry(
            ramka_bed_brak, textvariable=self.kolejka_brak_sufiks_var, width=14
        )
        entry_kol_brak_sufiks.grid(row=0, column=3, sticky="w")
        entry_kol_brak_sufiks.bind("<FocusIn>", lambda _e: self.kolejka_typ_beda_var.set("brak"))

        ramka_dodaj = ttk.Frame(ramka_formularz)
        ramka_dodaj.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(8, 0))

        ttk.Label(
            ramka_dodaj,
            text="Pliki w każdej pozycji zostaną połączone względem kolejności nazw.",
            foreground="#555555",
        ).pack(side="left")

        self.przycisk_dodaj_do_kolejki = ttk.Button(
            ramka_dodaj, text="+ Dodaj do kolejki", command=self.dodaj_do_kolejki, width=20
        )
        self.przycisk_dodaj_do_kolejki.pack(side="right")

        ramka_lista = ttk.LabelFrame(self.zawartosc_kolejka, text="Kolejka do przetworzenia", padding=8)
        ramka_lista.pack(fill="both", expand=True)

        ramka_tabela = ttk.Frame(ramka_lista)
        ramka_tabela.pack(fill="both", expand=True)

        kolumny = ("lp", "pliki", "bed", "sufiks", "status")
        self.tabela_kolejki = ttk.Treeview(
            ramka_tabela, columns=kolumny, show="headings", height=5, selectmode="browse"
        )
        self.tabela_kolejki.heading("lp", text="#")
        self.tabela_kolejki.heading("pliki", text="Pliki audio")
        self.tabela_kolejki.heading("bed", text="Bed")
        self.tabela_kolejki.heading("sufiks", text="Sufiks")
        self.tabela_kolejki.heading("status", text="Status")

        self.tabela_kolejki.column("lp", width=34, minwidth=30, anchor="center", stretch=False)
        self.tabela_kolejki.column("pliki", width=310, minwidth=180, anchor="w", stretch=True)
        self.tabela_kolejki.column("bed", width=165, minwidth=110, anchor="w", stretch=False)
        self.tabela_kolejki.column("sufiks", width=90, minwidth=65, anchor="center", stretch=False)
        self.tabela_kolejki.column("status", width=120, minwidth=90, anchor="center", stretch=False)

        pasek_przewijania = ttk.Scrollbar(
            ramka_tabela, orient="vertical", command=self.tabela_kolejki.yview
        )
        self.tabela_kolejki.configure(yscrollcommand=pasek_przewijania.set)

        self.tabela_kolejki.pack(side="left", fill="both", expand=True)
        pasek_przewijania.pack(side="right", fill="y")

        ramka_zarzadzanie = ttk.Frame(ramka_lista)
        ramka_zarzadzanie.pack(fill="x", pady=(6, 0))

        self.przycisk_kol_usun = ttk.Button(
            ramka_zarzadzanie, text="Usuń zaznaczone", command=self.usun_z_kolejki
        )
        self.przycisk_kol_usun.pack(side="left", padx=(0, 5))

        self.przycisk_kol_gora = ttk.Button(
            ramka_zarzadzanie, text="▲ Wyżej", command=lambda: self.przesun_w_kolejce(-1), width=9
        )
        self.przycisk_kol_gora.pack(side="left", padx=(0, 5))

        self.przycisk_kol_dol = ttk.Button(
            ramka_zarzadzanie, text="▼ Niżej", command=lambda: self.przesun_w_kolejce(1), width=9
        )
        self.przycisk_kol_dol.pack(side="left", padx=(0, 5))

        self.przycisk_kol_wyczysc = ttk.Button(
            ramka_zarzadzanie, text="Wyczyść kolejkę", command=self.wyczysc_kolejke
        )
        self.przycisk_kol_wyczysc.pack(side="right")

    def _przy_wyborze_beda_kolejki(self, _event=None):
        self.kolejka_typ_beda_var.set("zapisany")
        self._aktualizuj_podglad_sufiksu_kolejki()

    def _aktualizuj_podglad_sufiksu_kolejki(self):
        nazwa = self.kolejka_wybrany_bed_var.get()
        if nazwa not in self.bedy:
            self.kolejka_bed_sufiks_podglad_var.set("")
            return

        info = self.bedy[nazwa]
        nazwa_pliku = os.path.basename(info["plik"])
        sufiks_opis = info["sufiks"] if info["sufiks"] else "(brak)"
        self.kolejka_bed_sufiks_podglad_var.set(f"Plik: {nazwa_pliku}  |  Sufiks: {sufiks_opis}")

    def wycentruj_okno(self, okno, szerokosc, wysokosc):
        self.root.update_idletasks()
        okno.update_idletasks()

        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()

        if root_w <= 1 or root_h <= 1:
            root_w = self.root.winfo_reqwidth()
            root_h = self.root.winfo_reqheight()

        x = root_x + (root_w - szerokosc) // 2
        y = root_y + (root_h - wysokosc) // 2
        okno.geometry(f"{szerokosc}x{wysokosc}+{x}+{y}")

    def dopasuj_rozmiar_okna(self):
        if not self._interfejs_gotowy:
            return

        self.root.update_idletasks()
        aktywna = self.notebook.index(self.notebook.select())
        req_w = max(780, self.root.winfo_reqwidth())
        req_h = self.root.winfo_reqheight()

        aktualna_szer = self.root.winfo_width()
        szerokosc = aktualna_szer if aktualna_szer >= 780 else max(800, req_w)

        if aktywna == 0:
            docelowa_wys = req_h
            min_h = max(380, req_h)
        else:
            docelowa_wys = max(req_h, 600 if not self.logi_widoczne else 800)
            min_h = max(560, req_h if not self.logi_widoczne else req_h - 80)

        self.root.minsize(780, min_h)
        self.root.geometry(f"{szerokosc}x{docelowa_wys}")

    def przy_zmianie_zakladki(self, _event=None):
        aktywna = self.notebook.index(self.notebook.select())
        if aktywna == 0:
            self.zawartosc_kolejka.pack_forget()
            self.pusty_wypelniacz_kolejka.pack(fill="x")
            self.pusty_wypelniacz_standard.pack_forget()
            self.zawartosc_standard.pack(fill="x")
            self.notebook.pack_configure(fill="x", expand=False)
            self.przycisk_start.configure(text="Rozpocznij analizę")
        else:
            self.zawartosc_standard.pack_forget()
            self.pusty_wypelniacz_standard.pack(fill="x")
            self.pusty_wypelniacz_kolejka.pack_forget()
            self.zawartosc_kolejka.pack(fill="both", expand=True)
            self.notebook.pack_configure(fill="both", expand=True)
            self.przycisk_start.configure(text="Przetwórz kolejkę")

        self.dopasuj_rozmiar_okna()

    def odswiez_liste_bedow(self):
        for widget in self.ramka_lista_bedow.winfo_children():
            widget.destroy()

        for idx, (nazwa_beda, info) in enumerate(self.bedy.items()):
            nazwa_pliku = os.path.basename(info["plik"])
            ttk.Radiobutton(
                self.ramka_lista_bedow,
                text=f"{nazwa_beda} ({nazwa_pliku})",
                variable=self.wybrany_bed,
                value=nazwa_beda,
            ).grid(row=idx // 2, column=idx % 2, sticky="w", padx=(0, 25), pady=2)

        nazwy_bedow = list(self.bedy.keys())
        self.kolejka_bed_combo["values"] = nazwy_bedow
        if self.kolejka_wybrany_bed_var.get() not in self.bedy and nazwy_bedow:
            domyslny = DOMYSLNY_BED if DOMYSLNY_BED in self.bedy else nazwy_bedow[0]
            self.kolejka_wybrany_bed_var.set(domyslny)
        self._aktualizuj_podglad_sufiksu_kolejki()
        self.dopasuj_rozmiar_okna()

    def przelacz_logi(self):
        if self.logi_widoczne:
            self.ramka_logi.pack_forget()
            self.przycisk_logi.configure(text="Pokaż logi ▼")
            self.logi_widoczne = False
        else:
            self.ramka_logi.pack(fill="both", expand=True, padx=10, pady=(0, 10))
            self.przycisk_logi.configure(text="Ukryj logi ▲")
            self.logi_widoczne = True

        self.dopasuj_rozmiar_okna()

    # --- Okna dialogowe z menu ---

    def otworz_okno_dodawania_beda(self):
        if not self._sprawdz_czy_wolno_edytowac("dodaniem własnego beda"):
            return

        okno = tk.Toplevel(self.root)
        okno.withdraw()
        okno.title("Dodaj własnego beda")
        okno.resizable(False, False)
        okno.transient(self.root)

        nazwa_var = tk.StringVar()
        sciezka_var = tk.StringVar()

        ramka = ttk.Frame(okno, padding=15)
        ramka.pack(fill="both", expand=True)

        ttk.Label(ramka, text="Nazwa beda:").grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(ramka, textvariable=nazwa_var, width=42).grid(
            row=0, column=1, columnspan=2, sticky="ew", padx=(10, 0), pady=5
        )

        ttk.Label(ramka, text="Sufiks nazwy pliku:").grid(row=1, column=0, sticky="w", pady=5)
        pole_sufiks = PoleZPlaceholderem(ramka, placeholder="_POR", width=22)
        pole_sufiks.grid(row=1, column=1, sticky="w", padx=(10, 0), pady=5)

        ttk.Label(ramka, text="Plik beda:").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Entry(ramka, textvariable=sciezka_var, width=32).grid(
            row=2, column=1, sticky="ew", padx=(10, 5), pady=5
        )

        def wybierz_plik():
            plik = filedialog.askopenfilename(
                parent=okno,
                title="Wybierz plik z bedem",
                filetypes=FILTRY_PLIKOW_AUDIO,
            )
            if plik:
                sciezka_var.set(plik)

        ttk.Button(ramka, text="Wybierz...", command=wybierz_plik).grid(row=2, column=2, pady=5)

        def zapisz():
            nazwa = nazwa_var.get().strip()
            sciezka = sciezka_var.get().strip()
            sufiks = pole_sufiks.pobierz_wartosc()

            if not nazwa:
                messagebox.showwarning("Brak nazwy", "Podaj nazwę dla nowego beda.", parent=okno)
                return
            if nazwa in ("Custom", "Brak", "Brak beda") or nazwa in DOMYSLNE_BEDY:
                messagebox.showwarning(
                    "Niedozwolona nazwa", "Ta nazwa jest zarezerwowana. Wybierz inną.", parent=okno
                )
                return
            if not sciezka or not os.path.isfile(sciezka):
                messagebox.showwarning("Brak pliku", "Wybierz poprawny plik audio z bedem.", parent=okno)
                return

            poprawny_sufiks, blad_sufiksu = waliduj_sufiks(sufiks)
            if not poprawny_sufiks:
                messagebox.showwarning("Niepoprawny sufiks", blad_sufiksu, parent=okno)
                return

            if not sufiks:
                potwierdzenie = messagebox.askyesno(
                    "Brak sufiksu",
                    "Nie podano sufiksu nazwy pliku.\nCzy na pewno chcesz stworzyć customowy bed bez sufiksu?",
                    parent=okno,
                )
                if not potwierdzenie:
                    return

            self.bedy[nazwa] = {"plik": sciezka, "sufiks": sufiks, "domyslne": False}
            if not self.zapisz_bedy_uzytkownika():
                del self.bedy[nazwa]
                return

            self.odswiez_liste_bedow()
            self.wybrany_bed.set(nazwa)
            self.kolejka_wybrany_bed_var.set(nazwa)
            self._aktualizuj_podglad_sufiksu_kolejki()
            okno.destroy()

        ramka_przyciski = ttk.Frame(ramka)
        ramka_przyciski.grid(row=3, column=0, columnspan=3, pady=(15, 0))
        ttk.Button(ramka_przyciski, text="Zapisz beda", command=zapisz, width=15).pack(side="left", padx=5)
        ttk.Button(ramka_przyciski, text="Anuluj", command=okno.destroy, width=12).pack(side="left", padx=5)

        self.wycentruj_okno(okno, 520, 215)
        okno.deiconify()
        okno.grab_set()

    def otworz_okno_usuwania_beda(self):
        if not self._sprawdz_czy_wolno_edytowac("usunięciem własnego beda"):
            return

        wlasne = [nazwa for nazwa, info in self.bedy.items() if not info.get("domyslne", False)]
        if not wlasne:
            messagebox.showinfo(
                "Brak własnych bedów",
                "Nie masz zapisanych żadnych własnych bedów do usunięcia.",
                parent=self.root,
            )
            return

        okno = tk.Toplevel(self.root)
        okno.withdraw()
        okno.title("Usuń własnego beda")
        okno.resizable(False, False)
        okno.transient(self.root)

        wybor_var = tk.StringVar(value=wlasne[0])
        ramka = ttk.Frame(okno, padding=15)
        ramka.pack(fill="both", expand=True)

        ttk.Label(ramka, text="Wybierz beda do usunięcia:").pack(anchor="w")
        ttk.Combobox(ramka, textvariable=wybor_var, values=wlasne, state="readonly", width=38).pack(
            pady=10, fill="x"
        )

        def usun():
            cel = wybor_var.get()
            if cel in self.bedy:
                kopia = self.bedy.pop(cel)
                if not self.zapisz_bedy_uzytkownika():
                    self.bedy[cel] = kopia
                    return
                if self.wybrany_bed.get() == cel:
                    self.wybrany_bed.set(DOMYSLNY_BED)
                self.odswiez_liste_bedow()
            okno.destroy()

        ramka_przyciski = ttk.Frame(ramka)
        ramka_przyciski.pack(pady=(5, 0))
        ttk.Button(ramka_przyciski, text="Usuń", command=usun, width=12).pack(side="left", padx=5)
        ttk.Button(ramka_przyciski, text="Anuluj", command=okno.destroy, width=12).pack(side="left", padx=5)

        self.wycentruj_okno(okno, 360, 140)
        okno.deiconify()
        okno.grab_set()

    def resetuj_ustawienia(self):
        if not self._sprawdz_czy_wolno_edytowac("zresetowaniem ustawień"):
            return

        potwierdzenie = messagebox.askyesno(
            "Reset do ustawień fabrycznych",
            "Czy na pewno chcesz zresetować program do ustawień fabrycznych?\n\n"
            "Spowoduje to usunięcie wszystkich zapisanych własnych bedów, wyczyszczenie kolejki "
            "oraz przywrócenie domyślnych ścieżek i parametrów detekcji.",
            parent=self.root,
        )
        if not potwierdzenie:
            return

        if os.path.isfile(PLIK_KONFIGURACJI):
            try:
                os.remove(PLIK_KONFIGURACJI)
            except Exception as e:
                messagebox.showerror(
                    "Błąd", f"Nie udało się usunąć pliku konfiguracji:\n{e}", parent=self.root
                )
                return

        self._blad_konfiguracji = None
        self.bedy = {k: dict(v) for k, v in DOMYSLNE_BEDY.items()}
        self.standard_tryb_zrodla.set("folder")
        self.folder_wejsciowy.set(DOMYSLNY_FOLDER_WEJSCIOWY)
        self.standard_wybrane_pliki.clear()
        self.standard_pliki_opis_var.set("")
        self.folder_wyjsciowy.set(DOMYSLNY_FOLDER_WYJSCIOWY)
        self.wybrany_bed.set(DOMYSLNY_BED)
        self.custom_bed_sciezka.set("")
        self.custom_bed_sufiks.set("_CUSTOM")
        self.brak_beda_sufiks.set(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.prog_var.set(DOMYSLNY_PROG)
        self.side_var.set(DOMYSLNY_SIDE)
        self.scalaj_przerwy_var.set(DOMYSLNE_SCALANIE_PRZERW)

        self.kolejka.clear()
        self.kolejka_wybrane_pliki.clear()
        self.kolejka_pliki_opis_var.set("")
        self.kolejka_typ_beda_var.set("zapisany")
        self.kolejka_wybrany_bed_var.set(DOMYSLNY_BED)
        self.kolejka_custom_bed_var.set("")
        self.pole_kol_custom_sufiks.resetuj()
        self.kolejka_brak_sufiks_var.set(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.odswiez_tabele_kolejki()

        self.odswiez_liste_bedow()
        messagebox.showinfo("Zresetowano", "Przywrócono ustawienia fabryczne programu.", parent=self.root)

    def pokaz_info_parametry(self):
        okno = tk.Toplevel(self.root)
        okno.withdraw()
        okno.title("Informacje o parametrach detekcji")
        okno.resizable(False, False)
        okno.transient(self.root)

        opis = (
            "1. Próg podobieństwa (domyślnie 0.35)\n"
            "Określa, jak bardzo muzyka w tle wykrytego fragmentu mowy musi przypominać "
            "wybrany bed, aby nagranie zostało zapisane. Program wykorzystuje widmo "
            "Log-CQT (5 oktaw z rozróżnieniem barwy i wysokości dźwięków) połączone ze "
            "zmianami czasowymi (Delta) oraz kołową korelacją FFT (obsługuje też zapętlenia "
            "beda i długie wejścia).\n"
            "• Wyższa wartość (np. 0.45 - 0.60): bardziej restrykcyjny filtr. Lepiej odrzuca "
            "inne utwory i jingle, ale może pominąć wejścia z bardzo cichym bedem.\n"
            "• Niższa wartość (np. 0.25 - 0.30): wyłapuje więcej wejść na bardzo cichym bedzie "
            "lub w trybie mono, ale zwiększa ryzyko przepuszczenia innych nagrań.\n"
            "Wskazówka: rozwiń okno logów podczas testu, aby zobaczyć dokładne wartości "
            "podobieństwa dla swoich wejść oraz dla innych utworów.\n\n"
            "2. Użyj kanału Side (L - R)\n"
            "Odejmuje kanał prawy od lewego przed analizą podkładu. Ponieważ głos prowadzącego "
            "zazwyczaj znajduje się w centrum panoramy (mono), ta operacja niemal całkowicie "
            "wycisza mowę i zostawia sam stereofoniczny bed. Ułatwia to jego rozpoznanie.\n"
            "• Zostaw włączone dla standardowych nagrań stereo.\n"
            "• Wyłącz, jeśli Twoje nagrania lub plik z bedem są zapisane w mono (wtedy kanał "
            "Side jest pusty i detekcja nie zadziała).\n\n"
            "3. Scalaj krótkie przerwy na tym samym bedzie\n"
            "Jeśli prowadzący zrobi krótki oddech lub pauzę (do 4 s), a podkład gra dalej "
            "w tej samej synchronizacji, program łączy takie fragmenty w jedno ciągłe wejście "
            "zamiast ciąć je na drobne kawałki ze sztuczną ciszą w środku. Dodatkowo delikatnie "
            "wygładza krawędzie (150 ms marginesu + 25 ms fade), aby uniknąć trzasków i uciętych liter.\n\n"
            "4. Brak beda (wykrywanie samej mowy mówionej)\n"
            "Gdy nie wskazujesz konkretnego pliku beda, program wykrywa segmenty mowy i ocenia "
            "ich charakter (dominacja głosu w centrum panoramy stereo, pasmo mowy 150-3500 Hz, "
            "dynamika sylabiczna i niski poziom subbasu), aby wyłapać wypowiedzi prowadzącego "
            "(również na nieznanym bedzie w tle) i odfiltrować utwory muzyczne. Próg podobieństwa "
            "reguluje czułość tej oceny."
        )

        ramka = ttk.Frame(okno, padding=15)
        ramka.pack(fill="both", expand=True)

        pole = scrolledtext.ScrolledText(ramka, wrap=tk.WORD, height=15)
        pole.insert("1.0", opis)
        pole.configure(state="disabled")
        pole.pack(fill="both", expand=True)

        ttk.Button(ramka, text="Zamknij", command=okno.destroy, width=12).pack(pady=(10, 0))

        self.wycentruj_okno(okno, 560, 360)
        okno.deiconify()

    # --- Wybór ścieżek w trybie standardowym ---

    def _katalog_poczatkowy(self, preferowane):
        for sciezka in preferowane:
            if sciezka and os.path.isdir(sciezka):
                return sciezka
        return KATALOG_SKRYPTU

    def wybierz_folder_wejsciowy(self):
        poczatkowy = self._katalog_poczatkowy([self.folder_wejsciowy.get()])
        sciezka = filedialog.askdirectory(
            title="Wybierz folder z nagraniami",
            initialdir=poczatkowy,
        )
        if sciezka:
            self.folder_wejsciowy.set(sciezka)
            self.standard_tryb_zrodla.set("folder")

    def wybierz_pliki_standard(self):
        poczatkowy = self._katalog_poczatkowy([self.folder_wejsciowy.get(), self.ostatni_katalog_kolejki])
        pliki = filedialog.askopenfilenames(
            title="Wybierz pliki audio lub archiwa ZIP do analizy",
            initialdir=poczatkowy,
            filetypes=FILTRY_PLIKOW_WEJSCIOWYCH,
        )
        if not pliki:
            return

        unikalne = sorted(
            dict.fromkeys(os.path.abspath(p) for p in pliki),
            key=lambda p: os.path.basename(p),
        )
        self.ostatni_katalog_kolejki = os.path.dirname(unikalne[0])
        self.standard_wybrane_pliki = unikalne
        self.standard_pliki_opis_var.set(formatuj_wybrane_pliki(unikalne))
        self.standard_tryb_zrodla.set("pliki")

    def wybierz_folder_wyjsciowy(self):
        poczatkowy = self._katalog_poczatkowy([self.folder_wyjsciowy.get()])
        sciezka = filedialog.askdirectory(
            title="Wybierz folder do zapisu wyników",
            initialdir=poczatkowy,
        )
        if sciezka:
            self.folder_wyjsciowy.set(sciezka)

    def wybierz_customowy_bed(self):
        sciezka = filedialog.askopenfilename(
            title="Wybierz plik z własnym bedem",
            filetypes=FILTRY_PLIKOW_AUDIO,
        )
        if sciezka:
            self.custom_bed_sciezka.set(sciezka)
            self.wybrany_bed.set("Custom")

    # --- Obsługa kolejki ---

    def wybierz_pliki_kolejki(self):
        poczatkowy = self._katalog_poczatkowy([self.ostatni_katalog_kolejki])
        pliki = filedialog.askopenfilenames(
            title="Wybierz pliki audio lub archiwa ZIP dla pozycji w kolejce",
            initialdir=poczatkowy,
            filetypes=FILTRY_PLIKOW_WEJSCIOWYCH,
        )
        if not pliki:
            return

        unikalne = sorted(
            dict.fromkeys(os.path.abspath(p) for p in pliki),
            key=lambda p: os.path.basename(p),
        )
        self.ostatni_katalog_kolejki = os.path.dirname(unikalne[0])
        self.kolejka_wybrane_pliki = unikalne
        self.kolejka_pliki_opis_var.set(formatuj_wybrane_pliki(unikalne))

    def wyczysc_pliki_kolejki(self):
        if self.przetwarzanie_aktywne:
            return
        self.kolejka_wybrane_pliki = []
        self.kolejka_pliki_opis_var.set("")

    def wybierz_custom_bed_kolejki(self):
        sciezka = filedialog.askopenfilename(
            title="Wybierz plik customowego beda",
            initialdir=KATALOG_SKRYPTU,
            filetypes=FILTRY_PLIKOW_AUDIO,
        )
        if sciezka:
            self.kolejka_custom_bed_var.set(sciezka)
            self.kolejka_typ_beda_var.set("custom")

    def _pobierz_beda_dla_kolejki(self):
        typ_beda = self.kolejka_typ_beda_var.get()

        if typ_beda == "zapisany":
            nazwa_beda = self.kolejka_wybrany_bed_var.get()
            if nazwa_beda not in self.bedy:
                messagebox.showwarning("Brak beda", "Wybierz zapisanego beda z listy.", parent=self.root)
                return None
            sciezka_bedu = self.sciezka_zapisanego_beda(nazwa_beda)
            if not os.path.isfile(sciezka_bedu):
                messagebox.showerror(
                    "Brak pliku beda", f"Nie znaleziono pliku beda:\n{sciezka_bedu}", parent=self.root
                )
                return None
            return sciezka_bedu, self.bedy[nazwa_beda]["sufiks"], nazwa_beda

        if typ_beda == "brak":
            sufiks = self.kolejka_brak_sufiks_var.get().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                messagebox.showwarning("Niepoprawny sufiks", blad, parent=self.root)
                return None
            return None, sufiks, "Brak beda"

        sciezka_bedu = self.kolejka_custom_bed_var.get().strip()
        if not sciezka_bedu or not os.path.isfile(sciezka_bedu):
            messagebox.showwarning(
                "Brak pliku beda",
                "Wybierz poprawny plik audio dla customowego beda.",
                parent=self.root,
            )
            return None

        sufiks = self.pole_kol_custom_sufiks.pobierz_wartosc()
        poprawny, blad = waliduj_sufiks(sufiks)
        if not poprawny:
            messagebox.showwarning("Niepoprawny sufiks", blad, parent=self.root)
            self.pole_kol_custom_sufiks.focus_set()
            return None

        if not sufiks:
            potwierdzenie = messagebox.askyesno(
                "Brak sufiksu",
                "Nie podano sufiksu nazwy pliku dla customowego beda.\n"
                "Czy na pewno chcesz dodać tę pozycję bez sufiksu?",
                parent=self.root,
            )
            if not potwierdzenie:
                self.pole_kol_custom_sufiks.focus_set()
                return None

        return sciezka_bedu, sufiks, f"Custom ({os.path.basename(sciezka_bedu)})"

    def dodaj_do_kolejki(self):
        if self.przetwarzanie_aktywne:
            return

        wybrane_pliki = list(self.kolejka_wybrane_pliki)
        if not wybrane_pliki:
            messagebox.showwarning("Brak plików", "Wybierz pliki audio do dodania do kolejki.", parent=self.root)
            return

        for sciezka in wybrane_pliki:
            if not os.path.isfile(sciezka):
                messagebox.showwarning(
                    "Niepoprawny plik", f"Nie znaleziono pliku:\n{sciezka}", parent=self.root
                )
                return

        wynik_beda = self._pobierz_beda_dla_kolejki()
        if wynik_beda is None:
            return

        sciezka_bedu, sufiks, etykieta_beda = wynik_beda
        pozycja = {
            "pliki": sorted(wybrane_pliki, key=lambda p: os.path.basename(p)),
            "etykieta_beda": etykieta_beda,
            "sciezka_bedu": sciezka_bedu,
            "sufiks": sufiks,
            "status": "Oczekuje",
        }
        self.kolejka.append(pozycja)
        self.odswiez_tabele_kolejki()

        self.kolejka_wybrane_pliki = []
        self.kolejka_pliki_opis_var.set("")
        if self.kolejka_typ_beda_var.get() == "custom":
            self.kolejka_custom_bed_var.set("")
            self.pole_kol_custom_sufiks.resetuj()

    def odswiez_tabele_kolejki(self, zaznacz_indeks=None):
        for iid in self.tabela_kolejki.get_children():
            self.tabela_kolejki.delete(iid)

        for idx, poz in enumerate(self.kolejka):
            pliki = poz["pliki"]
            nazwy_plikow = " + ".join(os.path.basename(p) for p in pliki)
            if len(pliki) > 2:
                nazwy_plikow = f"({len(pliki)}) {nazwy_plikow}"
            sufiks_tekst = poz["sufiks"] if poz["sufiks"] else "(brak)"
            self.tabela_kolejki.insert(
                "",
                "end",
                iid=str(idx),
                values=(idx + 1, nazwy_plikow, poz["etykieta_beda"], sufiks_tekst, poz["status"]),
            )

        if zaznacz_indeks is not None and 0 <= zaznacz_indeks < len(self.kolejka):
            self.tabela_kolejki.selection_set(str(zaznacz_indeks))
            self.tabela_kolejki.see(str(zaznacz_indeks))

    def ustaw_status_pozycji_kolejki(self, indeks, status):
        def _aktualizuj():
            if 0 <= indeks < len(self.kolejka):
                self.kolejka[indeks]["status"] = status
                iid = str(indeks)
                if self.tabela_kolejki.exists(iid):
                    self.tabela_kolejki.set(iid, "status", status)

        self.root.after(0, _aktualizuj)

    def usun_z_kolejki(self):
        if self.przetwarzanie_aktywne:
            return
        zaznaczenie = self.tabela_kolejki.selection()
        if not zaznaczenie:
            return
        indeks = int(zaznaczenie[0])
        if 0 <= indeks < len(self.kolejka):
            del self.kolejka[indeks]
            nowe_zazn = min(indeks, len(self.kolejka) - 1) if self.kolejka else None
            self.odswiez_tabele_kolejki(zaznacz_indeks=nowe_zazn)

    def przesun_w_kolejce(self, kierunek):
        if self.przetwarzanie_aktywne:
            return
        zaznaczenie = self.tabela_kolejki.selection()
        if not zaznaczenie:
            return
        indeks = int(zaznaczenie[0])
        nowy_indeks = indeks + kierunek
        if 0 <= nowy_indeks < len(self.kolejka):
            self.kolejka[indeks], self.kolejka[nowy_indeks] = (
                self.kolejka[nowy_indeks],
                self.kolejka[indeks],
            )
            self.odswiez_tabele_kolejki(zaznacz_indeks=nowy_indeks)

    def wyczysc_kolejke(self):
        if self.przetwarzanie_aktywne or not self.kolejka:
            return
        self.kolejka.clear()
        self.odswiez_tabele_kolejki()

    def _ustaw_stan_interfejsu(self, aktywne_przetwarzanie):
        stan_przyciskow = "disabled" if aktywne_przetwarzanie else "normal"
        self.przycisk_start.configure(state=stan_przyciskow)

        for przycisk in (
            self.przycisk_std_folder,
            self.przycisk_std_pliki,
            self.przycisk_kol_pliki,
            self.przycisk_kol_wyczysc_pliki,
            self.przycisk_kol_custom_bed,
            self.przycisk_dodaj_do_kolejki,
            self.przycisk_kol_usun,
            self.przycisk_kol_gora,
            self.przycisk_kol_dol,
            self.przycisk_kol_wyczysc,
        ):
            przycisk.configure(state=stan_przyciskow)

        aktywna_zakladka = self.notebook.index(self.notebook.select())
        for idx in (0, 1):
            stan_zakladki = "disabled" if (aktywne_przetwarzanie and idx != aktywna_zakladka) else "normal"
            self.notebook.tab(idx, state=stan_zakladki)

    # --- Logowanie, postęp i okno zakończenia ---

    def loguj(self, tekst):
        def _dopisz():
            self.pole_logow.configure(state="normal")
            self.pole_logow.insert(tk.END, tekst + "\n")
            self.pole_logow.see(tk.END)
            self.pole_logow.configure(state="disabled")

        self.root.after(0, _dopisz)

    def ustaw_postep(self, wartosc, maksimum=None):
        def _aktualizuj():
            if maksimum is not None:
                self.pasek_postepu["maximum"] = maksimum
            self.pasek_postepu["value"] = wartosc

        self.root.after(0, _aktualizuj)

    def otworz_w_reaperze(self, projekty_reaper, folder_wy, okno_rodzic):
        if not projekty_reaper:
            messagebox.showinfo(
                "Brak plików",
                "Nie zapisano żadnych plików audio do otwarcia w programie REAPER.",
                parent=okno_rodzic,
            )
            return

        sciezka_reapera = znajdz_reapera()
        if not sciezka_reapera:
            zapisz_mimo_to = messagebox.askyesno(
                "Nie znaleziono programu REAPER",
                "Nie wykryto zainstalowanego programu REAPER na tym komputerze.\n"
                "Czy mimo to wygenerować plik projektu (.rpp) w folderze wynikowym?",
                parent=okno_rodzic,
            )
            if not zapisz_mimo_to:
                return

        sciezki_rpp = []
        try:
            for projekt in projekty_reaper:
                sciezka_rpp = utworz_projekt_reaper(projekt)
                sciezki_rpp.append(sciezka_rpp)
                self.loguj(f"Utworzono projekt REAPER: {sciezka_rpp}")
        except Exception as e:
            messagebox.showerror(
                "Błąd tworzenia projektu REAPER",
                f"Nie udało się wygenerować pliku projektu (.rpp):\n{e}",
                parent=okno_rodzic,
            )
            return

        if not sciezka_reapera:
            messagebox.showinfo(
                "Zapisano projekt REAPER",
                f"Wygenerowano pliki projektu (.rpp): {len(sciezki_rpp)}\n"
                f"Lokalizacja: {folder_wy}",
                parent=okno_rodzic,
            )
            otworz_folder(folder_wy)
            return

        try:
            subprocess.Popen([sciezka_reapera, *sciezki_rpp])
        except Exception as e:
            messagebox.showerror(
                "Błąd uruchamiania REAPER",
                f"Wygenerowano plik projektu (.rpp), ale nie udało się uruchomić programu REAPER:\n{e}",
                parent=okno_rodzic,
            )

    def pokaz_okno_zakonczenia(
        self, folder_wy, zapisane_pliki, podsumowanie=None, projekty_reaper=None
    ):
        okno = tk.Toplevel(self.root)
        okno.withdraw()
        okno.title("Analiza zakończona")
        okno.resizable(False, False)
        okno.transient(self.root)

        liczba = len(zapisane_pliki)
        naglowek = podsumowanie or "Zakończono przetwarzanie nagrania."
        tekst = f"{naglowek}\nZapisano plików: {liczba}"
        ttk.Label(okno, text=tekst, justify="center").pack(pady=(20, 20), padx=15)

        ramka_przyciski = ttk.Frame(okno)
        ramka_przyciski.pack(pady=(0, 15))

        ttk.Button(okno, text="Ok", command=okno.destroy, width=12).pack(
            in_=ramka_przyciski, side="left", padx=5
        )
        ttk.Button(
            okno,
            text="Odsłuchaj",
            command=lambda: otworz_folder(folder_wy),
            width=12,
        ).pack(in_=ramka_przyciski, side="left", padx=5)
        ttk.Button(
            okno,
            text="Popraw w Reaper",
            command=lambda: self.otworz_w_reaperze(projekty_reaper or [], folder_wy, okno),
            width=16,
        ).pack(in_=ramka_przyciski, side="left", padx=5)

        self.wycentruj_okno(okno, 450, 160)
        okno.deiconify()
        okno.grab_set()
        okno.focus_force()

    def zakoncz_prace(
        self,
        folder_wy=None,
        zapisane_pliki=None,
        blad_komunikat=None,
        podsumowanie=None,
        projekty_reaper=None,
    ):
        def _odblokuj():
            self.przetwarzanie_aktywne = False
            self._ustaw_stan_interfejsu(False)
            if blad_komunikat:
                messagebox.showerror("Błąd", blad_komunikat, parent=self.root)
            elif folder_wy is not None:
                self.pokaz_okno_zakonczenia(
                    folder_wy,
                    zapisane_pliki or [],
                    podsumowanie=podsumowanie,
                    projekty_reaper=projekty_reaper or [],
                )

        self.root.after(0, _odblokuj)

    # --- Walidacja i uruchamianie analizy ---

    def _odczytaj_prog(self):
        try:
            prog = float(self.prog_var.get())
        except (tk.TclError, ValueError):
            messagebox.showwarning(
                "Niepoprawny próg",
                "Podaj poprawną wartość liczbową progu podobieństwa (np. 0.35).",
                parent=self.root,
            )
            return None

        if not (0.0 <= prog <= 1.0):
            messagebox.showwarning(
                "Niepoprawny próg",
                "Próg podobieństwa musi mieścić się w przedziale od 0.00 do 1.00.",
                parent=self.root,
            )
            return None

        return prog

    def _pobierz_beda_standard(self):
        bed = self.wybrany_bed.get()

        if bed == "Brak":
            sufiks = self.brak_beda_sufiks.get().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                messagebox.showwarning("Niepoprawny sufiks", blad, parent=self.root)
                return None
            return None, sufiks

        if bed == "Custom":
            sciezka_bedu = self.custom_bed_sciezka.get().strip()
            sufiks = self.custom_bed_sufiks.get().strip()
            if not sciezka_bedu or not os.path.isfile(sciezka_bedu):
                messagebox.showwarning(
                    "Brak pliku beda",
                    "Wybierz poprawny plik audio dla jednorazowego customowego beda.",
                    parent=self.root,
                )
                return None
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                messagebox.showwarning("Niepoprawny sufiks", blad, parent=self.root)
                return None
            return sciezka_bedu, sufiks

        if bed not in self.bedy:
            messagebox.showwarning("Brak beda", "Wybierz poprawny zapisany bed.", parent=self.root)
            return None

        info = self.bedy[bed]
        sciezka_bedu = self.sciezka_zapisanego_beda(bed)
        if not os.path.isfile(sciezka_bedu):
            messagebox.showerror(
                "Brak pliku beda",
                f"Nie znaleziono pliku:\n{sciezka_bedu}",
                parent=self.root,
            )
            return None
        return sciezka_bedu, info["sufiks"]

    def uruchom_akcje_glowna(self):
        aktywna = self.notebook.index(self.notebook.select())
        if aktywna == 0:
            self.uruchom_analize()
        else:
            self.uruchom_kolejke()

    def uruchom_analize(self):
        if self.przetwarzanie_aktywne:
            return

        prog = self._odczytaj_prog()
        if prog is None:
            return

        tryb_zrodla = self.standard_tryb_zrodla.get()
        folder_we = self.folder_wejsciowy.get().strip()
        folder_wy = self.folder_wyjsciowy.get().strip()
        wybrane_pliki = None

        if tryb_zrodla == "folder":
            if not folder_we or not os.path.isdir(folder_we):
                messagebox.showwarning(
                    "Brak folderu", "Wybierz poprawny folder z nagraniami.", parent=self.root
                )
                return
        else:
            wybrane_pliki = list(self.standard_wybrane_pliki)
            if not wybrane_pliki:
                messagebox.showwarning(
                    "Brak plików", "Wybierz pliki audio do analizy.", parent=self.root
                )
                return
            for sciezka in wybrane_pliki:
                if not os.path.isfile(sciezka):
                    messagebox.showwarning(
                        "Niepoprawny plik", f"Nie znaleziono pliku:\n{sciezka}", parent=self.root
                    )
                    return
            wybrane_pliki = sorted(wybrane_pliki, key=lambda p: os.path.basename(p))

        if not folder_wy:
            messagebox.showwarning(
                "Brak folderu", "Wybierz poprawny folder wyjściowy.", parent=self.root
            )
            return

        wynik_beda = self._pobierz_beda_standard()
        if wynik_beda is None:
            return
        sciezka_bedu, sufiks = wynik_beda

        uzyj_side = self.side_var.get()
        scalaj_przerwy = self.scalaj_przerwy_var.get()

        self.przetwarzanie_aktywne = True
        self._ustaw_stan_interfejsu(True)
        self.ustaw_postep(0, 100)

        watek = threading.Thread(
            target=self.proces_analizy,
            args=(
                folder_we,
                folder_wy,
                sciezka_bedu,
                sufiks,
                prog,
                uzyj_side,
                scalaj_przerwy,
                wybrane_pliki,
            ),
            daemon=True,
        )
        watek.start()

    def uruchom_kolejke(self):
        if self.przetwarzanie_aktywne:
            return

        prog = self._odczytaj_prog()
        if prog is None:
            return

        if not self.kolejka:
            messagebox.showwarning(
                "Pusta kolejka",
                "Kolejka jest pusta. Dodaj najpierw przynajmniej jedną pozycję.",
                parent=self.root,
            )
            return

        folder_wy = self.folder_wyjsciowy.get().strip()
        if not folder_wy:
            messagebox.showwarning(
                "Brak folderu", "Wybierz poprawny folder wyjściowy.", parent=self.root
            )
            return

        for idx, poz in enumerate(self.kolejka, start=1):
            if poz["sciezka_bedu"] is not None and not os.path.isfile(poz["sciezka_bedu"]):
                messagebox.showerror(
                    "Brak pliku beda",
                    f"Pozycja #{idx}: nie znaleziono pliku beda:\n{poz['sciezka_bedu']}",
                    parent=self.root,
                )
                return
            for sciezka_pliku in poz["pliki"]:
                if not os.path.isfile(sciezka_pliku):
                    messagebox.showerror(
                        "Brak pliku audio",
                        f"Pozycja #{idx}: nie znaleziono pliku:\n{sciezka_pliku}",
                        parent=self.root,
                    )
                    return

        for idx in range(len(self.kolejka)):
            self.ustaw_status_pozycji_kolejki(idx, "Oczekuje")

        kopia_kolejki = [
            {
                "pliki": list(poz["pliki"]),
                "etykieta_beda": poz["etykieta_beda"],
                "sciezka_bedu": poz["sciezka_bedu"],
                "sufiks": poz["sufiks"],
            }
            for poz in self.kolejka
        ]
        uzyj_side = self.side_var.get()
        scalaj_przerwy = self.scalaj_przerwy_var.get()

        self.przetwarzanie_aktywne = True
        self._ustaw_stan_interfejsu(True)
        self.ustaw_postep(0, 100)

        watek = threading.Thread(
            target=self.proces_kolejki,
            args=(kopia_kolejki, folder_wy, prog, uzyj_side, scalaj_przerwy),
            daemon=True,
        )
        watek.start()

    # --- Rdzeń przetwarzania audio ---

    def _zapewnij_segmenter(self):
        if self.seg is None:
            self.loguj("Ładowanie modelu inaSpeechSegmenter...")
            self.seg = Segmenter(detect_gender=False)

    def _analizuj_plik_bez_beda(self, segmentation, audio, prog, uzyj_side):
        y_mid, y_side, czy_stereo = sygnaly_mid_side_z_audiosegment(audio, sr=SR)
        dlugosc_y = len(y_mid)
        uzyj_stereo = uzyj_side and czy_stereo
        dopasowane = []

        for label, start, stop in segmentation:
            if label != "speech" or (stop - start) < MIN_DLUGOSC_BEZ_BEDA_SEK:
                continue

            start_probka = max(0, int(start * SR))
            stop_probka = min(dlugosc_y, int(stop * SR))
            frag_mid = y_mid[start_probka:stop_probka]
            frag_side = y_side[start_probka:stop_probka] if y_side is not None else None

            pasuje, wynik = ocen_mowe_bez_beda(
                frag_mid, frag_side, sr=SR, uzyj_side=uzyj_stereo, prog=prog
            )
            self.loguj(f"    {start:.1f}s - {stop:.1f}s | mowa: {wynik:.2f} | zapis: {pasuje}")
            if pasuje:
                dopasowane.append((start, stop, 0.0))

        return dopasowane

    def _analizuj_plik_z_bedem(self, segmentation, audio, wzorzec_beda, prog, uzyj_side):
        y_caly = sygnal_z_audiosegment(audio, sr=SR, side=uzyj_side)
        dlugosc_y = len(y_caly)
        dlugosc_beda_sek = wzorzec_beda["dlugosc_sek"]
        dopasowane = []

        for label, start, stop in segmentation:
            if label != "speech":
                continue

            dlugosc_frag = stop - start
            if dlugosc_frag < MIN_DLUGOSC_SEK:
                continue

            # Krótkie wypowiedzi (0.6-2.0 s) analizujemy w oknie 2.0 s z kontekstem otoczenia
            if dlugosc_frag < MIN_OKNO_ANALIZY_SEK:
                srodek = 0.5 * (start + stop)
                analiza_start = max(0.0, srodek - 0.5 * MIN_OKNO_ANALIZY_SEK)
                analiza_stop = min(dlugosc_y / SR, analiza_start + MIN_OKNO_ANALIZY_SEK)
                analiza_start = max(0.0, analiza_stop - MIN_OKNO_ANALIZY_SEK)
            else:
                analiza_start = start
                analiza_stop = stop

            start_probka = max(0, int(analiza_start * SR))
            stop_probka = min(dlugosc_y, int(analiza_stop * SR))
            y_frag = y_caly[start_probka:stop_probka]

            pasuje, wynik, poz_beda = czy_gra_podklad(y_frag, wzorzec_beda, sr=SR, prog=prog)
            if dlugosc_beda_sek > 0 and analiza_start != start:
                poz_beda = (poz_beda + (start - analiza_start)) % dlugosc_beda_sek

            self.loguj(
                f"    {start:.1f}s - {stop:.1f}s | podobieństwo: {wynik:.2f} | zapis: {pasuje}"
            )
            if pasuje:
                dopasowane.append((start, stop, poz_beda))

        return dopasowane

    def _dolacz_dopasowane_wycinki(
        self,
        polaczona_mowa,
        wycinki_reaper,
        zrodlo_info,
        audio,
        dopasowane,
        odstep,
        scalaj_przerwy,
        tryb_bez_beda,
        dlugosc_beda_sek,
    ):
        if not dopasowane:
            return polaczona_mowa

        if scalaj_przerwy:
            if tryb_bez_beda:
                przedzialy = scal_fragmenty_bez_beda(dopasowane)
            else:
                przedzialy = scal_fragmenty_na_bedzie(dopasowane, dlugosc_beda_sek)
            if len(przedzialy) < len(dopasowane):
                self.loguj(
                    f"    Scalono {len(dopasowane)} fragmentów w {len(przedzialy)} płynnych wejść."
                )
        else:
            przedzialy = [(s, e) for s, e, _ in dopasowane]

        dlugosc_audio_ms = len(audio)
        margines_sek = MARGINES_KRAWEDZI_SEK if scalaj_przerwy else 0.0
        poprz_stop_ms = 0

        for start_s, stop_s in przedzialy:
            start_ms = max(poprz_stop_ms, int((start_s - margines_sek) * 1000))
            stop_ms = min(dlugosc_audio_ms, int((stop_s + margines_sek) * 1000))
            if stop_ms <= start_ms:
                continue

            wycinek = audio[start_ms:stop_ms]
            ma_fade = len(wycinek) > 2 * FADE_KRAWEDZI_MS
            if ma_fade:
                wycinek = wycinek.fade_in(FADE_KRAWEDZI_MS).fade_out(FADE_KRAWEDZI_MS)

            if len(polaczona_mowa) > 0:
                polaczona_mowa += odstep
            pozycja_na_osi_sek = len(polaczona_mowa) / 1000.0
            polaczona_mowa += wycinek

            wycinki_reaper.append(
                {
                    "pozycja_sek": pozycja_na_osi_sek,
                    "start_sek": start_ms / 1000.0,
                    "dlugosc_sek": (stop_ms - start_ms) / 1000.0,
                    "fade_sek": (FADE_KRAWEDZI_MS / 1000.0) if ma_fade else 0.0,
                    "sciezka_zrodlowa": zrodlo_info["sciezka"] if zrodlo_info["zip_zrodlo"] is None else None,
                    "nazwa_zrodla": zrodlo_info["nazwa"],
                    "zip_zrodlo": zrodlo_info["zip_zrodlo"],
                    "zip_wpis": zrodlo_info["zip_wpis"],
                    "sample_rate": audio.frame_rate,
                }
            )
            poprz_stop_ms = stop_ms

        return polaczona_mowa

    def _przetworz_zestaw_plikow(
        self,
        pliki_audio,
        wzorzec_beda,
        prog,
        uzyj_side,
        odstep,
        scalaj_przerwy=True,
        po_pliku=None,
    ):
        if pliki_audio and isinstance(pliki_audio[0], dict):
            elementy = list(pliki_audio)
        elif pliki_audio and isinstance(pliki_audio[0], tuple):
            elementy = [
                {
                    "sciezka": sciezka,
                    "nazwa": nazwa,
                    "zip_zrodlo": None,
                    "zip_wpis": None,
                }
                for sciezka, nazwa in pliki_audio
            ]
        else:
            posortowane = sorted(pliki_audio, key=lambda p: os.path.basename(p))
            elementy = [
                {
                    "sciezka": os.path.abspath(p),
                    "nazwa": os.path.basename(p),
                    "zip_zrodlo": None,
                    "zip_wpis": None,
                }
                for p in posortowane
            ]

        czas_modyfikacji = os.path.getmtime(elementy[0]["sciezka"])
        data_pliku = datetime.fromtimestamp(czas_modyfikacji).strftime("%Y.%m.%d")
        polaczona_mowa = AudioSegment.empty()
        wycinki_reaper = []
        tryb_bez_beda = wzorzec_beda is None
        dlugosc_beda_sek = 0.0 if tryb_bez_beda else wzorzec_beda["dlugosc_sek"]

        for zrodlo_info in elementy:
            sciezka_pliku = zrodlo_info["sciezka"]
            self.loguj(f"  Plik: {zrodlo_info['nazwa']}")
            segmentation = self.seg(sciezka_pliku)
            audio = AudioSegment.from_file(sciezka_pliku)

            if tryb_bez_beda:
                dopasowane = self._analizuj_plik_bez_beda(segmentation, audio, prog, uzyj_side)
            else:
                dopasowane = self._analizuj_plik_z_bedem(
                    segmentation, audio, wzorzec_beda, prog, uzyj_side
                )

            polaczona_mowa = self._dolacz_dopasowane_wycinki(
                polaczona_mowa,
                wycinki_reaper,
                zrodlo_info,
                audio,
                dopasowane,
                odstep,
                scalaj_przerwy,
                tryb_bez_beda,
                dlugosc_beda_sek,
            )

            # Zwolnij bufor PCM przed dekodowaniem kolejnego pliku (niższy szczytowy RAM)
            audio = None

            if po_pliku is not None:
                po_pliku()

        return polaczona_mowa, data_pliku, wycinki_reaper

    def proces_analizy(
        self,
        folder_we,
        folder_wy,
        sciezka_bedu,
        sufiks,
        prog,
        uzyj_side,
        scalaj_przerwy=DOMYSLNE_SCALANIE_PRZERW,
        wybrane_pliki=None,
    ):
        try:
            os.makedirs(folder_wy, exist_ok=True)

            if wybrane_pliki is not None:
                pliki_wejsciowe = sorted(wybrane_pliki, key=lambda p: os.path.basename(p))
                opis_zrodla = f"wybranych plików ({odmien_pliki(len(pliki_wejsciowe))})"
            else:
                sciezka_bedu_abs = os.path.abspath(sciezka_bedu) if sciezka_bedu else None
                pliki_wejsciowe = [
                    os.path.join(folder_we, f)
                    for f in sorted(os.listdir(folder_we))
                    if os.path.isfile(os.path.join(folder_we, f))
                    and f.lower().endswith(ROZSZERZENIA_WEJSCIOWE)
                    and os.path.abspath(os.path.join(folder_we, f)) != sciezka_bedu_abs
                ]
                opis_zrodla = (
                    f"folderu: {os.path.basename(folder_we) or folder_we} "
                    f"({odmien_pliki(len(pliki_wejsciowe))})"
                )

            if not pliki_wejsciowe:
                self.loguj("Nie znaleziono żadnych plików audio ani archiwów ZIP do przetworzenia.")
                self.zakoncz_prace(
                    blad_komunikat="Brak plików audio lub archiwów ZIP do przetworzenia w wybranym folderze."
                )
                return

            self._zapewnij_segmenter()

            if sciezka_bedu is None:
                self.loguj(f"Tryb bez beda: wykrywanie mowy mówionej (Side={uzyj_side})...")
                wzorzec_beda = None
            else:
                self.loguj(f"Analizowanie beda: {os.path.basename(sciezka_bedu)} (Side={uzyj_side})...")
                y_podklad = wyciagnij_sygnal(sciezka_bedu, sr=SR, side=uzyj_side)
                wzorzec_beda = przygotuj_wzorzec_beda(y_podklad, sr=SR)

            odstep = AudioSegment.silent(duration=ODSTEP_CISZY_MS)
            zapisane_pliki = []
            projekty_reaper = []
            postep = {"wartosc": 0}

            def aktualizuj_postep():
                postep["wartosc"] += 1
                self.ustaw_postep(postep["wartosc"])

            self.loguj(f"\nPrzetwarzanie {opis_zrodla}...")
            with tempfile.TemporaryDirectory(prefix="ekstraktor_zip_") as katalog_tymczasowy:
                pliki_do_przetworzenia = przygotuj_pliki_do_analizy(
                    pliki_wejsciowe, katalog_tymczasowy, loguj_fn=self.loguj
                )
                self.ustaw_postep(0, len(pliki_do_przetworzenia))
                polaczona_mowa, data_pliku, wycinki_reaper = self._przetworz_zestaw_plikow(
                    pliki_do_przetworzenia,
                    wzorzec_beda,
                    prog,
                    uzyj_side,
                    odstep,
                    scalaj_przerwy=scalaj_przerwy,
                    po_pliku=aktualizuj_postep,
                )

            if len(polaczona_mowa) > 0:
                nazwa_wyjsciowa = f"{data_pliku}{sufiks}.mp3"
                sciezka_wyjsciowa = os.path.join(folder_wy, nazwa_wyjsciowa)
                polaczona_mowa.export(sciezka_wyjsciowa, format="mp3")
                zapisane_pliki.append(sciezka_wyjsciowa)
                projekty_reaper.append(
                    {"sciezka_wyjsciowa": sciezka_wyjsciowa, "wycinki": wycinki_reaper}
                )
                self.loguj(f"Zapisano: {sciezka_wyjsciowa}")
            else:
                self.loguj("Nie wykryto pasującej mowy w wybranych plikach.")

            self.loguj("\nZakończono przetwarzanie.")
            self.zakoncz_prace(
                folder_wy=folder_wy,
                zapisane_pliki=zapisane_pliki,
                podsumowanie="Zakończono przetwarzanie nagrania.",
                projekty_reaper=projekty_reaper,
            )

        except Exception as e:
            self.loguj(f"\nBŁĄD: {e}")
            self.zakoncz_prace(blad_komunikat=f"Wystąpił błąd podczas przetwarzania:\n{e}")

    def proces_kolejki(
        self, pozycje, folder_wy, prog, uzyj_side, scalaj_przerwy=DOMYSLNE_SCALANIE_PRZERW
    ):
        try:
            os.makedirs(folder_wy, exist_ok=True)
            self._zapewnij_segmenter()

            liczby_plikow = [policz_pliki_audio_w_zrodle(poz["pliki"]) for poz in pozycje]
            lacznie_plikow = sum(liczby_plikow)
            self.ustaw_postep(0, max(lacznie_plikow, 1))

            odstep = AudioSegment.silent(duration=ODSTEP_CISZY_MS)
            cache_bedow = {}
            zapisane_pliki = []
            projekty_reaper = []
            zajete_sciezki = set()
            liczba_bledow = 0
            postep = {"wartosc": 0}

            def aktualizuj_postep():
                postep["wartosc"] += 1
                self.ustaw_postep(postep["wartosc"])

            self.loguj(f"\n=== Rozpoczęto przetwarzanie kolejki ({len(pozycje)} poz.) ===")

            for idx, poz in enumerate(pozycje):
                numer = idx + 1
                pliki = poz["pliki"]
                sciezka_bedu = poz["sciezka_bedu"]
                sufiks = poz["sufiks"]

                self.ustaw_status_pozycji_kolejki(idx, "Przetwarzanie...")
                self.loguj(
                    f"\n[{numer}/{len(pozycje)}] Bed: {poz['etykieta_beda']} | "
                    f"Sufiks: {sufiks or '(brak)'} | Źródła: {len(pliki)}"
                )

                try:
                    if sciezka_bedu is None:
                        self.loguj(f"  Tryb bez beda: wykrywanie mowy mówionej (Side={uzyj_side})...")
                        wzorzec_beda = None
                    else:
                        klucz_bedu = (os.path.abspath(sciezka_bedu), uzyj_side)
                        if klucz_bedu not in cache_bedow:
                            self.loguj(
                                f"  Analizowanie beda: {os.path.basename(sciezka_bedu)} (Side={uzyj_side})..."
                            )
                            y_podklad = wyciagnij_sygnal(sciezka_bedu, sr=SR, side=uzyj_side)
                            cache_bedow[klucz_bedu] = przygotuj_wzorzec_beda(y_podklad, sr=SR)
                        wzorzec_beda = cache_bedow[klucz_bedu]

                    with tempfile.TemporaryDirectory(prefix="ekstraktor_zip_") as katalog_tymczasowy:
                        pliki_do_przetworzenia = przygotuj_pliki_do_analizy(
                            pliki, katalog_tymczasowy, loguj_fn=self.loguj
                        )
                        polaczona_mowa, data_pliku, wycinki_reaper = self._przetworz_zestaw_plikow(
                            pliki_do_przetworzenia,
                            wzorzec_beda,
                            prog,
                            uzyj_side,
                            odstep,
                            scalaj_przerwy=scalaj_przerwy,
                            po_pliku=aktualizuj_postep,
                        )

                    if len(polaczona_mowa) > 0:
                        sciezka_wyjsciowa = unikalna_sciezka_wyjsciowa(
                            folder_wy, data_pliku, sufiks, zajete_sciezki
                        )
                        polaczona_mowa.export(sciezka_wyjsciowa, format="mp3")
                        zajete_sciezki.add(os.path.abspath(sciezka_wyjsciowa))
                        zapisane_pliki.append(sciezka_wyjsciowa)
                        projekty_reaper.append(
                            {"sciezka_wyjsciowa": sciezka_wyjsciowa, "wycinki": wycinki_reaper}
                        )
                        self.ustaw_status_pozycji_kolejki(idx, "Zapisano")
                        self.loguj(f"  Zapisano: {sciezka_wyjsciowa}")
                    else:
                        self.ustaw_status_pozycji_kolejki(idx, "Brak mowy")
                        self.loguj(f"  Nie wykryto pasującej mowy dla pozycji #{numer}.")

                except Exception as blad_poz:
                    liczba_bledow += 1
                    self.ustaw_status_pozycji_kolejki(idx, "Błąd")
                    self.loguj(f"  BŁĄD w pozycji #{numer}: {blad_poz}")
                    postep["wartosc"] = sum(liczby_plikow[:numer])
                    self.ustaw_postep(postep["wartosc"])

            self.loguj("\n=== Zakończono przetwarzanie kolejki ===")
            if liczba_bledow > 0:
                podsumowanie = (
                    f"Zakończono przetwarzanie kolejki ({len(pozycje)} poz., błędów: {liczba_bledow})."
                )
            else:
                podsumowanie = f"Zakończono przetwarzanie kolejki ({len(pozycje)} poz.)."

            self.zakoncz_prace(
                folder_wy=folder_wy,
                zapisane_pliki=zapisane_pliki,
                podsumowanie=podsumowanie,
                projekty_reaper=projekty_reaper,
            )

        except Exception as e:
            self.loguj(f"\nBŁĄD: {e}")
            self.zakoncz_prace(blad_komunikat=f"Wystąpił błąd podczas przetwarzania kolejki:\n{e}")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    root = tk.Tk()
    app = AplikacjaAudio(root)
    root.mainloop()
