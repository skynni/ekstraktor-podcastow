import os
import re
import sys
import json
import math
import time
import uuid
import shutil
import zipfile
import hashlib
import tempfile
import warnings
import subprocess
import webbrowser
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from aktualizator import ELEMENTY_UZYTKOWNIKA, NAZWA_EXE_APLIKACJI

# Zabezpieczenie strumieni przed brakiem konsoli w trybie portable (--windowed)
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

_ORYGINALNY_POPEN = subprocess.Popen


def _zainstaluj_ukrywanie_okien_cmd():
    """Na Windows domyślnie ukrywa okna konsoli (ffmpeg/ffprobe) w trybie okienkowym."""
    if sys.platform != "win32":
        return
    flaga_bez_okna = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    flaga_nowa_konsola = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)

    class _PopenBezOkna(_ORYGINALNY_POPEN):
        def __init__(self, *args, **kwargs):
            flags = kwargs.get("creationflags", 0)
            if not (flags & flaga_nowa_konsola):
                kwargs["creationflags"] = flags | flaga_bez_okna
            super().__init__(*args, **kwargs)

    subprocess.Popen = _PopenBezOkna


# Musi wykonać się przed importem librosa, inaSpeechSegmenter i pydub (które importują Popen)
_zainstaluj_ukrywanie_okien_cmd()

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
try:
    import soundfile as sf
except Exception:
    sf = None
try:
    import soxr
except Exception:
    soxr = None
from scipy.fft import irfft, next_fast_len, rfft
from scipy.signal import resample_poly
from inaSpeechSegmenter import Segmenter
import inaSpeechSegmenter.segmenter as _ina_segmenter
from pydub import AudioSegment


def _podlacz_lokalne_modele_portable():
    """Zapewnia wczytywanie lokalnych wag z models/inaSpeechSegmenter również w Keras 2."""
    katalog_lokalny = os.path.join(_KATALOG_MODELI_PORTABLE, "inaSpeechSegmenter")
    if not os.path.isdir(katalog_lokalny):
        return
    oryg_get_remote = getattr(_ina_segmenter, "get_remote", None)
    if oryg_get_remote is None:
        return

    def _get_remote_portable(model_fname):
        lokalny = os.path.join(katalog_lokalny, model_fname)
        if os.path.isfile(lokalny):
            return lokalny
        return oryg_get_remote(model_fname)

    _ina_segmenter.get_remote = _get_remote_portable


_podlacz_lokalne_modele_portable()

# Domyślne bedy: nazwa -> {"plik": nazwa_lub_sciezka, "sufiks": sufiks, "domyslne": True}
WERSJA_APLIKACJI = "2.4.0"
GITHUB_REPO = "skynni/ekstraktor-podcastow"
URL_GITHUB_RELEASES = f"https://github.com/{GITHUB_REPO}/releases"
URL_GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
URL_GITHUB_API_TAGS = f"https://api.github.com/repos/{GITHUB_REPO}/tags?per_page=15"
NAZWA_IKONY_APLIKACJI = "app_icon.ico"
DOMYSLNY_BED = "Pasmo popołudniowe"
DOMYSLNE_BEDY = {
    "Pasmo poranne": {"plik": "BED Poranek.mp3", "sufiks": "_POR", "domyslne": True},
    DOMYSLNY_BED: {"plik": "BED Livingroom.mp3", "sufiks": "_POP", "domyslne": True},
}
ZAREZERWOWANE_NAZWY_BEDOW = frozenset({"Custom", "Brak", "Brak beda"})

SR = 22050
HOP_LENGTH = 512
CQT_N_BINS = 60
CQT_BINS_PER_OCTAVE = 12
CQT_FMIN = librosa.note_to_hz("C2")
SR_SKAN_BEDA = 11025
HOP_SKAN_BEDA = 512
CQT_N_BINS_SKAN = 48
OKNO_SKAN_BEDA_SEK = 4.0
KROK_SKAN_BEDA_SEK = 2.0
OKNO_KRAWEDZI_BEDA_SEK = 2.5
KROK_KRAWEDZI_BEDA_SEK = 0.5
KROK_PROFILU_GLOSU_SEK = 0.5
MIN_DLUGOSC_GLOSU_NA_BEDZIE_SEK = 2.5
MAX_LUKA_GLOSU_NA_BEDZIE_SEK = 8.0
MIN_RATIO_SIDE_BEDA = 0.15
PROG_NADMIARU_GLOSU_MS = 1.25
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
BATCH_SIZE_SEGMENTERA = 512
STRIDE_SEGMENTERA = 4  # Ocena okna 680 ms co 80 ms (88% nakładania) + interpolacja do 20 ms przed Viterbim
BITRATE_EKSPORTU_MP3 = "128k"
POZIOM_KOMPRESJI_LAME = "7"

DEFINICJE_SKROTOW = [
    ("start", "Rozpocznij analizę / Przetwórz kolejkę", "Ctrl+Return", False),
    ("przerwij_lub_wroc", "Przerwij analizę / Wróć z Ustawień", "Esc", False),
    ("usun_z_kolejki", "Usuń zaznaczoną pozycję z kolejki", "Del", True),
    ("otworz_wyniki", "Otwórz folder wyników", "Ctrl+Shift+O", False),
    ("otworz_ustawienia", "Otwórz / zamknij Ustawienia", "Ctrl+,", False),
    ("przelacz_tryb", "Przełącz tryb (Pojedyncze pasmo / Kolejka)", "Ctrl+Tab", False),
]
DOMYSLNE_SKROTY = {klucz: dom for klucz, _etyk, dom, _lokalny in DEFINICJE_SKROTOW}
ETYKIETY_SKROTOW = {klucz: etyk for klucz, etyk, _dom, _lokalny in DEFINICJE_SKROTOW}
SKROTY_LOKALNE_TABELI = {klucz for klucz, _etyk, _dom, lokalny in DEFINICJE_SKROTOW if lokalny}

ZAREZERWOWANE_SKROTY_SYSTEMOWE = {
    "Ctrl+C",
    "Ctrl+V",
    "Ctrl+X",
    "Ctrl+A",
    "Ctrl+Z",
    "Ctrl+Y",
    "Alt+F4",
    "Alt+Tab",
}
_POLSKIE_LITERY_ALTGR = {"A", "C", "E", "L", "N", "O", "S", "X", "Z"}

_KLAWISZE_FUNKCYJNE_BEZ_MODYFIKATORA = {
    "Esc",
    "F1",
    "F2",
    "F3",
    "F4",
    "F5",
    "F6",
    "F7",
    "F8",
    "F9",
    "F10",
    "F11",
    "F12",
}
_KLAWISZE_LOKALNE_BEZ_MODYFIKATORA = _KLAWISZE_FUNKCYJNE_BEZ_MODYFIKATORA | {
    "Del",
    "Backspace",
    "Ins",
}

ROZSZERZENIA_AUDIO = (".mp3", ".wav", ".flac", ".ogg", ".m4a")
ROZSZERZENIA_WEJSCIOWE = ROZSZERZENIA_AUDIO + (".zip",)

_WZORZEC_AUDIO = " ".join(f"*{ext}" for ext in ROZSZERZENIA_AUDIO)
_WZORZEC_WEJSCIE = " ".join(f"*{ext}" for ext in ROZSZERZENIA_WEJSCIOWE)
QT_FILTR_AUDIO = f"Pliki audio ({_WZORZEC_AUDIO});;Wszystkie pliki (*.*)"
QT_FILTR_WEJSCIE = (
    f"Pliki audio i archiwa ZIP ({_WZORZEC_WEJSCIE});;"
    f"Pliki audio ({_WZORZEC_AUDIO});;"
    "Archiwa ZIP (*.zip);;"
    "Wszystkie pliki (*.*)"
)

ZNAKI_NIEDOZWOLONE_PLIKU = re.compile(r'[\\/:*?"<>|]')
NAZWA_FOLDERU_BEDY = "Bedy"
KATALOG_BEDOW = os.path.join(KATALOG_SKRYPTU, NAZWA_FOLDERU_BEDY)
NAZWA_FOLDERU_PODCASTY = "Podcasty"
DOMYSLNY_FOLDER_WEJSCIOWY = os.path.join(KATALOG_SKRYPTU, "nagrania")
DOMYSLNY_FOLDER_WYJSCIOWY = f"./{NAZWA_FOLDERU_PODCASTY}"
PLIK_KONFIGURACJI = os.path.join(KATALOG_SKRYPTU, "bedy_uzytkownika.json")
PLIK_USTAWIEN_UI = os.path.join(KATALOG_SKRYPTU, "ustawienia_ui.json")


def rozwiaz_sciezke_folderu(sciezka, domyslna=None):
    """Rozwiązuje ścieżkę folderu; ścieżki względne odnosi zawsze do KATALOG_SKRYPTU."""
    surowa = (sciezka or "").strip()
    if not surowa:
        surowa = (domyslna or "").strip()
    if not surowa:
        return ""
    if os.path.isabs(surowa):
        return os.path.normpath(surowa)
    return os.path.normpath(os.path.join(KATALOG_SKRYPTU, surowa))


def normalizuj_sciezke_wyjsciowa(sciezka):
    """Normalizuje zapisywaną ścieżkę folderu wyjściowego, zachowując formę względną ./Podcasty."""
    surowa = (sciezka or "").strip()
    if not surowa:
        return ""
    rozwiazana = rozwiaz_sciezke_folderu(surowa)
    domyslna_abs = rozwiaz_sciezke_folderu(DOMYSLNY_FOLDER_WYJSCIOWY)
    if os.path.normcase(rozwiazana) == os.path.normcase(domyslna_abs):
        return DOMYSLNY_FOLDER_WYJSCIOWY
    if not os.path.isabs(surowa):
        wzgledna = os.path.normpath(surowa).replace("\\", "/")
        if wzgledna in (".", ""):
            return "./"
        if not wzgledna.startswith(("./", "../")):
            wzgledna = f"./{wzgledna}"
        return wzgledna
    return rozwiazana

OPIS_PARAMETROW_DETEKCJI = [
    (
        "1. Próg podobieństwa (domyślnie 0.35)",
        "Określa, jak bardzo muzyka w tle wykrytego fragmentu mowy musi przypominać "
        "wybrany bed, aby nagranie zostało zapisane. Program wykorzystuje widmo "
        "Log-CQT (5 oktaw z rozróżnieniem barwy i wysokości dźwięków) połączone ze "
        "zmianami czasowymi (Delta) oraz kołową korelacją FFT (obsługuje też zapętlenia "
        "beda i długie wejścia).\n"
        "- Wyższa wartość (np. 0.45 - 0.60): bardziej restrykcyjny filtr. Lepiej odrzuca "
        "inne utwory i jingle, ale może pominąć wejścia z bardzo cichym bedem.\n"
        "- Niższa wartość (np. 0.25 - 0.30): wyłapuje więcej wejść na bardzo cichym bedzie "
        "lub w trybie mono, ale zwiększa ryzyko przepuszczenia innych nagrań.\n"
        "Wartości podobieństwa dla swoich wejść i innych utworów sprawdzisz w logach w Ustawieniach zaawansowanych.",
    ),
    (
        "2. Kanał Side (L - R)",
        "Odejmuje kanał prawy od lewego przed analizą podkładu. Ponieważ głos prowadzącego "
        "zazwyczaj znajduje się w centrum panoramy (mono), ta operacja niemal całkowicie "
        "wycisza mowę i zostawia sam stereofoniczny bed.\n"
        "- Zostaw włączone dla standardowych nagrań stereo.\n"
        "- Wyłącz, jeśli Twoje nagrania lub plik z bedem są zapisane w mono (wtedy kanał "
        "Side jest pusty i detekcja nie zadziała).",
    ),
    (
        "3. Scalanie krótkich przerw na tym samym bedzie",
        "Jeśli prowadzący zrobi krótki oddech lub pauzę (do 8 s), a podkład gra dalej, "
        "program łączy takie fragmenty w jedno ciągłe wejście "
        "zamiast ciąć je na drobne kawałki ze sztuczną ciszą w środku. Na krawędziach dodaje "
        "150 ms marginesu i 25 ms fade, żeby uniknąć trzasków i uciętych końcówek słów.",
    ),
    (
        "4. Brak beda (wykrywanie samych wypowiedzi)",
        "Gdy nie wskazujesz konkretnego pliku beda, program wykrywa segmenty mowy i ocenia "
        "ich charakter (dominacja głosu w centrum panoramy stereo, pasmo mowy 150-3500 Hz, "
        "dynamika sylabiczna i niski poziom subbasu), aby wyłapać wypowiedzi prowadzącego "
        "(również na nieznanym bedzie w tle) i odfiltrować utwory muzyczne. Próg podobieństwa "
        "reguluje czułość tej oceny.",
    ),
]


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


def czy_dostepny_ffmpeg():
    """Sprawdza, czy dostępny jest plik wykonywalny ffmpeg (lokalnie w bin/ lub w PATH)."""
    konwerter = getattr(AudioSegment, "converter", None)
    if konwerter:
        if os.path.isfile(konwerter):
            return True
        if shutil.which(konwerter):
            return True
    return shutil.which("ffmpeg") is not None


# --- Konfiguracja bedów i ustawień interfejsu ---


def wczytaj_bedy():
    bedy = {k: dict(v) for k, v in DOMYSLNE_BEDY.items()}
    if not os.path.isfile(PLIK_KONFIGURACJI):
        return bedy, None

    try:
        with open(PLIK_KONFIGURACJI, "r", encoding="utf-8") as f:
            dane = json.load(f)
        if not isinstance(dane, dict):
            raise ValueError("Nieprawidłowa struktura JSON (oczekiwano słownika).")
    except Exception as e:
        return bedy, str(e)

    for nazwa, info in dane.items():
        if not isinstance(info, dict) or "plik" not in info:
            continue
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
    return bedy, None


def zapisz_bedy_do_pliku(bedy):
    do_zapisu = {
        nazwa: {"plik": info["plik"], "sufiks": info["sufiks"]}
        for nazwa, info in bedy.items()
        if not info.get("domyslne", False)
    }
    with open(PLIK_KONFIGURACJI, "w", encoding="utf-8") as f:
        json.dump(do_zapisu, f, ensure_ascii=False, indent=2)


def _czy_identyczne_pliki(sciezka_a, sciezka_b):
    try:
        if os.path.getsize(sciezka_a) != os.path.getsize(sciezka_b):
            return False
        sha_a = hashlib.sha256()
        sha_b = hashlib.sha256()
        with open(sciezka_a, "rb") as fa, open(sciezka_b, "rb") as fb:
            while True:
                blok_a = fa.read(256 * 1024)
                blok_b = fb.read(256 * 1024)
                if not blok_a and not blok_b:
                    break
                sha_a.update(blok_a)
                sha_b.update(blok_b)
        return sha_a.digest() == sha_b.digest()
    except OSError:
        return False


def skopiuj_bed_do_folderu_programu(sciezka_zrodlowa):
    """Kopiuje plik audio beda do folderu Bedy/ i zwraca ścieżkę względną (np. 'Bedy/plik.mp3')."""
    if not sciezka_zrodlowa or not os.path.isfile(sciezka_zrodlowa):
        raise FileNotFoundError(f"Nie znaleziono pliku beda: {sciezka_zrodlowa}")

    os.makedirs(KATALOG_BEDOW, exist_ok=True)
    zrodlo_abs = os.path.abspath(sciezka_zrodlowa)
    katalog_bedow_abs = os.path.abspath(KATALOG_BEDOW)
    nazwa_oryg = os.path.basename(zrodlo_abs)

    if os.path.normcase(os.path.dirname(zrodlo_abs)) == os.path.normcase(katalog_bedow_abs):
        return f"{NAZWA_FOLDERU_BEDY}/{nazwa_oryg}"

    baza, rozsz = os.path.splitext(nazwa_oryg)
    cel = os.path.join(katalog_bedow_abs, nazwa_oryg)
    licznik = 2
    while os.path.exists(cel):
        if os.path.isfile(cel) and _czy_identyczne_pliki(zrodlo_abs, cel):
            return f"{NAZWA_FOLDERU_BEDY}/{os.path.basename(cel)}"
        cel = os.path.join(katalog_bedow_abs, f"{baza}_{licznik}{rozsz}")
        licznik += 1

    shutil.copy2(zrodlo_abs, cel)
    return f"{NAZWA_FOLDERU_BEDY}/{os.path.basename(cel)}"


def sciezka_zapisanego_beda(bedy, nazwa_beda):
    info = bedy[nazwa_beda]
    plik = info["plik"]
    if info.get("domyslne", False):
        w_folderze_bedy = os.path.join(KATALOG_BEDOW, plik)
        if os.path.isfile(w_folderze_bedy):
            return w_folderze_bedy
        starsza = os.path.join(KATALOG_SKRYPTU, plik)
        if os.path.isfile(starsza):
            return starsza
        return w_folderze_bedy
    if os.path.isabs(plik):
        return os.path.normpath(plik)
    return rozwiaz_sciezke_folderu(plik)


def czy_plik_w_folderze_bedow(sciezka_pliku):
    """Sprawdza, czy podana ścieżka wskazuje na plik wewnątrz folderu Bedy/ programu."""
    if not sciezka_pliku:
        return False
    sciezka_abs = os.path.abspath(sciezka_pliku)
    katalog_bedow_abs = os.path.abspath(KATALOG_BEDOW)
    try:
        wspolny = os.path.commonpath([sciezka_abs, katalog_bedow_abs])
    except ValueError:
        return False
    return (
        os.path.normcase(wspolny) == os.path.normcase(katalog_bedow_abs)
        and os.path.normcase(sciezka_abs) != os.path.normcase(katalog_bedow_abs)
    )


def czy_plik_beda_mozna_usunac(sciezka_pliku, bedy, sciezki_w_uzyciu=None):
    """Zwraca True tylko wtedy, gdy stary plik beda leży w Bedy/ i nie jest już używany."""
    if not sciezka_pliku or not os.path.isfile(sciezka_pliku):
        return False
    if not czy_plik_w_folderze_bedow(sciezka_pliku):
        return False

    cel_norm = os.path.normcase(os.path.abspath(sciezka_pliku))
    for info in DOMYSLNE_BEDY.values():
        dom_abs = os.path.abspath(os.path.join(KATALOG_BEDOW, info["plik"]))
        if os.path.normcase(dom_abs) == cel_norm:
            return False

    for nazwa in bedy:
        sciezka_beda = os.path.abspath(sciezka_zapisanego_beda(bedy, nazwa))
        if os.path.normcase(sciezka_beda) == cel_norm:
            return False

    for sciezka in sciezki_w_uzyciu or ():
        if sciezka and os.path.normcase(os.path.abspath(sciezka)) == cel_norm:
            return False

    return True


def znajdz_ikone_aplikacji():
    kandydaci = [os.path.join(KATALOG_SKRYPTU, NAZWA_IKONY_APLIKACJI)]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        kandydaci.append(os.path.join(meipass, NAZWA_IKONY_APLIKACJI))
    for sciezka in kandydaci:
        if os.path.isfile(sciezka):
            return sciezka
    return None


def normalizuj_skrot(sekwencja):
    """Normalizuje zapis skrótu klawiszowego (ujednolica Enter -> Return i wielkość liter)."""
    if not sekwencja or not isinstance(sekwencja, str):
        return ""
    tekst = sekwencja.strip()
    if not tekst:
        return ""
    czesci = [c.strip() for c in tekst.split("+") if c.strip()]
    if not czesci:
        return ""
    modyfikatory = []
    klawisz = ""
    kolejnosc_mod = ("Ctrl", "Alt", "Shift", "Meta")
    mapa_mod = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift", "meta": "Meta"}
    mapa_klawiszy = {
        "enter": "Return",
        "return": "Return",
        "escape": "Esc",
        "esc": "Esc",
        "delete": "Del",
        "del": "Del",
        "insert": "Ins",
        "ins": "Ins",
        "space": "Space",
        "backspace": "Backspace",
        "tab": "Tab",
        "backtab": "Tab",
        "pgup": "PgUp",
        "pageup": "PgUp",
        "pgdown": "PgDown",
        "pagedown": "PgDown",
        "home": "Home",
        "end": "End",
        "up": "Up",
        "down": "Down",
        "left": "Left",
        "right": "Right",
    }
    for cz in czesci:
        low = cz.lower()
        if low in mapa_mod:
            kan = mapa_mod[low]
            if kan not in modyfikatory:
                modyfikatory.append(kan)
        else:
            if low in mapa_klawiszy:
                klawisz = mapa_klawiszy[low]
            elif len(cz) == 1:
                klawisz = cz.upper()
            elif low.startswith("f") and low[1:].isdigit():
                klawisz = "F" + low[1:]
            else:
                klawisz = cz
    if not klawisz:
        return ""
    posortowane_mod = [m for m in kolejnosc_mod if m in modyfikatory]
    return "+".join([*posortowane_mod, klawisz])


def formatuj_skrot_do_wyswietlenia(sekwencja):
    """Zwraca przyjazną etykietę skrótu (np. Ctrl+Return -> Ctrl+Enter)."""
    norm = normalizuj_skrot(sekwencja)
    if not norm:
        return "(brak)"
    czesci = norm.split("+")
    if czesci[-1] == "Return":
        czesci[-1] = "Enter"
    elif czesci[-1] == "Del":
        czesci[-1] = "Delete"
    return "+".join(czesci)


def waliduj_skrot(klucz_akcji, sekwencja, aktualne_skroty):
    """Sprawdza poprawność skrótu: kolizje z innymi akcjami, klawisze systemowe i pisanie tekstu."""
    if klucz_akcji not in DOMYSLNE_SKROTY:
        return False, "Nieznana akcja skrótu klawiszowego."

    norm = normalizuj_skrot(sekwencja)
    if not norm:
        return True, None  # Pusta wartość oznacza wyłączenie skrótu

    if norm in ZAREZERWOWANE_SKROTY_SYSTEMOWE:
        return (
            False,
            f"Skrót '{formatuj_skrot_do_wyswietlenia(norm)}' jest zarezerwowany przez system lub edycję tekstu.",
        )

    czesci = norm.split("+")
    klawisz = czesci[-1]
    modyfikatory = set(czesci[:-1])

    if {"Ctrl", "Alt"}.issubset(modyfikatory) and klawisz in _POLSKIE_LITERY_ALTGR:
        return (
            False,
            f"Skrót '{formatuj_skrot_do_wyswietlenia(norm)}' koliduje z wpisywaniem polskich znaków (prawy Alt / AltGr).",
        )

    ma_ctrl_lub_alt = bool(modyfikatory & {"Ctrl", "Alt"})
    jest_lokalny = klucz_akcji in SKROTY_LOKALNE_TABELI

    if not ma_ctrl_lub_alt:
        dozwolone = (
            _KLAWISZE_LOKALNE_BEZ_MODYFIKATORA
            if jest_lokalny
            else _KLAWISZE_FUNKCYJNE_BEZ_MODYFIKATORA
        )
        if klawisz not in dozwolone:
            return (
                False,
                "Aby nie blokować wpisywania tekstu w polach, użyj kombinacji z Ctrl lub Alt "
                "(albo klawisza funkcyjnego F1-F12 / Esc).",
            )

    for inny_klucz, inny_skrot in aktualne_skroty.items():
        if inny_klucz == klucz_akcji:
            continue
        if normalizuj_skrot(inny_skrot) == norm:
            nazwa_innej = ETYKIETY_SKROTOW.get(inny_klucz, inny_klucz)
            return (
                False,
                f"Skrót '{formatuj_skrot_do_wyswietlenia(norm)}' jest już przypisany do akcji:\n{nazwa_innej}.",
            )

    return True, None


def _wczytaj_zapisane_skroty(zapisane_skroty):
    """Wczytuje i waliduje skróty z JSON-a, uzupełniając brakujące domyślnymi bez kolizji."""
    wynik = {}
    uzyte = set()
    for klucz in DOMYSLNE_SKROTY:
        wart = zapisane_skroty.get(klucz)
        if not isinstance(wart, str):
            continue
        kandydat = normalizuj_skrot(wart)
        if not kandydat:
            wynik[klucz] = ""
            continue
        poprawny, _ = waliduj_skrot(klucz, kandydat, wynik)
        if poprawny and kandydat not in uzyte:
            wynik[klucz] = kandydat
            uzyte.add(kandydat)

    for klucz, dom in DOMYSLNE_SKROTY.items():
        if klucz in wynik:
            continue
        dom_norm = normalizuj_skrot(dom)
        if dom_norm and dom_norm not in uzyte:
            wynik[klucz] = dom_norm
            uzyte.add(dom_norm)
        else:
            wynik[klucz] = ""
    return wynik


def wczytaj_ustawienia_ui():
    domyslne = {
        "motyw": "auto",
        "folder_wyjsciowy": DOMYSLNY_FOLDER_WYJSCIOWY,
        "folder_wejsciowy": DOMYSLNY_FOLDER_WEJSCIOWY,
        "ostatni_katalog": DOMYSLNY_FOLDER_WEJSCIOWY,
        "ostatni_bed": DOMYSLNY_BED,
        "prog": DOMYSLNY_PROG,
        "uzyj_side": DOMYSLNY_SIDE,
        "scalaj_przerwy": DOMYSLNE_SCALANIE_PRZERW,
        "skroty": dict(DOMYSLNE_SKROTY),
    }
    if not os.path.isfile(PLIK_USTAWIEN_UI):
        return domyslne
    try:
        with open(PLIK_USTAWIEN_UI, "r", encoding="utf-8") as f:
            dane = json.load(f)
        if not isinstance(dane, dict):
            return domyslne
        if dane.get("motyw") in ("auto", "light", "dark"):
            domyslne["motyw"] = dane["motyw"]
        stary_domyslny_wy = os.path.normcase(
            os.path.normpath(os.path.join(KATALOG_SKRYPTU, "wyniki"))
        )
        wart_wy = dane.get("folder_wyjsciowy")
        if isinstance(wart_wy, str) and wart_wy.strip():
            rozw_wy = rozwiaz_sciezke_folderu(wart_wy)
            if os.path.normcase(rozw_wy) == stary_domyslny_wy:
                domyslne["folder_wyjsciowy"] = DOMYSLNY_FOLDER_WYJSCIOWY
            else:
                domyslne["folder_wyjsciowy"] = normalizuj_sciezke_wyjsciowa(wart_wy)
        for klucz_kat in ("folder_wejsciowy", "ostatni_katalog"):
            wart = dane.get(klucz_kat)
            if isinstance(wart, str) and wart.strip():
                domyslne[klucz_kat] = os.path.normpath(wart.strip())
        ostatni_bed = dane.get("ostatni_bed")
        if isinstance(ostatni_bed, str) and ostatni_bed.strip():
            domyslne["ostatni_bed"] = ostatni_bed.strip()
        prog = dane.get("prog")
        if isinstance(prog, (int, float)) and not isinstance(prog, bool):
            domyslne["prog"] = round(min(0.95, max(0.05, float(prog))), 2)
        if isinstance(dane.get("uzyj_side"), bool):
            domyslne["uzyj_side"] = dane["uzyj_side"]
        if isinstance(dane.get("scalaj_przerwy"), bool):
            domyslne["scalaj_przerwy"] = dane["scalaj_przerwy"]
        zapisane_skroty = dane.get("skroty")
        if isinstance(zapisane_skroty, dict):
            domyslne["skroty"] = _wczytaj_zapisane_skroty(zapisane_skroty)
    except Exception:
        pass
    return domyslne


def zapisz_ustawienia_ui(ustawienia):
    try:
        with open(PLIK_USTAWIEN_UI, "w", encoding="utf-8") as f:
            json.dump(ustawienia, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


# --- Pomocnicze funkcje DSP i plików ---


def waliduj_sufiks(sufiks):
    if not sufiks:
        return True, None
    if ".." in sufiks or ZNAKI_NIEDOZWOLONE_PLIKU.search(sufiks):
        return (
            False,
            'Sufiks zawiera niedozwolone znaki nazwy pliku (\\ / : * ? " < > | lub ..).',
        )
    return True, None


def _resampluj_sygnal(sygnal, sr_zrodlo, sr_cel):
    if sr_zrodlo == sr_cel or len(sygnal) == 0:
        return sygnal.astype(np.float32, copy=False)
    if soxr is not None:
        try:
            return soxr.resample(
                sygnal.astype(np.float32, copy=False), int(sr_zrodlo), int(sr_cel), quality="HQ"
            ).astype(np.float32, copy=False)
        except Exception:
            pass
    dzielnik = math.gcd(int(sr_zrodlo), int(sr_cel))
    return resample_poly(
        sygnal, int(sr_cel) // dzielnik, int(sr_zrodlo) // dzielnik
    ).astype(np.float32)


def wyciagnij_sygnal(sciezka, sr=SR, side=True):
    """Wczytuje plik beda do float32 (kanał Side lub mono), preferując szybki soundfile + soxr."""
    if sf is not None:
        try:
            dane, sr_zrodlo = sf.read(sciezka, dtype="float32", always_2d=True)
            if dane.shape[1] >= 2:
                y = (dane[:, 0] - dane[:, 1]) if side else (0.5 * (dane[:, 0] + dane[:, 1]))
            else:
                y = dane[:, 0]
            return _resampluj_sygnal(y, sr_zrodlo, sr)
        except Exception:
            pass
    y, _ = librosa.load(sciezka, sr=sr, mono=False)
    if side and y.ndim == 2:
        return (y[0] - y[1]).astype(np.float32)
    if y.ndim == 2:
        return librosa.to_mono(y).astype(np.float32)
    return y.astype(np.float32)


def _wczytaj_audio_pcm(sciezka):
    """Dekoduje plik audio raz do tablicy 2D int16 (N, kanaly) oraz sample_rate."""
    if sf is not None:
        try:
            probki, sr = sf.read(sciezka, dtype="int16", always_2d=True)
            if not probki.flags.c_contiguous:
                probki = np.ascontiguousarray(probki)
            return probki, int(sr)
        except Exception:
            pass
    audio = AudioSegment.from_file(sciezka)
    audio_16 = audio if audio.sample_width == 2 else audio.set_sample_width(2)
    probki = np.frombuffer(audio_16.raw_data, dtype=np.int16)
    kanaly = max(1, int(audio_16.channels))
    probki = probki.reshape(-1, kanaly)
    return probki, int(audio_16.frame_rate)


def _wyciagnij_sygnal_z_pcm(probki_int16, sr_zrodlo, sr_cel, side=False, czy_przerwano_fn=None):
    """Konwertuje 2D int16 PCM do mono lub Side float32 w sr_cel strumieniowo (niskie zużycie RAM)."""
    sr_zrodlo = int(sr_zrodlo)
    sr_cel = int(sr_cel)
    n_probek = len(probki_int16)
    if n_probek == 0:
        return np.empty(0, dtype=np.float32)

    kanaly = probki_int16.shape[1]
    uzyj_side = bool(side) and kanaly >= 2
    skala_mono = np.float32(0.5 / 32768.0) if kanaly >= 2 else np.float32(1.0 / 32768.0)
    skala_side = np.float32(1.0 / 32768.0)
    krok = max(sr_zrodlo * 30, 65536)

    def _miks_wycinka(sl):
        if uzyj_side:
            return (sl[:, 0].astype(np.float32) - sl[:, 1].astype(np.float32)) * skala_side
        if kanaly >= 2:
            return (sl[:, 0].astype(np.float32) + sl[:, 1].astype(np.float32)) * skala_mono
        return sl[:, 0].astype(np.float32) * skala_mono

    if sr_zrodlo == sr_cel:
        return _miks_wycinka(probki_int16)

    if soxr is None:
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
        return _resampluj_sygnal(_miks_wycinka(probki_int16), sr_zrodlo, sr_cel)

    strumien = soxr.ResampleStream(
        sr_zrodlo, sr_cel, num_channels=1, dtype="float32", quality="HQ"
    )
    fragmenty = []
    for start in range(0, n_probek, krok):
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
        wycinek = probki_int16[start : start + krok]
        ostatni = (start + krok) >= n_probek
        wyj = strumien.resample_chunk(_miks_wycinka(wycinek), last=ostatni)
        if len(wyj) > 0:
            fragmenty.append(wyj)
    if not fragmenty:
        return np.empty(0, dtype=np.float32)
    return np.concatenate(fragmenty).astype(np.float32, copy=False)


def _wyciagnij_mono_16k_z_pcm(probki_int16, sr_zrodlo, czy_przerwano_fn=None):
    """Konwertuje 2D int16 PCM do 16 kHz mono float32 strumieniowo (niskie zużycie RAM)."""
    return _wyciagnij_sygnal_z_pcm(
        probki_int16, sr_zrodlo, sr_cel=16000, side=False, czy_przerwano_fn=czy_przerwano_fn
    )


def _oblicz_cechy_segmentera_z_pcm(probki_int16, sr_zrodlo, czy_przerwano_fn=None):
    """Wyznacza (mspec, loge, difflen) dla inaSpeechSegmenter bezpośrednio z PCM w RAM."""
    sig16 = _wyciagnij_mono_16k_z_pcm(probki_int16, sr_zrodlo, czy_przerwano_fn=czy_przerwano_fn)
    if czy_przerwano_fn is not None and czy_przerwano_fn():
        raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
    if len(sig16) < 400:
        return None, None, 0
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message="divide by zero encountered in log", category=RuntimeWarning
        )
        _, loge, _, mspec = _ina_segmenter.mfcc(sig16, get_mspec=True)

    if len(loge) == 0 or len(mspec) == 0:
        return None, None, 0

    difflen = 0
    if len(loge) < 68:
        difflen = 68 - len(loge)
        mspec = np.concatenate((mspec, np.ones((difflen, 24), dtype=mspec.dtype) * np.min(mspec)))
    return mspec, loge, difflen


def _wyciagnij_wycinek_sygnalu(probki_int16, sr_zrodlo, start_sek, stop_sek, sr_cel=SR, side=True):
    """Wycina i resampluje wyłącznie wskazany fragment mowy (zamiast całego wielogodzinnego pliku)."""
    n_probek = len(probki_int16)
    i0 = max(0, int(start_sek * sr_zrodlo))
    i1 = min(n_probek, int(stop_sek * sr_zrodlo))
    if i1 <= i0:
        return np.empty(0, dtype=np.float32)
    sl = probki_int16[i0:i1]
    if sl.shape[1] >= 2:
        if side:
            sygnal = (sl[:, 0].astype(np.float32) - sl[:, 1].astype(np.float32)) * np.float32(
                1.0 / 32768.0
            )
        else:
            sygnal = (sl[:, 0].astype(np.float32) + sl[:, 1].astype(np.float32)) * np.float32(
                0.5 / 32768.0
            )
    else:
        sygnal = sl[:, 0].astype(np.float32) * np.float32(1.0 / 32768.0)
    return _resampluj_sygnal(sygnal, sr_zrodlo, sr_cel)


def _wyciagnij_wycinek_mid_side(probki_int16, sr_zrodlo, start_sek, stop_sek, sr_cel=SR):
    """Wycina i resampluje sygnały Mid oraz Side wyłącznie dla wskazanego fragmentu mowy."""
    n_probek = len(probki_int16)
    i0 = max(0, int(start_sek * sr_zrodlo))
    i1 = min(n_probek, int(stop_sek * sr_zrodlo))
    if i1 <= i0:
        return np.empty(0, dtype=np.float32), None, False
    sl = probki_int16[i0:i1]
    if sl.shape[1] >= 2:
        l_ch = sl[:, 0].astype(np.float32)
        r_ch = sl[:, 1].astype(np.float32)
        skala = np.float32(0.5 / 32768.0)
        mid = _resampluj_sygnal((l_ch + r_ch) * skala, sr_zrodlo, sr_cel)
        side = _resampluj_sygnal((l_ch - r_ch) * skala, sr_zrodlo, sr_cel)
        return mid, side, True
    mid = _resampluj_sygnal(sl[:, 0].astype(np.float32) * np.float32(1.0 / 32768.0), sr_zrodlo, sr_cel)
    return mid, None, False


def _wytnij_klip_pcm(probki_int16, sr_zrodlo, start_ms, stop_ms, sr_cel, kanaly_cel, fade_ms=FADE_KRAWEDZI_MS):
    """Wycina fragment PCM int16, dopasowuje format do docelowego, nakłada fade-in/out i zwraca bytes."""
    n_probek = len(probki_int16)
    i0 = max(0, int(round(start_ms * sr_zrodlo / 1000.0)))
    i1 = min(n_probek, int(round(stop_ms * sr_zrodlo / 1000.0)))
    if i1 <= i0:
        return b"", False

    klip = probki_int16[i0:i1]

    # Dopasowanie liczby kanałów (np. gdy w jednym zestawie są pliki mono i stereo)
    kanaly_zr = klip.shape[1]
    if kanaly_zr != kanaly_cel:
        if kanaly_cel == 2 and kanaly_zr == 1:
            klip = np.repeat(klip, 2, axis=1)
        elif kanaly_cel == 1 and kanaly_zr >= 2:
            srednia = ((klip[:, 0].astype(np.int32) + klip[:, 1].astype(np.int32)) // 2).astype(np.int16)
            klip = srednia[:, np.newaxis]
        elif kanaly_zr > kanaly_cel:
            klip = klip[:, :kanaly_cel]

    # Dopasowanie częstotliwości próbkowania (tylko jeśli pliki w zestawie mają różne SR)
    if sr_zrodlo != sr_cel:
        klip_f = klip.astype(np.float32) * np.float32(1.0 / 32768.0)
        if soxr is not None:
            przeskalowany = soxr.resample(klip_f, int(sr_zrodlo), int(sr_cel), quality="HQ")
            if przeskalowany.ndim == 1:
                przeskalowany = przeskalowany[:, np.newaxis]
        else:
            przeskalowany = np.column_stack(
                [_resampluj_sygnal(klip_f[:, ch], sr_zrodlo, sr_cel) for ch in range(klip_f.shape[1])]
            )
        klip = np.clip(np.round(przeskalowany * 32767.0), -32768, 32767).astype(np.int16)
    else:
        klip = np.array(klip, dtype=np.int16, copy=True)

    # Płynny fade-in i fade-out na krawędziach (zapobiega trzaskom)
    n_klip = len(klip)
    n_fade = int(round(fade_ms * sr_cel / 1000.0))
    ma_fade = n_fade > 0 and n_klip > 2 * n_fade
    if ma_fade:
        rampa_in = np.linspace(0.0, 1.0, n_fade, endpoint=False, dtype=np.float32)[:, np.newaxis]
        rampa_out = np.linspace(1.0, 0.0, n_fade, endpoint=False, dtype=np.float32)[:, np.newaxis]
        klip[:n_fade] = np.round(klip[:n_fade].astype(np.float32) * rampa_in).astype(np.int16)
        klip[-n_fade:] = np.round(klip[-n_fade:].astype(np.float32) * rampa_out).astype(np.int16)

    if not klip.flags.c_contiguous:
        klip = np.ascontiguousarray(klip)
    return klip.tobytes(), ma_fade


def _znajdz_plik_ffmpeg():
    konwerter = getattr(AudioSegment, "converter", None)
    if konwerter and (os.path.isfile(konwerter) or shutil.which(konwerter)):
        return konwerter
    return shutil.which("ffmpeg") or "ffmpeg"


def _zapisz_strumien_pcm_do_ffmpeg(proc, fragmenty_pcm, czy_przerwano_fn=None):
    """Podaje kolejne bufory PCM do stdin procesu ffmpeg z obsługą przerwania i BrokenPipe."""
    for porcja in fragmenty_pcm:
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
        if not porcja:
            continue
        try:
            proc.stdin.write(porcja)
        except BrokenPipeError:
            break


def _posprzataj_proces_ffmpeg(proc, sciezka_wyjsciowa):
    try:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
    except OSError:
        pass
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    if os.path.isfile(sciezka_wyjsciowa):
        try:
            os.remove(sciezka_wyjsciowa)
        except OSError:
            pass


def _eksportuj_pcm_do_mp3(fragmenty_pcm, sr, kanaly, sciezka_wyjsciowa, czy_przerwano_fn=None):
    """Strumieniuje bufory int16 PCM bezpośrednio do ffmpeg (bez tymczasowego WAV i bez deadlocka stderr)."""
    polecenie = [
        _znajdz_plik_ffmpeg(),
        "-y",
        "-v",
        "error",
        "-f",
        "s16le",
        "-ar",
        str(int(sr)),
        "-ac",
        str(int(kanaly)),
        "-i",
        "pipe:0",
        "-c:a",
        "libmp3lame",
        "-b:a",
        BITRATE_EKSPORTU_MP3,
        "-compression_level",
        POZIOM_KOMPRESJI_LAME,
        sciezka_wyjsciowa,
    ]
    with tempfile.TemporaryFile() as plik_stderr:
        proc = subprocess.Popen(
            polecenie,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=plik_stderr,
        )
        try:
            _zapisz_strumien_pcm_do_ffmpeg(proc, fragmenty_pcm, czy_przerwano_fn)
            try:
                proc.stdin.close()
            except OSError:
                pass
            kod = proc.wait()
            if kod != 0:
                plik_stderr.seek(0)
                blad = plik_stderr.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(
                    f"Błąd eksportu MP3 (ffmpeg kod {kod}): {blad or 'nieznany błąd'}"
                )
        except BaseException:
            _posprzataj_proces_ffmpeg(proc, sciezka_wyjsciowa)
            raise


def _normalizuj_ramki(macierz):
    macierz = macierz - np.mean(macierz, axis=0, keepdims=True)
    normy = np.linalg.norm(macierz, axis=0, keepdims=True) + 1e-8
    return macierz / normy


def oblicz_cechy_audio(y, sr=SR, hop_length=HOP_LENGTH, n_bins=CQT_N_BINS):
    cqt = np.abs(
        librosa.cqt(
            y=y,
            sr=sr,
            hop_length=hop_length,
            n_bins=n_bins,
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


def _oblicz_profil_ms_mowy(y_mono, y_side, sr=SR, krok_sek=KROK_PROFILU_GLOSU_SEK):
    """Wyznacza profil stosunku RMS Mid/Side w paśmie mowy (300-3400 Hz) w krokach krok_sek."""
    if len(y_mono) == 0 or len(y_side) == 0:
        return np.empty(0, dtype=np.float32)
    n_fft = min(1024, max(64, len(y_mono)))
    hop = min(512, max(16, n_fft // 2))
    stft_m = np.abs(librosa.stft(y_mono, n_fft=n_fft, hop_length=hop)) ** 2
    stft_s = np.abs(librosa.stft(y_side, n_fft=n_fft, hop_length=hop)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    maska = (freqs >= 300.0) & (freqs <= 3400.0)
    if not np.any(maska):
        return np.empty(0, dtype=np.float32)
    em = np.sum(stft_m[maska, :], axis=0)
    es = np.sum(stft_s[maska, :], axis=0)
    fps = sr / float(hop)
    n_krokow = max(1, int(np.ceil(len(y_mono) / float(sr * krok_sek))))
    stosunki = np.zeros(n_krokow, dtype=np.float32)
    prog_ciszy = 1e-4
    for k in range(n_krokow):
        f0 = int(k * krok_sek * fps)
        if f0 >= len(em):
            stosunki[k] = stosunki[k - 1] if k > 0 else 0.0
            continue
        f1 = max(f0 + 1, min(len(em), int((k + 1) * krok_sek * fps)))
        rm = float(np.sqrt(np.mean(em[f0:f1])))
        if rm < prog_ciszy:
            stosunki[k] = 0.0
            continue
        rs = float(np.sqrt(np.mean(es[f0:f1]) + 1e-12))
        stosunki[k] = rm / rs
    return stosunki


def _zbuduj_wzorzec_fft(cechy, sr, hop_length):
    """Buduje podwojony bufor FFT do kołowej korelacji z wzorcem beda."""
    n_bed = cechy.shape[1]
    bed_podwojony = np.concatenate([cechy, cechy], axis=1)
    n_fft = next_fast_len(bed_podwojony.shape[1])
    fft_bed = rfft(bed_podwojony, n=n_fft, axis=1).astype(np.complex64)
    return {
        "n_bed": n_bed,
        "dlugosc_sek": n_bed * hop_length / float(sr),
        "n_fft": n_fft,
        "fft_bed": fft_bed,
    }


def przygotuj_wzorzec_beda(y_podklad, sr=SR, y_podklad_mid=None, y_podklad_side=None):
    if len(y_podklad) < int(MIN_DLUGOSC_SEK * sr):
        raise ValueError("Plik beda jest zbyt krótki lub pusty.")

    cechy_beda = oblicz_cechy_audio(y_podklad, sr=sr)
    if cechy_beda.shape[1] < MIN_RAMEK_BEDA:
        raise ValueError("Plik beda nie zawiera wystarczającej ilości danych audio.")

    wzorzec = _zbuduj_wzorzec_fft(cechy_beda, sr=sr, hop_length=HOP_LENGTH)

    # Wzorzec do szybkiego skanowania całego nagrania (11025 Hz, 4 oktawy Log-CQT+Delta)
    y_skan = _resampluj_sygnal(y_podklad.astype(np.float32, copy=False), sr, SR_SKAN_BEDA)
    cechy_skan = oblicz_cechy_audio(
        y_skan, sr=SR_SKAN_BEDA, hop_length=HOP_SKAN_BEDA, n_bins=CQT_N_BINS_SKAN
    )
    wzorzec_skan = (
        _zbuduj_wzorzec_fft(cechy_skan, sr=SR_SKAN_BEDA, hop_length=HOP_SKAN_BEDA)
        if cechy_skan.shape[1] >= MIN_RAMEK_BEDA
        else None
    )

    bed_jest_stereo = False
    profil_ms_mowy = None
    if y_podklad_mid is not None and y_podklad_side is not None and len(y_podklad_mid) == len(y_podklad_side):
        rms_mid = float(np.sqrt(np.mean(y_podklad_mid ** 2)) + 1e-12)
        rms_side = float(np.sqrt(np.mean(y_podklad_side ** 2)))
        if (rms_side / rms_mid) >= MIN_RATIO_SIDE_BEDA:
            bed_jest_stereo = True
            profil_ms_mowy = _oblicz_profil_ms_mowy(
                y_podklad_mid, y_podklad_side, sr=sr, krok_sek=KROK_PROFILU_GLOSU_SEK
            )

    wzorzec["scan"] = wzorzec_skan
    wzorzec["bed_jest_stereo"] = bed_jest_stereo
    wzorzec["profil_ms_mowy"] = profil_ms_mowy
    wzorzec["krok_profilu_sek"] = KROK_PROFILU_GLOSU_SEK
    return wzorzec


def _korelacja_okna_fft(cechy_frag, wzorzec_beda):
    n_bed = wzorzec_beda["n_bed"]
    n_fft = wzorzec_beda["n_fft"]
    fft_bed = wzorzec_beda["fft_bed"]
    n_frag = cechy_frag.shape[1]

    fft_frag = rfft(cechy_frag, n=n_fft, axis=1)
    korelacja = (
        irfft(np.sum(fft_bed * np.conj(fft_frag), axis=0), n=n_fft)[:n_bed] / float(n_frag)
    )
    najlepszy_indeks = int(np.argmax(korelacja))
    return float(korelacja[najlepszy_indeks]), najlepszy_indeks


def _korelacja_okien_wsadowa(cechy, starty, win_f, wzorzec_fft, czy_przerwano_fn=None, paczka_rozmiar=32):
    """Liczy maksymalną korelację i indeks przesunięcia w bedzie dla listy okien wsadowo."""
    n_fft = wzorzec_fft["n_fft"]
    n_bed = wzorzec_fft["n_bed"]
    fft_bed = wzorzec_fft["fft_bed"]
    wyniki = np.empty(len(starty), dtype=np.float32)
    indeksy = np.empty(len(starty), dtype=np.int64)

    for b0 in range(0, len(starty), paczka_rozmiar):
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
        b_starty = starty[b0 : b0 + paczka_rozmiar]
        paczka = np.stack([cechy[:, s : s + win_f] for s in b_starty], axis=0)
        fft_frag = rfft(paczka, n=n_fft, axis=2, workers=-1).astype(np.complex64)
        krzyz = np.einsum("cf,bcf->bf", fft_bed, np.conj(fft_frag))
        kor = irfft(krzyz, n=n_fft, axis=1, workers=-1)[:, :n_bed] / float(win_f)
        najlepsze = np.argmax(kor, axis=1)
        zakres = np.arange(len(b_starty))
        wyniki[b0 : b0 + len(b_starty)] = kor[zakres, najlepsze]
        indeksy[b0 : b0 + len(b_starty)] = najlepsze

    return wyniki, indeksy


def _wyznacz_starty_okien(n_fr, win_f, step_f):
    starty = np.arange(0, max(1, n_fr - win_f + 1), step_f, dtype=np.int64)
    if starty[-1] + win_f < n_fr:
        starty = np.append(starty, max(0, n_fr - win_f))
    return starty


def _skanuj_kandydatow_beda(y_skan, wzorzec_beda, prog, czy_przerwano_fn=None):
    """Szybki wsadowy skan całego nagrania (11025 Hz Log-CQT+Delta) w poszukiwaniu regionów z bedem."""
    if len(y_skan) < int(MIN_DLUGOSC_SEK * SR_SKAN_BEDA):
        return []
    wzorzec_skan = wzorzec_beda.get("scan")
    if not wzorzec_skan or wzorzec_skan["n_bed"] < MIN_RAMEK_BEDA:
        return []

    cechy = oblicz_cechy_audio(
        y_skan, sr=SR_SKAN_BEDA, hop_length=HOP_SKAN_BEDA, n_bins=CQT_N_BINS_SKAN
    )
    n_fr = cechy.shape[1]
    if n_fr < MIN_RAMEK_BEDA or cechy.shape[0] != wzorzec_skan["fft_bed"].shape[0]:
        return []

    win_f = min(
        wzorzec_skan["n_bed"],
        n_fr,
        max(MIN_RAMEK_BEDA, int(round(OKNO_SKAN_BEDA_SEK * SR_SKAN_BEDA / HOP_SKAN_BEDA))),
    )
    step_f = max(1, int(round(KROK_SKAN_BEDA_SEK * SR_SKAN_BEDA / HOP_SKAN_BEDA)))
    starty = _wyznacz_starty_okien(n_fr, win_f, step_f)
    wyniki, _ = _korelacja_okien_wsadowa(
        cechy, starty, win_f, wzorzec_skan, czy_przerwano_fn=czy_przerwano_fn
    )

    czasy = starty * (HOP_SKAN_BEDA / float(SR_SKAN_BEDA))
    dlugosc_okna_sek = win_f * (HOP_SKAN_BEDA / float(SR_SKAN_BEDA))
    prog_kand = max(0.24, float(prog) - 0.10)

    kandydaci = []
    for t_sek, sc in zip(czasy, wyniki):
        if sc < prog_kand:
            continue
        t_koniec = float(t_sek + dlugosc_okna_sek)
        if not kandydaci or float(t_sek) > kandydaci[-1][1] + OKNO_SKAN_BEDA_SEK:
            kandydaci.append([float(t_sek), t_koniec])
        else:
            kandydaci[-1][1] = max(kandydaci[-1][1], t_koniec)
    return kandydaci


def _doprecyzuj_krawedzie_beda(
    probki_int16, sr_zrodlo, rs, re, wzorzec_beda, prog, uzyj_side, czy_przerwano_fn=None
):
    """Doprecyzowuje dokładny początek/koniec beda (22050 Hz, wsadowo) i weryfikuje próg detekcji."""
    dlugosc_pliku_sek = len(probki_int16) / float(sr_zrodlo) if sr_zrodlo > 0 else 0.0
    pad_s = max(0.0, rs - 4.0)
    pad_e = min(dlugosc_pliku_sek, re + 4.0)
    y_pad = _wyciagnij_wycinek_sygnalu(
        probki_int16, sr_zrodlo, pad_s, pad_e, sr_cel=SR, side=uzyj_side
    )
    if len(y_pad) < int(MIN_DLUGOSC_SEK * SR):
        return None

    cechy_pad = oblicz_cechy_audio(y_pad, sr=SR)
    n_fr = cechy_pad.shape[1]
    n_bed = wzorzec_beda["n_bed"]
    if n_fr < MIN_RAMEK_BEDA or cechy_pad.shape[0] != wzorzec_beda["fft_bed"].shape[0]:
        return None

    win_f = min(
        n_bed,
        n_fr,
        max(MIN_RAMEK_BEDA, int(round(OKNO_KRAWEDZI_BEDA_SEK * SR / HOP_LENGTH))),
    )
    step_f = max(1, int(round(KROK_KRAWEDZI_BEDA_SEK * SR / HOP_LENGTH)))
    starty = _wyznacz_starty_okien(n_fr, win_f, step_f)
    wyniki, indeksy = _korelacja_okien_wsadowa(
        cechy_pad, starty, win_f, wzorzec_beda, czy_przerwano_fn=czy_przerwano_fn
    )

    najlepszy = float(np.max(wyniki)) if len(wyniki) else -1.0
    if najlepszy < prog:
        return None

    prog_krawedzi = max(0.25, float(prog) * 0.72)
    dl_okna_sek = win_f * HOP_LENGTH / float(SR)
    skala_czasu = HOP_LENGTH / float(SR)
    okna_ok = [
        (pad_s + float(f0) * skala_czasu, float(idx_f) * skala_czasu, float(sc_f))
        for f0, idx_f, sc_f in zip(starty, indeksy, wyniki)
        if sc_f >= prog_krawedzi
    ]
    if not okna_ok:
        return None

    bed_s = okna_ok[0][0]
    bed_e = min(dlugosc_pliku_sek, okna_ok[-1][0] + dl_okna_sek)
    return bed_s, bed_e, najlepszy, okna_ok


def _scal_nachodzace_regiony_beda(regiony):
    """Scala nakładające się lub stykające regiony beda po doprecyzowaniu krawędzi (±4 s)."""
    if not regiony:
        return []
    posortowane = sorted(regiony, key=lambda r: r[0])
    scalone = [list(posortowane[0])]
    for bed_s, bed_e, najlepszy, okna_ok in posortowane[1:]:
        poprz = scalone[-1]
        if bed_s <= poprz[1] + 0.5:
            poprz[1] = max(poprz[1], bed_e)
            poprz[2] = max(poprz[2], najlepszy)
            poprz[3] = sorted(poprz[3] + okna_ok, key=lambda o: o[0])
        else:
            scalone.append([bed_s, bed_e, najlepszy, list(okna_ok)])
    return [tuple(r) for r in scalone]


def _wyznacz_oczekiwany_profil_beda(n_krokow, bed_s, krok_sek, pewne_okna, czasy_okien, profil_beda, bed_dl_sek):
    """Wyrównuje profil Mid/Side czystego beda do osi czasu nagrania z tolerancją ±1 kroku."""
    n_bed_p = len(profil_beda)
    bed_p50 = float(np.median(profil_beda))
    bed_dilated = np.maximum.reduce(
        [profil_beda, np.roll(profil_beda, 1), np.roll(profil_beda, -1)]
    )
    oczekiwane = np.empty(n_krokow, dtype=np.float32)
    for k in range(n_krokow):
        t_abs = bed_s + k * krok_sek
        najblizszy = int(np.argmin(np.abs(czasy_okien - t_abs)))
        t_ref, poz_ref, _ = pewne_okna[najblizszy]
        t_bed = (poz_ref + (t_abs - t_ref)) % bed_dl_sek
        idx_p = int(round(t_bed / krok_sek)) % n_bed_p
        oczekiwane[k] = max(float(bed_dilated[idx_p]), bed_p50 * 0.85)
    return oczekiwane


def _zbierz_i_scal_przedzialy_maski(aktywne, krok_sek, max_luka):
    """Zamienia maskę boolowską aktywności głosu na posortowaną listę scalonych przedziałów."""
    surowe = []
    w_trakcie = False
    pocz = 0
    for i, akt in enumerate(aktywne):
        if akt and not w_trakcie:
            pocz = i
            w_trakcie = True
        elif not akt and w_trakcie:
            surowe.append([pocz * krok_sek, i * krok_sek])
            w_trakcie = False
    if w_trakcie:
        surowe.append([pocz * krok_sek, len(aktywne) * krok_sek])

    scalone = []
    for s_lok, e_lok in surowe:
        if scalone and (s_lok - scalone[-1][1]) <= max_luka:
            scalone[-1][1] = e_lok
        else:
            scalone.append([s_lok, e_lok])
    return scalone


def _wykryj_glos_w_regionie_beda(
    probki_int16, sr_zrodlo, bed_s, bed_e, okna_beda, wzorzec_beda, uzyj_side, scalaj_przerwy
):
    """Weryfikuje obecność głosu i przycina czyste intra/outro beda (oraz odrzuca puste włączenia beda)."""
    if (bed_e - bed_s) < MIN_DLUGOSC_SEK or not okna_beda:
        return []

    bed_dl_sek = wzorzec_beda["dlugosc_sek"]
    profil_beda = wzorzec_beda.get("profil_ms_mowy")
    czy_tryb_stereo_ms = (
        uzyj_side
        and probki_int16.shape[1] >= 2
        and wzorzec_beda.get("bed_jest_stereo", False)
        and profil_beda is not None
        and len(profil_beda) >= 2
        and bed_dl_sek > 0
    )

    if not czy_tryb_stereo_ms:
        # Tryb mono: odrzuć wyłącznie niemal identyczny czysty bed bez żadnego głosu
        wyniki_okien = [o[2] for o in okna_beda]
        if len(wyniki_okien) >= 3 and float(np.median(wyniki_okien)) > 0.94 and min(wyniki_okien) > 0.90:
            return []
        t_ref, poz_ref, _ = okna_beda[0]
        poz_start = (poz_ref + (bed_s - t_ref)) % bed_dl_sek if bed_dl_sek > 0 else 0.0
        return [(bed_s, bed_e, poz_start)]

    krok_sek = float(wzorzec_beda.get("krok_profilu_sek", KROK_PROFILU_GLOSU_SEK))
    frag_mid, frag_side, _ = _wyciagnij_wycinek_mid_side(
        probki_int16, sr_zrodlo, bed_s, bed_e, sr_cel=SR
    )
    rec_ratios = _oblicz_profil_ms_mowy(frag_mid, frag_side, sr=SR, krok_sek=krok_sek)
    if len(rec_ratios) == 0:
        return []

    prog_pewnosci = max(0.35, max(o[2] for o in okna_beda) * 0.7)
    pewne_okna = [o for o in okna_beda if o[2] >= prog_pewnosci] or okna_beda
    czasy_okien = np.array([o[0] for o in pewne_okna], dtype=np.float64)

    oczekiwane = _wyznacz_oczekiwany_profil_beda(
        len(rec_ratios), bed_s, krok_sek, pewne_okna, czasy_okien, profil_beda, bed_dl_sek
    )
    nadmiar = rec_ratios / (oczekiwane + 1e-8)
    wygladzony = (
        np.convolve(nadmiar, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
        if len(nadmiar) >= 3
        else nadmiar
    )

    max_luka = MAX_LUKA_GLOSU_NA_BEDZIE_SEK if scalaj_przerwy else 1.5
    scalone = _zbierz_i_scal_przedzialy_maski(
        wygladzony >= PROG_NADMIARU_GLOSU_MS, krok_sek, max_luka
    )

    wynik = []
    for s_lok, e_lok in scalone:
        s_abs = bed_s + s_lok
        e_abs = min(bed_e, bed_s + e_lok)
        if (e_abs - s_abs) < MIN_DLUGOSC_GLOSU_NA_BEDZIE_SEK:
            continue
        najblizszy = int(np.argmin(np.abs(czasy_okien - s_abs)))
        t_ref, poz_ref, _ = pewne_okna[najblizszy]
        poz_start = (poz_ref + (s_abs - t_ref)) % bed_dl_sek
        wynik.append((s_abs, e_abs, poz_start))
    return wynik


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
    """Ocenia, czy fragment oznaczony jako mowa to faktyczna mowa mówiona."""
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
    cel = rozwiaz_sciezke_folderu(sciezka)
    os.makedirs(cel, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(cel)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", cel])
    else:
        subprocess.Popen(["xdg-open", cel])


def otworz_plik(sciezka):
    if not sciezka or not os.path.isfile(sciezka):
        return False
    if sys.platform == "win32":
        os.startfile(sciezka)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", sciezka])
    else:
        subprocess.Popen(["xdg-open", sciezka])
    return True


def otworz_url(url):
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        return False
    return bool(webbrowser.open(url))


_WZORZEC_SEMVER = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z.-]+))?")


def parsuj_wersje(tekst):
    """Zamienia tag wersji (np. 'v2.1.0' lub '2.0.0-beta.1') na porównywalną krotkę."""
    if not tekst or not isinstance(tekst, str):
        return None
    dopas = _WZORZEC_SEMVER.match(tekst.strip())
    if not dopas:
        return None
    czesci = [int(x) for x in dopas.group(1).split(".")]
    while len(czesci) < 3:
        czesci.append(0)
    prerelease = dopas.group(2)
    # Wydanie stabilne (1) jest nowsze niż pre-release (0) o tym samym numerze
    return (tuple(czesci), 0 if prerelease else 1, prerelease or "")


def czy_nowsza_wersja(kandydat, aktualna=WERSJA_APLIKACJI):
    v_kand = parsuj_wersje(kandydat)
    v_akt = parsuj_wersje(aktualna)
    if v_kand is None or v_akt is None:
        return False
    return v_kand > v_akt


def _pobierz_json_github(url, timeout=5.0):
    naglowki = {
        "User-Agent": f"Ekstraktor-podcastow/{WERSJA_APLIKACJI}",
        "Accept": "application/vnd.github+json",
    }
    req = urllib.request.Request(url, headers=naglowki)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        dane = resp.read().decode("utf-8", errors="replace")
    return json.loads(dane)


def _wybierz_zasoby_wydania(dane):
    """Wyciąga z odpowiedzi GitHub Release linki do archiwum portable ZIP oraz SHA256SUMS.txt."""
    url_zip = None
    nazwa_zip = None
    rozmiar_zip = None
    url_sha256 = None

    zasoby = dane.get("assets") if isinstance(dane, dict) else None
    if not isinstance(zasoby, list):
        return url_zip, nazwa_zip, rozmiar_zip, url_sha256

    for zasob in zasoby:
        if not isinstance(zasob, dict):
            continue
        nazwa = (zasob.get("name") or "").strip()
        url = (zasob.get("browser_download_url") or "").strip()
        if not nazwa or not url:
            continue
        low = nazwa.lower()
        if low.endswith(".zip"):
            if url_zip is None or "portable" in low:
                url_zip = url
                nazwa_zip = nazwa
                rozmiar = zasob.get("size")
                rozmiar_zip = int(rozmiar) if isinstance(rozmiar, int) and rozmiar > 0 else None
        elif low == "sha256sums.txt" or ("sha256" in low and low.endswith(".txt")):
            url_sha256 = url

    return url_zip, nazwa_zip, rozmiar_zip, url_sha256


def sprawdz_aktualizacje_github(aktualna_wersja=WERSJA_APLIKACJI, timeout=5.0):
    """Sprawdza w tle na GitHubie, czy istnieje nowszy tag/wydanie oraz zasoby portable."""
    wynik = {
        "dostepna": False,
        "aktualna_wersja": aktualna_wersja,
        "nowa_wersja": None,
        "url_pobrania": URL_GITHUB_RELEASES,
        "url_zip": None,
        "nazwa_zip": None,
        "rozmiar_zip": None,
        "url_sha256": None,
        "blad": None,
    }
    try:
        try:
            dane = _pobierz_json_github(URL_GITHUB_API_LATEST, timeout=timeout)
            tag = (dane.get("tag_name") or "").strip() if isinstance(dane, dict) else ""
            if tag:
                url = dane.get("html_url") or f"{URL_GITHUB_RELEASES}/tag/{tag}"
                url_zip, nazwa_zip, rozmiar_zip, url_sha256 = _wybierz_zasoby_wydania(dane)
                wynik["nowa_wersja"] = tag
                wynik["url_pobrania"] = url
                wynik["url_zip"] = url_zip
                wynik["nazwa_zip"] = nazwa_zip
                wynik["rozmiar_zip"] = rozmiar_zip
                wynik["url_sha256"] = url_sha256
                wynik["dostepna"] = czy_nowsza_wersja(tag, aktualna_wersja)
                return wynik
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise

        # Fallback: gdy opublikowano sam tag bez opublikowanego GitHub Release (404 dla /releases/latest)
        tagi = _pobierz_json_github(URL_GITHUB_API_TAGS, timeout=timeout)
        if isinstance(tagi, list):
            najnowszy_tag = None
            najnowsza_krotka = None
            for wpis in tagi:
                nazwa_tagu = (wpis.get("name") or "").strip() if isinstance(wpis, dict) else ""
                krotka = parsuj_wersje(nazwa_tagu)
                if krotka is not None and (najnowsza_krotka is None or krotka > najnowsza_krotka):
                    najnowsza_krotka = krotka
                    najnowszy_tag = nazwa_tagu
            if najnowszy_tag:
                wynik["nowa_wersja"] = najnowszy_tag
                wynik["url_pobrania"] = f"{URL_GITHUB_RELEASES}/tag/{najnowszy_tag}"
                wynik["dostepna"] = czy_nowsza_wersja(najnowszy_tag, aktualna_wersja)
        return wynik
    except Exception as e:
        wynik["blad"] = str(e)
        return wynik


_WZORZEC_SHA256 = re.compile(r"\b([0-9a-fA-F]{64})\b")


def parsuj_sha256sums(tresc, nazwa_pliku=None):
    """Wyciąga 64-znakową sumę SHA-256 dla wskazanego pliku z treści SHA256SUMS.txt."""
    if not tresc:
        return None
    pierwszy_hash = None
    cel = os.path.basename(nazwa_pliku).lower() if nazwa_pliku else None
    for linia in tresc.splitlines():
        dopas = _WZORZEC_SHA256.search(linia)
        if not dopas:
            continue
        suma = dopas.group(1).lower()
        if pierwszy_hash is None:
            pierwszy_hash = suma
        if cel and cel in linia.lower():
            return suma
    return pierwszy_hash


def _wykryj_wspolny_prefiks_zip(wpisy):
    """Wykrywa pojedynczy folder nadrzędny w archiwum ZIP (np. 'Ekstraktor_podcastow/')."""
    korzenie = set()
    for info in wpisy:
        sc = info.filename.replace("\\", "/").strip("/")
        if not sc:
            continue
        korzenie.add(sc.split("/", 1)[0])
    if len(korzenie) == 1:
        jedyny = next(iter(korzenie))
        if jedyny in (".", "..") or ":" in jedyny:
            return ""
        if any("/" in info.filename.replace("\\", "/").strip("/") for info in wpisy):
            return jedyny + "/"
    return ""


def _czy_bezpieczny_url_aktualizacji(url):
    """Sprawdza, czy adres aktualizacji używa HTTPS i pochodzi z domeny GitHuba."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return (
        host == "github.com"
        or host.endswith(".github.com")
        or host == "githubusercontent.com"
        or host.endswith(".githubusercontent.com")
    )


def _rozpakuj_paczke_aktualizacji(sciezka_zip, katalog_docelowy, pomin_dane_uzytkownika=True, czy_przerwano_fn=None):
    """Bezpiecznie rozpakowuje archiwum portable ZIP z ochroną zip-slip i pominięciem danych użytkownika."""
    docelowy_abs = os.path.abspath(katalog_docelowy)

    with zipfile.ZipFile(sciezka_zip, "r") as zf:
        wpisy = zf.infolist()
        if not wpisy:
            raise ValueError("Pobrane archiwum aktualizacji jest puste.")
        prefiks = _wykryj_wspolny_prefiks_zip(wpisy)

        # Najpierw zweryfikuj wszystkie ścieżki zanim usuniemy ewentualny poprzedni katalog staging
        plan = []
        for info in wpisy:
            oryg = info.filename.replace("\\", "/")
            if oryg.startswith("/") or any(c == ".." or ":" in c for c in oryg.split("/")):
                raise ValueError(f"Niebezpieczna ścieżka w archiwum: {info.filename}")

            rel = oryg
            if prefiks and rel.startswith(prefiks):
                rel = rel[len(prefiks):]
            rel = rel.lstrip("/")
            if not rel:
                continue

            czesci = [c for c in rel.split("/") if c and c != "."]
            if not czesci:
                continue

            if pomin_dane_uzytkownika and czesci[0] in ELEMENTY_UZYTKOWNIKA:
                continue

            cel = os.path.abspath(os.path.join(docelowy_abs, *czesci))
            if os.path.commonpath([docelowy_abs, cel]) != docelowy_abs:
                raise ValueError(f"Ścieżka poza katalogiem docelowym: {info.filename}")
            plan.append((info, cel))

        if os.path.isdir(docelowy_abs):
            shutil.rmtree(docelowy_abs)
        os.makedirs(docelowy_abs, exist_ok=True)

        for info, cel in plan:
            if czy_przerwano_fn is not None and czy_przerwano_fn():
                raise AnalizaPrzerwana("Przerwano rozpakowywanie aktualizacji.")
            if info.is_dir():
                os.makedirs(cel, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(cel), exist_ok=True)
                with zf.open(info, "r") as src, open(cel, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def _pobierz_plik_ze_strumienia(
    url_zip, sciezka_part, naglowki, rozmiar_oczekiwany, postep, przerwano, timeout
):
    """Pobiera archiwum aktualizacji strumieniowo na dysk i zwraca jego sumę SHA-256 (hex)."""
    sha256 = hashlib.sha256()
    req = urllib.request.Request(url_zip, headers=naglowki)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        nagl_dl = resp.headers.get("Content-Length")
        calkowity = int(nagl_dl) if (nagl_dl and nagl_dl.isdigit()) else (rozmiar_oczekiwany or 0)
        pobrane = 0
        postep(0, calkowity)

        with open(sciezka_part, "wb") as wyj:
            while True:
                if przerwano():
                    raise AnalizaPrzerwana("Pobieranie aktualizacji zostało przerwane.")
                porcja = resp.read(65536)
                if not porcja:
                    break
                wyj.write(porcja)
                sha256.update(porcja)
                pobrane += len(porcja)
                postep(pobrane, calkowity)

    if przerwano():
        raise AnalizaPrzerwana("Pobieranie aktualizacji zostało przerwane.")
    return sha256.hexdigest().lower()


def _zweryfikuj_sha256_z_url(url_sha256, nazwa_zip, obliczony_hash, naglowki):
    """Pobiera SHA256SUMS.txt i sprawdza zgodność sumy kontrolnej pobranej paczki."""
    req_sha = urllib.request.Request(url_sha256, headers=naglowki)
    with urllib.request.urlopen(req_sha, timeout=15.0) as resp_sha:
        tresc_sha = resp_sha.read().decode("utf-8", errors="replace")
    oczekiwany_hash = parsuj_sha256sums(tresc_sha, nazwa_zip)
    if not oczekiwany_hash:
        raise ValueError(
            "Nie udało się odczytać poprawnej sumy kontrolnej z pliku SHA256SUMS.txt.\n"
            "Pobrany plik został usunięty ze względów bezpieczeństwa."
        )
    if obliczony_hash != oczekiwany_hash:
        raise ValueError(
            "Suma kontrolna SHA-256 pobranego archiwum nie zgadza się z SHA256SUMS.txt.\n"
            "Pobrany plik został usunięty ze względów bezpieczeństwa."
        )


def pobierz_i_rozpakuj_aktualizacje(
    url_zip,
    nazwa_zip,
    url_sha256,
    katalog_docelowy,
    czy_in_place=True,
    rozmiar_oczekiwany=None,
    postep_fn=None,
    status_fn=None,
    czy_przerwano_fn=None,
    timeout=30.0,
):
    """Pobiera archiwum aktualizacji z GitHuba, weryfikuje SHA-256 i rozpakowuje do katalogu docelowego."""
    if not _czy_bezpieczny_url_aktualizacji(url_zip):
        raise ValueError("Nieprawidłowy adres URL paczki aktualizacji.")
    if url_sha256 and not _czy_bezpieczny_url_aktualizacji(url_sha256):
        raise ValueError("Nieprawidłowy adres URL pliku SHA256SUMS.txt.")

    postep = postep_fn or (lambda _p, _t: None)
    status = status_fn or (lambda _s: None)
    przerwano = czy_przerwano_fn or (lambda: False)

    katalog_nadrzedny = os.path.dirname(os.path.abspath(katalog_docelowy))
    os.makedirs(katalog_nadrzedny, exist_ok=True)
    sciezka_part = os.path.join(katalog_nadrzedny, "_update_download.zip.part")
    naglowki = {"User-Agent": f"Ekstraktor-podcastow/{WERSJA_APLIKACJI}"}
    rozpoczeto_rozpakowanie = False

    try:
        status("Łączenie z GitHubem...")
        obliczony_hash = _pobierz_plik_ze_strumienia(
            url_zip, sciezka_part, naglowki, rozmiar_oczekiwany, postep, przerwano, timeout
        )

        zweryfikowano_sha = False
        if url_sha256:
            status("Weryfikowanie sumy kontrolnej SHA-256...")
            _zweryfikuj_sha256_z_url(url_sha256, nazwa_zip, obliczony_hash, naglowki)
            zweryfikowano_sha = True

        status("Rozpakowywanie nowej wersji...")
        rozpoczeto_rozpakowanie = True
        _rozpakuj_paczke_aktualizacji(
            sciezka_part,
            katalog_docelowy,
            pomin_dane_uzytkownika=czy_in_place,
            czy_przerwano_fn=przerwano,
        )

        sciezka_exe = os.path.join(katalog_docelowy, NAZWA_EXE_APLIKACJI)
        if not os.path.isfile(sciezka_exe):
            raise ValueError(
                f"W rozpakowanej paczce nie znaleziono pliku {NAZWA_EXE_APLIKACJI}."
            )

        return {
            "katalog_nowej_wersji": os.path.abspath(katalog_docelowy),
            "sciezka_exe": os.path.abspath(sciezka_exe),
            "czy_in_place": bool(czy_in_place),
            "zweryfikowano_sha256": zweryfikowano_sha,
        }
    except Exception:
        if rozpoczeto_rozpakowanie and os.path.isdir(katalog_docelowy) and czy_in_place:
            try:
                shutil.rmtree(katalog_docelowy)
            except OSError:
                pass
        raise
    finally:
        if os.path.isfile(sciezka_part):
            try:
                os.remove(sciezka_part)
            except OSError:
                pass


_WZORCE_DATY_W_NAZWIE = (
    # YYYY-MM-DD, YYYY.MM.DD, YYYY_MM_DD
    (re.compile(r"(?<!\d)(20\d{2})[-._](0[1-9]|1[0-2])[-._](0[1-9]|[12]\d|3[01])(?!\d)"), "ymd"),
    # DD-MM-YYYY, DD.MM.YYYY, DD_MM_YYYY
    (re.compile(r"(?<!\d)(0[1-9]|[12]\d|3[01])[-._](0[1-9]|1[0-2])[-._](20\d{2})(?!\d)"), "dmy"),
    # YYYYMMDD
    (re.compile(r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)"), "ymd"),
    # DDMMYYYY
    (re.compile(r"(?<!\d)(0[1-9]|[12]\d|3[01])(0[1-9]|1[0-2])(20\d{2})(?!\d)"), "dmy"),
)


def wykryj_date_z_nazwy(tekst):
    """Próbuje odczytać poprawną datę kalendarzową z nazwy pliku (zwraca YYYY.MM.DD lub None)."""
    if not tekst:
        return None
    kandydaci = [os.path.basename(str(tekst).replace("\\", "/")), str(tekst)]
    for fragment in kandydaci:
        for wzorzec, uklad in _WZORCE_DATY_W_NAZWIE:
            for dopasowanie in wzorzec.finditer(fragment):
                g1, g2, g3 = (int(dopasowanie.group(1)), int(dopasowanie.group(2)), int(dopasowanie.group(3)))
                rok, miesiac, dzien = (g1, g2, g3) if uklad == "ymd" else (g3, g2, g1)
                try:
                    data = datetime(rok, miesiac, dzien)
                    return data.strftime("%Y.%m.%d")
                except ValueError:
                    continue
    return None


def ustal_date_pliku(zrodlo_info):
    """Wyznacza datę nagrania: najpierw z nazwy pliku lub archiwum ZIP, w razie braku z mtime."""
    z_nazwy = wykryj_date_z_nazwy(zrodlo_info.get("nazwa"))
    if z_nazwy:
        return z_nazwy, "nazwa"
    zip_zrodlo = zrodlo_info.get("zip_zrodlo")
    if zip_zrodlo:
        z_zipa = wykryj_date_z_nazwy(os.path.basename(zip_zrodlo))
        if z_zipa:
            return z_zipa, "zip"
    czas_modyfikacji = os.path.getmtime(zrodlo_info["sciezka"])
    return datetime.fromtimestamp(czas_modyfikacji).strftime("%Y.%m.%d"), "mtime"


def _data_modyfikacji_pliku(sciezka, opis_typu):
    nazwa_bazowa = os.path.basename(sciezka)
    try:
        return (
            datetime.fromtimestamp(os.path.getmtime(sciezka)).strftime("%Y.%m.%d"),
            f"data modyfikacji {opis_typu} ({nazwa_bazowa})",
        )
    except OSError:
        return None, None


def _wykryj_date_z_archiwum_zip(sciezka, nazwa_bazowa):
    try:
        with zipfile.ZipFile(sciezka, "r") as zf:
            wpisy = sorted(
                (info for info in zf.infolist() if _czy_wpis_audio_w_zip(info)),
                key=lambda info: info.filename.replace("\\", "/"),
            )
    except (zipfile.BadZipFile, OSError):
        wpisy = []

    if wpisy:
        pierwszy = wpisy[0]
        nazwa_wew = os.path.basename(pierwszy.filename.replace("\\", "/"))
        z_wew = wykryj_date_z_nazwy(pierwszy.filename)
        if z_wew:
            return z_wew, f"data z nazwy pliku w ZIP ({nazwa_wew})"
        z_zipa = wykryj_date_z_nazwy(nazwa_bazowa)
        if z_zipa:
            return z_zipa, f"data z nazwy archiwum ({nazwa_bazowa})"
        try:
            return (
                datetime(*pierwszy.date_time).strftime("%Y.%m.%d"),
                f"data modyfikacji pliku w ZIP ({nazwa_wew})",
            )
        except ValueError:
            pass

    z_zipa = wykryj_date_z_nazwy(nazwa_bazowa)
    if z_zipa:
        return z_zipa, f"data z nazwy archiwum ({nazwa_bazowa})"
    return _data_modyfikacji_pliku(sciezka, "archiwum")


def wykryj_date_z_pliku_bez_rozpakowywania(sciezka):
    """Szybko wyznacza datę audycji dla podglądu nazwy podcastu (bez wypakowywania ZIP)."""
    if not sciezka or not os.path.isfile(sciezka):
        return None, None

    nazwa_bazowa = os.path.basename(sciezka)
    if sciezka.lower().endswith(".zip"):
        return _wykryj_date_z_archiwum_zip(sciezka, nazwa_bazowa)

    z_nazwy = wykryj_date_z_nazwy(nazwa_bazowa)
    if z_nazwy:
        return z_nazwy, f"data z nazwy pliku ({nazwa_bazowa})"
    return _data_modyfikacji_pliku(sciezka, "pliku")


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


def unikalna_sciezka_wyjsciowa(folder_wy, data_pliku, sufiks, zajete_sciezki=None):
    zajete = zajete_sciezki if zajete_sciezki is not None else set()
    katalog_wy = rozwiaz_sciezke_folderu(folder_wy)
    podstawa = f"{data_pliku}{sufiks}"
    sciezka = os.path.join(katalog_wy, f"{podstawa}.mp3")
    abs_sciezka = os.path.abspath(sciezka)
    if abs_sciezka not in zajete and not os.path.exists(abs_sciezka):
        return sciezka

    licznik = 2
    while True:
        kandydat = os.path.join(katalog_wy, f"{podstawa}_{licznik}.mp3")
        abs_kandydat = os.path.abspath(kandydat)
        if abs_kandydat not in zajete and not os.path.exists(abs_kandydat):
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


def waliduj_pliki_wejsciowe(sciezki):
    """Filtruje i weryfikuje wybrane/upuszczone pliki wejściowe (audio oraz archiwa ZIP)."""
    poprawne = []
    bledy = []
    for sciezka in sciezki:
        pelna = os.path.abspath(sciezka)
        nazwa = os.path.basename(pelna)
        if not os.path.isfile(pelna):
            bledy.append(f"Nie znaleziono pliku: {nazwa}")
            continue
        if not pelna.lower().endswith(ROZSZERZENIA_WEJSCIOWE):
            bledy.append(f"Nieobsługiwany format: {nazwa}")
            continue
        if pelna.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(pelna, "r") as zf:
                    ma_audio = any(_czy_wpis_audio_w_zip(info) for info in zf.infolist())
                if not ma_audio:
                    bledy.append(f"Archiwum ZIP '{nazwa}' nie zawiera obsługiwanych plików audio.")
                    continue
            except zipfile.BadZipFile:
                bledy.append(f"Plik '{nazwa}' nie jest poprawnym archiwum ZIP.")
                continue
            except OSError as e:
                bledy.append(f"Nie można odczytać pliku '{nazwa}': {e}")
                continue
        poprawne.append(pelna)

    unikalne = sorted(dict.fromkeys(poprawne), key=lambda p: os.path.basename(p))
    return unikalne, bledy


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


# --- Generowanie projektów REAPER (.rpp) ---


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

    try:
        with zipfile.ZipFile(sciezka_zip, "r") as zf:
            info = zf.getinfo(nazwa_wpisu)
            if os.path.isfile(cel) and os.path.getsize(cel) == info.file_size:
                return os.path.abspath(cel)
            with zf.open(info, "r") as zrodlo, open(cel, "wb") as wyjscie:
                shutil.copyfileobj(zrodlo, wyjscie)
    except zipfile.BadZipFile as e:
        raise ValueError(
            f"Archiwum źródłowe '{os.path.basename(sciezka_zip)}' jest uszkodzone."
        ) from e
    except KeyError as e:
        raise FileNotFoundError(
            f"W archiwum '{os.path.basename(sciezka_zip)}' brakuje pliku '{nazwa_wpisu}'."
        ) from e

    return os.path.abspath(cel)


def _rozwiaz_zrodla_wejsc_reaper(wejscia, katalog_mediow_zip):
    """Rozwiązuje ścieżki oryginalnych nagrań źródłowych (wypakowując wpisy ZIP na żądanie)."""
    cache_zip = {}
    uzyte_nazwy_zip = set()
    rozwiazane = []

    for wejscie in wejscia:
        zip_zrodlo = wejscie.get("zip_zrodlo")
        zip_wpis = wejscie.get("zip_wpis")
        if zip_zrodlo and zip_wpis:
            klucz = (os.path.abspath(zip_zrodlo), zip_wpis)
            if klucz not in cache_zip:
                cache_zip[klucz] = _wypakuj_pojedynczy_wpis_zip(
                    zip_zrodlo, zip_wpis, katalog_mediow_zip, uzyte_nazwy_zip
                )
            sciezka_media = cache_zip[klucz]
        else:
            sciezka_media = wejscie.get("sciezka_zrodlowa")
            if not sciezka_media or not os.path.isfile(sciezka_media):
                raise FileNotFoundError(
                    f"Nie znaleziono oryginalnego pliku źródłowego:\n{sciezka_media}"
                )
            sciezka_media = os.path.abspath(sciezka_media)

        rozwiazane.append((wejscie, sciezka_media))
    return rozwiazane


def _zbuduj_naglowek_projektu_reaper(sciezka_wyjsciowa, nazwa_projektu, sample_rate):
    znaczek_czasu = int(time.time())
    return [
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


def _zbuduj_sciezke_projektu_reaper(nazwa_projektu, track_guid):
    return [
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


def _zbuduj_item_wejscia_reaper(idx, wejscie, sciezka_media):
    nazwa_pliku = os.path.basename(wejscie["nazwa_zrodla"].replace("\\", "/"))
    start_sek = wejscie["start_sek"]
    dlugosc_sek = wejscie["dlugosc_sek"]
    stop_sek = start_sek + dlugosc_sek
    fade_sek = wejscie.get("fade_sek", 0.0)
    etykieta_itemu = (
        f"Wejście {idx} - {nazwa_pliku} "
        f"({_formatuj_czas_mmss(start_sek)} - {_formatuj_czas_mmss(stop_sek)})"
    )
    typ_zrodla = _rpp_typ_zrodla(sciezka_media)

    return [
        "    <ITEM",
        f"      POSITION {wejscie['pozycja_sek']:.6f}",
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


def utworz_projekt_reaper(projekt):
    """Generuje plik projektu REAPER (.rpp) odwołujący się do oryginalnych nagrań źródłowych."""
    sciezka_wyjsciowa = projekt["sciezka_wyjsciowa"]
    wejscia = projekt.get("wycinki") or []
    if not wejscia:
        raise ValueError("Brak danych czasowych wycinków do wygenerowania projektu REAPER.")

    baza_sciezki = os.path.splitext(sciezka_wyjsciowa)[0]
    sciezka_rpp = baza_sciezki + ".rpp"
    nazwa_projektu = os.path.basename(baza_sciezki)
    rozwiazane = _rozwiaz_zrodla_wejsc_reaper(wejscia, baza_sciezki + "_zrodla")

    sample_rate = wejscia[0].get("sample_rate") or 44100
    linie = _zbuduj_naglowek_projektu_reaper(sciezka_wyjsciowa, nazwa_projektu, sample_rate)

    for idx, (wejscie, _sciezka_media) in enumerate(rozwiazane, start=1):
        nazwa_pliku = os.path.basename(wejscie["nazwa_zrodla"].replace("\\", "/"))
        start_opis = _formatuj_czas_mmss(wejscie["start_sek"])
        etykieta_markera = f"Wejście {idx} - {nazwa_pliku} ({start_opis})"
        linie.append(
            f"  MARKER {idx} {wejscie['pozycja_sek']:.6f} {_rpp_cytuj(etykieta_markera)} 0 0 1 B {_rpp_guid()} 0"
        )

    linie.extend(_zbuduj_sciezke_projektu_reaper(nazwa_projektu, _rpp_guid()))
    for idx, (wejscie, sciezka_media) in enumerate(rozwiazane, start=1):
        linie.extend(_zbuduj_item_wejscia_reaper(idx, wejscie, sciezka_media))
    linie.extend(["  >", ">", ""])

    with open(sciezka_rpp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linie))

    return sciezka_rpp


# --- Rdzeń przetwarzania audio (niezależny od GUI) ---


class AnalizaPrzerwana(Exception):
    """Wyjątek podnoszony, gdy użytkownik przerwie trwającą analizę."""


class SilnikAudio:
    """Silnik analizy i ekstrakcji mowy z nagrań audio oraz archiwów ZIP."""

    def __init__(self):
        self.seg = None
        self._cache_bedow = {}
        self._fn_infer_vad = None
        self._fn_infer_vad_model = None

    @staticmethod
    def _sprawdz_przerwanie(czy_przerwano_fn):
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")

    def zapewnij_segmenter(self, loguj_fn=None, status_fn=None):
        if self.seg is None:
            if status_fn is not None:
                status_fn("Ładowanie modelu AI (inaSpeechSegmenter)...")
            if loguj_fn is not None:
                loguj_fn("Ładowanie modelu inaSpeechSegmenter...")
            self.seg = Segmenter(detect_gender=False, batch_size=BATCH_SIZE_SEGMENTERA)

    def _pobierz_fn_infer_vad(self, vad):
        """Zwraca skompilowaną funkcję grafową @tf.function dla modelu VAD (bez ponownego trasowania)."""
        if self._fn_infer_vad is not None and self._fn_infer_vad_model is vad.nn:
            return self._fn_infer_vad

        import tensorflow as tf

        nmel = int(getattr(vad, "nmel", 21))

        @tf.function(
            input_signature=[tf.TensorSpec(shape=[None, 68, nmel, 1], dtype=tf.float32)],
            reduce_retracing=True,
        )
        def _infer(tensor_wej):
            return vad.nn(tensor_wej, training=False)

        self._fn_infer_vad = _infer
        self._fn_infer_vad_model = vad.nn
        return _infer

    def pobierz_wzorzec_beda(self, sciezka_bedu, uzyj_side, loguj_fn=None, status_fn=None):
        """Wczytuje i buforuje wzorzec CQT/FFT beda w pamięci między analizami."""
        abs_sc = os.path.abspath(sciezka_bedu)
        try:
            st = os.stat(abs_sc)
            klucz = (abs_sc, st.st_mtime_ns, st.st_size, bool(uzyj_side))
        except OSError:
            klucz = (abs_sc, 0, 0, bool(uzyj_side))

        wzorzec = self._cache_bedow.get(klucz)
        if wzorzec is not None:
            if loguj_fn is not None:
                loguj_fn(
                    f"Użyto zapamiętanego wzorca beda: {os.path.basename(sciezka_bedu)} (Side={uzyj_side})."
                )
            return wzorzec

        if status_fn is not None:
            status_fn(f"Analizowanie beda: {os.path.basename(sciezka_bedu)}...")
        if loguj_fn is not None:
            loguj_fn(f"Analizowanie beda: {os.path.basename(sciezka_bedu)} (Side={uzyj_side})...")
        probki_bed, sr_bed = _wczytaj_audio_pcm(abs_sc)
        y_bed_mid = _wyciagnij_sygnal_z_pcm(probki_bed, sr_bed, sr_cel=SR, side=False)
        if probki_bed.shape[1] >= 2:
            y_bed_side = _wyciagnij_sygnal_z_pcm(probki_bed, sr_bed, sr_cel=SR, side=True)
            # _wyciagnij_wycinek_mid_side skaluje Side przez 0.5*(L-R), więc zachowujemy identyczną skalę
            y_bed_side_ms = y_bed_side * np.float32(0.5)
        else:
            y_bed_side = None
            y_bed_side_ms = None
        y_podklad = y_bed_side if (uzyj_side and y_bed_side is not None) else y_bed_mid
        wzorzec = przygotuj_wzorzec_beda(
            y_podklad, sr=SR, y_podklad_mid=y_bed_mid, y_podklad_side=y_bed_side_ms
        )
        self._cache_bedow[klucz] = wzorzec
        return wzorzec

    @staticmethod
    def _wybierz_okna_do_oceny_vad(lseg, inlabel, n_total, n_raw, lpad, stride):
        segmenty_info = []
        indeksy_do_oceny = []
        for lab, start, stop in lseg:
            if lab != inlabel:
                segmenty_info.append((lab, start, stop, None, 0))
                continue
            start_c = max(0, min(start, n_total))
            stop_c = max(start_c, min(stop, n_total))
            dl = stop_c - start_c
            if dl == 0:
                segmenty_info.append((lab, start, stop, np.empty(0, dtype=np.int64), 0))
                continue
            lok_idx = np.arange(0, dl, stride, dtype=np.int64)
            if lok_idx[-1] != dl - 1:
                lok_idx = np.append(lok_idx, dl - 1)
            indeksy_do_oceny.append(np.clip((start_c + lok_idx) - lpad, 0, n_raw - 1))
            segmenty_info.append((lab, start, stop, lok_idx, dl))
        return segmenty_info, indeksy_do_oceny

    def _ocen_okna_vad_paczkami(self, raw_view, indeksy_do_oceny, vad, czy_przerwano_fn):
        liczba_klas = len(vad.outlabels)
        if not indeksy_do_oceny:
            return np.empty((0, liczba_klas), dtype=np.float32)

        wszystkie_raw = np.concatenate(indeksy_do_oceny)
        n_eval = len(wszystkie_raw)
        rozmiar_paczki = max(64, int(getattr(vad, "batch_size", BATCH_SIZE_SEGMENTERA)))
        infer_fn = self._pobierz_fn_infer_vad(vad)
        wyniki_eval = np.empty((n_eval, liczba_klas), dtype=np.float32)

        for idx in range(0, n_eval, rozmiar_paczki):
            self._sprawdz_przerwanie(czy_przerwano_fn)
            p = raw_view[wszystkie_raw[idx : idx + rozmiar_paczki]].astype(np.float32, copy=True)
            plaskie = p.reshape(len(p), -1)
            sr = np.mean(plaskie, axis=1, keepdims=True)
            odch = np.std(plaskie, axis=1, keepdims=True)
            with np.errstate(divide="ignore", invalid="ignore"):
                plaskie -= sr
                plaskie /= odch
            poprawne = np.all(np.isfinite(plaskie), axis=1)
            if not np.all(poprawne):
                p[~poprawne] = 0.0
            pred = infer_fn(p[:, :, :, np.newaxis]).numpy()
            if not np.all(poprawne):
                pred[~poprawne] = 0.5
            wyniki_eval[idx : idx + len(p)] = pred
        return wyniki_eval

    def _dekoduj_viterbi_z_interpolacja(self, segmenty_info, wyniki_eval, vad, stride, czy_przerwano_fn):
        liczba_klas = len(vad.outlabels)
        macierz_przejsc = _ina_segmenter.diag_trans_exp(vad.viterbi_arg, liczba_klas)
        ret = []
        offset = 0
        for lab, start, stop, lok_idx, dl in segmenty_info:
            self._sprawdz_przerwanie(czy_przerwano_fn)
            if lab != vad.inlabel:
                ret.append((lab, start, stop))
                continue
            k = len(lok_idx)
            r_sub = wyniki_eval[offset : offset + k]
            offset += k
            if dl == 0:
                continue
            if stride == 1 or k == dl:
                r = r_sub
            else:
                x_full = np.arange(dl, dtype=np.float32)
                x_sub = lok_idx.astype(np.float32)
                r = np.empty((dl, liczba_klas), dtype=np.float32)
                for c in range(liczba_klas):
                    r[:, c] = np.interp(x_full, x_sub, r_sub[:, c])
            with warnings.catch_warnings():
                warnings.filterwarnings(
                    "ignore", message="divide by zero encountered in log", category=RuntimeWarning
                )
                pred = _ina_segmenter.viterbi_decoding(
                    np.log(np.maximum(r, 1e-12)), macierz_przejsc
                )
            for lab2, start2, stop2 in _ina_segmenter._binidx2seglist(pred):
                ret.append((vad.outlabels[int(lab2)], start2 + start, stop2 + start))
        return [(lab, start * 0.02, stop * 0.02) for lab, start, stop in ret]

    def _segmentuj_z_cech(self, mspec, loge, difflen, czy_przerwano_fn=None, stride=STRIDE_SEGMENTERA):
        """Szybka segmentacja AI: widok okien bez kopiowania, skompilowany graf @tf.function i krok 80 ms."""
        self._sprawdz_przerwanie(czy_przerwano_fn)
        if mspec is None or loge is None or len(loge) == 0 or not np.any(np.isfinite(loge)):
            return []
        vad = getattr(self.seg, "vad", None)
        if vad is None or getattr(self.seg, "detect_gender", False):
            return self.seg.segment_feats(mspec, loge, difflen, 0)

        lseg = [
            ("noEnergy" if lab == 0 else "energy", start, stop)
            for lab, start, stop in _ina_segmenter._binidx2seglist(
                _ina_segmenter._energy_activity(loge, self.seg.energy_ratio)[::2]
            )
        ]

        mspec_vad = np.ascontiguousarray(mspec[:, : vad.nmel] if vad.nmel < 24 else mspec)
        w, base_step = 68, 2
        n_frames, h = mspec_vad.shape
        if n_frames < w:
            return []
        n_raw = ((n_frames - w) // base_step) + 1
        lpad = w // (2 * base_step)
        rpad = w // (2 * base_step) - 1 + (n_frames % 2)
        n_total = lpad + n_raw + rpad - (int(difflen / 2) if difflen > 0 else 0)

        raw_view = _ina_segmenter.vaw(mspec_vad, (w, h), step=base_step).reshape(n_raw, w, h)
        stride = max(1, int(stride))
        segmenty_info, indeksy_do_oceny = self._wybierz_okna_do_oceny_vad(
            lseg, vad.inlabel, n_total, n_raw, lpad, stride
        )
        wyniki_eval = self._ocen_okna_vad_paczkami(
            raw_view, indeksy_do_oceny, vad, czy_przerwano_fn
        )
        return self._dekoduj_viterbi_z_interpolacja(
            segmenty_info, wyniki_eval, vad, stride, czy_przerwano_fn
        )

    @staticmethod
    def _przygotuj_plik_roboczy(
        zrodlo_info, tryb_bez_beda=True, uzyj_side=True, czy_przerwano_fn=None
    ):
        """Dekoduje plik raz do PCM int16 i liczy cechy wejściowe dla wybranego trybu analizy."""
        if czy_przerwano_fn is not None and czy_przerwano_fn():
            raise AnalizaPrzerwana("Analiza została przerwana przez użytkownika.")
        probki_int16, sr_zrodlo = _wczytaj_audio_pcm(zrodlo_info["sciezka"])
        if tryb_bez_beda:
            mspec, loge, difflen = _oblicz_cechy_segmentera_z_pcm(
                probki_int16, sr_zrodlo, czy_przerwano_fn=czy_przerwano_fn
            )
            return ("bez_beda", probki_int16, sr_zrodlo, mspec, loge, difflen)
        y_skan = _wyciagnij_sygnal_z_pcm(
            probki_int16, sr_zrodlo, sr_cel=SR_SKAN_BEDA, side=uzyj_side, czy_przerwano_fn=czy_przerwano_fn
        )
        return ("z_bedem", probki_int16, sr_zrodlo, y_skan)

    def _analizuj_plik_bez_beda(
        self, segmentation, probki_int16, sr_zrodlo, prog, uzyj_side, loguj_fn, czy_przerwano_fn=None
    ):
        czy_stereo = probki_int16.shape[1] >= 2
        uzyj_stereo = uzyj_side and czy_stereo
        dopasowane = []

        for label, start, stop in segmentation:
            self._sprawdz_przerwanie(czy_przerwano_fn)
            if label != "speech" or (stop - start) < MIN_DLUGOSC_BEZ_BEDA_SEK:
                continue

            frag_mid, frag_side, _ = _wyciagnij_wycinek_mid_side(
                probki_int16, sr_zrodlo, start, stop, sr_cel=SR
            )
            pasuje, wynik = ocen_mowe_bez_beda(
                frag_mid, frag_side, sr=SR, uzyj_side=uzyj_stereo, prog=prog
            )
            loguj_fn(f"    {start:.1f}s - {stop:.1f}s | mowa: {wynik:.2f} | zapis: {pasuje}")
            if pasuje:
                dopasowane.append((start, stop, 0.0))

        return dopasowane

    def _dolacz_dopasowane_wycinki(
        self,
        fragmenty_pcm,
        stan_wyjscia,
        wycinki_reaper,
        zrodlo_info,
        probki_int16,
        sr_zrodlo,
        dopasowane,
        scalaj_przerwy,
        tryb_bez_beda,
        dlugosc_beda_sek,
        loguj_fn,
    ):
        if not dopasowane:
            return

        if scalaj_przerwy:
            if tryb_bez_beda:
                przedzialy = scal_fragmenty_bez_beda(dopasowane)
            else:
                przedzialy = scal_fragmenty_na_bedzie(dopasowane, dlugosc_beda_sek)
            if len(przedzialy) < len(dopasowane):
                loguj_fn(
                    f"    Scalono {len(dopasowane)} fragmentów w {len(przedzialy)} płynnych wejść."
                )
        else:
            przedzialy = [(s, e) for s, e, _ in dopasowane]

        dlugosc_audio_ms = int(round(len(probki_int16) * 1000.0 / sr_zrodlo)) if sr_zrodlo > 0 else 0
        margines_sek = MARGINES_KRAWEDZI_SEK if scalaj_przerwy else 0.0
        poprz_stop_ms = 0

        for start_s, stop_s in przedzialy:
            start_ms = max(poprz_stop_ms, int((start_s - margines_sek) * 1000))
            stop_ms = min(dlugosc_audio_ms, int((stop_s + margines_sek) * 1000))
            if stop_ms <= start_ms:
                continue

            if stan_wyjscia["sr"] is None:
                stan_wyjscia["sr"] = int(sr_zrodlo)
                stan_wyjscia["kanaly"] = int(probki_int16.shape[1])
                n_cisza = int(round(ODSTEP_CISZY_MS * stan_wyjscia["sr"] / 1000.0))
                stan_wyjscia["cisza_probki"] = n_cisza
                stan_wyjscia["cisza_bytes"] = bytes(n_cisza * stan_wyjscia["kanaly"] * 2)

            sr_cel = stan_wyjscia["sr"]
            kanaly_cel = stan_wyjscia["kanaly"]
            klip_bytes, ma_fade = _wytnij_klip_pcm(
                probki_int16, sr_zrodlo, start_ms, stop_ms, sr_cel, kanaly_cel, FADE_KRAWEDZI_MS
            )
            if not klip_bytes:
                continue

            if fragmenty_pcm:
                fragmenty_pcm.append(stan_wyjscia["cisza_bytes"])
                stan_wyjscia["probki"] += stan_wyjscia["cisza_probki"]

            pozycja_na_osi_sek = stan_wyjscia["probki"] / float(sr_cel)
            fragmenty_pcm.append(klip_bytes)
            n_klip_probek = len(klip_bytes) // (kanaly_cel * 2)
            stan_wyjscia["probki"] += n_klip_probek

            wycinki_reaper.append(
                {
                    "pozycja_sek": pozycja_na_osi_sek,
                    "start_sek": start_ms / 1000.0,
                    "dlugosc_sek": (stop_ms - start_ms) / 1000.0,
                    "fade_sek": (FADE_KRAWEDZI_MS / 1000.0) if ma_fade else 0.0,
                    "sciezka_zrodlowa": zrodlo_info["sciezka"]
                    if zrodlo_info["zip_zrodlo"] is None
                    else None,
                    "nazwa_zrodla": zrodlo_info["nazwa"],
                    "zip_zrodlo": zrodlo_info["zip_zrodlo"],
                    "zip_wpis": zrodlo_info["zip_wpis"],
                    "sample_rate": sr_cel,
                }
            )
            poprz_stop_ms = stop_ms

    @staticmethod
    def _normalizuj_liste_nagran_zrodlowych(pliki_audio):
        if pliki_audio and isinstance(pliki_audio[0], dict):
            return list(pliki_audio)
        if pliki_audio and isinstance(pliki_audio[0], tuple):
            return [
                {"sciezka": sciezka, "nazwa": nazwa, "zip_zrodlo": None, "zip_wpis": None}
                for sciezka, nazwa in pliki_audio
            ]
        posortowane = sorted(pliki_audio, key=lambda p: os.path.basename(p))
        return [
            {
                "sciezka": os.path.abspath(p),
                "nazwa": os.path.basename(p),
                "zip_zrodlo": None,
                "zip_wpis": None,
            }
            for p in posortowane
        ]

    def _analizuj_plik_z_bedem_bezposrednio(
        self,
        y_skan,
        probki_int16,
        sr_zrodlo,
        wzorzec_beda,
        prog,
        uzyj_side,
        scalaj_przerwy,
        loguj_fn,
        czy_przerwano_fn=None,
    ):
        """Tryb z bedem (Bed-First): najpierw wykrywa regiony z bedem, potem przycina czysty bed bez głosu."""
        kandydaci = _skanuj_kandydatow_beda(
            y_skan, wzorzec_beda, prog=prog, czy_przerwano_fn=czy_przerwano_fn
        )
        doprecyzowane = []
        for rs, re in kandydaci:
            self._sprawdz_przerwanie(czy_przerwano_fn)
            wynik_kraw = _doprecyzuj_krawedzie_beda(
                probki_int16,
                sr_zrodlo,
                rs,
                re,
                wzorzec_beda,
                prog=prog,
                uzyj_side=uzyj_side,
                czy_przerwano_fn=czy_przerwano_fn,
            )
            if wynik_kraw is not None:
                doprecyzowane.append(wynik_kraw)

        dopasowane = []
        for bed_s, bed_e, najlepszy, okna_ok in _scal_nachodzace_regiony_beda(doprecyzowane):
            self._sprawdz_przerwanie(czy_przerwano_fn)
            fragmenty_glosu = _wykryj_glos_w_regionie_beda(
                probki_int16,
                sr_zrodlo,
                bed_s,
                bed_e,
                okna_ok,
                wzorzec_beda,
                uzyj_side=uzyj_side,
                scalaj_przerwy=scalaj_przerwy,
            )
            if not fragmenty_glosu:
                loguj_fn(
                    f"    {bed_s:.1f}s - {bed_e:.1f}s | podobieństwo: {najlepszy:.2f} | "
                    f"pominięto (sam bed bez głosu prowadzącego)"
                )
                continue
            for s_abs, e_abs, poz_start in fragmenty_glosu:
                loguj_fn(
                    f"    {s_abs:.1f}s - {e_abs:.1f}s | podobieństwo: {najlepszy:.2f} | zapis: True"
                )
                dopasowane.append((s_abs, e_abs, poz_start))
        return dopasowane

    def _przetworz_nagranie_zrodlowe(
        self,
        idx,
        liczba_nagran,
        zrodlo_info,
        dane_nagrania,
        wzorzec_beda,
        prog,
        uzyj_side,
        scalaj_przerwy,
        fragmenty_pcm,
        stan_wyjscia,
        wycinki_reaper,
        loguj,
        status_fn,
        po_pliku,
        czy_przerwano_fn,
    ):
        tryb_bez_beda = wzorzec_beda is None
        dlugosc_beda_sek = 0.0 if tryb_bez_beda else wzorzec_beda["dlugosc_sek"]

        self._sprawdz_przerwanie(czy_przerwano_fn)
        if status_fn is not None:
            status_fn(
                f"Analizowanie ({idx}/{liczba_nagran}): {os.path.basename(zrodlo_info['nazwa'])}"
            )
        loguj(f"  Plik: {zrodlo_info['nazwa']}")

        if tryb_bez_beda:
            _tag, probki_int16, sr_zrodlo, mspec, loge, difflen = dane_nagrania
            segmentation = self._segmentuj_z_cech(
                mspec, loge, difflen, czy_przerwano_fn=czy_przerwano_fn
            )
            self._sprawdz_przerwanie(czy_przerwano_fn)
            if not any(lab == "speech" for lab, _, _ in segmentation):
                dopasowane = []
            else:
                dopasowane = self._analizuj_plik_bez_beda(
                    segmentation, probki_int16, sr_zrodlo, prog, uzyj_side, loguj, czy_przerwano_fn
                )
        else:
            _tag, probki_int16, sr_zrodlo, y_skan = dane_nagrania
            dopasowane = self._analizuj_plik_z_bedem_bezposrednio(
                y_skan,
                probki_int16,
                sr_zrodlo,
                wzorzec_beda,
                prog,
                uzyj_side,
                scalaj_przerwy,
                loguj,
                czy_przerwano_fn,
            )

        self._sprawdz_przerwanie(czy_przerwano_fn)
        self._dolacz_dopasowane_wycinki(
            fragmenty_pcm,
            stan_wyjscia,
            wycinki_reaper,
            zrodlo_info,
            probki_int16,
            sr_zrodlo,
            dopasowane,
            scalaj_przerwy,
            tryb_bez_beda,
            dlugosc_beda_sek,
            loguj,
        )
        if po_pliku is not None:
            po_pliku()

    def przetworz_zestaw_plikow(
        self,
        pliki_audio,
        wzorzec_beda,
        prog,
        uzyj_side,
        scalaj_przerwy=True,
        loguj_fn=None,
        status_fn=None,
        po_pliku=None,
        czy_przerwano_fn=None,
    ):
        loguj = loguj_fn or (lambda _msg: None)
        nagrania = self._normalizuj_liste_nagran_zrodlowych(pliki_audio)

        data_pliku, zrodlo_daty = ustal_date_pliku(nagrania[0])
        if zrodlo_daty in ("nazwa", "zip"):
            loguj(f"  Wykryto datę z nazwy pliku: {data_pliku}")

        fragmenty_pcm = []
        stan_wyjscia = {
            "sr": None,
            "kanaly": None,
            "probki": 0,
            "cisza_probki": 0,
            "cisza_bytes": b"",
        }
        wycinki_reaper = []
        wspolne_args = (
            wzorzec_beda,
            prog,
            uzyj_side,
            scalaj_przerwy,
            fragmenty_pcm,
            stan_wyjscia,
            wycinki_reaper,
            loguj,
            status_fn,
            po_pliku,
            czy_przerwano_fn,
        )

        tryb_bez_beda = wzorzec_beda is None
        if len(nagrania) == 1:
            zrodlo_info = nagrania[0]
            if status_fn is not None:
                status_fn(f"Wczytywanie (1/1): {os.path.basename(zrodlo_info['nazwa'])}")
            dane = self._przygotuj_plik_roboczy(
                zrodlo_info,
                tryb_bez_beda=tryb_bez_beda,
                uzyj_side=uzyj_side,
                czy_przerwano_fn=czy_przerwano_fn,
            )
            self._przetworz_nagranie_zrodlowe(1, 1, zrodlo_info, dane, *wspolne_args)
            del dane
        else:
            # Prefetch kolejnego nagrania źródłowego w tle (dekodowanie i resampling równolegle z analizą)
            pula = ThreadPoolExecutor(max_workers=1)
            przyszlosc = None
            try:
                if status_fn is not None:
                    status_fn(
                        f"Wczytywanie (1/{len(nagrania)}): {os.path.basename(nagrania[0]['nazwa'])}"
                    )
                przyszlosc = pula.submit(
                    self._przygotuj_plik_roboczy,
                    nagrania[0],
                    tryb_bez_beda,
                    uzyj_side,
                    czy_przerwano_fn,
                )
                for idx, zrodlo_info in enumerate(nagrania, start=1):
                    self._sprawdz_przerwanie(czy_przerwano_fn)
                    dane = przyszlosc.result()
                    przyszlosc = None
                    if idx < len(nagrania):
                        przyszlosc = pula.submit(
                            self._przygotuj_plik_roboczy,
                            nagrania[idx],
                            tryb_bez_beda,
                            uzyj_side,
                            czy_przerwano_fn,
                        )
                    self._przetworz_nagranie_zrodlowe(
                        idx, len(nagrania), zrodlo_info, dane, *wspolne_args
                    )
                    del dane
            finally:
                if przyszlosc is not None:
                    przyszlosc.cancel()
                pula.shutdown(wait=True, cancel_futures=True)

        wynik_pcm = {
            "fragmenty": fragmenty_pcm,
            "sr": stan_wyjscia["sr"],
            "kanaly": stan_wyjscia["kanaly"],
        }
        return wynik_pcm, data_pliku, wycinki_reaper

    def wykonaj_analize_standard(
        self,
        folder_we,
        folder_wy,
        sciezka_bedu,
        sufiks,
        prog,
        uzyj_side,
        scalaj_przerwy=DOMYSLNE_SCALANIE_PRZERW,
        wybrane_pliki=None,
        niestandardowa_data=None,
        loguj_fn=None,
        postep_fn=None,
        status_fn=None,
        czy_przerwano_fn=None,
    ):
        loguj = loguj_fn or (lambda _m: None)
        postep = postep_fn or (lambda _v, _mx=None: None)
        status = status_fn or (lambda _s: None)

        self._sprawdz_przerwanie(czy_przerwano_fn)
        folder_wy = rozwiaz_sciezke_folderu(folder_wy, DOMYSLNY_FOLDER_WYJSCIOWY)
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
            loguj("Nie znaleziono żadnych plików audio ani archiwów ZIP do przetworzenia.")
            raise ValueError(
                "Brak plików audio lub archiwów ZIP do przetworzenia w wybranym folderze."
            )

        if sciezka_bedu is None:
            self.zapewnij_segmenter(loguj_fn=loguj, status_fn=status)
            self._sprawdz_przerwanie(czy_przerwano_fn)
            status("Przygotowywanie analizy mowy (bez beda)...")
            loguj(f"Tryb bez beda: wykrywanie mowy mówionej (Side={uzyj_side})...")
            wzorzec_beda = None
        else:
            wzorzec_beda = self.pobierz_wzorzec_beda(
                sciezka_bedu, uzyj_side, loguj_fn=loguj, status_fn=status
            )

        self._sprawdz_przerwanie(czy_przerwano_fn)
        zapisane_pliki = []
        projekty_reaper = []
        licznik = {"wartosc": 0}

        def aktualizuj_postep():
            licznik["wartosc"] += 1
            postep(licznik["wartosc"], None)

        loguj(f"\nPrzetwarzanie {opis_zrodla}...")
        with tempfile.TemporaryDirectory(prefix="ekstraktor_zip_") as katalog_tymczasowy:
            pliki_do_przetworzenia = przygotuj_pliki_do_analizy(
                pliki_wejsciowe, katalog_tymczasowy, loguj_fn=loguj
            )
            self._sprawdz_przerwanie(czy_przerwano_fn)
            postep(0, len(pliki_do_przetworzenia))
            wynik_pcm, data_pliku, wycinki_reaper = self.przetworz_zestaw_plikow(
                pliki_do_przetworzenia,
                wzorzec_beda,
                prog,
                uzyj_side,
                scalaj_przerwy=scalaj_przerwy,
                loguj_fn=loguj,
                status_fn=status,
                po_pliku=aktualizuj_postep,
                czy_przerwano_fn=czy_przerwano_fn,
            )

        self._sprawdz_przerwanie(czy_przerwano_fn)
        if wynik_pcm["fragmenty"]:
            status("Eksportowanie wynikowego pliku MP3...")
            data_do_nazwy = niestandardowa_data or data_pliku
            sciezka_wyjsciowa = unikalna_sciezka_wyjsciowa(folder_wy, data_do_nazwy, sufiks)
            _eksportuj_pcm_do_mp3(
                wynik_pcm["fragmenty"],
                wynik_pcm["sr"],
                wynik_pcm["kanaly"],
                sciezka_wyjsciowa,
                czy_przerwano_fn=czy_przerwano_fn,
            )
            zapisane_pliki.append(sciezka_wyjsciowa)
            projekty_reaper.append(
                {"sciezka_wyjsciowa": sciezka_wyjsciowa, "wycinki": wycinki_reaper}
            )
            loguj(f"Zapisano: {sciezka_wyjsciowa}")
        else:
            loguj("Nie wykryto pasującej mowy w wybranych plikach.")

        loguj("\nZakończono przetwarzanie.")
        return {
            "folder_wy": folder_wy,
            "zapisane_pliki": zapisane_pliki,
            "projekty_reaper": projekty_reaper,
            "podsumowanie": "Zakończono przetwarzanie nagrania.",
            "uzyto_beda": sciezka_bedu is not None,
            "liczba_bledow": 0,
            "liczba_brak_mowy": 0 if zapisane_pliki else 1,
        }

    def _przetworz_pozycje_kolejki(
        self,
        idx,
        liczba_pozycji,
        poz,
        folder_wy,
        prog,
        uzyj_side,
        scalaj_przerwy,
        niestandardowa_data,
        zajete_sciezki,
        zapisane_pliki,
        projekty_reaper,
        loguj,
        status,
        status_poz,
        aktualizuj_postep,
        czy_przerwano_fn,
    ):
        numer = idx + 1
        pliki = poz["pliki"]
        sciezka_bedu = poz["sciezka_bedu"]
        sufiks = poz["sufiks"]

        if sciezka_bedu is None:
            loguj(f"  Tryb bez beda: wykrywanie mowy mówionej (Side={uzyj_side})...")
            wzorzec_beda = None
        else:
            wzorzec_beda = self.pobierz_wzorzec_beda(
                sciezka_bedu, uzyj_side, loguj_fn=lambda m: loguj(f"  {m}")
            )

        self._sprawdz_przerwanie(czy_przerwano_fn)
        with tempfile.TemporaryDirectory(prefix="ekstraktor_zip_") as katalog_tymczasowy:
            pliki_do_przetworzenia = przygotuj_pliki_do_analizy(
                pliki, katalog_tymczasowy, loguj_fn=loguj
            )
            self._sprawdz_przerwanie(czy_przerwano_fn)
            wynik_pcm, data_pliku, wycinki_reaper = self.przetworz_zestaw_plikow(
                pliki_do_przetworzenia,
                wzorzec_beda,
                prog,
                uzyj_side,
                scalaj_przerwy=scalaj_przerwy,
                loguj_fn=loguj,
                status_fn=lambda s, n=numer, tot=liczba_pozycji: status(f"[{n}/{tot}] {s}"),
                po_pliku=aktualizuj_postep,
                czy_przerwano_fn=czy_przerwano_fn,
            )

        self._sprawdz_przerwanie(czy_przerwano_fn)
        if not wynik_pcm["fragmenty"]:
            status_poz(idx, "Brak mowy")
            loguj(f"  Nie wykryto pasującej mowy dla pozycji #{numer}.")
            return False

        status(f"[{numer}/{liczba_pozycji}] Eksportowanie MP3...")
        data_do_nazwy = poz.get("niestandardowa_data") or niestandardowa_data or data_pliku
        sciezka_wyjsciowa = unikalna_sciezka_wyjsciowa(
            folder_wy, data_do_nazwy, sufiks, zajete_sciezki
        )
        _eksportuj_pcm_do_mp3(
            wynik_pcm["fragmenty"],
            wynik_pcm["sr"],
            wynik_pcm["kanaly"],
            sciezka_wyjsciowa,
            czy_przerwano_fn=czy_przerwano_fn,
        )
        zajete_sciezki.add(os.path.abspath(sciezka_wyjsciowa))
        zapisane_pliki.append(sciezka_wyjsciowa)
        projekty_reaper.append(
            {"sciezka_wyjsciowa": sciezka_wyjsciowa, "wycinki": wycinki_reaper}
        )
        status_poz(idx, "Zapisano")
        loguj(f"  Zapisano: {sciezka_wyjsciowa}")
        return True

    def wykonaj_kolejke(
        self,
        pozycje,
        folder_wy,
        prog,
        uzyj_side,
        scalaj_przerwy=DOMYSLNE_SCALANIE_PRZERW,
        niestandardowa_data=None,
        loguj_fn=None,
        postep_fn=None,
        status_fn=None,
        status_pozycji_fn=None,
        czy_przerwano_fn=None,
    ):
        loguj = loguj_fn or (lambda _m: None)
        postep = postep_fn or (lambda _v, _mx=None: None)
        status = status_fn or (lambda _s: None)
        status_poz = status_pozycji_fn or (lambda _i, _s: None)

        self._sprawdz_przerwanie(czy_przerwano_fn)
        folder_wy = rozwiaz_sciezke_folderu(folder_wy, DOMYSLNY_FOLDER_WYJSCIOWY)
        os.makedirs(folder_wy, exist_ok=True)
        if any(poz.get("sciezka_bedu") is None for poz in pozycje):
            self.zapewnij_segmenter(loguj_fn=loguj, status_fn=status)
            self._sprawdz_przerwanie(czy_przerwano_fn)

        liczby_plikow = [policz_pliki_audio_w_zrodle(poz["pliki"]) for poz in pozycje]
        postep(0, max(sum(liczby_plikow), 1))

        zapisane_pliki = []
        projekty_reaper = []
        zajete_sciezki = set()
        liczba_bledow = 0
        liczba_brak_mowy = 0
        uzyto_beda_przy_braku_mowy = False
        licznik = {"wartosc": 0}

        def aktualizuj_postep():
            licznik["wartosc"] += 1
            postep(licznik["wartosc"], None)

        loguj(f"\n=== Rozpoczęto przetwarzanie kolejki ({len(pozycje)} poz.) ===")

        for idx, poz in enumerate(pozycje):
            self._sprawdz_przerwanie(czy_przerwano_fn)
            numer = idx + 1
            status_poz(idx, "Przetwarzanie...")
            status(f"Kolejka [{numer}/{len(pozycje)}]: {poz['etykieta_beda']}")
            data_poz = poz.get("niestandardowa_data") or niestandardowa_data
            info_daty = f" | Data: {data_poz}" if data_poz else ""
            loguj(
                f"\n[{numer}/{len(pozycje)}] Bed: {poz['etykieta_beda']} | "
                f"Sufiks: {poz['sufiks'] or '(brak)'}{info_daty} | Źródła: {len(poz['pliki'])}"
            )

            try:
                zapisano_poz = self._przetworz_pozycje_kolejki(
                    idx,
                    len(pozycje),
                    poz,
                    folder_wy,
                    prog,
                    uzyj_side,
                    scalaj_przerwy,
                    niestandardowa_data,
                    zajete_sciezki,
                    zapisane_pliki,
                    projekty_reaper,
                    loguj,
                    status,
                    status_poz,
                    aktualizuj_postep,
                    czy_przerwano_fn,
                )
                if not zapisano_poz:
                    liczba_brak_mowy += 1
                    if poz.get("sciezka_bedu") is not None:
                        uzyto_beda_przy_braku_mowy = True
            except AnalizaPrzerwana:
                status_poz(idx, "Przerwano")
                raise
            except Exception as blad_poz:
                liczba_bledow += 1
                status_poz(idx, "Błąd")
                loguj(f"  BŁĄD w pozycji #{numer}: {blad_poz}")
                licznik["wartosc"] = sum(liczby_plikow[:numer])
                postep(licznik["wartosc"], None)

        loguj("\n=== Zakończono przetwarzanie kolejki ===")
        podsumowanie = (
            f"Zakończono przetwarzanie kolejki ({len(pozycje)} poz., błędów: {liczba_bledow})."
            if liczba_bledow > 0
            else f"Zakończono przetwarzanie kolejki ({len(pozycje)} poz.)."
        )
        return {
            "folder_wy": folder_wy,
            "zapisane_pliki": zapisane_pliki,
            "projekty_reaper": projekty_reaper,
            "podsumowanie": podsumowanie,
            "uzyto_beda": (
                uzyto_beda_przy_braku_mowy
                if liczba_brak_mowy > 0
                else any(poz.get("sciezka_bedu") is not None for poz in pozycje)
            ),
            "liczba_bledow": liczba_bledow,
            "liczba_brak_mowy": liczba_brak_mowy,
        }
