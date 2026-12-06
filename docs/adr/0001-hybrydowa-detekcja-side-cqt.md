---
status: accepted
---

# Hybrydowa detekcja mowy na kanale Side zamiast ASR

Redakcja potrzebuje szybko wycinać wejścia prowadzących z wielogodzinnych emisji radiowych na zwykłych komputerach biurowych bez GPU i w trybie offline, bez potrzeby generowania transkrypcji tekstu. Zdecydowaliśmy się na dwuetapowy potok: lekką segmentację mowy (`inaSpeechSegmenter` z krokiem 80 ms i liniową interpolacją prawdopodobieństw do siatki 20 ms przed dekoderem Viterbiego) połączoną z kołową korelacją FFT na widmie Log-CQT/Delta wyliczanym z kanału Side (`L - R`).

## Considered Options

- **Transkrypcja ASR (np. Whisper)**: odrzucona ze względu na wysoki czas obliczeń na CPU bez GPU, duży rozmiar modeli i fakt, że tekst nie jest redakcji potrzebny do rozpoznania znanego beda.
- **Sam detektor aktywności głosu (VAD)**: odrzucony, ponieważ przepuszcza wokale w piosenkach, dżingle i reklamy bez odróżniania, czy pod głosem gra właściwy bed.
- **Domyślne próbkowanie CNN co 20 ms (`step=2`)**: odrzucone jako domyślny tryb po pomiarach wydajności (3 godziny nagrania zajmowały ~6 minut i alokowały ~3 GB RAM na plik); przejście na krok 80 ms (nadal 88% nakładania na oknie 680 ms) i skompilowany graf `@tf.function` skróciło czas do ~1 min 30 s przy zachowaniu granic mieszczących się z zapasem w marginesie krawędzi 150 ms.

## Consequences

- W trybie z bedem kanał Side zakłada, że głos prowadzącego leży w centrum panoramy stereo, a bed jest stereofoniczny; dla nagrań lub bedów mono redaktor musi ręcznie wyłączyć tę opcję w Ustawieniach zaawansowanych.
- Detekcja nie rozumie treści wypowiedzi (nie potrafi np. wyciąć konkretnego tematu rozmowy), a jedynie rozróżnia mowę na zadanym bedzie (lub mowę mówioną w trybie bez beda) od muzyki.
