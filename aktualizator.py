import os
import sys
import time
import ctypes
import shutil
import threading
import subprocess

NAZWA_FOLDERU_STAGING = "_update_staging"
NAZWA_EXE_APLIKACJI = "Ekstraktor_podcastow.exe"

# Pliki i foldery użytkownika, których aktualizator nigdy nie usuwa ani nie nadpisuje
ELEMENTY_UZYTKOWNIKA = {
    "ustawienia_ui.json",
    "bedy_uzytkownika.json",
    "nagrania",
    "Podcasty",
    "Bedy",
    "wyniki",
}

# Foldery chronione przed usunięciem, do których aktualizator bezpiecznie dogrywa domyślne pliki nowej wersji
KATALOGI_SCALANE_Z_STAGING = {"Bedy"}

# Standardowe elementy wersji portable (dodatkowo usuwane są odpowiedniki z _update_staging)
DOMYSLNE_ELEMENTY_APLIKACJI = {
    NAZWA_EXE_APLIKACJI,
    "_internal",
    "bin",
    "models",
    "app_icon.ico",
    "README_PORTABLE.txt",
    "BED Livingroom.mp3",
    "BED Poranek.mp3",
}


def czy_katalog_zapisywalny(katalog):
    """Sprawdza realne prawo zapisu w katalogu poprzez krótki plik testowy."""
    if not katalog or not os.path.isdir(katalog):
        return False
    plik_test = os.path.join(katalog, f".ekstraktor_write_test_{os.getpid()}.tmp")
    try:
        with open(plik_test, "wb") as f:
            f.write(b"1")
        os.remove(plik_test)
        return True
    except OSError:
        return False


def pobierz_katalog_pobrane():
    """Zwraca katalog Pobrane użytkownika (lub katalog domowy, jeśli brak)."""
    dom = os.path.expanduser("~")
    for nazwa in ("Downloads", "Pobrane"):
        kand = os.path.join(dom, nazwa)
        if os.path.isdir(kand):
            return kand
    return dom


def _otworz_katalog_systemowo(sciezka):
    if not sciezka or not os.path.isdir(sciezka):
        return
    try:
        if sys.platform == "win32":
            os.startfile(sciezka)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", sciezka])
        else:
            subprocess.Popen(["xdg-open", sciezka])
    except OSError:
        pass


def _pokaz_okno_bledu_aktualizacji(tytul, tresc):
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(0, str(tresc), str(tytul), 0x30)
            return
        except Exception:
            pass
    try:
        sys.stderr.write(f"{tytul}: {tresc}\n")
    except Exception:
        pass


def poczekaj_na_zakonczenie_pid(pid, timeout_sek=20.0):
    """Czeka na zakończenie procesu o podanym PID (na Windows przez WaitForSingleObject)."""
    if not pid or pid <= 0 or pid == os.getpid():
        return
    if sys.platform == "win32":
        SYNCHRONIZE = 0x00100000
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
        if handle:
            try:
                kernel32.WaitForSingleObject(handle, int(max(1.0, timeout_sek) * 1000))
            finally:
                kernel32.CloseHandle(handle)
        return

    koniec = time.monotonic() + max(1.0, timeout_sek)
    while time.monotonic() < koniec:
        try:
            os.kill(int(pid), 0)
        except OSError:
            return
        time.sleep(0.2)


def _usun_sciezke_z_ponowieniem(sciezka, proby=10, odstep_sek=0.4):
    ostatni_blad = None
    for _ in range(proby):
        if not os.path.exists(sciezka):
            return
        try:
            if os.path.isdir(sciezka) and not os.path.islink(sciezka):
                shutil.rmtree(sciezka)
            else:
                os.remove(sciezka)
            return
        except OSError as e:
            ostatni_blad = e
            time.sleep(odstep_sek)
    if os.path.exists(sciezka) and ostatni_blad is not None:
        raise ostatni_blad


def _skopiuj_element(zrodlo, cel):
    if os.path.isdir(zrodlo):
        shutil.copytree(zrodlo, cel, dirs_exist_ok=True)
    else:
        os.makedirs(os.path.dirname(cel), exist_ok=True)
        shutil.copy2(zrodlo, cel)


def _scal_katalog_ze_staging(zrodlo_kat, cel_kat):
    """Kopiuje domyślne pliki z katalogu w stagingu bez usuwania plików użytkownika w cel_kat."""
    os.makedirs(cel_kat, exist_ok=True)
    for nazwa in sorted(os.listdir(zrodlo_kat)):
        _skopiuj_element(os.path.join(zrodlo_kat, nazwa), os.path.join(cel_kat, nazwa))


def _czy_wyglada_jak_folder_portable(katalog):
    return (
        os.path.isdir(katalog)
        and os.path.isfile(os.path.join(katalog, NAZWA_EXE_APLIKACJI))
        and os.path.isdir(os.path.join(katalog, "_internal"))
    )


def _rozmiar_sciezki_bajty(sciezka):
    if not os.path.exists(sciezka):
        return 0
    if os.path.isfile(sciezka):
        try:
            return os.path.getsize(sciezka)
        except OSError:
            return 0
    suma = 0
    for korzen, _podkatalogi, pliki in os.walk(sciezka):
        for nazwa in pliki:
            try:
                suma += os.path.getsize(os.path.join(korzen, nazwa))
            except OSError:
                pass
    return suma


def _sprawdz_warunki_aktualizacji(staging_abs, docelowy_abs):
    if staging_abs == docelowy_abs:
        raise RuntimeError("Katalog tymczasowy jest taki sam jak katalog docelowy.")
    if not _czy_wyglada_jak_folder_portable(staging_abs):
        raise RuntimeError(
            f"Folder '{NAZWA_FOLDERU_STAGING}' nie zawiera pełnej paczki aplikacji."
        )
    if not _czy_wyglada_jak_folder_portable(docelowy_abs):
        raise RuntimeError("Katalog docelowy nie wygląda jak instalacja portable aplikacji.")


def _sprawdz_wolne_miejsce_na_aktualizacje(staging_abs, docelowy_abs, wpisy_staging, do_usuniecia):
    rozmiar_nowych = sum(
        _rozmiar_sciezki_bajty(os.path.join(staging_abs, nazwa)) for nazwa in wpisy_staging
    )
    rozmiar_starych = sum(
        _rozmiar_sciezki_bajty(os.path.join(docelowy_abs, nazwa)) for nazwa in do_usuniecia
    )
    margines_bezp = 50 * 1024 * 1024
    try:
        wolne_bajty = shutil.disk_usage(docelowy_abs).free
    except OSError:
        return
    if (wolne_bajty + rozmiar_starych) < (rozmiar_nowych + margines_bezp):
        brakuje_mb = ((rozmiar_nowych + margines_bezp) - (wolne_bajty + rozmiar_starych)) / (1024 * 1024)
        raise RuntimeError(
            f"Za mało wolnego miejsca na dysku (brakuje ok. {brakuje_mb:.0f} MB). "
            "Zwolnij miejsce i spróbuj ponownie."
        )


def zastosuj_aktualizacje_z_staging(
    katalog_staging,
    katalog_docelowy,
    czekaj_pid=None,
    uruchom_nowa=True,
    pokaz_okno_bledu=True,
):
    """Podmienia pliki starej wersji w katalogu docelowym plikami z _update_staging."""
    staging_abs = os.path.abspath(katalog_staging)
    docelowy_abs = os.path.abspath(katalog_docelowy)

    if czekaj_pid:
        poczekaj_na_zakonczenie_pid(czekaj_pid, timeout_sek=20.0)
        time.sleep(0.35)

    try:
        _sprawdz_warunki_aktualizacji(staging_abs, docelowy_abs)

        wpisy_staging = [
            nazwa
            for nazwa in os.listdir(staging_abs)
            if nazwa not in ELEMENTY_UZYTKOWNIKA and nazwa != NAZWA_FOLDERU_STAGING
        ]
        katalogi_scalane = [
            nazwa
            for nazwa in sorted(KATALOGI_SCALANE_Z_STAGING)
            if os.path.isdir(os.path.join(staging_abs, nazwa))
        ]
        do_usuniecia = (DOMYSLNE_ELEMENTY_APLIKACJI | set(wpisy_staging)) - ELEMENTY_UZYTKOWNIKA
        do_usuniecia.discard(NAZWA_FOLDERU_STAGING)

        _sprawdz_wolne_miejsce_na_aktualizacje(
            staging_abs, docelowy_abs, wpisy_staging + katalogi_scalane, do_usuniecia
        )

        for nazwa in sorted(do_usuniecia):
            sciezka_stara = os.path.join(docelowy_abs, nazwa)
            if os.path.exists(sciezka_stara):
                _usun_sciezke_z_ponowieniem(sciezka_stara)

        for nazwa in sorted(wpisy_staging):
            _skopiuj_element(
                os.path.join(staging_abs, nazwa),
                os.path.join(docelowy_abs, nazwa),
            )

        for nazwa in katalogi_scalane:
            _scal_katalog_ze_staging(
                os.path.join(staging_abs, nazwa),
                os.path.join(docelowy_abs, nazwa),
            )

        nowe_exe = os.path.join(docelowy_abs, NAZWA_EXE_APLIKACJI)
        if not os.path.isfile(nowe_exe):
            raise RuntimeError("Po skopiowaniu brakuje pliku Ekstraktor_podcastow.exe.")

        if uruchom_nowa:
            subprocess.Popen(
                [
                    nowe_exe,
                    "--posprzataj-aktualizacje",
                    staging_abs,
                    "--czekaj-pid",
                    str(os.getpid()),
                ],
                cwd=docelowy_abs,
            )
        return True
    except Exception as e:
        if pokaz_okno_bledu:
            _otworz_katalog_systemowo(staging_abs)
            _pokaz_okno_bledu_aktualizacji(
                "Wymagane ręczne dokończenie aktualizacji",
                "Nie udało się automatycznie podmienić plików aplikacji.\n\n"
                f"Otwarto folder '{NAZWA_FOLDERU_STAGING}'. Zamknij program (jeśli jeszcze działa), "
                "przenieś całą zawartość tego folderu do głównego folderu aplikacji i wybierz "
                "'Zastąp pliki w miejscu docelowym'.\n\n"
                "Twoje ustawienia, bedy, nagrania i wyniki pozostają bezpieczne.\n\n"
                f"Szczegóły: {e}",
            )
        return False


def uruchom_sprzatanie_staging_w_tle(katalog_staging, czekaj_pid=None):
    """W wątku w tle usuwa roboczy podfolder _update_staging po zakończeniu procesu pomocniczego."""
    if not katalog_staging:
        return
    staging_abs = os.path.abspath(katalog_staging)
    if os.path.basename(os.path.normpath(staging_abs)) != NAZWA_FOLDERU_STAGING:
        return

    def _sprzataj():
        if czekaj_pid:
            poczekaj_na_zakonczenie_pid(czekaj_pid, timeout_sek=15.0)
            time.sleep(0.35)
        try:
            _usun_sciezke_z_ponowieniem(staging_abs, proby=12, odstep_sek=0.5)
        except OSError:
            pass

    watek = threading.Thread(target=_sprzataj, daemon=True)
    watek.start()
    return watek


def _odczytaj_argument(argv, flaga):
    try:
        idx = argv.index(flaga)
        if idx + 1 < len(argv):
            return argv[idx + 1]
    except ValueError:
        pass
    return None


def obsluz_argumenty_aktualizacji(argv):
    """Obsługuje flagi aktualizacji na samym starcie przed ciężkimi importami Qt/TensorFlow."""
    pid_str = _odczytaj_argument(argv, "--czekaj-pid")
    czekaj_pid = int(pid_str) if (pid_str and pid_str.isdigit()) else None

    cel_aktualizacji = _odczytaj_argument(argv, "--zastosuj-aktualizacje")
    if cel_aktualizacji:
        if getattr(sys, "frozen", False):
            katalog_staging = os.path.dirname(os.path.abspath(sys.executable))
        else:
            katalog_staging = os.path.dirname(os.path.abspath(__file__))
        ok = zastosuj_aktualizacje_z_staging(
            katalog_staging=katalog_staging,
            katalog_docelowy=cel_aktualizacji,
            czekaj_pid=czekaj_pid,
            uruchom_nowa=True,
            pokaz_okno_bledu=True,
        )
        sys.exit(0 if ok else 1)

    katalog_do_posprzatania = _odczytaj_argument(argv, "--posprzataj-aktualizacje")
    if katalog_do_posprzatania:
        uruchom_sprzatanie_staging_w_tle(katalog_do_posprzatania, czekaj_pid=czekaj_pid)
