---
status: accepted
---

# Hybrydowa detekcja mowy na kanale Side zamiast ASR

Redakcja potrzebuje szybko wycinać wejścia prowadzących z wielogodzinnych emisji radiowych na zwykłych komputerach biurowych bez GPU i w trybie offline, bez potrzeby generowania transkrypcji tekstu. Stosujemy architekturę rozdzieloną na dwa tryby:
- **Tryb z bedem (Bed-First + wyrównany profil Mid/Side):** najpierw szybki wsadowy skan Log-CQT/Delta + FFT po kanale Side (`L - R`) w `11025 Hz` wykrywa wszystkie regiony z wybranym bedem, następnie pełnorozdzielcza analiza `22050 Hz` doprecyzowuje krawędzie i weryfikuje próg detekcji, a na końcu lokalnie wyrównany w czasie profil stosunku `Mid/Side` w paśmie mowy (300-3400 Hz) odcina czysto instrumentalne intra/outro beda oraz odrzuca przypadkowe włączenia beda bez głosu prowadzącego.
- **Tryb bez beda:** lekka segmentacja mowy (`inaSpeechSegmenter` z krokiem 80 ms i liniową interpolacją prawdopodobieństw do siatki 20 ms przed dekoderem Viterbiego) połączona z oceną charakteru mowy (`ocen_mowe_bez_beda`).

## Considered Options

- **Transkrypcja ASR (np. Whisper)**: odrzucona ze względu na wysoki czas obliczeń na CPU bez GPU, duży rozmiar modeli i fakt, że tekst nie jest redakcji potrzebny do rozpoznania znanego beda.
- **Sam detektor aktywności głosu (VAD)**: odrzucony, ponieważ przepuszcza wokale w piosenkach, dżingle i reklamy bez odróżniania, czy pod głosem gra właściwy bed.
- **Mono-VAD (`inaSpeechSegmenter`) jako twarda bramka przed detekcją beda**: początkowo używane, ale przy głośnym, wyraźnym bedzie pod głosem prowadzącego mono-VAD klasyfikował większość wypowiedzi jako `music` (pomijając nawet ~88% czasu wejść mimo korelacji beda 0.62-0.95). W trybie z bedem zastąpione przez skanowanie najpierw po bedzie i weryfikację głosu na bazie nadmiaru energii w kanale Mid względem wyrównanego profilu beda.
- **Domyślne próbkowanie CNN co 20 ms (`step=2`) w trybie bez beda**: odrzucone jako domyślny tryb po pomiarach wydajności (3 godziny nagrania zajmowały ~6 minut i alokowały ~3 GB RAM na plik); przejście na krok 80 ms (nadal 88% nakładania na oknie 680 ms) i skompilowany graf `@tf.function` skróciło czas do ~1 min 30 s przy zachowaniu granic mieszczących się z zapasem w marginesie krawędzi 150 ms.

## Consequences

- W trybie z bedem aplikacja nie musi ładować modelu TensorFlow/`inaSpeechSegmenter`, co przyspiesza start, obniża zużycie RAM i utrzymuje pełną czułość nawet przy bardzo głośnym bedzie.
- W trybie z bedem kanał Side zakłada, że głos prowadzącego leży w centrum panoramy stereo, a bed jest stereofoniczny; dla nagrań lub bedów mono redaktor wyłącza tę opcję w Ustawieniach zaawansowanych (wtedy działa wariant mono z ochroną przed czystym, identycznym bedem bez głosu).
- Detekcja nie rozumie treści wypowiedzi (nie potrafi np. wyciąć konkretnego tematu rozmowy), a jedynie rozróżnia mowę na zadanym bedzie (lub mowę mówioną w trybie bez beda) od muzyki.
