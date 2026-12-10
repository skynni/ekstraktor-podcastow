# Ekstraktor podcastów

Program okienkowy dla Windows (PySide6 + Fluent Design), który wycina wejścia prowadzących z nagrań radiowych i archiwów ZIP. Rozpoznaje wypowiedzi na tle wskazanego beda albo w trybie bez beda, skleja wybrane wejścia w gotowy podcast MP3, a po analizie potrafi wygenerować projekt REAPER (`.rpp`) do ręcznych poprawek.

## Funkcje

- Interfejs z motywem systemowym, jasnym i ciemnym oraz przeciąganiem plików audio, archiwów ZIP i folderów prosto na okno.
- Tryb pojedynczego pasma (wybrane pliki/ZIP albo cały folder łączone w jeden podcast) oraz tryb kolejki, w którym każda pozycja ma własne nagrania źródłowe, bed, sufiks i datę audycji, a dodane wiersze można edytować, przesuwać i usuwać.
- Zarządzanie bedami w Ustawieniach: bedy domyślne i własne (dodawane także przez przeciągnięcie pliku audio na kartę i automatycznie kopiowane do folderu `Bedy/`), odsłuch, edycja nazwy, sufiksu oraz pliku audio (z pytaniem o usunięcie lub zachowanie starego pliku w `Bedy/`), a także jednorazowy plik beda i tryb bez beda.
- Data w nazwie podcastu pobierana ręcznie z pola "Data audycji" (z polskim kalendarzem, osobno dla każdej pozycji w kolejce), a gdy nie zostanie ustawiona, odczytywana z nazwy pliku lub zawartości archiwum ZIP i dopiero w ostateczności z daty modyfikacji pliku.
- Podgląd nazwy wynikowej na żywo (domyślnie w folderze `./Podcasty`) oraz automatyczne dopisywanie `_2`, `_3` itd., gdy plik o tej samej nazwie już istnieje.
- Generowanie projektu REAPER (`.rpp`) na żądanie przyciskiem "Popraw w Reaper", z markerami wejść i odwołaniami do oryginalnych nagrań źródłowych.
- Postęp analizy w dymku w rogu okna z procentem ukończenia i możliwością przerwania. Po zakończeniu program miga na pasku zadań, a okno podsumowania ma przycisk "Odtwórz" przy każdym zapisanym podcaście (dwuklik na wierszu też działa) oraz przycisk "Otwórz w eksploratorze plików". Gdy analiza nie zapisze żadnego podcastu, zamiast okna sukcesu pojawia się komunikat o braku rozpoznanej mowy z podpowiedzią co sprawdzić.
- Edytowalne skróty klawiszowe w Ustawieniach z blokadą duplikatów, skrótów systemowych i kombinacji kolidujących z polskimi znakami (`AltGr`).
- Sprawdzanie aktualizacji z GitHuba oraz pobieranie i automatyczna podmiana wersji portable bezpośrednio w aplikacji (z weryfikacją `SHA256SUMS.txt`, sprawdzaniem wolnego miejsca, zachowaniem Danych użytkownika i ręcznym fallbackiem w `_update_staging`).

## Jak działa detekcja

### Tryb z bedem (domyślny)

1. Program skanuje całe nagranie pod kątem wybranego beda, używając widma Log-CQT z deltami czasowymi i kołowej korelacji FFT (obsługuje zapętlone bedy i długie wejścia). Domyślnie analizuje kanał Side (`L - R`), dzięki czemu głos prowadzącego ze środka panoramy cichnie, a zostaje stereofoniczny bed.
2. Krawędzie każdego wykrytego regionu beda są doprecyzowywane w pełnej rozdzielczości (`22050 Hz`) i sprawdzane względem Progu detekcji.
3. Wewnątrz potwierdzonych fragmentów z bedem silnik porównuje lokalny stosunek `Mid/Side` w paśmie mowy (300-3400 Hz) z wyrównanym w czasie profilem samego beda. Odcina to czysto instrumentalne intra i outra oraz odrzuca przypadkowe włączenia samego beda bez głosu prowadzącego.
4. Krótkie pauzy w wypowiedzi (do 8 s przy włączonym scalaniu) zostają połączone w jedno wejście. Tryb z bedem nie ładuje modelu `inaSpeechSegmenter`, więc startuje szybciej i zużywa mniej RAM.

### Tryb bez beda

`inaSpeechSegmenter` wyznacza segmenty mowy, a silnik ocenia ich pasmo mowy, dynamikę i udział środka panoramy, żeby odrzucić piosenki i muzykę bez wskazywania pliku wzorcowego.

W obu trybach program dodaje na krawędziach wejść `150 ms` marginesu i `25 ms` fade, żeby uniknąć trzasków i uciętych końcówek słów.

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

Jeśli model nie jest jeszcze pobrany lokalnie, `inaSpeechSegmenter` pobierze wagi sieci przy pierwszym uruchomieniu analizy w trybie bez beda.

## Budowanie paczki portable

Aby zbudować `release/Ekstraktor_podcastow_portable_win64.zip` lokalnie:

```powershell
pip install pyinstaller
python build_portable.py
```

Workflow GitHub Actions (`.github/workflows/release.yml`) buduje paczkę automatycznie i tworzy szkic wydania po wypchnięciu taga `v*` (np. `v2.4.0`).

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
| `Bedy/` | Domyślne bedy (`BED Livingroom.mp3`, `BED Poranek.mp3`) oraz automatycznie kopiowane własne bedy redaktora |
| `tests/` | Testy jednostkowe silnika audio, aktualizatora i interfejsu GUI |
| `scripts/sprawdz_repo.py` | Szybka kontrola składni, typografii i reguł repozytorium |
| `GLOSSARY.md` | Słownik pojęć domenowych projektu |
| `docs/adr/` | Decyzje architektoniczne (ADR) projektu |
| `requirements.txt` | Zależności Pythona |
| `app_icon.ico` | Ikona aplikacji w kilku rozdzielczościach |
| `.github/workflows/release.yml` | Workflow GitHub Actions do budowania i weryfikacji wydań portable |

### Pliki tworzone lokalnie (ignorowane przez Git)

- `ustawienia_ui.json`: zapisany motyw, folder wyjściowy, ostatni folder wejściowy, ostatni bed, parametry detekcji i własne skróty klawiszowe.
- `bedy_uzytkownika.json`: lista zapisanych własnych bedów.
- `Bedy/`: domyślne bedy (`BED Livingroom.mp3`, `BED Poranek.mp3`) oraz automatycznie kopiowane własne bedy redaktora.
- `nagrania/` i `Podcasty/`: domyślne foldery robocze.
