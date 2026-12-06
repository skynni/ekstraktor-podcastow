---
status: accepted
---

# Generowanie projektu REAPER na żądanie z odwołaniami do oryginalnych nagrań źródłowych

Zdecydowaliśmy, że głównym produktem każdej analizy jest gotowy Podcast MP3, natomiast Projekt REAPER (`.rpp`) jest generowany dopiero na żądanie przyciskiem „Popraw w Reaper” i wskazuje bezpośrednio oryginalne Nagrania źródłowe (a dla archiwów ZIP wypakowuje użyte pliki do podfolderu `*_zrodla/`). Dzięki temu redaktor, który chce poprawić lekko uciętą końcówkę zdania, może w REAPERze swobodnie rozciągnąć krawędź wejścia w oryginalnej emisji i wyrenderować plik bez podwójnej stratnej kompresji MP3, a jednocześnie folder wyników nie jest zaśmiecany plikami `.rpp` i rozpakowanymi archiwami, gdy automatyczny Podcast jest od razu gotowy do publikacji.

## Considered Options

- **Otwieranie w REAPERze gotowego Podcastu MP3**: odrzucone, ponieważ wycięty MP3 nie zawiera już kontekstu przed i po wejściu (nie da się rozszerzyć uciętego słowa) i wymusza kolejną stratną rekompresję.
- **Automatyczne generowanie `.rpp` (i rozpakowywanie ZIP) przy każdej analizie**: odrzucone, ponieważ w większości przypadków Podcast nie wymaga poprawek, a automatyczne rozpakowywanie wielogodzinnych ZIP-ów do folderu wyników marnowałoby miejsce na dysku i utrudniało utrzymanie porządku.

## Consequences

- Projekt `.rpp` zależy od zachowania oryginalnych Nagrań źródłowych pod ich pierwotną ścieżką (lub źródłowego archiwum ZIP do momentu wygenerowania projektu).
- Jeśli redaktor przeniesie lub usunie oryginalny plik źródłowy przed kliknięciem „Popraw w Reaper”, wygenerowanie projektu zakończy się komunikatem o brakującym pliku źródłowym.
