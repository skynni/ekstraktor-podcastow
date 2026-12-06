# Ekstraktor podcastów

Program okienkowy dla Windows (PySide6 + Fluent Design), który wycina wypowiedzi prowadzącego z nagrań radiowych i archiwów ZIP. Rozpoznaje mowę na tle wskazanego podkładu (beda) albo bez podkładu, skleja wybrane fragmenty w plik MP3, a po analizie potrafi wygenerować projekt REAPER (`.rpp`) do ręcznych poprawek.

## Funkcje

- Interfejs z motywem systemowym, jasnym i ciemnym oraz przeciąganiem plików audio, archiwów ZIP i folderów prosto na okno.
- Tryb pojedynczego pasma (cały folder albo wybrane pliki/ZIP łączone w jeden wynik) oraz tryb kolejki, w którym każda pozycja ma własne pliki, bed, sufiks i datę audycji, a dodane wiersze można edytować, przesuwać i usuwać.
- Obsługa zapisanych bedów (domyślnych oraz dodanych w Ustawieniach, z możliwością odsłuchu), jednorazowego pliku podkładu oraz trybu bez beda, który wykrywa samą mowę i odrzuca muzykę.
- Data w nazwie pliku wynikowego pobierana ręcznie z pola "Data audycji" (osobno dla każdej pozycji w kolejce), a gdy nie zostanie ustawiona, odczytywana z nazwy pliku lub zawartości archiwum ZIP i dopiero w ostateczności z daty modyfikacji pliku.
- Podgląd nazwy wynikowej na żywo oraz automatyczne dopisywanie `_2`, `_3` itd., gdy plik o tej samej nazwie już istnieje w folderze wyjściowym.
- Generowanie projektu REAPER (`.rpp`) na żądanie przyciskiem "Popraw w Reaper", z markerami wejść i odwołaniami do oryginalnych plików źródłowych.
- Postęp analizy w dymku w rogu okna z procentem ukończenia i możliwością przerwania w trakcie pracy. Po zakończeniu program miga na pasku zadań, a w oknie podsumowania dwuklik na pliku uruchamia jego odsłuch; na dolnym pasku jest też przycisk szybkiego otwarcia folderu wyników.
- Edytowalne skróty klawiszowe w Ustawieniach z blokadą duplikatów, skrótów systemowych i kombinacji kolidujących z polskimi znakami (`AltGr`).
- Sprawdzanie aktualizacji z GitHuba oraz pobieranie i automatyczna podmiana wersji portable bezpośrednio w aplikacji (z weryfikacją sumy kontrolnej `SHA256SUMS.txt`, zachowaniem danych użytkownika i ręcznym fallbackiem w folderze `_update_staging`).

## Jak działa detekcja

1. `inaSpeechSegmenter` dzieli nagranie i wskazuje fragmenty zawierające mowę.
2. Dla wykrytej mowy program liczy widmo Log-CQT z deltami czasowymi i porównuje je ze wzorcem beda przez kołową korelację FFT, co działa także przy zapętlonym podkładzie i długich wejściach.
3. Przed analizą domyślnie odejmowane są kanały stereo (`L - R`, kanał Side), więc głos prowadzącego ze środka panoramy cichnie, a zostaje głównie stereofoniczny podkład.
4. Krótkie pauzy w mowie (do 4 s) przy zachowanej synchronizacji beda są łączone w jedno wejście. Do krawędzi program dodaje `150 ms` marginesu i `25 ms` fade, żeby nie było słychać trzasków ani uciętych końcówek słów.

## Pobranie wersji portable (Windows x64)

Jeśli nie chcesz instalować Pythona ani zależności:

1. Pobierz najnowsze archiwum `Ekstraktor_podcastow_portable_win64.zip` z zakładki [Releases](https://github.com/skynni/ekstraktor-podcastow/releases).
2. Rozpakuj całe archiwum do wybranego folderu. Nie przenoś samego pliku `.exe` bez folderów `_internal` i `bin`.
3. Uruchom `Ekstraktor_podcastow.exe`.

Paczka portable zawiera już FFmpeg i model AI, więc działa offline.

## Uruchomienie ze źródeł

Wymagany jest Python 3.11 (ze względu na `tensorflow>=2.13,<2.16`) oraz FFmpeg (`ffmpeg` i `ffprobe` w systemowym `PATH` albo w podkatalogu `bin/`).

```powershell
git clone https://github.com/skynni/ekstraktor-podcastow.git
cd ekstraktor-podcastow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python Ekstraktor_podcastow.py
```

Jeśli model nie jest jeszcze pobrany lokalnie, `inaSpeechSegmenter` pobierze wagi sieci przy pierwszym uruchomieniu analizy.

## Budowanie paczki portable

Aby zbudować `release/Ekstraktor_podcastow_portable_win64.zip` lokalnie:

```powershell
pip install pyinstaller
python build_portable.py
```

Workflow GitHub Actions (`.github/workflows/release.yml`) buduje paczkę automatycznie i tworzy szkic wydania po wypchnięciu taga `v*` (np. `v2.0.0`).

## Domyślne skróty klawiszowe

Skróty można zmienić lub wyłączyć w Ustawieniach w sekcji "Skróty klawiszowe":

| Akcja | Domyślny skrót |
| --- | --- |
| Rozpocznij analizę / Przetwórz kolejkę | `Ctrl+Enter` |
| Przerwij analizę / Wróć z Ustawień | `Esc` |
| Usuń zaznaczoną pozycję z kolejki | `Delete` |
| Otwórz folder wyników | `Ctrl+Shift+O` |
| Otwórz / zamknij Ustawienia | `Ctrl+,` |
| Przełącz tryb (Pojedyncze pasmo / Kolejka) | `Ctrl+Tab` |

## Struktura projektu

| Plik | Opis |
| --- | --- |
| `Ekstraktor_podcastow.py` | Główne okno aplikacji (`OknoGlowne`), nawigacja, obsługa analizy, kolejki, aktualizacji i ustawień |
| `audio_engine.py` | Silnik DSP niezależny od GUI, obsługa ZIP, generowanie `.rpp`, konfiguracja i pobieranie aktualizacji |
| `aktualizator.py` | Lekki moduł podmiany wersji portable (`_update_staging`) bez zewnętrznych zależności i bez skryptów `.bat` |
| `ui_widgets.py` | Komponenty PySide6/Fluent (Drag & Drop, wybór daty, skróty klawiszowe, dialogi, wątki robocze) |
| `build_portable.py` | Skrypt budowania paczki portable w PyInstaller |
| `GLOSSARY.md` | Słownik pojęć domenowych projektu |
| `docs/adr/` | Decyzje architektoniczne (ADR) projektu |
| `requirements.txt` | Zależności Pythona |
| `app_icon.ico` | Ikona aplikacji w kilku rozdzielczościach |
| `.github/workflows/release.yml` | Workflow GitHub Actions do budowania i weryfikacji wydań portable |

### Pliki tworzone lokalnie (ignorowane przez Git)

- `ustawienia_ui.json`: zapisany motyw, folder wyjściowy, ostatni folder wejściowy, ostatni bed, parametry detekcji i własne skróty klawiszowe.
- `bedy_uzytkownika.json`: lista zapisanych własnych bedów.
- `Bedy/`: domyślne podkłady (`BED Livingroom.mp3`, `BED Poranek.mp3`) oraz automatycznie kopiowane własne bedy redaktora.
- `nagrania/` i `Podcasty/`: domyślne foldery robocze.
