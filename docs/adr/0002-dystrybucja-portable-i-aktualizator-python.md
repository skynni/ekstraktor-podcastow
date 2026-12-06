---
status: accepted
---

# Dystrybucja portable Windows i dwuetapowy aktualizator w czystym Pythonie

Komputery redakcyjne działają pod Windows (często bez uprawnień administratora i bez lokalnej instalacji Pythona/FFmpeg), a projekt nie posiada płatnego certyfikatu podpisywania kodu (Code Signing), przez co Windows SmartScreen i antywirusy szczególnie surowo reagują na niepodpisane instalatory oraz skrypty `.bat`/PowerShell modyfikujące pliki wykonywalne. Zdecydowaliśmy się na dystrybucję jako paczka portable (`PyInstaller --onedir` z dołączonym `ffmpeg`/`ffprobe` i wagami modelu offline) oraz wbudowany, dwuetapowy aktualizator w czystym Pythonie (`aktualizator.py`), który rozpakowuje zweryfikowane przez `SHA256SUMS.txt` wydanie do `_update_staging/`, podmienia wyłącznie pliki aplikacji w tym samym folderze z uruchomionego stamtąd lekkiego procesu pomocniczego (przed importem Qt/TensorFlow), a w razie blokady systemu otwiera `_update_staging/` z instrukcją ręcznego przeniesienia plików.

## Considered Options

- **Klasyczny instalator Windows (Inno Setup / MSI)**: odrzucony ze względu na brak uprawnień administratora na części stanowisk oraz silniejsze ostrzeżenia SmartScreen dla niepodpisanego instalatora.
- **Podmiana przez skrypt `.bat` / PowerShell**: odrzucona, ponieważ uruchamianie skryptów powłoki usuwających `.exe` z niepodpisanej aplikacji jest typowym wzorcem powodującym fałszywe alarmy antywirusów.
- **Rozpakowywanie każdej wersji do nowego katalogu z numerem wersji**: odrzucone, ponieważ zrywa skróty na pulpicie i pasku zadań redaktorów oraz rozprasza ich konfigurację i foldery robocze.

## Consequences

- Skróty w systemie Windows i wszystkie Dane użytkownika (`ustawienia_ui.json`, `bedy_uzytkownika.json`, `nagrania/`, `Podcasty/`, własne pliki w `Bedy/`, starszy `wyniki/` oraz prywatne pliki w katalogu programu) pozostają na miejscu po każdej aktualizacji.
- Wczesna obsługa flag `--zastosuj-aktualizacje` i `--posprzataj-aktualizacje` na początku `Ekstraktor_podcastow.py` musi pozostać przed ciężkimi importami GUI/ML, aby proces pomocniczy działał szybko i nie ładował niepotrzebnych DLL.
- Paczka portable ma większy rozmiar (kilkaset MB przez TensorFlow, PySide6 i FFmpeg), ale działa od razu po rozpakowaniu i bez dostępu do internetu.
