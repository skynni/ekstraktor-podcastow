# Ekstraktor podcastów

Kontekst redakcyjny wyodrębniania wypowiedzi prowadzących z surowych nagrań emisji radiowej, składania ich w gotowe podcasty oraz przygotowywania opcjonalnych projektów montażowych do ręcznych poprawek.

## Language

### Materiał audio i produkty

**Nagranie źródłowe**:
Surowy plik dźwiękowy z emisji radiowej (pojedynczy lub dostarczony w archiwum) stanowiący wejście do analizy; nagrania z jednego pasma mają nazwy układające się chronologicznie alfabetycznie (np. przedziały godzinowe).
_Avoid_: Plik audio, źródło, materiał

**Wejście**:
Pojedyncza, ciągła wypowiedź prowadzącego wykryta w nagraniu źródłowym (po ewentualnym scaleniu krótkich przerw).
_Avoid_: Wycinek, fragment, klip, segment

**Podcast**:
Końcowy plik dźwiękowy złożony ze wszystkich zaakceptowanych wejść z jednego pasma, rozdzielonych krótką ciszą i gotowy do publikacji.
_Avoid_: Plik wynikowy, połączona mowa, nagranie wyjściowe

**Projekt REAPER**:
Opcjonalny plik projektu montażowego generowany na żądanie po analizie, służący do ręcznego poprawiania krawędzi wejść bezpośrednio na oryginalnych nagraniach źródłowych.
_Avoid_: Kopia zapasowa projektu, główny wynik

### Organizacja pracy i nazewnictwo

**Pasmo**:
Pojedynczy blok antenowy lub audycja złożona z jednego lub więcej nagrań źródłowych, wyboru beda (lub trybu bez beda), sufiksu oraz daty audycji, z której powstaje dokładnie jeden podcast.
_Avoid_: Zadanie, analiza pojedyncza, paczka

**Kolejka**:
Uporządkowana lista wielu pasm przetwarzanych sekwencyjnie w jednym uruchomieniu; różne pozycje mogą korzystać z tego samego beda.
_Avoid_: Tryb wsadowy, lista zadań

**Pozycja kolejki**:
Pojedyncze pasmo dodane do kolejki z własnym zestawem nagrań źródłowych, bedem, sufiksem oraz datą audycji.
_Avoid_: Wiersz, element kolejki

**Data audycji**:
Data przypisywana do nazwy podcastu; domyślnie odpowiada dacie początku pasma (pierwszego nagrania źródłowego w kolejności), może być nadpisana ręcznie przez redaktora, a kolizje nazw nigdy nie nadpisują istniejącego podcastu.
_Avoid_: Data pliku, data eksportu

**Sufiks**:
Krótki identyfikator dopisywany po dacie w nazwie podcastu, pozwalający rozróżniać audycje i pasma w jednym wspólnym folderze docelowym bez tworzenia podfolderów.
_Avoid_: Dopisek, tag

### Podkłady i detekcja mowy

**Bed**:
Wzorcowy podkład muzyczny używany do odróżnienia wypowiedzi prowadzącego od pozostałej zawartości emisji (piosenek, dżingli, reklam); występuje jako bed domyślny, zapisany przez redaktora lub jednorazowy.
_Avoid_: Podkład, tło muzyczne, muzyka

**Tryb z bedem**:
Tryb analizy akceptujący wyłącznie te wypowiedzi prowadzącego, pod którymi wykryto wybrany bed.
_Avoid_: Tryb standardowy

**Tryb bez beda**:
Tryb analizy wyodrębniający wypowiedzi mówione na dowolnym lub nieznanym tle i odrzucający utwory muzyczne bez wskazywania pliku wzorcowego.
_Avoid_: Sama mowa

**Próg detekcji**:
Parametr czułości decydujący o zakwalifikowaniu fragmentu mowy do podcastu - w trybie z bedem oznacza minimalne podobieństwo do wzorca beda, a w trybie bez beda minimalną pewność, że fragment jest mową mówioną.
_Avoid_: Próg podobieństwa, czułość

**Kanał Side**:
Składowa różnicowa sygnału stereo wyciszająca głos prowadzącego ze środka panoramy i uwypuklająca stereofoniczny bed (nie ma zastosowania do nagrań mono).
_Avoid_: Tryb stereo, odjęcie wokalu

**Scalanie przerw**:
Reguła łącząca sąsiednie wypowiedzi rozdzielone krótką pauzą prowadzącego w jedno ciągłe wejście zamiast dzielić je sztuczną ciszą.
_Avoid_: Klejenie fragmentów

### Własność danych i cykl życia

**Dane użytkownika**:
Wszystkie zasoby i konfiguracja należące do redaktora w katalogu roboczym aplikacji (ustawienia, lista własnych bedów, nagrania źródłowe, gotowe podcasty oraz prywatne pliki umieszczone obok programu), których aplikacja nigdy nie usuwa ani nie nadpisuje automatycznie.
_Avoid_: Pliki robocze aplikacji

**Reset fabryczny**:
Przywrócenie domyślnej konfiguracji aplikacji oraz wyczyszczenie kolejki i listy własnych bedów bez usuwania jakichkolwiek fizycznych plików dźwiękowych redaktora.
_Avoid_: Czyszczenie danych, reinstalacja
