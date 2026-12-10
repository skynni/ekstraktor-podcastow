# Ekstraktor podcastów - nawigacja dla agentów

## Dokumenty referencyjne (czytaj przed zmianą w danym obszarze)
- `GLOSSARY.md` - kanoniczne nazwy domenowe w kodzie i UI (Nagranie źródłowe, Wejście, Podcast, Pasmo, Kolejka, Bed, Projekt REAPER, Dane użytkownika).
- `CODING_STANDARDS.md` - reguły ocenne stosowane podczas code review.
- `docs/adr/0001-hybrydowa-detekcja-side-cqt.md` - przed zmianami w detekcji w trybie z bedem (Bed-First Log-CQT + wyrównany profil Mid/Side), trybie bez beda (`inaSpeechSegmenter`), progu detekcji lub kanale Side.
- `docs/adr/0002-dystrybucja-portable-i-aktualizator-python.md` - przed zmianami w aktualizatorze, strukturze portable lub `build_portable.py`.
- `docs/adr/0003-projekt-reaper-na-oryginalnych-zrodlach.md` - przed zmianami w eksporcie projektu REAPER (`.rpp`) i obsłudze źródeł ZIP.

## Mapa plików i ukryte zależności
- `Ekstraktor_podcastow.py` - główne okno PySide6/Fluent, logika widoków pasma, kolejki i ustawień.
- `ui_widgets.py` - komponenty UI (karty Drag & Drop, przełączniki, kalendarz, dymki postępu, skróty).
- `audio_engine.py` - silnik DSP/ML (tryb z bedem: Bed-First Log-CQT + profil `Mid/Side` bez ładowania `inaSpeechSegmenter`; tryb bez beda: `inaSpeechSegmenter`), `soxr`, eksport MP3 przez `ffmpeg`, eksport REAPER i pobieranie aktualizacji. Ukryte niezmienniki: `_zainstaluj_ukrywanie_okien_cmd()` wykonuje się przed importem `librosa`, `inaSpeechSegmenter` i `pydub`; `_wyciagnij_wycinek_mid_side()` skaluje Side jako `0.5*(L-R)`, a CQT jako `L-R` (profil beda musi używać skali `0.5*(L-R)`).
- `aktualizator.py` - bez-zależnościowy worker uruchamiany osobnym procesem do podmiany plików portable; współdzieli `ELEMENTY_UZYTKOWNIKA` i `NAZWA_EXE_APLIKACJI` z `audio_engine.py`.
- `build_portable.py` - pakowanie PyInstaller (jawnie dołącza `soxr`, `soxr.libs/*.dll`, `soundfile`, `ffmpeg.exe`, domyślne bedy i opcjonalnie wagi modelu).

## Weryfikacja lokalna i pułapki środowiska
- Interpreter projektu: `.\.venv\Scripts\python.exe` (Windows PowerShell 5.1 - łącz polecenia średnikiem `;`, nie `&&`).
- Szybka kontrola przed commitem (< 1 s): `.\.venv\Scripts\python.exe scripts/sprawdz_repo.py`
- Testy jednostkowe: `$env:USERPROFILE = $env:TEMP; .\.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Ustawienie `USERPROFILE = TEMP` omija `PermissionError` przy zapisie cache Keras (`~/.keras`) podczas importu `inaSpeechSegmenter` w środowisku odizolowanym.
- Jednorazowa aktywacja lokalnego hooka: `git config core.hooksPath .githooks`
