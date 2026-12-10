# Standardy kodu (etap review)

Reguły mechaniczne (składnia, nieużywane importy, zakaz znaków `U+2013`/`U+2014`, zakaz `print()` w kodzie aplikacji) egzekwują `scripts/sprawdz_repo.py` oraz `ruff` (`pyproject.toml`). Ten dokument obejmuje wyłącznie kryteria wymagające oceny recenzenta.

## Spójność domenowa
- Nowe komunikaty UI, nazwy funkcji pomocniczych i komentarze używają terminologii z `GLOSSARY.md` (np. *Nagranie źródłowe*, *Wejście*, *Podcast*, *Pasmo*, *Kolejka*, *Pozycja kolejki*, *Bed*, *Próg detekcji*, *Dane użytkownika*).
- Publiczne sygnatury metod i nazwy atrybutów widgetów pozostają kompatybilne wstecz, jeśli zmiana ma charakter refaktoryzacji.

## Bezpieczeństwo Danych użytkownika
- Żadna operacja (eksport Podcastu, projekt REAPER, aktualizacja w miejscu, Reset fabryczny) nie nadpisuje ani nie usuwa plików redaktora (nagrań źródłowych, gotowych podcastów, konfiguracji z `ELEMENTY_UZYTKOWNIKA` ani prywatnych plików obok `.exe`).
- Kolizje nazw plików wynikowych rozwiązuj przez unikalny sufiks, zachowując poprzedni plik.

## Odporność I/O i UX na Windows
- Operacje plikowe, sieciowe i wywołania procesów zewnętrznych (`ffmpeg`, eksplorator, aktualizator) obsługują konkretne wyjątki (`OSError`, `subprocess.SubprocessError`, `urllib.error.URLError`, `zipfile.BadZipFile`) i przekazują czytelny komunikat w języku polskim.
- Procesy pomocnicze uruchamiane w tle z GUI ukrywają okno konsoli (`CREATE_NO_WINDOW`) i sprzątają wątki/zasoby po zakończeniu lub przerwaniu pracy.
- Sprawdzaj przypadki brzegowe audio: puste nagranie, czystą ciszę (RMS = 0), nagrania mono w trybie kanału Side oraz zablokowane analizy podczas pobierania aktualizacji.
- W trybie z bedem zachowuj potok Bed-First (wykrywanie regionu beda przed oceną głosu w `Mid/Side`, bez bramkowania przez mono-VAD `inaSpeechSegmenter`); przy zmianach w detekcji sprawdzaj zgodność skali `Mid/Side` (`0.5*(L-R)`), strażnik ciszy (`rm < 1e-4`) oraz scalanie nachodzących kandydatów po rozszerzeniu krawędzi.
