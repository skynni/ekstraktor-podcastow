import os
import sys
import ctypes
import subprocess
import multiprocessing

from aktualizator import (
    NAZWA_FOLDERU_STAGING,
    czy_katalog_zapisywalny,
    obsluz_argumenty_aktualizacji,
    pobierz_katalog_pobrane,
)

obsluz_argumenty_aktualizacji(sys.argv)

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    ComboBox,
    FluentIcon,
    FluentWidget,
    InfoBar,
    InfoBarIcon,
    InfoBarPosition,
    LineEdit,
    MessageBox,
    PopUpAniStackedWidget,
    PrimaryPushButton,
    PushButton,
    PushSettingCard,
    ScrollArea,
    SettingCard,
    SettingCardGroup,
    StrongBodyLabel,
    SwitchButton,
    TableWidget,
    Theme,
    TitleLabel,
    ToolButton,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    isDarkTheme,
    setCustomStyleSheet,
    setTheme,
    setThemeColor,
)

from audio_engine import (
    DOMYSLNE_BEDY,
    DOMYSLNY_BED,
    DOMYSLNY_FOLDER_WEJSCIOWY,
    DOMYSLNY_FOLDER_WYJSCIOWY,
    DOMYSLNY_PROG,
    DOMYSLNY_SIDE,
    DOMYSLNY_SUFIKS_BRAK_BEDA,
    DOMYSLNE_SCALANIE_PRZERW,
    DOMYSLNE_SKROTY,
    ETYKIETY_SKROTOW,
    KATALOG_SKRYPTU,
    NAZWA_FOLDERU_BEDY,
    PLIK_KONFIGURACJI,
    QT_FILTR_AUDIO,
    QT_FILTR_WEJSCIE,
    ROZSZERZENIA_AUDIO,
    ROZSZERZENIA_WEJSCIOWE,
    SilnikAudio,
    WERSJA_APLIKACJI,
    ZAREZERWOWANE_NAZWY_BEDOW,
    czy_dostepny_ffmpeg,
    czy_plik_beda_mozna_usunac,
    czy_plik_w_folderze_bedow,
    formatuj_skrot_do_wyswietlenia,
    formatuj_wybrane_pliki,
    normalizuj_sciezke_wyjsciowa,
    normalizuj_skrot,
    odmien_pliki,
    otworz_folder,
    otworz_plik,
    otworz_url,
    rozwiaz_sciezke_folderu,
    sciezka_zapisanego_beda,
    skopiuj_bed_do_folderu_programu,
    unikalna_sciezka_wyjsciowa,
    utworz_projekt_reaper,
    waliduj_pliki_wejsciowe,
    waliduj_skrot,
    waliduj_sufiks,
    wczytaj_bedy,
    wczytaj_ustawienia_ui,
    wykryj_date_z_pliku_bez_rozpakowywania,
    zapisz_bedy_do_pliku,
    zapisz_ustawienia_ui,
    znajdz_ikone_aplikacji,
    znajdz_reapera,
)
from ui_widgets import (
    DropZoneWidget,
    DymekPostepuAnalizy,
    KartaSkrotowKlawiszowych,
    KartaZUpuszczaniem,
    OknoEdycjiBedaDialog,
    OknoEdycjiPozycjiKolejkiDialog,
    OknoGotowejAktualizacjiDialog,
    OknoParametrowDialog,
    OknoZakonczeniaDialog,
    PrzelacznikSegmentowy,
    UstawieniaZaawansowaneCard,
    WatekPobieraniaAktualizacji,
    WatekPrzetwarzania,
    WatekSprawdzaniaAktualizacji,
    WyborDatyPicker,
    wydobadz_upuszczone_sciezki,
)


def _utworz_przewijana_strone(nazwa_obiektu, parent=None):
    strona = QWidget(parent)
    strona.setObjectName(nazwa_obiektu)
    uklad_zew = QVBoxLayout(strona)
    uklad_zew.setContentsMargins(0, 0, 0, 0)
    uklad_zew.setSpacing(0)

    scroll = ScrollArea(strona)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.enableTransparentBackground()

    kontener = QWidget()
    kontener.setStyleSheet("QWidget { background: transparent; }")
    uklad_tresc = QVBoxLayout(kontener)
    uklad_tresc.setContentsMargins(28, 18, 28, 14)
    uklad_tresc.setSpacing(12)

    scroll.setWidget(kontener)
    uklad_zew.addWidget(scroll, 1)
    return strona, uklad_zew, uklad_tresc, scroll


class OknoGlowne(FluentWidget):
    """Główne okno aplikacji Ekstraktor podcastów w stylu Windows 11 Fluent Design."""

    def __init__(self):
        self.dymek_postepu = None
        self._dymek_aktualizacji = None
        super().__init__()
        self.setWindowTitle("Ekstraktor podcastów")
        self._sciezka_ikony = znajdz_ikone_aplikacji()
        if self._sciezka_ikony:
            self.setWindowIcon(QIcon(self._sciezka_ikony))
        self.resize(960, 680)
        self.setMinimumSize(820, 620)
        self.setAcceptDrops(True)

        self._timer_ukryj_overlay = QTimer(self)
        self._timer_ukryj_overlay.setSingleShot(True)
        self._timer_ukryj_overlay.timeout.connect(self._ukryj_wszystkie_overlaye)

        self.silnik = SilnikAudio()
        self.watek_roboczy = None
        self.watek_aktualizacji = None
        self.watek_pobierania_aktualizacji = None
        self._info_aktualizacji = None
        self._gotowa_aktualizacja = None
        self._baner_aktualizacji = None
        self._pobieranie_aktualizacji_aktywne = False
        self.przetwarzanie_aktywne = False
        self._przerywanie_w_toku = False
        self._synchronizacja_ustawien = False
        self._postep_maksimum = 0
        self._aktywny_tryb_analizy = "standard"

        self.bedy, self._blad_konfiguracji = wczytaj_bedy()
        self.ustawienia_ui = wczytaj_ustawienia_ui()
        self.kolejka = []
        self.standard_wybrane_pliki = []
        self.kolejka_wybrane_pliki = []

        # Wspólny stan ustawień (wczytany z ustawienia_ui.json)
        self._folder_wyjsciowy = self.ustawienia_ui.get(
            "folder_wyjsciowy", DOMYSLNY_FOLDER_WYJSCIOWY
        )
        self._folder_wejsciowy = self.ustawienia_ui.get(
            "folder_wejsciowy", DOMYSLNY_FOLDER_WEJSCIOWY
        )
        kandydat_kat = self.ustawienia_ui.get("ostatni_katalog", self._folder_wejsciowy)
        if kandydat_kat and os.path.isdir(kandydat_kat):
            self.ostatni_katalog = kandydat_kat
        elif os.path.isdir(self._folder_wejsciowy):
            self.ostatni_katalog = self._folder_wejsciowy
        elif os.path.isdir(DOMYSLNY_FOLDER_WEJSCIOWY):
            self.ostatni_katalog = DOMYSLNY_FOLDER_WEJSCIOWY
        else:
            self.ostatni_katalog = KATALOG_SKRYPTU
        self._ostatni_bed = self.ustawienia_ui.get("ostatni_bed", DOMYSLNY_BED)
        self._prog = self.ustawienia_ui.get("prog", DOMYSLNY_PROG)
        self._uzyj_side = self.ustawienia_ui.get("uzyj_side", DOMYSLNY_SIDE)
        self._scalaj_przerwy = self.ustawienia_ui.get(
            "scalaj_przerwy", DOMYSLNE_SCALANIE_PRZERW
        )
        self._skroty = dict(self.ustawienia_ui.get("skroty", DOMYSLNE_SKROTY))
        self._obiekty_skrotow = []
        self._nagrywanie_skrotu = False
        self._std_zrodlo_wybrane = False

        self._zastosuj_motyw(self.ustawienia_ui.get("motyw", "auto"), zapisz=False)
        setThemeColor("#0078D4")

        self._zbuduj_strone_analizy()
        self._zbuduj_strone_kolejki()
        self._zbuduj_strone_ustawien()
        self._zbuduj_nawigacje()

        self.odswiez_liste_bedow(zaznacz_nazwe=self._ostatni_bed)
        self._odswiez_licznik_folderu_standard()
        self._odswiez_podglad_nazwy_std()
        self._odswiez_podglad_nazwy_kol()
        self._zastosuj_skroty_klawiszowe()
        self._wycentruj_na_ekranie()

        if self._blad_konfiguracji:
            self.dopisz_log(
                f"OSTRZEŻENIE: Nie udało się wczytać {PLIK_KONFIGURACJI}: {self._blad_konfiguracji}"
            )
            QTimer.singleShot(250, self._pokaz_ostrzezenie_konfiguracji)

        if not czy_dostepny_ffmpeg():
            self.dopisz_log(
                "OSTRZEŻENIE: Nie wykryto programu FFmpeg (w folderze bin/ ani w systemowym PATH)."
            )
            QTimer.singleShot(350, self._pokaz_ostrzezenie_ffmpeg)

        QTimer.singleShot(1500, lambda: self.sprawdz_aktualizacje(reczne=False))

    def _zastosuj_skroty_klawiszowe(self):
        for skrot in self._obiekty_skrotow:
            skrot.setEnabled(False)
            skrot.deleteLater()
        self._obiekty_skrotow.clear()

        mapa_akcji = {
            "start": (self, Qt.ShortcutContext.WindowShortcut, self._skrot_uruchom),
            "przerwij_lub_wroc": (self, Qt.ShortcutContext.WindowShortcut, self._skrot_escape),
            "usun_z_kolejki": (
                self.tabela_kolejki,
                Qt.ShortcutContext.WidgetWithChildrenShortcut,
                self.usun_z_kolejki,
            ),
            "otworz_wyniki": (self, Qt.ShortcutContext.WindowShortcut, self.otworz_folder_wynikow),
            "otworz_ustawienia": (self, Qt.ShortcutContext.WindowShortcut, self.przelacz_ustawienia),
            "przelacz_tryb": (self, Qt.ShortcutContext.WindowShortcut, self._skrot_przelacz_tryb),
        }

        for klucz, (rodzic, kontekst, callback) in mapa_akcji.items():
            seq = normalizuj_skrot(self._skroty.get(klucz, ""))
            if not seq:
                continue
            warianty = [seq]
            if seq == "Return" or seq.endswith("+Return"):
                warianty.append(seq[:-6] + "Enter")
            for wariant in warianty:
                sc = QShortcut(QKeySequence(wariant), rodzic, context=kontekst)
                sc.setEnabled(not self._nagrywanie_skrotu)
                sc.activated.connect(callback)
                self._obiekty_skrotow.append(sc)

        self._odswiez_podpowiedzi_skrotow_przyciskow()

    def _odswiez_podpowiedzi_skrotow_przyciskow(self):
        if hasattr(self, "btn_folder_wynikow"):
            sk = self._skroty.get("otworz_wyniki", "")
            dopisek = f" ({formatuj_skrot_do_wyswietlenia(sk)})" if sk else ""
            self.btn_folder_wynikow.setToolTip(f"Otwórz folder wyników{dopisek}")
        if hasattr(self, "btn_ustawienia"):
            sk = self._skroty.get("otworz_ustawienia", "")
            dopisek = f" ({formatuj_skrot_do_wyswietlenia(sk)})" if sk else ""
            self.btn_ustawienia.setToolTip(f"Ustawienia{dopisek}")

    def _ustaw_pauze_skrotow(self, pauza):
        self._nagrywanie_skrotu = bool(pauza)
        for skrot in self._obiekty_skrotow:
            skrot.setEnabled(not self._nagrywanie_skrotu)

    def _zmien_skrot_klawiszowy(self, klucz, nowa_sekwencja):
        norm = normalizuj_skrot(nowa_sekwencja)
        poprzedni = normalizuj_skrot(self._skroty.get(klucz, ""))
        if norm == poprzedni:
            self.karta_skrotow.odswiez_skroty(self._skroty)
            return

        poprawny, blad = waliduj_skrot(klucz, norm, self._skroty)
        if not poprawny:
            self.karta_skrotow.odswiez_skroty(self._skroty)
            self._pokaz_ostrzezenie("Nie można przypisać skrótu", blad)
            return

        self._skroty[klucz] = norm
        self._zapisz_ustawienia_trwale()
        self._zastosuj_skroty_klawiszowe()
        self.karta_skrotow.odswiez_skroty(self._skroty)

        nazwa_akcji = ETYKIETY_SKROTOW.get(klucz, klucz)
        if norm:
            self._pokaz_sukces(
                "Zapisano skrót",
                f"{nazwa_akcji}: {formatuj_skrot_do_wyswietlenia(norm)}",
            )
        else:
            self._pokaz_info("Wyłączono skrót", f"Usunięto skrót dla: {nazwa_akcji}.")

    def _resetuj_skroty_klawiszowe(self):
        self._skroty = dict(DOMYSLNE_SKROTY)
        self._zapisz_ustawienia_trwale()
        self._zastosuj_skroty_klawiszowe()
        self.karta_skrotow.odswiez_skroty(self._skroty)
        self._pokaz_sukces("Przywrócono domyślne", "Przywrócono domyślne skróty klawiszowe.")

    def _skrot_uruchom(self):
        if self.przetwarzanie_aktywne:
            return
        if self.stackedWidget.currentWidget() is self.widok_roboczy:
            self._uruchom_aktywny_tryb()

    def _skrot_escape(self):
        if self.stackedWidget.currentWidget() is self.strona_ustawien:
            self.przelacz_ustawienia()
        elif self.przetwarzanie_aktywne:
            self.przerwij_analize()

    def _skrot_przelacz_tryb(self):
        if self.przetwarzanie_aktywne:
            return
        if self.stackedWidget.currentWidget() is self.widok_roboczy:
            self._ustaw_tryb_kolejki(not self.sw_tryb_kolejki.isChecked())

    def _pokaz_ostrzezenie_ffmpeg(self):
        InfoBar.warning(
            title="Nie wykryto FFmpeg",
            content="Brak ffmpeg.exe w folderze bin/ i w PATH. Bez niego analiza plików audio nie zadziała.",
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=8000,
            parent=self,
        )

    # --- Sprawdzanie i pobieranie aktualizacji z GitHuba ---

    def sprawdz_aktualizacje(self, reczne=False):
        if self.watek_aktualizacji is not None and self.watek_aktualizacji.isRunning():
            return
        if self._pobieranie_aktualizacji_aktywne:
            return
        if reczne and hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(False)
            self.btn_sprawdz_aktualizacje.setText("Sprawdzanie...")

        self.watek_aktualizacji = WatekSprawdzaniaAktualizacji(reczne=reczne, parent=self)
        self.watek_aktualizacji.wynik_signal.connect(self._po_sprawdzeniu_aktualizacji)
        self.watek_aktualizacji.finished.connect(self._wyczysc_watek_aktualizacji)
        self.watek_aktualizacji.start()

    def _wyczysc_watek_aktualizacji(self):
        watek = self.watek_aktualizacji
        self.watek_aktualizacji = None
        if watek is not None:
            watek.deleteLater()

    def _wyczysc_watek_pobierania_aktualizacji(self):
        watek = self.watek_pobierania_aktualizacji
        self.watek_pobierania_aktualizacji = None
        if watek is not None:
            watek.deleteLater()

    def _otworz_strone_aktualizacji(self):
        info = self._info_aktualizacji or {}
        url = info.get("url_pobrania")
        if url:
            otworz_url(url)

    def _zamknij_baner_aktualizacji(self):
        if self._baner_aktualizacji is not None:
            try:
                self._baner_aktualizacji.close()
            except RuntimeError:
                pass
            self._baner_aktualizacji = None

    def _odswiez_przycisk_aktualizacji(self):
        if not hasattr(self, "btn_pobierz_aktualizacje"):
            return
        info = self._info_aktualizacji
        if not info or not info.get("dostepna") or not info.get("nowa_wersja"):
            self.btn_pobierz_aktualizacje.hide()
            return

        nowa = info["nowa_wersja"]
        gotowa = self._gotowa_aktualizacja
        if (
            gotowa
            and gotowa.get("nowa_wersja") == nowa
            and os.path.isfile(gotowa.get("sciezka_exe", ""))
        ):
            self.btn_pobierz_aktualizacje.setEnabled(True)
            tekst = (
                "Przejdź do nowszej wersji aplikacji"
                if gotowa.get("czy_in_place")
                else "Otwórz folder nowej wersji"
            )
            self.btn_pobierz_aktualizacje.setText(tekst)
            self.btn_pobierz_aktualizacje.show()
        elif self._pobieranie_aktualizacji_aktywne:
            self.btn_pobierz_aktualizacje.setEnabled(False)
            self.btn_pobierz_aktualizacje.setText("Pobieranie...")
            self.btn_pobierz_aktualizacje.show()
        else:
            self.btn_pobierz_aktualizacje.setEnabled(True)
            self.btn_pobierz_aktualizacje.setText(f"Pobierz {nowa}")
            self.btn_pobierz_aktualizacje.show()

    def _pokaz_powiadomienie_aktualizacji(self, nowa_wersja):
        self._zamknij_baner_aktualizacji()
        info = self._info_aktualizacji or {}
        ma_zip = bool(info.get("url_zip"))
        tresc = (
            f"Aktualna wersja: v{WERSJA_APLIKACJI}. Kliknij poniżej, aby pobrać i przygotować aktualizację."
            if ma_zip
            else f"Aktualna wersja: v{WERSJA_APLIKACJI}. Otwórz stronę wydania na GitHubie."
        )
        bar = InfoBar(
            icon=InfoBarIcon.INFORMATION,
            title=f"Dostępna nowa wersja ({nowa_wersja})",
            content=tresc,
            orient=Qt.Orientation.Vertical,
            isClosable=True,
            duration=-1,
            position=InfoBarPosition.TOP,
            parent=self,
        )
        gotowa = self._gotowa_aktualizacja
        if (
            gotowa
            and gotowa.get("nowa_wersja") == nowa_wersja
            and os.path.isfile(gotowa.get("sciezka_exe", ""))
        ):
            etykieta_btn = (
                "Przejdź do nowszej wersji aplikacji"
                if gotowa.get("czy_in_place")
                else "Otwórz folder nowej wersji"
            )
        else:
            etykieta_btn = f"Pobierz {nowa_wersja}"

        btn_pobierz = PrimaryPushButton(FluentIcon.DOWNLOAD, etykieta_btn, bar)
        btn_pobierz.setFixedHeight(30)
        btn_pobierz.clicked.connect(self.rozpocznij_pobieranie_aktualizacji)
        bar.addWidget(btn_pobierz)
        bar.show()
        self._baner_aktualizacji = bar
        return bar

    def _po_sprawdzeniu_aktualizacji(self, wynik, reczne):
        if hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(True)
            self.btn_sprawdz_aktualizacje.setText("Sprawdź aktualizacje")

        if wynik.get("blad"):
            if reczne:
                self._pokaz_ostrzezenie(
                    "Brak połączenia z GitHubem",
                    "Nie udało się sprawdzić aktualizacji. Sprawdź połączenie z siecią lub spróbuj ponownie później.",
                )
            return

        if wynik.get("dostepna") and wynik.get("nowa_wersja"):
            self._info_aktualizacji = wynik
            nowa = wynik["nowa_wersja"]
            self._odswiez_przycisk_aktualizacji()
            self._pokaz_powiadomienie_aktualizacji(nowa)
        elif reczne:
            self._pokaz_sukces(
                "Aplikacja jest aktualna",
                f"Korzystasz z najnowszej wersji (v{WERSJA_APLIKACJI}).",
            )

    def _wyznacz_katalog_pobrania_aktualizacji(self, nowa_wersja):
        bezpieczna_nazwa = (
            "".join(c if (c.isalnum() or c in "._-") else "_" for c in nowa_wersja).strip("_")
            or "nowa"
        )
        czy_in_place = bool(getattr(sys, "frozen", False)) and czy_katalog_zapisywalny(
            KATALOG_SKRYPTU
        )
        if czy_in_place:
            return os.path.join(KATALOG_SKRYPTU, NAZWA_FOLDERU_STAGING), True
        katalog_pobrane = os.path.join(
            pobierz_katalog_pobrane(), f"Ekstraktor_podcastow_{bezpieczna_nazwa}"
        )
        return katalog_pobrane, False

    def _otworz_dymek_aktualizacji(self, nowa_wersja):
        if self._dymek_aktualizacji is not None:
            try:
                self._dymek_aktualizacji.close()
            except RuntimeError:
                pass
            self._dymek_aktualizacji = None

        self._dymek_aktualizacji = DymekPostepuAnalizy(
            f"Pobieranie {nowa_wersja}...",
            "Łączenie z GitHubem...",
            self,
            podpowiedz_zamkniecia="Anuluj pobieranie aktualizacji",
        )
        self._dymek_aktualizacji.closedSignal.connect(self._przy_zamknieciu_dymka_aktualizacji)
        self._dymek_aktualizacji.show()
        self._dymek_aktualizacji.raise_()

    def rozpocznij_pobieranie_aktualizacji(self):
        info = self._info_aktualizacji or {}
        nowa = info.get("nowa_wersja")
        if not nowa:
            return

        gotowa = self._gotowa_aktualizacja
        if (
            gotowa
            and gotowa.get("nowa_wersja") == nowa
            and os.path.isfile(gotowa.get("sciezka_exe", ""))
        ):
            self._zamknij_baner_aktualizacji()
            self._pokaz_okno_gotowej_aktualizacji(gotowa)
            return

        if self._pobieranie_aktualizacji_aktywne:
            return

        if self.przetwarzanie_aktywne:
            self._pokaz_ostrzezenie(
                "Analiza w toku",
                "Poczekaj na zakończenie bieżącej analizy przed pobraniem aktualizacji.",
            )
            return

        url_zip = info.get("url_zip")
        if not url_zip:
            self._otworz_strone_aktualizacji()
            return

        katalog_docelowy, czy_in_place = self._wyznacz_katalog_pobrania_aktualizacji(nowa)

        self._zamknij_baner_aktualizacji()
        self._pobieranie_aktualizacji_aktywne = True
        self._odswiez_przycisk_aktualizacji()
        if hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(False)

        self._otworz_dymek_aktualizacji(nowa)

        parametry = {
            "url_zip": url_zip,
            "nazwa_zip": info.get("nazwa_zip"),
            "url_sha256": info.get("url_sha256"),
            "katalog_docelowy": katalog_docelowy,
            "czy_in_place": czy_in_place,
            "rozmiar_oczekiwany": info.get("rozmiar_zip"),
        }
        self.watek_pobierania_aktualizacji = WatekPobieraniaAktualizacji(parametry, parent=self)
        self.watek_pobierania_aktualizacji.postep_signal.connect(
            self._aktualizuj_postep_aktualizacji
        )
        self.watek_pobierania_aktualizacji.status_signal.connect(
            self._ustaw_status_aktualizacji
        )
        self.watek_pobierania_aktualizacji.zakonczono_signal.connect(
            self._po_pobraniu_aktualizacji
        )
        self.watek_pobierania_aktualizacji.przerwano_signal.connect(
            self._po_przerwaniu_aktualizacji
        )
        self.watek_pobierania_aktualizacji.blad_signal.connect(self._po_bledzie_aktualizacji)
        self.watek_pobierania_aktualizacji.finished.connect(
            self._wyczysc_watek_pobierania_aktualizacji
        )
        self.watek_pobierania_aktualizacji.start()

    def _przy_zamknieciu_dymka_aktualizacji(self):
        self._dymek_aktualizacji = None
        if self._pobieranie_aktualizacji_aktywne:
            self._przerwij_pobieranie_aktualizacji()

    def _przerwij_pobieranie_aktualizacji(self):
        if self.watek_pobierania_aktualizacji is not None:
            self.watek_pobierania_aktualizacji.przerwij()

    def _aktualizuj_postep_aktualizacji(self, pobrane_kb, calkowite_kb):
        if self._dymek_aktualizacji is None:
            return
        nowa = (self._info_aktualizacji or {}).get("nowa_wersja") or ""
        pobrane_mb = pobrane_kb / 1024.0
        try:
            if calkowite_kb > 0:
                procent = min(100, max(0, int(round(100 * pobrane_kb / calkowite_kb))))
                calk_mb = calkowite_kb / 1024.0
                self._dymek_aktualizacji.ustaw_tytul(f"Pobieranie {nowa} ({procent}%)...")
                self._dymek_aktualizacji.ustaw_tresc(f"{pobrane_mb:.1f} / {calk_mb:.1f} MB")
            else:
                self._dymek_aktualizacji.ustaw_tytul(f"Pobieranie {nowa}...")
                self._dymek_aktualizacji.ustaw_tresc(f"Pobrano {pobrane_mb:.1f} MB")
        except RuntimeError:
            self._dymek_aktualizacji = None

    def _ustaw_status_aktualizacji(self, tekst):
        if self._dymek_aktualizacji is not None:
            try:
                self._dymek_aktualizacji.ustaw_tresc(tekst)
            except RuntimeError:
                self._dymek_aktualizacji = None

    def _po_pobraniu_aktualizacji(self, wynik):
        self._pobieranie_aktualizacji_aktywne = False
        nowa = (self._info_aktualizacji or {}).get("nowa_wersja") or "nowa wersja"
        wynik["nowa_wersja"] = nowa
        self._gotowa_aktualizacja = wynik

        if hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(True)
        self._odswiez_przycisk_aktualizacji()

        if self._dymek_aktualizacji is not None:
            try:
                self._dymek_aktualizacji.zakoncz_sukcesem(
                    f"Pobrano {nowa}",
                    "Nowa wersja jest gotowa do uruchomienia.",
                )
            except RuntimeError:
                pass
            self._dymek_aktualizacji = None

        QApplication.alert(self, 0)
        self._pokaz_okno_gotowej_aktualizacji(wynik)

    def _pokaz_okno_gotowej_aktualizacji(self, wynik):
        nowa = wynik.get("nowa_wersja") or ""
        dialog = OknoGotowejAktualizacjiDialog(nowa, wynik, parent=self)
        if dialog.exec():
            if wynik.get("czy_in_place"):
                self._przejdz_do_nowszej_wersji(wynik)
            else:
                try:
                    otworz_folder(wynik["katalog_nowej_wersji"])
                except Exception as e:
                    self._pokaz_blad_toast("Nie można otworzyć folderu", str(e))

    def _przejdz_do_nowszej_wersji(self, wynik):
        if self.przetwarzanie_aktywne:
            self._pokaz_ostrzezenie(
                "Analiza w toku",
                "Poczekaj na zakończenie bieżącej analizy przed przejściem do nowej wersji.",
            )
            return

        sciezka_exe = wynik.get("sciezka_exe")
        katalog_staging = wynik.get("katalog_nowej_wersji")
        try:
            if not sciezka_exe or not os.path.isfile(sciezka_exe):
                raise FileNotFoundError(f"Nie znaleziono pliku: {sciezka_exe}")
            subprocess.Popen(
                [
                    sciezka_exe,
                    "--zastosuj-aktualizacje",
                    KATALOG_SKRYPTU,
                    "--czekaj-pid",
                    str(os.getpid()),
                ],
                cwd=katalog_staging,
            )
        except Exception as e:
            if katalog_staging and os.path.isdir(katalog_staging):
                try:
                    otworz_folder(katalog_staging)
                except Exception:
                    pass
            self._pokaz_blad_okno(
                "Wymagane ręczne dokończenie aktualizacji",
                "System Windows lub program antywirusowy zablokował automatyczne uruchomienie nowej wersji.\n\n"
                f"Otwarto folder '{NAZWA_FOLDERU_STAGING}'. Aby dokończyć aktualizację:\n"
                "1. Zamknij ten program.\n"
                f"2. Przenieś całą zawartość folderu '{NAZWA_FOLDERU_STAGING}' do głównego folderu aplikacji.\n"
                "3. Wybierz 'Zastąp pliki w miejscu docelowym'.\n\n"
                "Twoje ustawienia, bedy, nagrania i wyniki pozostaną nienaruszone.\n\n"
                f"Szczegóły: {e}",
            )
            return

        QApplication.quit()

    def _po_przerwaniu_aktualizacji(self):
        self._pobieranie_aktualizacji_aktywne = False
        if hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(True)
        self._odswiez_przycisk_aktualizacji()

        if self._dymek_aktualizacji is not None:
            try:
                self._dymek_aktualizacji.zakoncz_przerwaniem(
                    "Pobieranie przerwane",
                    "Pobieranie aktualizacji zostało anulowane.",
                )
            except RuntimeError:
                pass
            self._dymek_aktualizacji = None
        else:
            self._pokaz_info("Pobieranie przerwane", "Pobieranie aktualizacji zostało anulowane.")

    def _po_bledzie_aktualizacji(self, komunikat):
        self._pobieranie_aktualizacji_aktywne = False
        if hasattr(self, "btn_sprawdz_aktualizacje"):
            self.btn_sprawdz_aktualizacje.setEnabled(True)
        self._odswiez_przycisk_aktualizacji()

        krotki = komunikat.splitlines()[0] if komunikat else "Nie udało się pobrać aktualizacji."
        if self._dymek_aktualizacji is not None:
            try:
                self._dymek_aktualizacji.zakoncz_przerwaniem("Błąd pobierania", krotki)
            except RuntimeError:
                pass
            self._dymek_aktualizacji = None

        okno = MessageBox(
            "Błąd pobierania aktualizacji",
            f"Nie udało się pobrać lub zweryfikować nowej wersji:\n\n{komunikat}\n\n"
            "Możesz spróbować ponownie później albo pobrać paczkę bezpośrednio ze strony GitHuba.",
            self,
        )
        okno.yesButton.setText("Otwórz GitHub")
        okno.cancelButton.setText("Zamknij")
        if okno.exec():
            self._otworz_strone_aktualizacji()

    def _wycentruj_na_ekranie(self):
        ekran = QApplication.primaryScreen()
        if not ekran:
            return
        geometria = ekran.availableGeometry()
        x = geometria.x() + (geometria.width() - self.width()) // 2
        y = geometria.y() + (geometria.height() - self.height()) // 2
        self.move(max(geometria.x(), x), max(geometria.y(), y))

    def _pokaz_ostrzezenie_konfiguracji(self):
        okno = MessageBox(
            "Błąd pliku konfiguracji",
            f"Nie udało się odczytać pliku z własnymi bedami:\n{PLIK_KONFIGURACJI}\n\n"
            f"Szczegóły: {self._blad_konfiguracji}\n"
            "Załadowano tylko bedy domyślne.",
            self,
        )
        okno.yesButton.setText("OK")
        okno.cancelButton.hide()
        okno.exec()

    # --- Powiadomienia (InfoBar) i pomocnicze dialogi ---

    def _pokaz_info(self, tytul, tresc):
        InfoBar.info(
            title=tytul,
            content=tresc,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=3200,
            parent=self,
        )

    def _pokaz_sukces(self, tytul, tresc):
        InfoBar.success(
            title=tytul,
            content=tresc,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=3200,
            parent=self,
        )

    def _pokaz_ostrzezenie(self, tytul, tresc):
        InfoBar.warning(
            title=tytul,
            content=tresc,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=4500,
            parent=self,
        )

    def _pokaz_blad_toast(self, tytul, tresc):
        InfoBar.error(
            title=tytul,
            content=tresc,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=4500,
            parent=self,
        )

    def _pokaz_blad_okno(self, tytul, tresc, rodzic=None):
        okno = MessageBox(tytul, tresc, rodzic or self)
        okno.yesButton.setText("OK")
        okno.cancelButton.hide()
        okno.exec()

    def _zapytaj_tak_nie(self, tytul, tresc, tekst_tak="Tak", tekst_nie="Anuluj", rodzic=None):
        okno = MessageBox(tytul, tresc, rodzic or self)
        okno.yesButton.setText(tekst_tak)
        okno.cancelButton.setText(tekst_nie)
        return bool(okno.exec())

    def _katalog_poczatkowy(self, preferowane):
        for sciezka in preferowane:
            if sciezka and os.path.isdir(sciezka):
                return sciezka
        return KATALOG_SKRYPTU

    def _sprawdz_czy_wolno_edytowac(self, akcja):
        if not self.przetwarzanie_aktywne:
            return True
        self._pokaz_ostrzezenie(
            "Analiza w toku",
            f"Poczekaj na zakończenie aktualnej analizy przed {akcja}.",
        )
        return False

    # --- Nawigacja (przełącznik trybu w nagłówku + wyśrodkowany dolny kafelek akcji) ---

    def _zbuduj_nawigacje(self):
        uklad_glowny = QVBoxLayout(self)
        uklad_glowny.setContentsMargins(0, self.titleBar.height(), 0, 0)
        uklad_glowny.setSpacing(0)

        self.stackedWidget = PopUpAniStackedWidget(self)
        uklad_glowny.addWidget(self.stackedWidget, 1)

        # Widok roboczy: wspólny nagłówek + zawartość (Analiza / Kolejka) + wyśrodkowany kafelek akcji
        self.widok_roboczy = QWidget(self)
        self.widok_roboczy.setObjectName("widok_roboczy")
        ukl_roboczy = QVBoxLayout(self.widok_roboczy)
        ukl_roboczy.setContentsMargins(0, 0, 0, 0)
        ukl_roboczy.setSpacing(0)

        naglowek_widget = QWidget(self.widok_roboczy)
        ukl_nagl = QHBoxLayout(naglowek_widget)
        ukl_nagl.setContentsMargins(28, 14, 28, 6)
        ukl_nagl.setSpacing(12)

        kol_tytul = QVBoxLayout()
        kol_tytul.setSpacing(2)
        self.lbl_tytul_glowny = TitleLabel("Analiza nagrania", naglowek_widget)
        self.lbl_podtytul_glowny = CaptionLabel(
            "Wyodrębnianie wypowiedzi z nagrań radiowych oraz archiwów ZIP",
            naglowek_widget,
        )
        kol_tytul.addWidget(self.lbl_tytul_glowny)
        kol_tytul.addWidget(self.lbl_podtytul_glowny)
        ukl_nagl.addLayout(kol_tytul, 1)

        # Przełącznik trybu wyśrodkowany wertykalnie względem tytułu i podtytułu, po prawej stronie
        wiersz_przelacznik = QHBoxLayout()
        wiersz_przelacznik.setSpacing(8)
        wiersz_przelacznik.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_tryb_pojedynczy = BodyLabel("Pojedyncze pasmo", naglowek_widget)
        self.lbl_tryb_pojedynczy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_tryb_pojedynczy.mouseReleaseEvent = lambda _e: self._ustaw_tryb_kolejki(False)

        self.sw_tryb_kolejki = SwitchButton(naglowek_widget)
        self.sw_tryb_kolejki.setOnText("")
        self.sw_tryb_kolejki.setOffText("")
        self.sw_tryb_kolejki.setFixedWidth(48)
        self.sw_tryb_kolejki.setToolTip("Przełącz między analizą pojedynczego pasma a trybem kolejki")
        self.sw_tryb_kolejki.checkedChanged.connect(self._przy_zmianie_trybu_kolejki)

        self.lbl_tryb_kolejka = BodyLabel("Kolejka", naglowek_widget)
        self.lbl_tryb_kolejka.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_tryb_kolejka.mouseReleaseEvent = lambda _e: self._ustaw_tryb_kolejki(True)

        wiersz_przelacznik.addWidget(self.lbl_tryb_pojedynczy)
        wiersz_przelacznik.addWidget(self.sw_tryb_kolejki)
        wiersz_przelacznik.addWidget(self.lbl_tryb_kolejka)
        ukl_nagl.addLayout(wiersz_przelacznik)
        ukl_nagl.setAlignment(wiersz_przelacznik, Qt.AlignmentFlag.AlignVCenter)

        ukl_roboczy.addWidget(naglowek_widget)

        self.stacked_tryb = PopUpAniStackedWidget(self.widok_roboczy)
        self.stacked_tryb.addWidget(self.strona_analizy)
        self.stacked_tryb.addWidget(self.strona_kolejki)
        ukl_roboczy.addWidget(self.stacked_tryb, 1)

        # Dolna sekcja akcji na całą szerokość okna: Start / Przerwij + wybór daty + Ustawienia
        kontener_dol = QWidget(self.widok_roboczy)
        ukl_dol_zew = QVBoxLayout(kontener_dol)
        ukl_dol_zew.setContentsMargins(28, 6, 28, 18)

        kafelek_akcji = CardWidget(kontener_dol)
        ukl_kafelek = QHBoxLayout(kafelek_akcji)
        ukl_kafelek.setContentsMargins(16, 12, 16, 12)
        ukl_kafelek.setSpacing(12)

        self.stos_start = QStackedWidget(kafelek_akcji)
        self.stos_start.setFixedHeight(38)
        self.stos_start.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.btn_start = PrimaryPushButton(FluentIcon.PLAY_SOLID, "Rozpocznij analizę", self.stos_start)
        self.btn_start.setMinimumWidth(190)
        self.btn_start.setFixedHeight(38)
        self.btn_start.clicked.connect(self._uruchom_aktywny_tryb)
        self.stos_start.addWidget(self.btn_start)

        self.btn_przerwij = PrimaryPushButton(
            FluentIcon.PAUSE_BOLD.icon(Theme.DARK), "Przerwij analizę", self.stos_start
        )
        self.btn_przerwij.setMinimumWidth(190)
        self.btn_przerwij.setFixedHeight(38)
        czerwony_qss = (
            "PrimaryPushButton {"
            "  background-color: #C42B1C;"
            "  border: 1px solid #C42B1C;"
            "  border-bottom: 1px solid #9A2015;"
            "  color: white;"
            "}"
            "PrimaryPushButton:hover {"
            "  background-color: #D13438;"
            "  border: 1px solid #D13438;"
            "  border-bottom: 1px solid #9A2015;"
            "}"
            "PrimaryPushButton:pressed {"
            "  background-color: #A4262C;"
            "  border: 1px solid #A4262C;"
            "  color: rgba(255, 255, 255, 0.78);"
            "}"
            "PrimaryPushButton:disabled {"
            "  background-color: rgba(196, 43, 28, 0.55);"
            "  border: 1px solid transparent;"
            "  color: rgba(255, 255, 255, 0.78);"
            "}"
        )
        setCustomStyleSheet(self.btn_przerwij, czerwony_qss, czerwony_qss)
        self.btn_przerwij.clicked.connect(self.przerwij_analize)
        self.stos_start.addWidget(self.btn_przerwij)

        ukl_kafelek.addWidget(self.stos_start)

        self.picker_daty = WyborDatyPicker(kafelek_akcji)
        self.picker_daty.dateChanged.connect(self._przy_zmianie_daty_nagrania)
        self.picker_daty.zresetowano.connect(self._przy_resecie_daty_nagrania)
        ukl_kafelek.addWidget(self.picker_daty)

        self.btn_wyczysc_date = TransparentToolButton(FluentIcon.CLOSE, kafelek_akcji)
        self.btn_wyczysc_date.setFixedSize(32, 32)
        self.btn_wyczysc_date.setToolTip("Przywróć automatyczną datę z pliku")
        self.btn_wyczysc_date.clicked.connect(self.picker_daty.reset)
        self.btn_wyczysc_date.hide()
        ukl_kafelek.addWidget(self.btn_wyczysc_date)

        self.lbl_podglad_nazwy = CaptionLabel("", kafelek_akcji)
        self.lbl_podglad_nazwy.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.lbl_podglad_nazwy.installEventFilter(
            ToolTipFilter(self.lbl_podglad_nazwy, showDelay=250, position=ToolTipPosition.TOP)
        )
        ukl_kafelek.addWidget(self.lbl_podglad_nazwy, 1)

        self.btn_folder_wynikow = ToolButton(FluentIcon.FOLDER, kafelek_akcji)
        self.btn_folder_wynikow.setFixedSize(38, 38)
        self.btn_folder_wynikow.setToolTip("Otwórz folder wyników")
        self.btn_folder_wynikow.installEventFilter(
            ToolTipFilter(self.btn_folder_wynikow, showDelay=250, position=ToolTipPosition.TOP)
        )
        self.btn_folder_wynikow.clicked.connect(self.otworz_folder_wynikow)
        ukl_kafelek.addWidget(self.btn_folder_wynikow)

        self.btn_ustawienia = ToolButton(FluentIcon.SETTING, kafelek_akcji)
        self.btn_ustawienia.setFixedSize(38, 38)
        self.btn_ustawienia.setToolTip("Ustawienia")
        self.btn_ustawienia.installEventFilter(
            ToolTipFilter(self.btn_ustawienia, showDelay=250, position=ToolTipPosition.TOP)
        )
        self.btn_ustawienia.clicked.connect(self.przelacz_ustawienia)
        ukl_kafelek.addWidget(self.btn_ustawienia)

        ukl_dol_zew.addWidget(kafelek_akcji)
        ukl_roboczy.addWidget(kontener_dol)

        self.stackedWidget.addWidget(self.widok_roboczy)
        self.stackedWidget.addWidget(self.strona_ustawien)
        self.stackedWidget.setCurrentWidget(self.widok_roboczy)
        self.stacked_tryb.setCurrentWidget(self.strona_analizy)

        self._odswiez_etykiety_trybu(False)
        self.titleBar.raise_()

    def _przy_zmianie_daty_nagrania(self, _qdate):
        if not self.sw_tryb_kolejki.isChecked():
            self.btn_wyczysc_date.show()
        self._odswiez_podglad_nazwy_std()

    def _przy_resecie_daty_nagrania(self):
        self.btn_wyczysc_date.hide()
        self._odswiez_podglad_nazwy_std()

    def _przy_zmianie_daty_form_kolejki(self, _qdate):
        self.btn_wyczysc_date_kolejki.show()
        self._odswiez_podglad_nazwy_kol()

    def _przy_resecie_daty_form_kolejki(self):
        self.btn_wyczysc_date_kolejki.hide()
        self._odswiez_podglad_nazwy_kol()

    def _uruchom_aktywny_tryb(self):
        if self.sw_tryb_kolejki.isChecked():
            self.uruchom_kolejke()
        else:
            self.uruchom_analize_standard()

    def przerwij_analize(self):
        if not self.przetwarzanie_aktywne or self._przerywanie_w_toku:
            return
        self._przerywanie_w_toku = True
        self.btn_przerwij.setEnabled(False)
        self.btn_przerwij.setText("Przerywanie...")
        if self.watek_roboczy is not None:
            self.watek_roboczy.przerwij()
        self._ustaw_status_roboczy("Przerywanie analizy...")

    def changeEvent(self, event):
        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and not getattr(self, "przetwarzanie_aktywne", False)
            and hasattr(self, "seg_std_zrodlo")
        ):
            self._odswiez_licznik_folderu_standard()
            self._odswiez_podglad_nazwy_kol()
            self._odswiez_podpowiedzi_wynikow_kolejki()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for attr in ("dymek_postepu", "_dymek_aktualizacji"):
            dymek = getattr(self, attr, None)
            if dymek is not None:
                try:
                    dymek.dopasuj_rozmiar_i_pozycje()
                except RuntimeError:
                    setattr(self, attr, None)

    def _ustaw_tryb_kolejki(self, czy_kolejka):
        if self.przetwarzanie_aktywne:
            return
        self.sw_tryb_kolejki.setChecked(bool(czy_kolejka))

    def _przy_zmianie_trybu_kolejki(self, czy_kolejka):
        self._ukryj_wszystkie_overlaye()
        if czy_kolejka:
            self.stacked_tryb.setCurrentWidget(self.strona_kolejki)
            self.lbl_tytul_glowny.setText("Tryb kolejki")
            self.lbl_podtytul_glowny.setText(
                "Przetwarzanie kilku zestawów nagrań z różnymi bedami"
            )
            self.btn_start.setText("Przetwórz kolejkę")
            self.picker_daty.hide()
            self.btn_wyczysc_date.hide()
            self.lbl_podglad_nazwy.setText("")
            self.lbl_podglad_nazwy.setToolTip("")
        else:
            self.stacked_tryb.setCurrentWidget(self.strona_analizy)
            self.lbl_tytul_glowny.setText("Analiza nagrania")
            self.lbl_podtytul_glowny.setText(
                "Wyodrębnianie wypowiedzi z nagrań radiowych oraz archiwów ZIP"
            )
            self.btn_start.setText("Rozpocznij analizę")
            self.picker_daty.show()
            self.btn_wyczysc_date.setVisible(self.picker_daty.pobierz_date_str() is not None)
            self._odswiez_podglad_nazwy_std()
        self._odswiez_etykiety_trybu(czy_kolejka)

    def _odswiez_etykiety_trybu(self, czy_kolejka):
        ciemny = isDarkTheme()
        akcent = "#4CC2FF" if ciemny else "#0078D4"
        tlo_akt = "rgba(76, 194, 255, 0.14)" if ciemny else "rgba(0, 120, 212, 0.10)"
        kolor_nieakt = "rgba(255, 255, 255, 0.65)" if ciemny else "rgba(0, 0, 0, 0.62)"

        styl_akt = (
            f"color: {akcent};"
            f"background-color: {tlo_akt};"
            f"border-bottom: 2px solid {akcent};"
            f"border-radius: 6px;"
            f"padding: 4px 10px;"
        )
        styl_nieakt = (
            f"color: {kolor_nieakt};"
            f"background-color: transparent;"
            f"border-bottom: 2px solid transparent;"
            f"border-radius: 6px;"
            f"padding: 4px 10px;"
        )

        self.lbl_tryb_pojedynczy.setStyleSheet(styl_nieakt if czy_kolejka else styl_akt)
        self.lbl_tryb_kolejka.setStyleSheet(styl_akt if czy_kolejka else styl_nieakt)

    def przelacz_ustawienia(self):
        self._ukryj_wszystkie_overlaye()
        otwarte = self.stackedWidget.currentWidget() is self.strona_ustawien
        if otwarte:
            self.stackedWidget.setCurrentWidget(self.widok_roboczy)
        else:
            self.stackedWidget.setCurrentWidget(self.strona_ustawien)

    def switchTo(self, strona):
        self._ukryj_wszystkie_overlaye()
        if strona is self.strona_ustawien:
            self.stackedWidget.setCurrentWidget(self.strona_ustawien)
        elif strona is self.strona_kolejki:
            self.stackedWidget.setCurrentWidget(self.widok_roboczy)
            self.sw_tryb_kolejki.setChecked(True)
        else:
            self.stackedWidget.setCurrentWidget(self.widok_roboczy)
            self.sw_tryb_kolejki.setChecked(False)

    # --- Strona 1: Analiza (tryb standardowy) ---

    def _zbuduj_strone_analizy(self):
        self.strona_analizy, _uklad_zew, uklad, self.scroll_analizy = _utworz_przewijana_strone(
            "strona_analizy", self
        )
        uklad.setContentsMargins(28, 10, 28, 14)

        uklad.addWidget(self._zbuduj_karte_zrodla_pasma())
        uklad.addWidget(self._zbuduj_karte_beda_pasma())
        uklad.addStretch(1)

    def _zbuduj_karte_zrodla_pasma(self):
        self.karta_std_zrodlo = KartaZUpuszczaniem(
            on_pliki=self._ustaw_pliki_standard_z_drop,
            on_folder=self._ustaw_folder_standard_z_drop,
            on_blad=self._pokaz_blad_toast,
            tekst_zachety="Przeciągnij tutaj pliki audio, archiwa ZIP lub folder",
            tekst_aktywny="Puść tutaj, aby wczytać nagrania",
            tekst_pomocniczy="Obsługiwane formaty: MP3, WAV, FLAC, OGG, M4A, ZIP oraz foldery",
            on_drag_enter_okno=self._anuluj_ukrycie_overlay,
            on_drag_leave_okno=self._zaplanuj_ukrycie_overlay,
            on_drop_zakonczony=self._ukryj_wszystkie_overlaye,
            parent=self.strona_analizy,
        )
        uklad_zrodlo = QVBoxLayout(self.karta_std_zrodlo)
        uklad_zrodlo.setContentsMargins(18, 16, 18, 16)
        uklad_zrodlo.setSpacing(12)

        wiersz_nagl_zrodlo = QHBoxLayout()
        wiersz_nagl_zrodlo.addWidget(StrongBodyLabel("Nagrania wejściowe", self.karta_std_zrodlo))
        wiersz_nagl_zrodlo.addStretch(1)
        self.lbl_std_licznik = CaptionLabel("", self.karta_std_zrodlo)
        wiersz_nagl_zrodlo.addWidget(self.lbl_std_licznik)
        uklad_zrodlo.addLayout(wiersz_nagl_zrodlo)

        self.seg_std_zrodlo = PrzelacznikSegmentowy(self.karta_std_zrodlo)
        self.seg_std_zrodlo.addItem("pliki", "Wybrane pliki / ZIP")
        self.seg_std_zrodlo.addItem("folder", "Folder z nagraniami")
        self.seg_std_zrodlo.setCurrentItem("pliki")
        uklad_zrodlo.addWidget(self.seg_std_zrodlo)

        self.stos_std_zrodlo = QStackedWidget(self.karta_std_zrodlo)
        self.stos_std_zrodlo.addWidget(self._zbuduj_podstrone_plikow_pasma())
        self.stos_std_zrodlo.addWidget(self._zbuduj_podstrone_folderu_pasma())
        uklad_zrodlo.addWidget(self.stos_std_zrodlo)

        self.seg_std_zrodlo.currentItemChanged.connect(self._przy_zmianie_trybu_zrodla_std)
        return self.karta_std_zrodlo

    def _zbuduj_podstrone_plikow_pasma(self):
        str_pliki = QWidget()
        ukl_pliki = QVBoxLayout(str_pliki)
        ukl_pliki.setContentsMargins(0, 4, 0, 0)
        ukl_pliki.setSpacing(10)

        self.drop_std_pliki = DropZoneWidget(
            "Przeciągnij tutaj pliki audio lub archiwa ZIP",
            "Albo kliknij, aby wybrać pliki (połączą się alfabetycznie).",
            akceptuj_foldery=True,
            parent=str_pliki,
        )
        self.drop_std_pliki.pliki_upuszczone.connect(self._ustaw_pliki_standard_z_drop)
        self.drop_std_pliki.folder_upuszczony.connect(self._ustaw_folder_standard_z_drop)
        self.drop_std_pliki.blad_upuszczenia.connect(self._pokaz_blad_toast)
        self.drop_std_pliki.kliknieto.connect(self.wybierz_pliki_standard)
        ukl_pliki.addWidget(self.drop_std_pliki)

        wiersz_pliki_btn = QHBoxLayout()
        self.btn_std_pliki = PushButton(FluentIcon.FOLDER_ADD, "Wybierz pliki...", str_pliki)
        self.btn_std_pliki.clicked.connect(self.wybierz_pliki_standard)
        self.btn_std_wyczysc = PushButton(FluentIcon.BROOM, "Wyczyść wybór", str_pliki)
        self.btn_std_wyczysc.clicked.connect(self.wyczysc_pliki_standard)
        wiersz_pliki_btn.addWidget(self.btn_std_pliki)
        wiersz_pliki_btn.addWidget(self.btn_std_wyczysc)
        wiersz_pliki_btn.addStretch(1)
        ukl_pliki.addLayout(wiersz_pliki_btn)
        return str_pliki

    def _zbuduj_podstrone_folderu_pasma(self):
        str_folder = QWidget()
        ukl_folder = QVBoxLayout(str_folder)
        ukl_folder.setContentsMargins(0, 4, 0, 0)
        ukl_folder.setSpacing(8)

        wiersz_folder = QHBoxLayout()
        wiersz_folder.setSpacing(8)
        self.edit_std_folder = LineEdit(str_folder)
        self.edit_std_folder.setAcceptDrops(False)
        self.edit_std_folder.setText(self._folder_wejsciowy)
        self.edit_std_folder.setPlaceholderText("Wybierz folder z nagraniami audio lub archiwami ZIP...")
        self.edit_std_folder.textChanged.connect(self._odswiez_licznik_folderu_standard)
        self.edit_std_folder.editingFinished.connect(self._zapisz_folder_wejsciowy_z_pola)
        wiersz_folder.addWidget(self.edit_std_folder, 1)

        self.btn_std_folder = PushButton(FluentIcon.FOLDER, "Wybierz folder...", str_folder)
        self.btn_std_folder.clicked.connect(self.wybierz_folder_wejsciowy)
        wiersz_folder.addWidget(self.btn_std_folder)
        ukl_folder.addLayout(wiersz_folder)

        lbl_folder_opis = CaptionLabel(
            "Obsługuje pliki MP3, WAV, FLAC, OGG, M4A i ZIP z tego folderu (bez podfolderów). "
            "Folder lub pliki można też upuścić na kartę.",
            str_folder,
        )
        lbl_folder_opis.setWordWrap(True)
        ukl_folder.addWidget(lbl_folder_opis)
        return str_folder

    def _zbuduj_karte_beda_pasma(self):
        karta_bed = CardWidget(self.strona_analizy)
        uklad_bed = QVBoxLayout(karta_bed)
        uklad_bed.setContentsMargins(18, 16, 18, 16)
        uklad_bed.setSpacing(12)

        uklad_bed.addWidget(StrongBodyLabel("Wybór beda", karta_bed))

        self.seg_std_bed = PrzelacznikSegmentowy(karta_bed)
        self.seg_std_bed.addItem("zapisany", "Zapisany bed")
        self.seg_std_bed.addItem("custom", "Jednorazowy custom")
        self.seg_std_bed.addItem("brak", "Brak beda")
        self.seg_std_bed.setCurrentItem("zapisany")
        uklad_bed.addWidget(self.seg_std_bed)

        self.stos_std_bed = QStackedWidget(karta_bed)

        # Podstrona: Zapisany bed
        str_bed_zap = QWidget()
        ukl_bed_zap = QHBoxLayout(str_bed_zap)
        ukl_bed_zap.setContentsMargins(0, 4, 0, 0)
        ukl_bed_zap.setSpacing(12)
        self.combo_std_bed = ComboBox(str_bed_zap)
        self.combo_std_bed.setMinimumWidth(260)
        self.combo_std_bed.currentTextChanged.connect(self._aktualizuj_podglad_beda_std)
        self.lbl_std_bed_info = CaptionLabel("", str_bed_zap)
        ukl_bed_zap.addWidget(self.combo_std_bed)
        ukl_bed_zap.addWidget(self.lbl_std_bed_info, 1)
        self.stos_std_bed.addWidget(str_bed_zap)

        # Podstrona: Jednorazowy custom
        str_bed_cus = QWidget()
        ukl_bed_cus = QHBoxLayout(str_bed_cus)
        ukl_bed_cus.setContentsMargins(0, 4, 0, 0)
        ukl_bed_cus.setSpacing(8)
        self.edit_std_custom_bed = LineEdit(str_bed_cus)
        self.edit_std_custom_bed.setPlaceholderText("Ścieżka do pliku audio podkładu...")
        self.edit_std_custom_bed.textChanged.connect(self._odswiez_podglad_nazwy_std)
        self.btn_std_custom_bed = PushButton(FluentIcon.FOLDER, "Wybierz plik...", str_bed_cus)
        self.btn_std_custom_bed.clicked.connect(self.wybierz_customowy_bed_std)
        self.edit_std_custom_sufiks = LineEdit(str_bed_cus)
        self.edit_std_custom_sufiks.setText("_CUSTOM")
        self.edit_std_custom_sufiks.setPlaceholderText("_CUSTOM")
        self.edit_std_custom_sufiks.setFixedWidth(120)
        self.edit_std_custom_sufiks.textChanged.connect(self._odswiez_podglad_nazwy_std)
        ukl_bed_cus.addWidget(self.edit_std_custom_bed, 1)
        ukl_bed_cus.addWidget(self.btn_std_custom_bed)
        ukl_bed_cus.addWidget(BodyLabel("Sufiks:", str_bed_cus))
        ukl_bed_cus.addWidget(self.edit_std_custom_sufiks)
        self.stos_std_bed.addWidget(str_bed_cus)

        # Podstrona: Brak beda
        str_bed_brak = QWidget()
        ukl_bed_brak = QHBoxLayout(str_bed_brak)
        ukl_bed_brak.setContentsMargins(0, 4, 0, 0)
        ukl_bed_brak.setSpacing(10)
        lbl_brak_opis = CaptionLabel(
            "Wykrywanie wypowiedzi (także na nieznanym podkładzie) i odcinanie muzyki.",
            str_bed_brak,
        )
        lbl_brak_opis.setWordWrap(True)
        self.edit_std_brak_sufiks = LineEdit(str_bed_brak)
        self.edit_std_brak_sufiks.setText(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.edit_std_brak_sufiks.setPlaceholderText("_MOWA")
        self.edit_std_brak_sufiks.setFixedWidth(120)
        self.edit_std_brak_sufiks.textChanged.connect(self._odswiez_podglad_nazwy_std)
        ukl_bed_brak.addWidget(lbl_brak_opis, 1)
        ukl_bed_brak.addWidget(BodyLabel("Sufiks:", str_bed_brak))
        ukl_bed_brak.addWidget(self.edit_std_brak_sufiks)
        self.stos_std_bed.addWidget(str_bed_brak)

        uklad_bed.addWidget(self.stos_std_bed)
        self.seg_std_bed.currentItemChanged.connect(self._przy_zmianie_typu_beda_std)
        return karta_bed

    # --- Strona 2: Kolejka ---

    def _zbuduj_strone_kolejki(self):
        self.strona_kolejki = QWidget(self)
        self.strona_kolejki.setObjectName("strona_kolejki")
        uklad_zew = QVBoxLayout(self.strona_kolejki)
        uklad_zew.setContentsMargins(0, 0, 0, 0)
        uklad_zew.setSpacing(0)

        kontener_gora = QWidget(self.strona_kolejki)
        uklad = QVBoxLayout(kontener_gora)
        uklad.setContentsMargins(28, 10, 28, 12)
        uklad.setSpacing(12)

        uklad.addWidget(self._zbuduj_karte_formularza_kolejki(kontener_gora))
        uklad.addWidget(self._zbuduj_karte_tabeli_kolejki(kontener_gora), 1)
        uklad_zew.addWidget(kontener_gora, 1)

    def _zbuduj_karte_formularza_kolejki(self, rodzic):
        self.karta_kol_form = KartaZUpuszczaniem(
            on_pliki=self._ustaw_pliki_kolejki_z_drop,
            on_folder=None,
            on_blad=self._pokaz_blad_toast,
            tekst_zachety="Przeciągnij tutaj pliki audio lub archiwa ZIP",
            tekst_aktywny="Puść tutaj, aby dodać pliki do pozycji w kolejce",
            tekst_pomocniczy="Obsługiwane formaty: MP3, WAV, FLAC, OGG, M4A oraz archiwa ZIP",
            on_drag_enter_okno=self._anuluj_ukrycie_overlay,
            on_drag_leave_okno=self._zaplanuj_ukrycie_overlay,
            on_drop_zakonczony=self._ukryj_wszystkie_overlaye,
            parent=rodzic,
        )
        uklad_form = QVBoxLayout(self.karta_kol_form)
        uklad_form.setContentsMargins(18, 14, 18, 14)
        uklad_form.setSpacing(10)

        wiersz_kol_pliki = QHBoxLayout()
        wiersz_kol_pliki.setSpacing(8)
        wiersz_kol_pliki.addWidget(StrongBodyLabel("Pliki / ZIP:", self.karta_kol_form))
        self.edit_kol_pliki = LineEdit(self.karta_kol_form)
        self.edit_kol_pliki.setAcceptDrops(False)
        self.edit_kol_pliki.setReadOnly(True)
        self.edit_kol_pliki.setPlaceholderText(
            "Wybierz lub przeciągnij pliki audio albo archiwa ZIP (1 pozycja = 1 wynik)..."
        )
        self.btn_kol_pliki = PushButton(FluentIcon.FOLDER_ADD, "Wybierz pliki...", self.karta_kol_form)
        self.btn_kol_pliki.clicked.connect(self.wybierz_pliki_kolejki)
        self.btn_kol_wyczysc_pliki = PushButton(FluentIcon.BROOM, "Wyczyść", self.karta_kol_form)
        self.btn_kol_wyczysc_pliki.clicked.connect(self.wyczysc_pliki_kolejki)
        wiersz_kol_pliki.addWidget(self.edit_kol_pliki, 1)
        wiersz_kol_pliki.addWidget(self.btn_kol_pliki)
        wiersz_kol_pliki.addWidget(self.btn_kol_wyczysc_pliki)
        uklad_form.addLayout(wiersz_kol_pliki)

        self.seg_kol_bed = PrzelacznikSegmentowy(self.karta_kol_form)
        self.seg_kol_bed.addItem("zapisany", "Zapisany bed")
        self.seg_kol_bed.addItem("custom", "Customowy bed")
        self.seg_kol_bed.addItem("brak", "Brak beda (sama mowa)")
        self.seg_kol_bed.setCurrentItem("zapisany")
        uklad_form.addWidget(self.seg_kol_bed)

        self.stos_kol_bed = self._zbuduj_stos_bedow_kolejki(self.karta_kol_form)
        uklad_form.addWidget(self.stos_kol_bed)
        self.seg_kol_bed.currentItemChanged.connect(self._przy_zmianie_typu_beda_kol)

        wiersz_dodaj = QHBoxLayout()
        wiersz_dodaj.setSpacing(8)
        self.picker_daty_kolejki = WyborDatyPicker(self.karta_kol_form, kompaktowy=True)
        self.picker_daty_kolejki.setMinimumWidth(145)
        self.picker_daty_kolejki.setFixedHeight(32)
        self.picker_daty_kolejki.dateChanged.connect(self._przy_zmianie_daty_form_kolejki)
        self.picker_daty_kolejki.zresetowano.connect(self._przy_resecie_daty_form_kolejki)
        wiersz_dodaj.addWidget(self.picker_daty_kolejki)

        self.btn_wyczysc_date_kolejki = TransparentToolButton(FluentIcon.CLOSE, self.karta_kol_form)
        self.btn_wyczysc_date_kolejki.setFixedSize(28, 28)
        self.btn_wyczysc_date_kolejki.setToolTip("Przywróć automatyczną datę z pliku")
        self.btn_wyczysc_date_kolejki.clicked.connect(self.picker_daty_kolejki.reset)
        self.btn_wyczysc_date_kolejki.hide()
        wiersz_dodaj.addWidget(self.btn_wyczysc_date_kolejki)

        self.lbl_kol_podglad_nazwy = CaptionLabel("", self.karta_kol_form)
        self.lbl_kol_podglad_nazwy.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.lbl_kol_podglad_nazwy.installEventFilter(
            ToolTipFilter(self.lbl_kol_podglad_nazwy, showDelay=250, position=ToolTipPosition.TOP)
        )
        wiersz_dodaj.addWidget(self.lbl_kol_podglad_nazwy, 1)
        self.btn_dodaj_do_kolejki = PrimaryPushButton(
            FluentIcon.ADD, "Dodaj do kolejki", self.karta_kol_form
        )
        self.btn_dodaj_do_kolejki.clicked.connect(self.dodaj_do_kolejki)
        wiersz_dodaj.addWidget(self.btn_dodaj_do_kolejki)
        uklad_form.addLayout(wiersz_dodaj)
        return self.karta_kol_form

    def _zbuduj_stos_bedow_kolejki(self, rodzic):
        stos = QStackedWidget(rodzic)

        # Kolejka -> Zapisany bed
        str_kz = QWidget()
        ukl_kz = QHBoxLayout(str_kz)
        ukl_kz.setContentsMargins(0, 2, 0, 0)
        ukl_kz.setSpacing(12)
        self.combo_kol_bed = ComboBox(str_kz)
        self.combo_kol_bed.setMinimumWidth(250)
        self.combo_kol_bed.currentTextChanged.connect(self._aktualizuj_podglad_beda_kol)
        self.lbl_kol_bed_info = CaptionLabel("", str_kz)
        ukl_kz.addWidget(self.combo_kol_bed)
        ukl_kz.addWidget(self.lbl_kol_bed_info, 1)
        stos.addWidget(str_kz)

        # Kolejka -> Custom bed
        str_kc = QWidget()
        ukl_kc = QHBoxLayout(str_kc)
        ukl_kc.setContentsMargins(0, 2, 0, 0)
        ukl_kc.setSpacing(8)
        self.edit_kol_custom_bed = LineEdit(str_kc)
        self.edit_kol_custom_bed.setAcceptDrops(False)
        self.edit_kol_custom_bed.setPlaceholderText("Ścieżka do pliku customowego beda...")
        self.btn_kol_custom_bed = PushButton(FluentIcon.FOLDER, "Wybierz plik...", str_kc)
        self.btn_kol_custom_bed.clicked.connect(self.wybierz_custom_bed_kolejki)
        self.edit_kol_custom_sufiks = LineEdit(str_kc)
        self.edit_kol_custom_sufiks.setAcceptDrops(False)
        self.edit_kol_custom_sufiks.setPlaceholderText("_CUSTOM")
        self.edit_kol_custom_sufiks.setFixedWidth(120)
        self.edit_kol_custom_sufiks.textChanged.connect(self._odswiez_podglad_nazwy_kol)
        ukl_kc.addWidget(self.edit_kol_custom_bed, 1)
        ukl_kc.addWidget(self.btn_kol_custom_bed)
        ukl_kc.addWidget(BodyLabel("Sufiks:", str_kc))
        ukl_kc.addWidget(self.edit_kol_custom_sufiks)
        stos.addWidget(str_kc)

        # Kolejka -> Brak beda
        str_kb = QWidget()
        ukl_kb = QHBoxLayout(str_kb)
        ukl_kb.setContentsMargins(0, 2, 0, 0)
        ukl_kb.setSpacing(10)
        ukl_kb.addWidget(
            CaptionLabel("Wykrywanie samych wypowiedzi (bez pliku podkładu).", str_kb), 1
        )
        self.edit_kol_brak_sufiks = LineEdit(str_kb)
        self.edit_kol_brak_sufiks.setAcceptDrops(False)
        self.edit_kol_brak_sufiks.setText(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.edit_kol_brak_sufiks.setPlaceholderText("_MOWA")
        self.edit_kol_brak_sufiks.setFixedWidth(120)
        self.edit_kol_brak_sufiks.textChanged.connect(self._odswiez_podglad_nazwy_kol)
        ukl_kb.addWidget(BodyLabel("Sufiks:", str_kb))
        ukl_kb.addWidget(self.edit_kol_brak_sufiks)
        stos.addWidget(str_kb)
        return stos

    def _zbuduj_karte_tabeli_kolejki(self, rodzic):
        karta_tabela = CardWidget(rodzic)
        uklad_tab = QVBoxLayout(karta_tabela)
        uklad_tab.setContentsMargins(18, 14, 18, 14)
        uklad_tab.setSpacing(10)

        wiersz_tab_bar = QHBoxLayout()
        self.lbl_kol_tytul = StrongBodyLabel("Kolejka do przetworzenia (0)", karta_tabela)
        wiersz_tab_bar.addWidget(self.lbl_kol_tytul)
        wiersz_tab_bar.addStretch(1)

        self.btn_kol_gora = ToolButton(FluentIcon.UP, karta_tabela)
        self.btn_kol_gora.setToolTip("Przesuń zaznaczoną pozycję wyżej")
        self.btn_kol_gora.clicked.connect(lambda: self.przesun_w_kolejce(-1))

        self.btn_kol_dol = ToolButton(FluentIcon.DOWN, karta_tabela)
        self.btn_kol_dol.setToolTip("Przesuń zaznaczoną pozycję niżej")
        self.btn_kol_dol.clicked.connect(lambda: self.przesun_w_kolejce(1))

        self.btn_kol_edytuj = PushButton(FluentIcon.EDIT, "Edytuj", karta_tabela)
        self.btn_kol_edytuj.setToolTip("Edytuj zaznaczoną pozycję w kolejce (lub kliknij wiersz dwukrotnie)")
        self.btn_kol_edytuj.clicked.connect(self.edytuj_pozycje_kolejki)

        self.btn_kol_usun = PushButton(FluentIcon.DELETE, "Usuń", karta_tabela)
        self.btn_kol_usun.clicked.connect(self.usun_z_kolejki)

        self.btn_kol_wyczysc = PushButton(FluentIcon.BROOM, "Wyczyść kolejkę", karta_tabela)
        self.btn_kol_wyczysc.clicked.connect(self.wyczysc_kolejke)

        wiersz_tab_bar.addWidget(self.btn_kol_gora)
        wiersz_tab_bar.addWidget(self.btn_kol_dol)
        wiersz_tab_bar.addWidget(self.btn_kol_edytuj)
        wiersz_tab_bar.addWidget(self.btn_kol_usun)
        wiersz_tab_bar.addWidget(self.btn_kol_wyczysc)
        uklad_tab.addLayout(wiersz_tab_bar)

        self.tabela_kolejki = TableWidget(karta_tabela)
        self.tabela_kolejki.itemDoubleClicked.connect(
            lambda item: self.edytuj_pozycje_kolejki(item.row())
        )
        self.tabela_kolejki.setColumnCount(6)
        self.tabela_kolejki.setHorizontalHeaderLabels(
            ["#", "Pliki audio", "Bed", "Sufiks", "Data audycji", "Status"]
        )
        self.tabela_kolejki.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela_kolejki.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela_kolejki.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela_kolejki.verticalHeader().hide()
        self.tabela_kolejki.verticalHeader().setDefaultSectionSize(42)
        self.tabela_kolejki.setBorderVisible(True)
        self.tabela_kolejki.setBorderRadius(8)

        naglowek_tab = self.tabela_kolejki.horizontalHeader()
        naglowek_tab.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        naglowek_tab.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        naglowek_tab.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        naglowek_tab.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        naglowek_tab.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        naglowek_tab.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.tabela_kolejki.setColumnWidth(0, 38)
        self.tabela_kolejki.setColumnWidth(2, 145)
        self.tabela_kolejki.setColumnWidth(3, 85)
        self.tabela_kolejki.setColumnWidth(4, 186)
        self.tabela_kolejki.setColumnWidth(5, 112)

        uklad_tab.addWidget(self.tabela_kolejki, 1)
        return karta_tabela

    # --- Strona ustawień (w tym zarządzanie bedami) ---

    def _zbuduj_strone_ustawien(self):
        self.strona_ustawien, _uklad_zew, uklad, self.scroll_ustawien = _utworz_przewijana_strone(
            "strona_ustawien", self
        )
        uklad.setContentsMargins(28, 14, 28, 22)
        uklad.setSpacing(16)

        wiersz_nagl = QHBoxLayout()
        kol_nagl = QVBoxLayout()
        kol_nagl.setSpacing(2)
        kol_nagl.addWidget(TitleLabel("Ustawienia", self.strona_ustawien))
        lbl_ust_opis = CaptionLabel(
            "Wygląd aplikacji, zarządzanie podkładami (bedami) oraz konfiguracja programu",
            self.strona_ustawien,
        )
        lbl_ust_opis.setWordWrap(True)
        kol_nagl.addWidget(lbl_ust_opis)
        wiersz_nagl.addLayout(kol_nagl, 1)

        btn_wroc = PushButton(FluentIcon.RETURN, "Wróć do analizy", self.strona_ustawien)
        btn_wroc.clicked.connect(self.przelacz_ustawienia)
        wiersz_nagl.addWidget(btn_wroc, 0, Qt.AlignmentFlag.AlignTop)
        uklad.addLayout(wiersz_nagl)

        # 1. Folder wyjściowy
        grupa_folder = SettingCardGroup("Folder wyjściowy", self.strona_ustawien)
        self.karta_ust_wyjscie = PushSettingCard(
            "Zmień folder",
            FluentIcon.FOLDER,
            "Folder zapisu wyników",
            self._folder_wyjsciowy,
            grupa_folder,
        )
        self.karta_ust_wyjscie.clicked.connect(self.wybierz_folder_wyjsciowy)
        grupa_folder.addSettingCard(self.karta_ust_wyjscie)
        uklad.addWidget(grupa_folder)

        # 2. Zarządzanie bedami
        self._zbuduj_sekcje_bedow_w_ustawieniach(uklad)

        # 3. Skróty klawiszowe (pod zarządzaniem bedami)
        self.karta_skrotow = KartaSkrotowKlawiszowych(
            skroty=self._skroty,
            on_zmiana_skrotu=self._zmien_skrot_klawiszowy,
            on_reset_skrotow=self._resetuj_skroty_klawiszowe,
            parent=self.strona_ustawien,
        )
        self.karta_skrotow.zmieniono_rozwiniecie.connect(self._przy_rozwinieciu_skrotow)
        self.karta_skrotow.nagrywanie_aktywne.connect(self._ustaw_pauze_skrotow)
        uklad.addWidget(self.karta_skrotow)

        # 4-6. Wygląd, ustawienia zaawansowane, pomoc i reset
        self._zbuduj_sekcje_wygladu_i_pomocy(uklad)

        # 7. O programie
        self._zbuduj_sekcje_o_programie(uklad)

        self._odswiez_styl_wersji()
        uklad.addStretch(1)

    def _zbuduj_sekcje_bedow_w_ustawieniach(self, uklad):
        uklad.addWidget(StrongBodyLabel("Zarządzanie bedami", self.strona_ustawien))

        komunikat_folder_beda = (
            "Przeciągnij pojedynczy plik audio (MP3, WAV, FLAC, OGG lub M4A) zamiast folderu."
        )
        komunikat_format_beda = "Plik beda musi być plikiem audio: MP3, WAV, FLAC, OGG lub M4A."
        self.karta_dodaj_beda = KartaZUpuszczaniem(
            on_pliki=self._ustaw_plik_nowego_beda_z_drop,
            on_folder=None,
            on_blad=self._pokaz_blad_toast,
            tekst_zachety="Przeciągnij tutaj plik audio beda",
            tekst_aktywny="Puść tutaj, aby wybrać plik beda",
            tekst_pomocniczy="Obsługiwane formaty: MP3, WAV, FLAC, OGG, M4A",
            on_drag_enter_okno=self._anuluj_ukrycie_overlay,
            on_drag_leave_okno=self._zaplanuj_ukrycie_overlay,
            on_drop_zakonczony=self._ukryj_wszystkie_overlaye,
            rozszerzenia=ROZSZERZENIA_AUDIO,
            komunikat_folder=komunikat_folder_beda,
            komunikat_format=komunikat_format_beda,
            parent=self.strona_ustawien,
        )
        karta_dodaj = self.karta_dodaj_beda
        ukl_dodaj = QVBoxLayout(karta_dodaj)
        ukl_dodaj.setContentsMargins(18, 14, 18, 14)
        ukl_dodaj.setSpacing(10)
        ukl_dodaj.addWidget(StrongBodyLabel("Dodaj własnego beda", karta_dodaj))

        siatka = QGridLayout()
        siatka.setHorizontalSpacing(12)
        siatka.setVerticalSpacing(10)
        siatka.setColumnStretch(1, 1)

        siatka.addWidget(BodyLabel("Nazwa beda:", karta_dodaj), 0, 0)
        self.edit_nowy_bed_nazwa = LineEdit(karta_dodaj)
        self.edit_nowy_bed_nazwa.setAcceptDrops(False)
        self.edit_nowy_bed_nazwa.setPlaceholderText("np. Pasmo wieczorne")
        siatka.addWidget(self.edit_nowy_bed_nazwa, 0, 1)

        siatka.addWidget(BodyLabel("Sufiks nazwy pliku:", karta_dodaj), 0, 2)
        self.edit_nowy_bed_sufiks = LineEdit(karta_dodaj)
        self.edit_nowy_bed_sufiks.setAcceptDrops(False)
        self.edit_nowy_bed_sufiks.setPlaceholderText("np. _WIE")
        self.edit_nowy_bed_sufiks.setFixedWidth(130)
        siatka.addWidget(self.edit_nowy_bed_sufiks, 0, 3)

        self.drop_nowy_bed_plik = DropZoneWidget(
            "Przeciągnij tutaj plik audio beda",
            "Albo kliknij, aby wybrać plik (MP3, WAV, FLAC, OGG, M4A).",
            akceptuj_foldery=False,
            rozszerzenia=ROZSZERZENIA_AUDIO,
            komunikat_folder=komunikat_folder_beda,
            komunikat_format=komunikat_format_beda,
            parent=karta_dodaj,
        )
        self.drop_nowy_bed_plik.setMinimumHeight(74)
        self.drop_nowy_bed_plik.pliki_upuszczone.connect(self._ustaw_plik_nowego_beda_z_drop)
        self.drop_nowy_bed_plik.blad_upuszczenia.connect(self._pokaz_blad_toast)
        self.drop_nowy_bed_plik.kliknieto.connect(self._wybierz_plik_nowego_beda)
        siatka.addWidget(self.drop_nowy_bed_plik, 1, 0, 1, 4)

        siatka.addWidget(BodyLabel("Plik audio beda:", karta_dodaj), 2, 0)
        self.edit_nowy_bed_plik = LineEdit(karta_dodaj)
        self.edit_nowy_bed_plik.setAcceptDrops(False)
        self.edit_nowy_bed_plik.setPlaceholderText(
            "Wybierz lub przeciągnij plik MP3, WAV, FLAC, OGG lub M4A..."
        )
        self.edit_nowy_bed_plik.textChanged.connect(self._odswiez_drop_nowego_beda)
        siatka.addWidget(self.edit_nowy_bed_plik, 2, 1, 1, 2)

        self.btn_nowy_bed_plik = PushButton(FluentIcon.FOLDER, "Wybierz plik...", karta_dodaj)
        self.btn_nowy_bed_plik.clicked.connect(self._wybierz_plik_nowego_beda)
        siatka.addWidget(self.btn_nowy_bed_plik, 2, 3)
        ukl_dodaj.addLayout(siatka)

        wiersz_zapisz = QHBoxLayout()
        wiersz_zapisz.addStretch(1)
        self.btn_zapisz_nowego_beda = PrimaryPushButton(
            FluentIcon.SAVE, "Zapisz beda", karta_dodaj
        )
        self.btn_zapisz_nowego_beda.clicked.connect(self.dodaj_wlasnego_beda)
        wiersz_zapisz.addWidget(self.btn_zapisz_nowego_beda)
        ukl_dodaj.addLayout(wiersz_zapisz)
        uklad.addWidget(karta_dodaj)

        karta_lista = CardWidget(self.strona_ustawien)
        ukl_lista = QVBoxLayout(karta_lista)
        ukl_lista.setContentsMargins(18, 14, 18, 14)
        ukl_lista.setSpacing(10)
        ukl_lista.addWidget(StrongBodyLabel("Zapisane bedy", karta_lista))

        self.tabela_bedow = TableWidget(karta_lista)
        self.tabela_bedow.setColumnCount(5)
        self.tabela_bedow.setHorizontalHeaderLabels(["Nazwa", "Typ", "Plik", "Sufiks", ""])
        self.tabela_bedow.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tabela_bedow.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela_bedow.verticalHeader().hide()
        self.tabela_bedow.setBorderVisible(True)
        self.tabela_bedow.setBorderRadius(8)
        self.tabela_bedow.setMinimumHeight(180)

        nagl_b = self.tabela_bedow.horizontalHeader()
        nagl_b.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        nagl_b.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        nagl_b.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        nagl_b.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        nagl_b.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.tabela_bedow.setColumnWidth(0, 185)
        self.tabela_bedow.setColumnWidth(1, 90)
        self.tabela_bedow.setColumnWidth(3, 90)
        self.tabela_bedow.setColumnWidth(4, 112)
        self.tabela_bedow.itemDoubleClicked.connect(self._przy_dwukliku_tabeli_bedow)

        ukl_lista.addWidget(self.tabela_bedow)
        uklad.addWidget(karta_lista)

    def _zbuduj_sekcje_wygladu_i_pomocy(self, uklad):
        grupa_wyglad = SettingCardGroup("Wygląd", self.strona_ustawien)
        karta_motyw = SettingCard(
            FluentIcon.BRUSH,
            "Motyw aplikacji",
            "Dopasuj kolory do Windows lub wybierz tryb jasny / ciemny",
            grupa_wyglad,
        )
        self.combo_motyw = ComboBox(karta_motyw)
        self.combo_motyw.addItems(["Systemowy (Windows)", "Jasny", "Ciemny"])
        mapa_indeks = {"auto": 0, "light": 1, "dark": 2}
        self.combo_motyw.setCurrentIndex(mapa_indeks.get(self.ustawienia_ui.get("motyw", "auto"), 0))
        self.combo_motyw.setMinimumWidth(190)
        self.combo_motyw.currentIndexChanged.connect(self._przy_zmianie_motywu_combo)
        karta_motyw.hBoxLayout.addWidget(self.combo_motyw, 0, Qt.AlignmentFlag.AlignRight)
        karta_motyw.hBoxLayout.addSpacing(16)
        grupa_wyglad.addSettingCard(karta_motyw)
        uklad.addWidget(grupa_wyglad)

        self.karta_zaawansowane = UstawieniaZaawansowaneCard(
            prog=self._prog,
            uzyj_side=self._uzyj_side,
            scalaj_przerwy=self._scalaj_przerwy,
            on_prog=self._ustaw_prog,
            on_side=self._ustaw_side,
            on_scalaj=self._ustaw_scalanie,
            on_info=self.pokaz_info_parametry,
            on_kopiuj_logi=self._kopiuj_logi,
            on_wyczysc_logi=self._wyczysc_logi,
            parent=self.strona_ustawien,
        )
        self.karta_zaawansowane.zmieniono_rozwiniecie.connect(self._przy_rozwinieciu_zaawansowanych)
        self.pole_logow = self.karta_zaawansowane.pole_logow
        uklad.addWidget(self.karta_zaawansowane)

        grupa_sys = SettingCardGroup("Pomoc i reset", self.strona_ustawien)
        karta_info = PushSettingCard(
            "Otwórz opis",
            FluentIcon.INFO,
            "Informacje o parametrach detekcji",
            "Opis progu podobieństwa, kanału Side, scalania przerw i trybu bez beda",
            grupa_sys,
        )
        karta_info.clicked.connect(self.pokaz_info_parametry)
        grupa_sys.addSettingCard(karta_info)

        self.karta_ust_reset = PushSettingCard(
            "Resetuj",
            FluentIcon.DELETE,
            "Reset do ustawień fabrycznych",
            "Czyści listę własnych bedów, kolejkę i przywraca domyślne parametry (bez usuwania plików audio)",
            grupa_sys,
        )
        self.karta_ust_reset.clicked.connect(self.resetuj_ustawienia)
        grupa_sys.addSettingCard(self.karta_ust_reset)
        uklad.addWidget(grupa_sys)

    def _zbuduj_sekcje_o_programie(self, uklad):
        uklad.addWidget(StrongBodyLabel("O programie", self.strona_ustawien))
        karta_o_prog = CardWidget(self.strona_ustawien)
        ukl_o_prog = QHBoxLayout(karta_o_prog)
        ukl_o_prog.setContentsMargins(18, 14, 18, 14)
        ukl_o_prog.setSpacing(14)

        lbl_ikona_app = QLabel(karta_o_prog)
        lbl_ikona_app.setFixedSize(44, 44)
        if self._sciezka_ikony:
            pix = QIcon(self._sciezka_ikony).pixmap(128, 128).scaled(
                44,
                44,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            lbl_ikona_app.setPixmap(pix)
        ukl_o_prog.addWidget(lbl_ikona_app, 0, Qt.AlignmentFlag.AlignTop)

        kol_o_prog = QVBoxLayout()
        kol_o_prog.setSpacing(4)

        wiersz_nazwa_ver = QHBoxLayout()
        wiersz_nazwa_ver.setSpacing(8)
        wiersz_nazwa_ver.addWidget(StrongBodyLabel("Ekstraktor podcastów", karta_o_prog))
        self.lbl_wersja_badge = CaptionLabel(f"v{WERSJA_APLIKACJI}", karta_o_prog)
        wiersz_nazwa_ver.addWidget(self.lbl_wersja_badge)
        wiersz_nazwa_ver.addStretch(1)
        kol_o_prog.addLayout(wiersz_nazwa_ver)

        lbl_opis_app = BodyLabel(
            "Wycina wypowiedzi z nagrań radiowych i archiwów ZIP. "
            "Obsługuje bedy, kolejkę i eksport projektów REAPER (.rpp).",
            karta_o_prog,
        )
        lbl_opis_app.setWordWrap(True)
        kol_o_prog.addWidget(lbl_opis_app)

        lbl_tech_app = CaptionLabel(
            "PySide6 + Fluent Design  |  inaSpeechSegmenter  |  Log-CQT",
            karta_o_prog,
        )
        kol_o_prog.addWidget(lbl_tech_app)

        wiersz_akt_app = QHBoxLayout()
        wiersz_akt_app.setContentsMargins(0, 4, 0, 0)
        wiersz_akt_app.setSpacing(8)
        self.btn_pobierz_aktualizacje = PrimaryPushButton(
            FluentIcon.DOWNLOAD, "Pobierz nową wersję", karta_o_prog
        )
        self.btn_pobierz_aktualizacje.clicked.connect(self.rozpocznij_pobieranie_aktualizacji)
        self.btn_pobierz_aktualizacje.hide()
        wiersz_akt_app.addWidget(self.btn_pobierz_aktualizacje)

        self.btn_sprawdz_aktualizacje = PushButton(
            FluentIcon.SYNC, "Sprawdź aktualizacje", karta_o_prog
        )
        self.btn_sprawdz_aktualizacje.clicked.connect(
            lambda: self.sprawdz_aktualizacje(reczne=True)
        )
        wiersz_akt_app.addWidget(self.btn_sprawdz_aktualizacje)
        wiersz_akt_app.addStretch(1)
        kol_o_prog.addLayout(wiersz_akt_app)
        ukl_o_prog.addLayout(kol_o_prog, 1)
        uklad.addWidget(karta_o_prog)

    # --- Synchronizacja ustawień i motywu ---

    def _przy_rozwinieciu_skrotow(self, rozwiniete):
        if rozwiniete:
            QTimer.singleShot(
                30,
                lambda: self.scroll_ustawien.ensureWidgetVisible(self.karta_skrotow),
            )

    def _przy_rozwinieciu_zaawansowanych(self, rozwiniete):
        if rozwiniete:
            QTimer.singleShot(
                30,
                lambda: self.scroll_ustawien.ensureWidgetVisible(self.karta_zaawansowane),
            )

    def _zastosuj_motyw(self, klucz_motywu, zapisz=True):
        mapa = {"auto": Theme.AUTO, "light": Theme.LIGHT, "dark": Theme.DARK}
        setTheme(mapa.get(klucz_motywu, Theme.AUTO))
        if hasattr(self, "drop_std_pliki"):
            self.drop_std_pliki.odswiez_styl()
        if hasattr(self, "drop_nowy_bed_plik"):
            self.drop_nowy_bed_plik.odswiez_styl()
        if hasattr(self, "karta_std_zrodlo"):
            self.karta_std_zrodlo.odswiez_styl_overlay()
        if hasattr(self, "karta_kol_form"):
            self.karta_kol_form.odswiez_styl_overlay()
        if hasattr(self, "karta_dodaj_beda"):
            self.karta_dodaj_beda.odswiez_styl_overlay()
        if hasattr(self, "sw_tryb_kolejki"):
            self._odswiez_etykiety_trybu(self.sw_tryb_kolejki.isChecked())
        if hasattr(self, "lbl_wersja_badge"):
            self._odswiez_styl_wersji()
        if zapisz:
            self.ustawienia_ui["motyw"] = klucz_motywu
            zapisz_ustawienia_ui(self.ustawienia_ui)

    def _odswiez_styl_wersji(self):
        ciemny = isDarkTheme()
        akcent = "#4CC2FF" if ciemny else "#0078D4"
        tlo = "rgba(76, 194, 255, 0.16)" if ciemny else "rgba(0, 120, 212, 0.10)"
        self.lbl_wersja_badge.setStyleSheet(
            f"color: {akcent}; background-color: {tlo}; border-radius: 5px; padding: 2px 8px;"
        )

    def _przy_zmianie_motywu_combo(self, indeks):
        klucze = {0: "auto", 1: "light", 2: "dark"}
        self._zastosuj_motyw(klucze.get(indeks, "auto"), zapisz=True)

    def _zapisz_ustawienia_trwale(self):
        self.ustawienia_ui["folder_wyjsciowy"] = self._folder_wyjsciowy
        self.ustawienia_ui["folder_wejsciowy"] = self._folder_wejsciowy
        self.ustawienia_ui["ostatni_katalog"] = self.ostatni_katalog
        self.ustawienia_ui["ostatni_bed"] = self._ostatni_bed
        self.ustawienia_ui["prog"] = self._prog
        self.ustawienia_ui["uzyj_side"] = self._uzyj_side
        self.ustawienia_ui["scalaj_przerwy"] = self._scalaj_przerwy
        self.ustawienia_ui["skroty"] = dict(self._skroty)
        zapisz_ustawienia_ui(self.ustawienia_ui)

    def _otworz_folder_bezpiecznie(self, sciezka):
        try:
            otworz_folder(sciezka)
        except OSError as e:
            self._pokaz_blad_toast("Nie można otworzyć folderu", str(e))

    def _otworz_plik_bezpiecznie(self, sciezka):
        try:
            if not otworz_plik(sciezka):
                self._pokaz_blad_toast(
                    "Brak pliku", f"Nie znaleziono pliku: {os.path.basename(sciezka)}"
                )
        except OSError as e:
            self._pokaz_blad_toast("Nie można otworzyć pliku", str(e))

    def otworz_folder_wynikow(self):
        cel = rozwiaz_sciezke_folderu(self._folder_wyjsciowy, DOMYSLNY_FOLDER_WYJSCIOWY)
        self._otworz_folder_bezpiecznie(cel)

    def _zapisz_folder_wejsciowy_z_pola(self):
        sciezka = self.edit_std_folder.text().strip()
        if sciezka and os.path.isdir(sciezka):
            norm = os.path.normpath(sciezka)
            self._std_zrodlo_wybrane = True
            self._folder_wejsciowy = norm
            self.ostatni_katalog = norm
            self._zapisz_ustawienia_trwale()
            self._odswiez_podglad_nazwy_std()

    def _ustaw_prog(self, wartosc):
        if self._synchronizacja_ustawien:
            return
        self._synchronizacja_ustawien = True
        try:
            self._prog = round(float(wartosc), 2)
            self.karta_zaawansowane.spin_prog.setValue(self._prog)
            self.karta_zaawansowane.odswiez_podsumowanie(
                self._prog, self._uzyj_side, self._scalaj_przerwy
            )
            self._zapisz_ustawienia_trwale()
        finally:
            self._synchronizacja_ustawien = False

    def _ustaw_side(self, stan):
        if self._synchronizacja_ustawien:
            return
        self._synchronizacja_ustawien = True
        try:
            self._uzyj_side = bool(stan)
            self.karta_zaawansowane.sw_side.setChecked(self._uzyj_side)
            self.karta_zaawansowane.odswiez_podsumowanie(
                self._prog, self._uzyj_side, self._scalaj_przerwy
            )
            self._zapisz_ustawienia_trwale()
        finally:
            self._synchronizacja_ustawien = False

    def _ustaw_scalanie(self, stan):
        if self._synchronizacja_ustawien:
            return
        self._synchronizacja_ustawien = True
        try:
            self._scalaj_przerwy = bool(stan)
            self.karta_zaawansowane.sw_scalaj.setChecked(self._scalaj_przerwy)
            self.karta_zaawansowane.odswiez_podsumowanie(
                self._prog, self._uzyj_side, self._scalaj_przerwy
            )
            self._zapisz_ustawienia_trwale()
        finally:
            self._synchronizacja_ustawien = False

    def _ustaw_folder_wyjsciowy(self, sciezka, zapisz=True):
        self._folder_wyjsciowy = normalizuj_sciezke_wyjsciowa(sciezka)
        if hasattr(self, "karta_ust_wyjscie"):
            self.karta_ust_wyjscie.setContent(self._folder_wyjsciowy or "(nie wybrano)")
        if zapisz:
            self._zapisz_ustawienia_trwale()
        self._odswiez_podglad_nazwy_std()
        self._odswiez_podglad_nazwy_kol()
        self._odswiez_podpowiedzi_wynikow_kolejki()

    # --- Podgląd nazwy pliku wynikowego ---

    def _przy_zmianie_typu_beda_std(self, klucz):
        self.stos_std_bed.setCurrentIndex({"zapisany": 0, "custom": 1, "brak": 2}[klucz])
        self._odswiez_podglad_nazwy_std()

    def _przy_zmianie_typu_beda_kol(self, klucz):
        self.stos_kol_bed.setCurrentIndex({"zapisany": 0, "custom": 1, "brak": 2}[klucz])
        self._odswiez_podglad_nazwy_kol()

    def _pierwszy_plik_do_podgladu(self, tryb_zrodla, folder_we, wybrane_pliki, sciezka_bedu=None):
        if tryb_zrodla == "pliki":
            istniejace = [p for p in wybrane_pliki if os.path.isfile(p)]
            if not istniejace:
                return None
            return sorted(istniejace, key=lambda p: os.path.basename(p))[0]
        if not folder_we or not os.path.isdir(folder_we):
            return None
        bed_abs = os.path.abspath(sciezka_bedu) if sciezka_bedu else None
        try:
            for nazwa in sorted(os.listdir(folder_we)):
                pelna = os.path.join(folder_we, nazwa)
                if (
                    os.path.isfile(pelna)
                    and nazwa.lower().endswith(ROZSZERZENIA_WEJSCIOWE)
                    and os.path.abspath(pelna) != bed_abs
                ):
                    return pelna
        except OSError:
            return None
        return None

    def _oblicz_podglad_nazwy(self, data_reczna, pierwszy_plik, sufiks, zajete_sciezki=None):
        if not pierwszy_plik or not os.path.isfile(pierwszy_plik):
            return "", "", None

        poprawny, _ = waliduj_sufiks(sufiks)
        if not poprawny:
            return "Wynik: niepoprawny sufiks", "Sufiks zawiera niedozwolone znaki nazwy pliku.", None

        if data_reczna:
            data_str = data_reczna
            zrodlo_opisu = "data ustawiona ręcznie"
        else:
            wykryta, opis_zrodla = wykryj_date_z_pliku_bez_rozpakowywania(pierwszy_plik)
            if not wykryta:
                return "", "", None
            data_str = wykryta
            zrodlo_opisu = opis_zrodla

        if self._folder_wyjsciowy:
            pelna = unikalna_sciezka_wyjsciowa(
                self._folder_wyjsciowy, data_str, sufiks, zajete_sciezki
            )
            nazwa_pliku = os.path.basename(pelna)
        else:
            nazwa_pliku = f"{data_str}{sufiks}.mp3"
            pelna = nazwa_pliku

        podpowiedz = f"Plik wynikowy: {pelna}\nŹródło daty: {zrodlo_opisu}"
        return f"Wynik: {nazwa_pliku}", podpowiedz, pelna

    def _odswiez_podglad_nazwy_std(self):
        if not hasattr(self, "lbl_podglad_nazwy") or not hasattr(self, "picker_daty"):
            return
        if hasattr(self, "sw_tryb_kolejki") and self.sw_tryb_kolejki.isChecked():
            self.lbl_podglad_nazwy.setText("")
            self.lbl_podglad_nazwy.setToolTip("")
            return
        tryb_zrodla = self.seg_std_zrodlo.currentRouteKey()
        if tryb_zrodla == "folder" and not getattr(self, "_std_zrodlo_wybrane", False):
            self.lbl_podglad_nazwy.setText("")
            self.lbl_podglad_nazwy.setToolTip("")
            return
        typ_beda = self.seg_std_bed.currentRouteKey()
        sciezka_bedu = None
        if typ_beda == "zapisany":
            nazwa = self.combo_std_bed.currentText()
            sufiks = self.bedy[nazwa]["sufiks"] if nazwa in self.bedy else ""
            if nazwa in self.bedy:
                sciezka_bedu = sciezka_zapisanego_beda(self.bedy, nazwa)
        elif typ_beda == "custom":
            sufiks = self.edit_std_custom_sufiks.text().strip()
            sciezka_bedu = self.edit_std_custom_bed.text().strip() or None
        else:
            sufiks = self.edit_std_brak_sufiks.text().strip()

        pierwszy = self._pierwszy_plik_do_podgladu(
            tryb_zrodla,
            self.edit_std_folder.text().strip(),
            self.standard_wybrane_pliki,
            sciezka_bedu=sciezka_bedu,
        )
        tekst, podpowiedz, _pelna = self._oblicz_podglad_nazwy(
            self.picker_daty.pobierz_date_str(), pierwszy, sufiks
        )
        self.lbl_podglad_nazwy.setText(tekst)
        self.lbl_podglad_nazwy.setToolTip(podpowiedz)

    def _odswiez_podglad_nazwy_kol(self):
        if not hasattr(self, "lbl_kol_podglad_nazwy") or not hasattr(self, "picker_daty_kolejki"):
            return
        typ_beda = self.seg_kol_bed.currentRouteKey()
        if typ_beda == "zapisany":
            nazwa = self.combo_kol_bed.currentText()
            sufiks = self.bedy[nazwa]["sufiks"] if nazwa in self.bedy else ""
        elif typ_beda == "custom":
            sufiks = self.edit_kol_custom_sufiks.text().strip()
        else:
            sufiks = self.edit_kol_brak_sufiks.text().strip()

        pierwszy = self._pierwszy_plik_do_podgladu(
            "pliki", "", self.kolejka_wybrane_pliki
        )
        tekst, podpowiedz, _pelna = self._oblicz_podglad_nazwy(
            self.picker_daty_kolejki.pobierz_date_str(), pierwszy, sufiks
        )
        self.lbl_kol_podglad_nazwy.setText(tekst)
        self.lbl_kol_podglad_nazwy.setToolTip(podpowiedz)

    def _odswiez_podpowiedzi_wynikow_kolejki(self):
        if not hasattr(self, "tabela_kolejki") or not self.kolejka:
            return
        zajete = set()
        for idx, poz in enumerate(self.kolejka):
            pliki = poz.get("pliki") or []
            pierwszy = pliki[0] if pliki else None
            _tekst, podpowiedz, pelna = self._oblicz_podglad_nazwy(
                poz.get("niestandardowa_data"), pierwszy, poz.get("sufiks", ""), zajete
            )
            if pelna:
                zajete.add(os.path.abspath(pelna))
            for kol in (0, 2, 3, 5):
                item = self.tabela_kolejki.item(idx, kol)
                if item is not None:
                    item.setToolTip(podpowiedz)
            pliki_item = self.tabela_kolejki.item(idx, 1)
            if pliki_item is not None:
                pliki_item.setToolTip("\n".join(pliki) + f"\n\n{podpowiedz}")

    # --- Obsługa źródeł w trybie standardowym ---

    def _przy_zmianie_trybu_zrodla_std(self, klucz):
        self.stos_std_zrodlo.setCurrentIndex(0 if klucz == "pliki" else 1)
        self._odswiez_licznik_folderu_standard()

    def _policz_pliki_w_folderze(self, folder):
        if not folder or not os.path.isdir(folder):
            return None
        try:
            return sum(
                1
                for f in os.listdir(folder)
                if os.path.isfile(os.path.join(folder, f))
                and f.lower().endswith(ROZSZERZENIA_WEJSCIOWE)
            )
        except OSError:
            return None

    def _odswiez_licznik_folderu_standard(self):
        tryb = self.seg_std_zrodlo.currentRouteKey()
        if tryb == "pliki":
            if self.standard_wybrane_pliki:
                self.lbl_std_licznik.setText(f"Wybrano: {odmien_pliki(len(self.standard_wybrane_pliki))}")
            else:
                self.lbl_std_licznik.setText("Nie wybrano plików")
            self._odswiez_podglad_nazwy_std()
            return

        folder = self.edit_std_folder.text().strip()
        ile = self._policz_pliki_w_folderze(folder)
        if ile is None:
            self.lbl_std_licznik.setText("Folder nie istnieje")
            self._odswiez_podglad_nazwy_std()
            return
        self.lbl_std_licznik.setText(f"W folderze: {odmien_pliki(ile)}")
        self._odswiez_podglad_nazwy_std()

    def _zastosuj_pliki_standard(self, pliki, pominiete_z_drop=0):
        poprawne, bledy = waliduj_pliki_wejsciowe(pliki)
        lacznie_pominietych = pominiete_z_drop + len(bledy)
        if not poprawne:
            powod = bledy[0] if bledy else "Obsługiwane formaty to: MP3, WAV, FLAC, OGG, M4A oraz ZIP."
            self._pokaz_blad_toast("Nie udało się dodać plików", powod)
            return

        self.ostatni_katalog = os.path.dirname(poprawne[0])
        self._zapisz_ustawienia_trwale()
        self.standard_wybrane_pliki = poprawne
        self.drop_std_pliki.ustaw_tekst(
            f"Wybrano: {odmien_pliki(len(poprawne))}",
            formatuj_wybrane_pliki(poprawne),
        )
        self.seg_std_zrodlo.setCurrentItem("pliki")
        self._odswiez_licznik_folderu_standard()

        if lacznie_pominietych > 0:
            self._pokaz_sukces(
                "Wczytano pliki",
                f"Dodano {odmien_pliki(len(poprawne))} (pominięto niepoprawne: {lacznie_pominietych}).",
            )
        else:
            self._pokaz_sukces("Wczytano pliki", f"Dodano {odmien_pliki(len(poprawne))} do analizy.")

    def _zastosuj_folder_standard(self, folder):
        folder_norm = os.path.normpath(folder)
        ile = self._policz_pliki_w_folderze(folder_norm)
        if ile is None:
            self._pokaz_blad_toast("Błąd folderu", f"Nie można odczytać folderu: {folder_norm}")
            return
        if ile == 0:
            self._pokaz_blad_toast(
                "Brak plików w folderze",
                "Wybrany folder nie zawiera obsługiwanych plików audio ani archiwów ZIP.",
            )
            return

        self._std_zrodlo_wybrane = True
        self._folder_wejsciowy = folder_norm
        self.ostatni_katalog = folder_norm
        self._zapisz_ustawienia_trwale()
        self.edit_std_folder.setText(folder_norm)
        self.seg_std_zrodlo.setCurrentItem("folder")
        self._odswiez_licznik_folderu_standard()
        nazwa = os.path.basename(folder_norm) or folder_norm
        self._pokaz_sukces("Wczytano folder", f"{nazwa} (znaleziono: {odmien_pliki(ile)}).")

    def _ustaw_pliki_standard_z_drop(self, pliki, pominiete=0):
        if self.przetwarzanie_aktywne:
            return
        self._zastosuj_pliki_standard(pliki, pominiete_z_drop=pominiete)

    def _ustaw_folder_standard_z_drop(self, folder):
        if self.przetwarzanie_aktywne:
            return
        self._zastosuj_folder_standard(folder)

    def wybierz_folder_wejsciowy(self):
        poczatkowy = self._katalog_poczatkowy([self.edit_std_folder.text().strip()])
        sciezka = QFileDialog.getExistingDirectory(self, "Wybierz folder z nagraniami", poczatkowy)
        if sciezka:
            self._zastosuj_folder_standard(sciezka)

    def wybierz_pliki_standard(self):
        if self.przetwarzanie_aktywne:
            return
        poczatkowy = self._katalog_poczatkowy([self.edit_std_folder.text().strip(), self.ostatni_katalog])
        pliki, _ = QFileDialog.getOpenFileNames(
            self, "Wybierz pliki audio lub archiwa ZIP do analizy", poczatkowy, QT_FILTR_WEJSCIE
        )
        if not pliki:
            return
        self._zastosuj_pliki_standard(pliki)

    def wyczysc_pliki_standard(self):
        if self.przetwarzanie_aktywne:
            return
        self.standard_wybrane_pliki = []
        self.drop_std_pliki.ustaw_tekst(
            "Przeciągnij tutaj pliki audio lub archiwa ZIP",
            "Albo kliknij, aby wybrać pliki (połączą się alfabetycznie).",
        )
        self._odswiez_licznik_folderu_standard()

    def wybierz_folder_wyjsciowy(self):
        if self.przetwarzanie_aktywne:
            return
        poczatkowy = self._katalog_poczatkowy([rozwiaz_sciezke_folderu(self._folder_wyjsciowy)])
        sciezka = QFileDialog.getExistingDirectory(self, "Wybierz folder do zapisu wyników", poczatkowy)
        if sciezka:
            self._ustaw_folder_wyjsciowy(sciezka)
            self._pokaz_sukces("Zmieniono folder wyjściowy", self._folder_wyjsciowy)

    def wybierz_customowy_bed_std(self):
        sciezka, _ = QFileDialog.getOpenFileName(
            self, "Wybierz plik z własnym bedem", KATALOG_SKRYPTU, QT_FILTR_AUDIO
        )
        if sciezka:
            self.edit_std_custom_bed.setText(os.path.normpath(sciezka))
            self.seg_std_bed.setCurrentItem("custom")

    # --- Zarządzanie bedami ---

    def _sformatuj_podglad_beda(self, nazwa):
        if nazwa not in self.bedy:
            return ""
        info = self.bedy[nazwa]
        sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
        nazwa_pliku = os.path.basename(info["plik"])
        sufiks_opis = info["sufiks"] if info["sufiks"] else "(brak)"
        brak_str = "  [BRAK PLIKU]" if not os.path.isfile(sciezka) else ""
        return f"Plik: {nazwa_pliku}  |  Sufiks: {sufiks_opis}{brak_str}"

    def _aktualizuj_podglad_beda_std(self, nazwa=None):
        cel = nazwa if nazwa is not None else self.combo_std_bed.currentText()
        self.lbl_std_bed_info.setText(self._sformatuj_podglad_beda(cel))
        if nazwa is not None and cel in self.bedy and cel != self._ostatni_bed:
            self._ostatni_bed = cel
            self._zapisz_ustawienia_trwale()
        self._odswiez_podglad_nazwy_std()

    def _aktualizuj_podglad_beda_kol(self, nazwa=None):
        cel = nazwa if nazwa is not None else self.combo_kol_bed.currentText()
        self.lbl_kol_bed_info.setText(self._sformatuj_podglad_beda(cel))
        if nazwa is not None and cel in self.bedy and cel != self._ostatni_bed:
            self._ostatni_bed = cel
            self._zapisz_ustawienia_trwale()
        self._odswiez_podglad_nazwy_kol()

    def odswiez_liste_bedow(self, zaznacz_nazwe=None, zamien_nazwe=None):
        poprz_std = zaznacz_nazwe or self.combo_std_bed.currentText()
        poprz_kol = zaznacz_nazwe or self.combo_kol_bed.currentText()
        if zamien_nazwe is not None:
            stara_nazwa, nowa_nazwa = zamien_nazwe
            if poprz_std == stara_nazwa:
                poprz_std = nowa_nazwa
            if poprz_kol == stara_nazwa:
                poprz_kol = nowa_nazwa
        nazwy = list(self.bedy.keys())
        domyslny = DOMYSLNY_BED if DOMYSLNY_BED in self.bedy else (nazwy[0] if nazwy else "")

        for combo, poprz in ((self.combo_std_bed, poprz_std), (self.combo_kol_bed, poprz_kol)):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(nazwy)
            wybor = poprz if poprz in self.bedy else domyslny
            if wybor:
                combo.setCurrentText(wybor)
            combo.blockSignals(False)

        self._aktualizuj_podglad_beda_std()
        self._aktualizuj_podglad_beda_kol()
        self._odswiez_tabele_bedow()

    def _odswiez_tabele_bedow(self):
        self.tabela_bedow.setRowCount(len(self.bedy))
        for wiersz, (nazwa, info) in enumerate(self.bedy.items()):
            jest_domyslny = bool(info.get("domyslne", False))
            sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
            if jest_domyslny:
                plik_tekst = f"{NAZWA_FOLDERU_BEDY}/{info['plik']}"
            elif not os.path.isabs(info["plik"]):
                plik_tekst = info["plik"]
            else:
                plik_tekst = sciezka
            if not os.path.isfile(sciezka):
                plik_tekst = f"[BRAK] {plik_tekst}"

            self.tabela_bedow.setItem(wiersz, 0, QTableWidgetItem(nazwa))
            typ_item = QTableWidgetItem("Domyślny" if jest_domyslny else "Własny")
            typ_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tabela_bedow.setItem(wiersz, 1, typ_item)
            self.tabela_bedow.setItem(wiersz, 2, QTableWidgetItem(plik_tekst))

            sufiks_item = QTableWidgetItem(info["sufiks"] if info["sufiks"] else "(brak)")
            sufiks_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tabela_bedow.setItem(wiersz, 3, sufiks_item)

            kontener = QWidget()
            kontener.setStyleSheet("QWidget { background: transparent; }")
            ukl = QHBoxLayout(kontener)
            ukl.setContentsMargins(4, 2, 4, 2)
            ukl.setSpacing(2)
            ukl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_odsluchaj = TransparentToolButton(FluentIcon.PLAY, kontener)
            btn_odsluchaj.setFixedSize(28, 28)
            btn_odsluchaj.setToolTip(f"Odsłuchaj beda '{nazwa}'")
            btn_odsluchaj.setEnabled(os.path.isfile(sciezka))
            btn_odsluchaj.clicked.connect(lambda _checked=False, n=nazwa: self.odsluchaj_beda(n))
            ukl.addWidget(btn_odsluchaj)

            if not jest_domyslny:
                btn_edytuj = TransparentToolButton(FluentIcon.EDIT, kontener)
                btn_edytuj.setFixedSize(28, 28)
                btn_edytuj.setToolTip(f"Edytuj beda '{nazwa}'")
                btn_edytuj.clicked.connect(lambda _checked=False, n=nazwa: self.edytuj_wlasnego_beda(n))
                ukl.addWidget(btn_edytuj)

                btn_usun = TransparentToolButton(FluentIcon.DELETE, kontener)
                btn_usun.setFixedSize(28, 28)
                btn_usun.setToolTip(f"Usuń beda '{nazwa}'")
                btn_usun.clicked.connect(lambda _checked=False, n=nazwa: self.usun_wlasnego_beda(n))
                ukl.addWidget(btn_usun)

            self.tabela_bedow.setCellWidget(wiersz, 4, kontener)

    def _przy_dwukliku_tabeli_bedow(self, item):
        if item is None:
            return
        nazwa_item = self.tabela_bedow.item(item.row(), 0)
        if nazwa_item is None:
            return
        nazwa = nazwa_item.text()
        if nazwa in self.bedy and not self.bedy[nazwa].get("domyslne", False):
            self.edytuj_wlasnego_beda(nazwa)

    def odsluchaj_beda(self, nazwa):
        if nazwa not in self.bedy:
            return
        sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
        self._otworz_plik_bezpiecznie(sciezka)

    def _zapisz_bedy_bezpiecznie(self):
        if self._blad_konfiguracji and os.path.isfile(PLIK_KONFIGURACJI):
            zgoda = self._zapytaj_tak_nie(
                "Uszkodzony plik konfiguracji",
                f"Poprzedni plik konfiguracji ({os.path.basename(PLIK_KONFIGURACJI)}) był uszkodzony.\n"
                "Czy chcesz go nadpisać nowymi ustawieniami?",
                tekst_tak="Nadpisz",
            )
            if not zgoda:
                return False
            self._blad_konfiguracji = None

        try:
            zapisz_bedy_do_pliku(self.bedy)
        except OSError as e:
            self._pokaz_blad_okno(
                "Błąd zapisu konfiguracji",
                f"Nie udało się zapisać pliku konfiguracji ({os.path.basename(PLIK_KONFIGURACJI)}):\n{e}",
            )
            return False
        return True

    def _odswiez_drop_nowego_beda(self, tekst=None):
        if not hasattr(self, "drop_nowy_bed_plik"):
            return
        sciezka = (tekst if tekst is not None else self.edit_nowy_bed_plik.text()).strip()
        if sciezka:
            self.drop_nowy_bed_plik.ustaw_tekst(
                f"Wybrany plik beda: {os.path.basename(sciezka)}",
                "Kliknij lub przeciągnij inny plik audio, aby go podmienić.",
            )
        else:
            self.drop_nowy_bed_plik.ustaw_tekst(
                "Przeciągnij tutaj plik audio beda",
                "Albo kliknij, aby wybrać plik (MP3, WAV, FLAC, OGG, M4A).",
            )

    def _ustaw_plik_nowego_beda_z_drop(self, pliki, pominiete=0):
        if not self._sprawdz_czy_wolno_edytowac("wyborem pliku nowego beda"):
            return
        if not pliki:
            return
        wybrany = os.path.normpath(pliki[0])
        self.edit_nowy_bed_plik.setText(wybrany)
        if len(pliki) > 1:
            self._pokaz_info(
                "Wybrano pierwszy plik beda",
                f"Ustawiono '{os.path.basename(wybrany)}' (bed może mieć tylko jeden plik audio).",
            )
        elif pominiete > 0:
            self._pokaz_sukces(
                "Wybrano plik beda",
                f"Ustawiono '{os.path.basename(wybrany)}' "
                f"(pominięto {odmien_pliki(pominiete)} w nieobsługiwanym formacie).",
            )
        else:
            self._pokaz_sukces("Wybrano plik beda", os.path.basename(wybrany))

    def _wybierz_plik_nowego_beda(self):
        aktualny = self.edit_nowy_bed_plik.text().strip()
        katalog_pocz = self._katalog_poczatkowy(
            [os.path.dirname(aktualny) if aktualny else "", self.ostatni_katalog, KATALOG_SKRYPTU]
        )
        sciezka, _ = QFileDialog.getOpenFileName(
            self, "Wybierz plik z bedem", katalog_pocz, QT_FILTR_AUDIO
        )
        if sciezka:
            self.edit_nowy_bed_plik.setText(os.path.normpath(sciezka))

    def dodaj_wlasnego_beda(self):
        if not self._sprawdz_czy_wolno_edytowac("dodaniem własnego beda"):
            return

        nazwa = self.edit_nowy_bed_nazwa.text().strip()
        sciezka = self.edit_nowy_bed_plik.text().strip()
        sufiks = self.edit_nowy_bed_sufiks.text().strip()

        if not nazwa:
            self._pokaz_ostrzezenie("Brak nazwy", "Podaj nazwę dla nowego beda.")
            self.edit_nowy_bed_nazwa.setFocus()
            return
        if nazwa in ZAREZERWOWANE_NAZWY_BEDOW or nazwa in DOMYSLNE_BEDY:
            self._pokaz_ostrzezenie("Niedozwolona nazwa", "Ta nazwa jest zarezerwowana. Wybierz inną.")
            return
        if not sciezka or not os.path.isfile(sciezka):
            self._pokaz_ostrzezenie("Brak pliku", "Wybierz poprawny plik audio z bedem.")
            return

        poprawny, blad = waliduj_sufiks(sufiks)
        if not poprawny:
            self._pokaz_ostrzezenie("Niepoprawny sufiks", blad)
            return

        if not sufiks:
            zgoda = self._zapytaj_tak_nie(
                "Brak sufiksu",
                "Nie podano sufiksu nazwy pliku.\nCzy na pewno chcesz zapisać własnego beda bez sufiksu?",
                tekst_tak="Zapisz bez sufiksu",
            )
            if not zgoda:
                return

        try:
            sciezka_zapisana = skopiuj_bed_do_folderu_programu(sciezka)
        except OSError as e:
            self._pokaz_blad_okno(
                "Błąd kopiowania pliku beda",
                f"Nie udało się skopiować pliku audio do folderu '{NAZWA_FOLDERU_BEDY}':\n{e}",
            )
            return

        poprzedni = self.bedy.get(nazwa)
        self.bedy[nazwa] = {"plik": sciezka_zapisana, "sufiks": sufiks, "domyslne": False}
        if not self._zapisz_bedy_bezpiecznie():
            if poprzedni is None:
                del self.bedy[nazwa]
            else:
                self.bedy[nazwa] = poprzedni
            return

        self.odswiez_liste_bedow(zaznacz_nazwe=nazwa)
        self.edit_nowy_bed_nazwa.clear()
        self.edit_nowy_bed_sufiks.clear()
        self.edit_nowy_bed_plik.clear()
        self._pokaz_sukces(
            "Zapisano beda",
            f"Dodano podkład '{nazwa}' (zapisano w folderze {NAZWA_FOLDERU_BEDY}).",
        )

    def edytuj_wlasnego_beda(self, nazwa):
        if not self._sprawdz_czy_wolno_edytowac("edycją własnego beda"):
            return
        if nazwa not in self.bedy or self.bedy[nazwa].get("domyslne", False):
            return

        stary_wpis = dict(self.bedy[nazwa])
        stara_sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
        stara_sciezka_abs = os.path.abspath(stara_sciezka)

        dialog = OknoEdycjiBedaDialog(
            nazwa=nazwa,
            info=stary_wpis,
            sciezka_pliku=stara_sciezka,
            istniejace_nazwy=self.bedy.keys(),
            ostatni_katalog=self.ostatni_katalog,
            parent=self,
        )
        if not dialog.exec() or dialog.wynik is None:
            return

        nowa_nazwa = dialog.wynik["nazwa"]
        nowy_sufiks = dialog.wynik["sufiks"]
        nowa_sciezka_we_abs = os.path.abspath(dialog.wynik["sciezka_pliku"])

        if not nowy_sufiks and stary_wpis.get("sufiks", ""):
            zgoda = self._zapytaj_tak_nie(
                "Brak sufiksu",
                "Usunięto sufiks nazwy pliku.\nCzy na pewno chcesz zapisać własnego beda bez sufiksu?",
                tekst_tak="Zapisz bez sufiksu",
            )
            if not zgoda:
                return

        czy_zmieniono_sciezke = os.path.normcase(nowa_sciezka_we_abs) != os.path.normcase(
            stara_sciezka_abs
        )
        if czy_zmieniono_sciezke:
            try:
                sciezka_zapisana = skopiuj_bed_do_folderu_programu(nowa_sciezka_we_abs)
            except OSError as e:
                self._pokaz_blad_okno(
                    "Błąd kopiowania pliku beda",
                    f"Nie udało się skopiować pliku audio do folderu '{NAZWA_FOLDERU_BEDY}':\n{e}",
                )
                return
            nowa_sciezka_abs = os.path.abspath(rozwiaz_sciezke_folderu(sciezka_zapisana))
            plik_podmieniony = os.path.normcase(nowa_sciezka_abs) != os.path.normcase(
                stara_sciezka_abs
            )
        else:
            sciezka_zapisana = stary_wpis["plik"]
            nowa_sciezka_abs = stara_sciezka_abs
            plik_podmieniony = False

        if (
            nowa_nazwa == nazwa
            and nowy_sufiks == stary_wpis.get("sufiks", "")
            and sciezka_zapisana == stary_wpis["plik"]
        ):
            return

        poprzednie_bedy = dict(self.bedy)
        nowy_wpis = {"plik": sciezka_zapisana, "sufiks": nowy_sufiks, "domyslne": False}
        nowe_bedy = {}
        for klucz, wartosc in self.bedy.items():
            if klucz == nazwa:
                nowe_bedy[nowa_nazwa] = nowy_wpis
            else:
                nowe_bedy[klucz] = wartosc

        self.bedy = nowe_bedy
        if not self._zapisz_bedy_bezpiecznie():
            self.bedy = poprzednie_bedy
            return

        if self._ostatni_bed == nazwa and nowa_nazwa != nazwa:
            self._ostatni_bed = nowa_nazwa
            self._zapisz_ustawienia_trwale()

        zmieniono_kolejke = False
        for poz in self.kolejka:
            if poz.get("etykieta_beda") == nazwa:
                poz["etykieta_beda"] = nowa_nazwa
                poz["sciezka_bedu"] = nowa_sciezka_abs
                poz["sufiks"] = nowy_sufiks
                zmieniono_kolejke = True

        self.odswiez_liste_bedow(zamien_nazwe=(nazwa, nowa_nazwa))
        if zmieniono_kolejke:
            self.odswiez_tabele_kolejki()

        usuniety_stary_plik = False
        stary_plik_wspoldzielony = False
        if (
            plik_podmieniony
            and os.path.isfile(stara_sciezka_abs)
            and czy_plik_w_folderze_bedow(stara_sciezka_abs)
        ):
            sciezki_w_kolejce = [
                poz.get("sciezka_bedu")
                for poz in self.kolejka
                if poz.get("sciezka_bedu")
            ]
            if czy_plik_beda_mozna_usunac(
                stara_sciezka_abs, self.bedy, sciezki_w_uzyciu=sciezki_w_kolejce
            ):
                nazwa_starego = os.path.basename(stara_sciezka_abs)
                usunac = self._zapytaj_tak_nie(
                    "Usunąć stary plik beda?",
                    f"Plik audio beda '{nowa_nazwa}' został podmieniony.\n\n"
                    f"Czy chcesz usunąć poprzedni plik audio z folderu {NAZWA_FOLDERU_BEDY}?\n"
                    f"{nazwa_starego}",
                    tekst_tak="Usuń stary plik",
                    tekst_nie="Zostaw plik",
                )
                if usunac:
                    try:
                        os.remove(stara_sciezka_abs)
                        usuniety_stary_plik = True
                    except OSError as e:
                        self._pokaz_ostrzezenie(
                            "Nie usunięto starego pliku",
                            f"Zmiany beda zostały zapisane, ale nie udało się usunąć pliku '{nazwa_starego}':\n{e}",
                        )
            else:
                stary_plik_wspoldzielony = True

        if usuniety_stary_plik:
            komunikat = (
                f"Zaktualizowano bed '{nowa_nazwa}' i usunięto poprzedni plik "
                f"z folderu {NAZWA_FOLDERU_BEDY}."
            )
        elif stary_plik_wspoldzielony:
            komunikat = (
                f"Zaktualizowano bed '{nowa_nazwa}'. Poprzedni plik pozostał w folderze "
                f"{NAZWA_FOLDERU_BEDY}, ponieważ korzysta z niego inny bed lub pozycja kolejki."
            )
        elif plik_podmieniony:
            komunikat = (
                f"Zaktualizowano bed '{nowa_nazwa}' (nowy plik zapisano w folderze {NAZWA_FOLDERU_BEDY})."
            )
        else:
            komunikat = f"Zaktualizowano bed '{nowa_nazwa}'."
        self._pokaz_sukces("Zaktualizowano beda", komunikat)

    def usun_wlasnego_beda(self, nazwa):
        if not self._sprawdz_czy_wolno_edytowac("usunięciem własnego beda"):
            return
        if nazwa not in self.bedy or self.bedy[nazwa].get("domyslne", False):
            return

        zgoda = self._zapytaj_tak_nie(
            "Usuń własnego beda",
            f"Czy na pewno chcesz usunąć zapisanego beda '{nazwa}'?",
            tekst_tak="Usuń",
        )
        if not zgoda:
            return

        kopia = self.bedy.pop(nazwa)
        if not self._zapisz_bedy_bezpiecznie():
            self.bedy[nazwa] = kopia
            return

        self.odswiez_liste_bedow()
        self._pokaz_info("Usunięto beda", f"Podkład '{nazwa}' został usunięty.")

    # --- Obsługa kolejki ---

    def _zastosuj_pliki_kolejki(self, pliki, pominiete_z_drop=0):
        poprawne, bledy = waliduj_pliki_wejsciowe(pliki)
        lacznie_pominietych = pominiete_z_drop + len(bledy)
        if not poprawne:
            powod = bledy[0] if bledy else "Obsługiwane formaty to: MP3, WAV, FLAC, OGG, M4A oraz ZIP."
            self._pokaz_blad_toast("Nie udało się dodać plików", powod)
            return

        self.ostatni_katalog = os.path.dirname(poprawne[0])
        self._zapisz_ustawienia_trwale()
        self.kolejka_wybrane_pliki = poprawne
        self.edit_kol_pliki.setText(formatuj_wybrane_pliki(poprawne))
        self._odswiez_podglad_nazwy_kol()

        if lacznie_pominietych > 0:
            self._pokaz_sukces(
                "Wczytano pliki",
                f"Wybrano {odmien_pliki(len(poprawne))} (pominięto niepoprawne: {lacznie_pominietych}).",
            )
        else:
            self._pokaz_sukces("Wczytano pliki", f"Wybrano {odmien_pliki(len(poprawne))} dla pozycji w kolejce.")

    def _ustaw_pliki_kolejki_z_drop(self, pliki, pominiete=0):
        if self.przetwarzanie_aktywne:
            return
        self._zastosuj_pliki_kolejki(pliki, pominiete_z_drop=pominiete)

    def wybierz_pliki_kolejki(self):
        if self.przetwarzanie_aktywne:
            return
        poczatkowy = self._katalog_poczatkowy([self.ostatni_katalog])
        pliki, _ = QFileDialog.getOpenFileNames(
            self, "Wybierz pliki audio lub archiwa ZIP dla kolejki", poczatkowy, QT_FILTR_WEJSCIE
        )
        if not pliki:
            return
        self._zastosuj_pliki_kolejki(pliki)

    def wyczysc_pliki_kolejki(self):
        if self.przetwarzanie_aktywne:
            return
        self.kolejka_wybrane_pliki = []
        self.edit_kol_pliki.clear()
        self._odswiez_podglad_nazwy_kol()

    def wybierz_custom_bed_kolejki(self):
        sciezka, _ = QFileDialog.getOpenFileName(
            self, "Wybierz plik customowego beda", KATALOG_SKRYPTU, QT_FILTR_AUDIO
        )
        if sciezka:
            self.edit_kol_custom_bed.setText(os.path.normpath(sciezka))
            self.seg_kol_bed.setCurrentItem("custom")

    def _pobierz_beda_dla_kolejki(self):
        typ = self.seg_kol_bed.currentRouteKey()

        if typ == "zapisany":
            nazwa = self.combo_kol_bed.currentText()
            if nazwa not in self.bedy:
                self._pokaz_ostrzezenie("Brak beda", "Wybierz zapisanego beda z listy.")
                return None
            sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
            if not os.path.isfile(sciezka):
                self._pokaz_blad_okno("Brak pliku beda", f"Nie znaleziono pliku beda:\n{sciezka}")
                return None
            return sciezka, self.bedy[nazwa]["sufiks"], nazwa

        if typ == "brak":
            sufiks = self.edit_kol_brak_sufiks.text().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                self._pokaz_ostrzezenie("Niepoprawny sufiks", blad)
                return None
            return None, sufiks, "Brak beda"

        sciezka = self.edit_kol_custom_bed.text().strip()
        if not sciezka or not os.path.isfile(sciezka):
            self._pokaz_ostrzezenie(
                "Brak pliku beda", "Wybierz poprawny plik audio dla customowego beda."
            )
            return None

        sufiks = self.edit_kol_custom_sufiks.text().strip()
        poprawny, blad = waliduj_sufiks(sufiks)
        if not poprawny:
            self._pokaz_ostrzezenie("Niepoprawny sufiks", blad)
            self.edit_kol_custom_sufiks.setFocus()
            return None

        if not sufiks:
            zgoda = self._zapytaj_tak_nie(
                "Brak sufiksu",
                "Nie podano sufiksu nazwy pliku dla customowego beda.\n"
                "Czy na pewno chcesz dodać tę pozycję bez sufiksu?",
                tekst_tak="Dodaj bez sufiksu",
            )
            if not zgoda:
                self.edit_kol_custom_sufiks.setFocus()
                return None

        return sciezka, sufiks, f"Custom ({os.path.basename(sciezka)})"

    def dodaj_do_kolejki(self):
        if self.przetwarzanie_aktywne:
            return

        wybrane = list(self.kolejka_wybrane_pliki)
        if not wybrane:
            self._pokaz_ostrzezenie("Brak plików", "Wybierz pliki audio lub archiwa ZIP do dodania.")
            return

        for sciezka in wybrane:
            if not os.path.isfile(sciezka):
                self._pokaz_ostrzezenie("Niepoprawny plik", f"Nie znaleziono pliku:\n{sciezka}")
                return

        wynik_beda = self._pobierz_beda_dla_kolejki()
        if wynik_beda is None:
            return

        sciezka_bedu, sufiks, etykieta_beda = wynik_beda
        niestandardowa_data = self.picker_daty_kolejki.pobierz_date_str()
        self.kolejka.append(
            {
                "pliki": sorted(wybrane, key=lambda p: os.path.basename(p)),
                "etykieta_beda": etykieta_beda,
                "sciezka_bedu": sciezka_bedu,
                "sufiks": sufiks,
                "niestandardowa_data": niestandardowa_data,
                "status": "Oczekuje",
            }
        )
        self.odswiez_tabele_kolejki(zaznacz_indeks=len(self.kolejka) - 1)

        self.kolejka_wybrane_pliki = []
        self.edit_kol_pliki.clear()
        self.picker_daty_kolejki.reset()
        self._odswiez_podglad_nazwy_kol()
        if self.seg_kol_bed.currentRouteKey() == "custom":
            self.edit_kol_custom_bed.clear()
            self.edit_kol_custom_sufiks.clear()

        self._pokaz_sukces("Dodano do kolejki", f"Pozycja #{len(self.kolejka)} ({etykieta_beda}).")

    def _kolor_statusu(self, status):
        if status == "Zapisano":
            return QColor("#107C10")
        if status == "Przetwarzanie...":
            return QColor("#0078D4")
        if status == "Błąd":
            return QColor("#D13438")
        if status == "Brak mowy":
            return QColor("#CA5010")
        if status == "Przerwano":
            return QColor("#8A8886")
        return None

    def _utworz_komorke_daty_kolejki(self, poz):
        kontener = QWidget(self.tabela_kolejki)
        kontener.setStyleSheet("QWidget { background: transparent; }")
        uklad = QHBoxLayout(kontener)
        uklad.setContentsMargins(6, 4, 6, 4)
        uklad.setSpacing(4)
        uklad.setAlignment(Qt.AlignmentFlag.AlignCenter)

        picker = WyborDatyPicker(kontener, kompaktowy=True)
        picker.ustaw_date_str(poz.get("niestandardowa_data"))
        uklad.addWidget(picker)

        btn_wyczysc = TransparentToolButton(FluentIcon.CLOSE, kontener)
        btn_wyczysc.setFixedSize(24, 24)
        btn_wyczysc.setToolTip("Przywróć automatyczną datę z pliku")
        btn_wyczysc.setVisible(bool(poz.get("niestandardowa_data")))
        uklad.addWidget(btn_wyczysc)

        def przy_zmianie(_qdate, p=poz, pk=picker, btn=btn_wyczysc):
            p["niestandardowa_data"] = pk.pobierz_date_str()
            btn.setVisible(p["niestandardowa_data"] is not None)
            self._odswiez_podpowiedzi_wynikow_kolejki()

        def przy_resecie(p=poz, btn=btn_wyczysc):
            p["niestandardowa_data"] = None
            btn.hide()
            self._odswiez_podpowiedzi_wynikow_kolejki()

        picker.dateChanged.connect(przy_zmianie)
        picker.zresetowano.connect(przy_resecie)
        btn_wyczysc.clicked.connect(picker.reset)

        kontener.setEnabled(not self.przetwarzanie_aktywne)
        return kontener

    def odswiez_tabele_kolejki(self, zaznacz_indeks=None):
        self.lbl_kol_tytul.setText(f"Kolejka do przetworzenia ({len(self.kolejka)})")
        self.tabela_kolejki.setRowCount(len(self.kolejka))

        for idx, poz in enumerate(self.kolejka):
            pliki = poz["pliki"]
            nazwy = " + ".join(os.path.basename(p) for p in pliki)
            if len(pliki) > 2:
                nazwy = f"({len(pliki)}) {nazwy}"
            sufiks_tekst = poz["sufiks"] if poz["sufiks"] else "(brak)"

            lp_item = QTableWidgetItem(str(idx + 1))
            lp_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            pliki_item = QTableWidgetItem(nazwy)
            pliki_item.setToolTip("\n".join(pliki))
            bed_item = QTableWidgetItem(poz["etykieta_beda"])
            suf_item = QTableWidgetItem(sufiks_tekst)
            suf_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            stat_item = QTableWidgetItem(poz["status"])
            stat_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            kolor = self._kolor_statusu(poz["status"])
            if kolor is not None:
                stat_item.setForeground(kolor)

            self.tabela_kolejki.setItem(idx, 0, lp_item)
            self.tabela_kolejki.setItem(idx, 1, pliki_item)
            self.tabela_kolejki.setItem(idx, 2, bed_item)
            self.tabela_kolejki.setItem(idx, 3, suf_item)
            self.tabela_kolejki.setCellWidget(idx, 4, self._utworz_komorke_daty_kolejki(poz))
            self.tabela_kolejki.setItem(idx, 5, stat_item)
            self.tabela_kolejki.setRowHeight(idx, 42)

        self._odswiez_podpowiedzi_wynikow_kolejki()
        if zaznacz_indeks is not None and 0 <= zaznacz_indeks < len(self.kolejka):
            self.tabela_kolejki.selectRow(zaznacz_indeks)

    def _aktualizuj_status_pozycji_kolejki(self, indeks, status):
        if 0 <= indeks < len(self.kolejka):
            self.kolejka[indeks]["status"] = status
            item = self.tabela_kolejki.item(indeks, 5)
            if item is not None:
                item.setText(status)
                kolor = self._kolor_statusu(status)
                if kolor is not None:
                    item.setForeground(kolor)

    def _zaznaczony_wiersz_kolejki(self):
        zaznaczone = self.tabela_kolejki.selectionModel().selectedRows()
        if not zaznaczone:
            return None
        return zaznaczone[0].row()

    def edytuj_pozycje_kolejki(self, indeks=None):
        if self.przetwarzanie_aktywne:
            return
        idx = indeks if isinstance(indeks, int) else self._zaznaczony_wiersz_kolejki()
        if idx is None or not (0 <= idx < len(self.kolejka)):
            if not self.kolejka:
                return
            self._pokaz_info("Wybierz pozycję", "Zaznacz w tabeli pozycję, którą chcesz edytować.")
            return

        dialog = OknoEdycjiPozycjiKolejkiDialog(
            pozycja=self.kolejka[idx],
            numer_pozycji=idx + 1,
            bedy=self.bedy,
            ostatni_katalog=self.ostatni_katalog,
            parent=self,
        )
        if dialog.exec() and dialog.wynik is not None:
            self.kolejka[idx] = dialog.wynik
            self.odswiez_tabele_kolejki(zaznacz_indeks=idx)
            self._pokaz_sukces(
                "Zaktualizowano pozycję",
                f"Pozycja #{idx + 1} ({dialog.wynik['etykieta_beda']}).",
            )

    def usun_z_kolejki(self):
        if self.przetwarzanie_aktywne:
            return
        idx = self._zaznaczony_wiersz_kolejki()
        if idx is None or not (0 <= idx < len(self.kolejka)):
            return
        del self.kolejka[idx]
        nowe = min(idx, len(self.kolejka) - 1) if self.kolejka else None
        self.odswiez_tabele_kolejki(zaznacz_indeks=nowe)

    def przesun_w_kolejce(self, kierunek):
        if self.przetwarzanie_aktywne:
            return
        idx = self._zaznaczony_wiersz_kolejki()
        if idx is None:
            return
        nowy = idx + kierunek
        if 0 <= nowy < len(self.kolejka):
            self.kolejka[idx], self.kolejka[nowy] = self.kolejka[nowy], self.kolejka[idx]
            self.odswiez_tabele_kolejki(zaznacz_indeks=nowy)

    def wyczysc_kolejke(self):
        if self.przetwarzanie_aktywne or not self.kolejka:
            return
        self.kolejka.clear()
        self.odswiez_tabele_kolejki()

    # --- Logi i okna informacyjne ---

    def dopisz_log(self, tekst):
        self.pole_logow.appendPlainText(tekst)
        suwak = self.pole_logow.verticalScrollBar()
        suwak.setValue(suwak.maximum())

    def _kopiuj_logi(self):
        tekst = self.pole_logow.toPlainText()
        if not tekst:
            self._pokaz_info("Puste logi", "Brak treści do skopiowania.")
            return
        QApplication.clipboard().setText(tekst)
        self._pokaz_sukces("Skopiowano", "Logi są w schowku.")

    def _wyczysc_logi(self):
        self.pole_logow.clear()

    def pokaz_info_parametry(self):
        dialog = OknoParametrowDialog(self)
        dialog.exec()

    def resetuj_ustawienia(self):
        if not self._sprawdz_czy_wolno_edytowac("zresetowaniem ustawień"):
            return

        zgoda = self._zapytaj_tak_nie(
            "Reset do ustawień fabrycznych",
            "Zresetować ustawienia do domyślnych?\n\n"
            "Usunie to własne bedy, wyczyści kolejkę i przywróci domyślne ścieżki, parametry oraz skróty.",
            tekst_tak="Resetuj",
        )
        if not zgoda:
            return

        if os.path.isfile(PLIK_KONFIGURACJI):
            try:
                os.remove(PLIK_KONFIGURACJI)
            except Exception as e:
                self._pokaz_blad_okno("Błąd", f"Nie udało się usunąć pliku konfiguracji:\n{e}")
                return

        self._blad_konfiguracji = None
        self.bedy = {k: dict(v) for k, v in DOMYSLNE_BEDY.items()}

        self.seg_std_zrodlo.setCurrentItem("pliki")
        self._std_zrodlo_wybrane = False
        self._folder_wejsciowy = DOMYSLNY_FOLDER_WEJSCIOWY
        self.ostatni_katalog = (
            DOMYSLNY_FOLDER_WEJSCIOWY
            if os.path.isdir(DOMYSLNY_FOLDER_WEJSCIOWY)
            else KATALOG_SKRYPTU
        )
        self._ostatni_bed = DOMYSLNY_BED
        self.edit_std_folder.setText(DOMYSLNY_FOLDER_WEJSCIOWY)
        self.wyczysc_pliki_standard()
        self._ustaw_folder_wyjsciowy(DOMYSLNY_FOLDER_WYJSCIOWY)
        self.seg_std_bed.setCurrentItem("zapisany")
        self.edit_std_custom_bed.clear()
        self.edit_std_custom_sufiks.setText("_CUSTOM")
        self.edit_std_brak_sufiks.setText(DOMYSLNY_SUFIKS_BRAK_BEDA)

        self._ustaw_prog(DOMYSLNY_PROG)
        self._ustaw_side(DOMYSLNY_SIDE)
        self._ustaw_scalanie(DOMYSLNE_SCALANIE_PRZERW)
        self._skroty = dict(DOMYSLNE_SKROTY)
        self._zastosuj_skroty_klawiszowe()
        self.karta_skrotow.odswiez_skroty(self._skroty)
        self._zapisz_ustawienia_trwale()
        self.picker_daty.reset()

        self.kolejka.clear()
        self.wyczysc_pliki_kolejki()
        self.picker_daty_kolejki.reset()
        self.seg_kol_bed.setCurrentItem("zapisany")
        self.edit_kol_custom_bed.clear()
        self.edit_kol_custom_sufiks.clear()
        self.edit_kol_brak_sufiks.setText(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.odswiez_tabele_kolejki()

        self.odswiez_liste_bedow(zaznacz_nazwe=DOMYSLNY_BED)
        self._odswiez_licznik_folderu_standard()
        self._pokaz_sukces("Zresetowano", "Przywrócono ustawienia fabryczne programu.")

    # --- Walidacja i uruchamianie analizy ---

    def _pobierz_beda_standard(self):
        typ = self.seg_std_bed.currentRouteKey()

        if typ == "brak":
            sufiks = self.edit_std_brak_sufiks.text().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                self._pokaz_ostrzezenie("Niepoprawny sufiks", blad)
                return None
            return None, sufiks

        if typ == "custom":
            sciezka = self.edit_std_custom_bed.text().strip()
            sufiks = self.edit_std_custom_sufiks.text().strip()
            if not sciezka or not os.path.isfile(sciezka):
                self._pokaz_ostrzezenie(
                    "Brak pliku beda", "Wybierz poprawny plik audio dla jednorazowego customowego beda."
                )
                return None
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                self._pokaz_ostrzezenie("Niepoprawny sufiks", blad)
                return None
            return sciezka, sufiks

        nazwa = self.combo_std_bed.currentText()
        if nazwa not in self.bedy:
            self._pokaz_ostrzezenie("Brak beda", "Wybierz poprawny zapisany bed.")
            return None

        sciezka = sciezka_zapisanego_beda(self.bedy, nazwa)
        if not os.path.isfile(sciezka):
            self._pokaz_blad_okno("Brak pliku beda", f"Nie znaleziono pliku:\n{sciezka}")
            return None
        return sciezka, self.bedy[nazwa]["sufiks"]

    def uruchom_analize_standard(self):
        if self.przetwarzanie_aktywne:
            return
        if self._pobieranie_aktualizacji_aktywne:
            self._pokaz_ostrzezenie(
                "Pobieranie aktualizacji w toku",
                "Poczekaj na zakończenie lub anuluj pobieranie aktualizacji przed rozpoczęciem analizy.",
            )
            return

        tryb_zrodla = self.seg_std_zrodlo.currentRouteKey()
        folder_we = self.edit_std_folder.text().strip()
        folder_wy = self._folder_wyjsciowy
        wybrane_pliki = None

        if tryb_zrodla == "folder":
            if not folder_we or not os.path.isdir(folder_we):
                self._pokaz_ostrzezenie("Brak folderu", "Wybierz poprawny folder z nagraniami.")
                return
        else:
            wybrane_pliki = list(self.standard_wybrane_pliki)
            if not wybrane_pliki:
                self._pokaz_ostrzezenie("Brak plików", "Wybierz pliki audio lub archiwa ZIP do analizy.")
                return
            for sciezka in wybrane_pliki:
                if not os.path.isfile(sciezka):
                    self._pokaz_ostrzezenie("Niepoprawny plik", f"Nie znaleziono pliku:\n{sciezka}")
                    return
            wybrane_pliki = sorted(wybrane_pliki, key=lambda p: os.path.basename(p))

        if not folder_wy:
            self._pokaz_ostrzezenie("Brak folderu", "Wybierz poprawny folder wyjściowy.")
            return

        wynik_beda = self._pobierz_beda_standard()
        if wynik_beda is None:
            return
        sciezka_bedu, sufiks = wynik_beda

        parametry = {
            "folder_we": folder_we,
            "folder_wy": folder_wy,
            "sciezka_bedu": sciezka_bedu,
            "sufiks": sufiks,
            "prog": self._prog,
            "uzyj_side": self._uzyj_side,
            "scalaj_przerwy": self._scalaj_przerwy,
            "wybrane_pliki": wybrane_pliki,
            "niestandardowa_data": self.picker_daty.pobierz_date_str(),
        }
        self._startuj_watek("standard", parametry)

    def uruchom_kolejke(self):
        if self.przetwarzanie_aktywne:
            return
        if self._pobieranie_aktualizacji_aktywne:
            self._pokaz_ostrzezenie(
                "Pobieranie aktualizacji w toku",
                "Poczekaj na zakończenie lub anuluj pobieranie aktualizacji przed uruchomieniem kolejki.",
            )
            return

        if not self.kolejka:
            self._pokaz_ostrzezenie("Pusta kolejka", "Dodaj najpierw przynajmniej jedną pozycję.")
            return

        folder_wy = self._folder_wyjsciowy
        if not folder_wy:
            self._pokaz_ostrzezenie("Brak folderu", "Wybierz poprawny folder wyjściowy.")
            return

        for idx, poz in enumerate(self.kolejka, start=1):
            if poz["sciezka_bedu"] is not None and not os.path.isfile(poz["sciezka_bedu"]):
                self._pokaz_blad_okno(
                    "Brak pliku beda",
                    f"Pozycja #{idx}: nie znaleziono pliku beda:\n{poz['sciezka_bedu']}",
                )
                return
            for sciezka_pliku in poz["pliki"]:
                if not os.path.isfile(sciezka_pliku):
                    self._pokaz_blad_okno(
                        "Brak pliku audio",
                        f"Pozycja #{idx}: nie znaleziono pliku:\n{sciezka_pliku}",
                    )
                    return

        for idx in range(len(self.kolejka)):
            self._aktualizuj_status_pozycji_kolejki(idx, "Oczekuje")

        kopia_kolejki = [
            {
                "pliki": list(poz["pliki"]),
                "etykieta_beda": poz["etykieta_beda"],
                "sciezka_bedu": poz["sciezka_bedu"],
                "sufiks": poz["sufiks"],
                "niestandardowa_data": poz.get("niestandardowa_data"),
            }
            for poz in self.kolejka
        ]
        parametry = {
            "pozycje": kopia_kolejki,
            "folder_wy": folder_wy,
            "prog": self._prog,
            "uzyj_side": self._uzyj_side,
            "scalaj_przerwy": self._scalaj_przerwy,
            "niestandardowa_data": None,
        }
        self._startuj_watek("kolejka", parametry)

    def _odswiez_wyglad_przycisku_start(self, aktywne):
        if aktywne:
            self.btn_przerwij.setEnabled(True)
            self.btn_przerwij.setText("Przerwij analizę")
            self.stos_start.setCurrentWidget(self.btn_przerwij)
        else:
            self.btn_start.setEnabled(True)
            self.btn_start.setText(
                "Przetwórz kolejkę" if self.sw_tryb_kolejki.isChecked() else "Rozpocznij analizę"
            )
            self.stos_start.setCurrentWidget(self.btn_start)

    def _otworz_dymek_postepu(self, tryb):
        if self.dymek_postepu is not None:
            try:
                self.dymek_postepu.close()
            except RuntimeError:
                pass
            self.dymek_postepu = None

        tytul = "Przetwarzanie kolejki..." if tryb == "kolejka" else "Analizowanie nagrania..."
        self.dymek_postepu = DymekPostepuAnalizy(tytul, "Przygotowywanie analizy...", self)
        self.dymek_postepu.closedSignal.connect(self._wyczysc_referencje_dymka)
        self.dymek_postepu.show()
        self.dymek_postepu.raise_()

    def _wyczysc_referencje_dymka(self):
        self.dymek_postepu = None

    def _startuj_watek(self, tryb, parametry):
        self.przetwarzanie_aktywne = True
        self._przerywanie_w_toku = False
        self._postep_maksimum = 0
        self._aktywny_tryb_analizy = tryb
        self._ustaw_stan_przetwarzania(True)
        self._otworz_dymek_postepu(tryb)

        self.watek_roboczy = WatekPrzetwarzania(self.silnik, tryb, parametry, parent=self)
        self.watek_roboczy.log_signal.connect(self.dopisz_log)
        self.watek_roboczy.postep_signal.connect(self._aktualizuj_postep_dymka)
        self.watek_roboczy.status_signal.connect(self._ustaw_status_roboczy)
        self.watek_roboczy.status_kolejki_signal.connect(self._aktualizuj_status_pozycji_kolejki)
        self.watek_roboczy.zakonczono_signal.connect(self._po_zakonczeniu_pracy)
        self.watek_roboczy.przerwano_signal.connect(self._po_przerwaniu_pracy)
        self.watek_roboczy.blad_signal.connect(self._po_bledzie_pracy)
        self.watek_roboczy.finished.connect(self._wyczysc_watek_roboczy)
        self.watek_roboczy.start()

    def _wyczysc_watek_roboczy(self):
        watek = self.watek_roboczy
        self.watek_roboczy = None
        if watek is not None:
            watek.deleteLater()

    def _aktualizuj_postep_dymka(self, wartosc, maksimum):
        if maksimum > 0:
            self._postep_maksimum = maksimum
        if self._postep_maksimum <= 0 or self.dymek_postepu is None:
            return
        procent = min(100, max(0, int(round(100 * wartosc / self._postep_maksimum))))
        baza = (
            "Przetwarzanie kolejki"
            if self._aktywny_tryb_analizy == "kolejka"
            else "Analizowanie nagrania"
        )
        try:
            self.dymek_postepu.ustaw_tytul(f"{baza} ({procent}%)...")
        except RuntimeError:
            self.dymek_postepu = None

    def _ustaw_stan_przetwarzania(self, aktywne):
        wlaczone = not aktywne
        self._odswiez_wyglad_przycisku_start(aktywne)

        for widget in (
            self.sw_tryb_kolejki,
            self.picker_daty,
            self.btn_wyczysc_date,
            self.picker_daty_kolejki,
            self.btn_wyczysc_date_kolejki,
            self.karta_std_zrodlo,
            self.karta_kol_form,
            self.karta_dodaj_beda,
            self.seg_std_zrodlo,
            self.edit_std_folder,
            self.btn_std_folder,
            self.btn_std_pliki,
            self.btn_std_wyczysc,
            self.seg_std_bed,
            self.combo_std_bed,
            self.edit_std_custom_bed,
            self.btn_std_custom_bed,
            self.edit_std_custom_sufiks,
            self.edit_std_brak_sufiks,
            self.karta_ust_wyjscie,
            self.btn_kol_pliki,
            self.btn_kol_wyczysc_pliki,
            self.seg_kol_bed,
            self.combo_kol_bed,
            self.edit_kol_custom_bed,
            self.btn_kol_custom_bed,
            self.edit_kol_custom_sufiks,
            self.edit_kol_brak_sufiks,
            self.btn_dodaj_do_kolejki,
            self.btn_kol_gora,
            self.btn_kol_dol,
            self.btn_kol_edytuj,
            self.btn_kol_usun,
            self.btn_kol_wyczysc,
            self.btn_zapisz_nowego_beda,
            self.karta_ust_reset,
            self.karta_zaawansowane.spin_prog,
            self.karta_zaawansowane.sw_side,
            self.karta_zaawansowane.sw_scalaj,
        ):
            widget.setEnabled(wlaczone)

        for wiersz in range(self.tabela_kolejki.rowCount()):
            komorka = self.tabela_kolejki.cellWidget(wiersz, 4)
            if komorka is not None:
                komorka.setEnabled(wlaczone)

    def _ustaw_status_roboczy(self, tekst):
        if self.dymek_postepu is not None:
            try:
                self.dymek_postepu.ustaw_tresc(tekst)
            except RuntimeError:
                self.dymek_postepu = None

    @staticmethod
    def _sformatuj_komunikat_braku_wynikow(wynik):
        liczba_bledow = int(wynik.get("liczba_bledow", 0))
        liczba_brak_mowy = int(wynik.get("liczba_brak_mowy", 0))
        uzyto_beda = bool(wynik.get("uzyto_beda", True))

        if liczba_bledow > 0 and liczba_brak_mowy == 0:
            return (
                "Błąd przetwarzania kolejki",
                "Nie utworzono żadnego podcastu",
                f"Przetwarzanie kolejki zakończyło się bez utworzenia żadnego podcastu "
                f"(liczba błędów: {liczba_bledow}).\n\n"
                "Sprawdź szczegóły błędów w logach w Ustawieniach.",
            )

        if uzyto_beda:
            tresc = (
                "Nie utworzono żadnego podcastu, ponieważ nie rozpoznano mowy pod pasującym bedem.\n\n"
                "Sprawdź, czy na pewno wybrano właściwego beda, albo spróbuj przeprowadzić "
                "ekstrakcję w trybie bez beda."
            )
            if liczba_bledow > 0:
                tresc += (
                    f"\n\nDodatkowo wystąpiły błędy przetwarzania w części pozycji kolejki "
                    f"({liczba_bledow}). Szczegóły znajdziesz w logach w Ustawieniach."
                )
            return ("Brak pasującej mowy", "Nie rozpoznano pasującej mowy", tresc)

        tresc = (
            "Nie utworzono żadnego podcastu, ponieważ nie rozpoznano mowy w wybranych "
            "nagraniach źródłowych.\n\n"
            "Sprawdź wybrane nagrania źródłowe albo spróbuj obniżyć Próg detekcji w Ustawieniach."
        )
        if liczba_bledow > 0:
            tresc += (
                f"\n\nDodatkowo wystąpiły błędy przetwarzania w części pozycji kolejki "
                f"({liczba_bledow}). Szczegóły znajdziesz w logach w Ustawieniach."
            )
        return ("Nie rozpoznano mowy", "Nie rozpoznano mowy", tresc)

    def _po_zakonczeniu_pracy(self, wynik):
        self.przetwarzanie_aktywne = False
        self._przerywanie_w_toku = False
        self._ustaw_stan_przetwarzania(False)
        self._odswiez_podglad_nazwy_std()
        self._odswiez_podglad_nazwy_kol()

        zapisane = wynik.get("zapisane_pliki", [])
        if not zapisane:
            tytul_dymka, tytul_okna, tresc_okna = self._sformatuj_komunikat_braku_wynikow(wynik)
            if self.dymek_postepu is not None:
                try:
                    self.dymek_postepu.zakoncz_przerwaniem(
                        tytul_dymka,
                        "Nie utworzono żadnego podcastu.",
                    )
                except RuntimeError:
                    pass
                self.dymek_postepu = None

            QApplication.alert(self, 0)
            self._pokaz_blad_okno(tytul_okna, tresc_okna)
            return

        if self.dymek_postepu is not None:
            try:
                self.dymek_postepu.zakoncz_sukcesem(
                    "Analiza zakończona",
                    f"Zapisano: {odmien_pliki(len(zapisane))}",
                )
            except RuntimeError:
                pass
            self.dymek_postepu = None

        QApplication.alert(self, 0)

        dialog = OknoZakonczeniaDialog(
            podsumowanie=wynik.get("podsumowanie", "Zakończono przetwarzanie."),
            folder_wy=wynik["folder_wy"],
            zapisane_pliki=zapisane,
            projekty_reaper=wynik.get("projekty_reaper", []),
            on_otworz_folder=self._otworz_folder_bezpiecznie,
            on_popraw_reaper=self.otworz_w_reaperze,
            on_otworz_plik=self._otworz_plik_bezpiecznie,
            parent=self,
        )
        dialog.exec()

    def _po_przerwaniu_pracy(self):
        self.przetwarzanie_aktywne = False
        self._przerywanie_w_toku = False
        self._ustaw_stan_przetwarzania(False)
        self._odswiez_podglad_nazwy_std()
        self._odswiez_podglad_nazwy_kol()

        if self.dymek_postepu is not None:
            try:
                self.dymek_postepu.zakoncz_przerwaniem(
                    "Analiza przerwana",
                    "Przetwarzanie zostało przerwane.",
                )
            except RuntimeError:
                pass
            self.dymek_postepu = None
        else:
            dymek = DymekPostepuAnalizy("Analiza przerwana", "Przetwarzanie zostało przerwane.", self)
            dymek.show()
            dymek.raise_()
            dymek.zakoncz_przerwaniem("Analiza przerwana", "Przetwarzanie zostało przerwane.")

    def _po_bledzie_pracy(self, komunikat):
        self.przetwarzanie_aktywne = False
        self._przerywanie_w_toku = False
        self._ustaw_stan_przetwarzania(False)
        self._odswiez_podglad_nazwy_std()
        self._odswiez_podglad_nazwy_kol()

        krotki = komunikat.splitlines()[0] if komunikat else "Wystąpił nieoczekiwany błąd."
        if self.dymek_postepu is not None:
            try:
                self.dymek_postepu.zakoncz_przerwaniem("Błąd analizy", krotki)
            except RuntimeError:
                pass
            self.dymek_postepu = None

        QApplication.alert(self, 0)
        self._pokaz_blad_okno("Błąd przetwarzania", komunikat)

    # --- Otwieranie projektów REAPER (.rpp) na żądanie ---

    def otworz_w_reaperze(self, projekty_reaper, folder_wy, okno_rodzic=None):
        rodzic = okno_rodzic or self
        if not projekty_reaper:
            self._pokaz_info("Brak plików", "Nie zapisano żadnych plików audio do otwarcia w programie REAPER.")
            return

        sciezka_reapera = znajdz_reapera()
        if not sciezka_reapera:
            zapisz_mimo_to = self._zapytaj_tak_nie(
                "Nie znaleziono programu REAPER",
                "Nie wykryto zainstalowanego programu REAPER na tym komputerze.\n"
                "Czy mimo to wygenerować plik projektu (.rpp) w folderze wynikowym?",
                tekst_tak="Wygeneruj .rpp",
                rodzic=rodzic,
            )
            if not zapisz_mimo_to:
                return

        sciezki_rpp = []
        try:
            for projekt in projekty_reaper:
                sciezka_rpp = utworz_projekt_reaper(projekt)
                sciezki_rpp.append(sciezka_rpp)
                self.dopisz_log(f"Utworzono projekt REAPER: {sciezka_rpp}")
        except Exception as e:
            self._pokaz_blad_okno(
                "Błąd tworzenia projektu REAPER",
                f"Nie udało się wygenerować pliku projektu (.rpp):\n{e}",
                rodzic=rodzic,
            )
            return

        if not sciezka_reapera:
            self._pokaz_sukces(
                "Zapisano projekt REAPER",
                f"Wygenerowano pliki .rpp ({len(sciezki_rpp)}) w folderze wynikowym.",
            )
            self._otworz_folder_bezpiecznie(folder_wy)
            return

        try:
            subprocess.Popen([sciezka_reapera, *sciezki_rpp])
            self._pokaz_sukces(
                "Otwarto w REAPER",
                f"Wygenerowano i otwarto {odmien_pliki(len(sciezki_rpp))} projektu (.rpp).",
            )
        except Exception as e:
            self._pokaz_blad_okno(
                "Błąd uruchamiania REAPER",
                f"Wygenerowano plik projektu (.rpp), ale nie udało się uruchomić programu REAPER:\n{e}",
                rodzic=rodzic,
            )

    # --- Obsługa przeciągania plików na obszar okna (nakładka wskazująca strefę drop) ---

    def _aktywna_karta_upuszczania(self):
        if self.przetwarzanie_aktywne:
            return None
        if self.stackedWidget.currentWidget() is self.strona_ustawien:
            return self.karta_dodaj_beda
        if self.stackedWidget.currentWidget() is not self.widok_roboczy:
            return None
        aktywny_tryb = self.stacked_tryb.currentWidget()
        if aktywny_tryb is self.strona_analizy:
            return self.karta_std_zrodlo
        if aktywny_tryb is self.strona_kolejki:
            return self.karta_kol_form
        return None

    def _anuluj_ukrycie_overlay(self):
        self._timer_ukryj_overlay.stop()

    def _zaplanuj_ukrycie_overlay(self):
        self._timer_ukryj_overlay.start(80)

    def _ukryj_wszystkie_overlaye(self):
        self._timer_ukryj_overlay.stop()
        if hasattr(self, "karta_std_zrodlo"):
            self.karta_std_zrodlo.ukryj_overlay()
        if hasattr(self, "karta_kol_form"):
            self.karta_kol_form.ukryj_overlay()
        if hasattr(self, "karta_dodaj_beda"):
            self.karta_dodaj_beda.ukryj_overlay()

    def dragEnterEvent(self, event):
        karta = self._aktywna_karta_upuszczania()
        if karta is None:
            event.ignore()
            return
        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            event.mimeData(), rozszerzenia=karta.rozszerzenia
        )
        if pliki or foldery or nieobslugiwane:
            self._anuluj_ukrycie_overlay()
            if not karta.overlay.isVisible():
                karta.pokaz_overlay(podswietlony=False)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        karta = self._aktywna_karta_upuszczania()
        if karta is not None:
            self._anuluj_ukrycie_overlay()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._zaplanuj_ukrycie_overlay()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._ukryj_wszystkie_overlaye()
        event.ignore()

    def _zatrzymaj_watek_przy_zamknieciu(self):
        watek = self.watek_roboczy
        if watek is None:
            return
        watek.blockSignals(True)
        watek.przerwij()
        if watek.isRunning():
            watek.wait(5000)
        if watek.isRunning():
            watek.setParent(None)
        self.watek_roboczy = None

    def closeEvent(self, event):
        if self.przetwarzanie_aktywne:
            zgoda = self._zapytaj_tak_nie(
                "Analiza w toku",
                "Przetwarzanie nadal trwa. Zamknięcie programu przerwie zapis plików.\n"
                "Czy na pewno chcesz zamknąć aplikację?",
                tekst_tak="Zamknij",
                tekst_nie="Zostań",
            )
            if not zgoda:
                event.ignore()
                return
            self._zatrzymaj_watek_przy_zamknieciu()
        if self._pobieranie_aktualizacji_aktywne:
            zgoda = self._zapytaj_tak_nie(
                "Pobieranie aktualizacji w toku",
                "Trwa pobieranie nowej wersji aplikacji. Zamknięcie programu przerwie pobieranie.\n"
                "Czy na pewno chcesz zamknąć aplikację?",
                tekst_tak="Zamknij",
                tekst_nie="Zostań",
            )
            if not zgoda:
                event.ignore()
                return
        if self.watek_pobierania_aktualizacji is not None:
            self.watek_pobierania_aktualizacji.blockSignals(True)
            self.watek_pobierania_aktualizacji.przerwij()
            if self.watek_pobierania_aktualizacji.isRunning():
                self.watek_pobierania_aktualizacji.wait(1500)
                if self.watek_pobierania_aktualizacji.isRunning():
                    self.watek_pobierania_aktualizacji.setParent(None)
            self.watek_pobierania_aktualizacji = None
        if self.watek_aktualizacji is not None:
            self.watek_aktualizacji.blockSignals(True)
            if self.watek_aktualizacji.isRunning():
                self.watek_aktualizacji.wait(500)
                if self.watek_aktualizacji.isRunning():
                    self.watek_aktualizacji.setParent(None)
            self.watek_aktualizacji = None
        event.accept()


def _zweryfikuj_srodowisko_uruchomieniowe():
    """Weryfikuje działanie natywnych DLL (soxr, soundfile) podczas smoke-testu."""
    import io
    import numpy as np
    import soundfile as sf
    import soxr

    probki = np.zeros(64, dtype=np.float32)
    przeskalowane = soxr.resample(probki, 44100, 16000)
    if len(przeskalowane) == 0:
        raise RuntimeError("soxr.resample zwrócił pusty bufor.")

    bufor = io.BytesIO()
    sf.write(bufor, probki, 16000, format="WAV")
    bufor.seek(0)
    odczyt, sr = sf.read(bufor)
    if sr != 16000 or len(odczyt) != 64:
        raise RuntimeError("Niepoprawny odczyt kontrolny z soundfile.")


def main():
    multiprocessing.freeze_support()
    if "--sprawdz-srodowisko" in sys.argv:
        # Szybki smoke-test po zbudowaniu paczki portable (weryfikuje importy i DLL bez otwierania GUI)
        _zweryfikuj_srodowisko_uruchomieniowe()
        sys.exit(0)
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"EkstraktorPodcastow.App.{WERSJA_APLIKACJI}"
            )
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    sciezka_ikony = znajdz_ikone_aplikacji()
    if sciezka_ikony:
        app.setWindowIcon(QIcon(sciezka_ikony))
    okno = OknoGlowne()
    okno.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
