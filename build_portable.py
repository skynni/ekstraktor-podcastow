import os
import sys
import shutil
import zipfile
import subprocess
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

KATALOG_PROJEKTU = Path(__file__).resolve().parent
SKRYPT_GLOWNY = KATALOG_PROJEKTU / "Ekstraktor_podcastow.py"
IKONA_APLIKACJI = KATALOG_PROJEKTU / "app_icon.ico"
NAZWA_APLIKACJI = "Ekstraktor_podcastow"
KATALOG_DIST = KATALOG_PROJEKTU / "dist" / NAZWA_APLIKACJI
KATALOG_RELEASE = KATALOG_PROJEKTU / "release"
SCIEZKA_ZIP_RELEASE = KATALOG_RELEASE / f"{NAZWA_APLIKACJI}_portable_win64.zip"

DOMYSLNE_PLIKI_BEDOW = [
    "BED Livingroom.mp3",
    "BED Poranek.mp3",
]

MODELE_SEGMENTERA = [
    "keras_speech_music_noise_cnn.hdf5",
]


def uruchom_pyinstaller():
    polecenie = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        NAZWA_APLIKACJI,
        "--collect-data",
        "librosa",
        "--collect-data",
        "inaSpeechSegmenter",
        "--collect-data",
        "qfluentwidgets",
        "--collect-all",
        "soxr",
        "--collect-binaries",
        "soundfile",
        "--collect-submodules",
        "inaSpeechSegmenter",
        "--collect-submodules",
        "qframelesswindow",
        "--collect-submodules",
        "scipy.signal",
        "--collect-submodules",
        "scipy.fft",
        "--hidden-import",
        "sklearn.utils._typedefs",
        "--hidden-import",
        "sklearn.neighbors._partition_nodes",
        "--hidden-import",
        "pyannote.core",
        "--hidden-import",
        "PySide6.QtSvg",
        "--hidden-import",
        "PySide6.QtXml",
        "--exclude-module",
        "onnxruntime",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "IPython",
        "--exclude-module",
        "jupyter",
        "--exclude-module",
        "notebook",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "_tkinter",
        "--exclude-module",
        "PySide6.QtWebEngineWidgets",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtWebChannel",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtQml",
        "--exclude-module",
        "PySide6.QtPdf",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "PySide6.QtMultimedia",
    ]
    if IKONA_APLIKACJI.is_file():
        polecenie.extend(["--icon", str(IKONA_APLIKACJI)])
        polecenie.extend(["--add-data", f"{IKONA_APLIKACJI};."])

    # Jeśli wheel soxr używa delvewheel (katalog soxr.libs z DLL-kami), dołącz je jawnie
    try:
        import soxr as _soxr_mod

        katalog_site = Path(_soxr_mod.__file__).resolve().parent.parent
        katalog_soxr_libs = katalog_site / "soxr.libs"
        if katalog_soxr_libs.is_dir():
            for plik_dll in sorted(katalog_soxr_libs.glob("*.dll")):
                polecenie.extend(["--add-binary", f"{plik_dll};soxr.libs"])
                polecenie.extend(["--add-binary", f"{plik_dll};."])
    except Exception:
        pass

    polecenie.append(str(SKRYPT_GLOWNY))
    print("Uruchamianie PyInstaller...")
    subprocess.run(polecenie, cwd=KATALOG_PROJEKTU, check=True)


def skopiuj_zasoby_portable():
    if not KATALOG_DIST.is_dir():
        raise FileNotFoundError(f"Nie znaleziono katalogu wynikowego: {KATALOG_DIST}")

    # 1. Domyślne pliki bedów w folderze Bedy/ oraz ikona obok pliku .exe
    katalog_bedow_dist = KATALOG_DIST / "Bedy"
    katalog_bedow_dist.mkdir(exist_ok=True)
    for nazwa in DOMYSLNE_PLIKI_BEDOW:
        zrodlo = KATALOG_PROJEKTU / "Bedy" / nazwa
        if not zrodlo.is_file():
            zrodlo = KATALOG_PROJEKTU / nazwa
        if zrodlo.is_file():
            shutil.copy2(zrodlo, katalog_bedow_dist / nazwa)
            print(f"Skopiowano bed do Bedy/: {nazwa}")
    if IKONA_APLIKACJI.is_file():
        shutil.copy2(IKONA_APLIKACJI, KATALOG_DIST / IKONA_APLIKACJI.name)
        print(f"Skopiowano ikonę: {IKONA_APLIKACJI.name}")

    # 2. Puste foldery robocze nagrania/ i Podcasty/
    (KATALOG_DIST / "nagrania").mkdir(exist_ok=True)
    (KATALOG_DIST / "Podcasty").mkdir(exist_ok=True)

    # 3. Dołączenie ffmpeg.exe i ffprobe.exe (dla działania bez instalacji FFmpeg)
    katalog_bin = KATALOG_DIST / "bin"
    katalog_bin.mkdir(exist_ok=True)
    for narzedzie in ("ffmpeg", "ffprobe"):
        sciezka = shutil.which(narzedzie)
        if sciezka and os.path.isfile(sciezka):
            cel = katalog_bin / f"{narzedzie}.exe"
            shutil.copy2(sciezka, cel)
            print(f"Dołączono {cel.name} z: {sciezka}")
        else:
            print(f"UWAGA: Nie znaleziono {narzedzie} w PATH - pominięto dołączenie.")

    # 4. Opcjonalne dołączenie pobranych wag inaSpeechSegmenter (działanie offline)
    katalog_keras = Path.home() / ".keras" / "inaSpeechSegmenter"
    try:
        if katalog_keras.is_dir():
            cel_modeli = KATALOG_DIST / "models" / "inaSpeechSegmenter"
            for plik_modelu in MODELE_SEGMENTERA:
                zrodlo_modelu = katalog_keras / plik_modelu
                if zrodlo_modelu.is_file():
                    cel_modeli.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(zrodlo_modelu, cel_modeli / plik_modelu)
                    print(f"Dołączono model offline: {plik_modelu}")
    except OSError:
        print("Pominięto kopiowanie lokalnych wag modelu (zostaną pobrane automatycznie przy pierwszym użyciu).")

    # 5. Krótka instrukcja dla użytkownika końcowego
    readme_tekst = (
        "Ekstraktor podcastow - wersja portable (Windows x64)\n"
        "=====================================================\n\n"
        "1. Rozpakuj cale archiwum do dowolnego folderu.\n"
        "2. Uruchom plik Ekstraktor_podcastow.exe.\n"
        "3. Wrzuc nagrania (lub archiwa .zip) do folderu 'nagrania', wybierz je recznie\n"
        "   albo przeciagnij bezposrednio na okno aplikacji (Drag & Drop).\n"
        "4. Mozesz analizowac pojedyncze pasmo albo przelaczyc aplikacje w tryb kolejki\n"
        "   z oddzielnym bedem i data audycji dla kazdej pozycji.\n"
        "5. Gotowe pliki MP3 zapisuja sie w folderze wyjsciowym (domyslnie './Podcasty',\n"
        "   mozna go zmienic w Ustawieniach). Po analizie mozesz tez wygenerowac projekt\n"
        "   REAPER (.rpp) przyciskiem 'Popraw w Reaper'.\n\n"
        "Uwaga: Nie przenos samego pliku .exe bez folderow '_internal' i 'bin'.\n"
    )
    (KATALOG_DIST / "README_PORTABLE.txt").write_text(readme_tekst, encoding="utf-8")


def spakuj_release_zip():
    KATALOG_RELEASE.mkdir(exist_ok=True)
    if SCIEZKA_ZIP_RELEASE.exists():
        SCIEZKA_ZIP_RELEASE.unlink()

    print(f"Pakowanie archiwum release: {SCIEZKA_ZIP_RELEASE.name}...")
    with zipfile.ZipFile(SCIEZKA_ZIP_RELEASE, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for sciezka in sorted(KATALOG_DIST.rglob("*")):
            rel = sciezka.relative_to(KATALOG_DIST.parent)
            if sciezka.is_dir():
                if not any(sciezka.iterdir()):
                    zf.writestr(f"{rel.as_posix()}/", b"")
            else:
                zf.write(sciezka, arcname=rel.as_posix())

    rozmiar_mb = SCIEZKA_ZIP_RELEASE.stat().st_size / (1024 * 1024)
    print(f"Gotowe! Utworzono: {SCIEZKA_ZIP_RELEASE} ({rozmiar_mb:.1f} MB)")


def main():
    if "--tylko-paczka" not in sys.argv:
        uruchom_pyinstaller()
    skopiuj_zasoby_portable()
    spakuj_release_zip()


if __name__ == "__main__":
    main()
