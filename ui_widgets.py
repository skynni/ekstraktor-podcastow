import os
import threading

from PySide6.QtCore import QDate, QEvent, QLocale, QPoint, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CalendarPicker,
    CaptionLabel,
    CardWidget,
    ComboBox,
    DoubleSpinBox,
    FluentIcon,
    IconWidget,
    LineEdit,
    MessageBoxBase,
    PlainTextEdit,
    PrimaryPushButton,
    PushButton,
    SegmentedWidget,
    StateToolTip,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    Theme,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    isDarkTheme,
    setCustomStyleSheet,
)
from qfluentwidgets.common.color import autoFallbackThemeColor
from qfluentwidgets.components.date_time.calendar_view import CalendarView

from audio_engine import (
    AnalizaPrzerwana,
    DEFINICJE_SKROTOW,
    DOMYSLNE_BEDY,
    DOMYSLNY_SUFIKS_BRAK_BEDA,
    KATALOG_SKRYPTU,
    NAZWA_FOLDERU_BEDY,
    OPIS_PARAMETROW_DETEKCJI,
    QT_FILTR_AUDIO,
    QT_FILTR_WEJSCIE,
    ROZSZERZENIA_WEJSCIOWE,
    ZAREZERWOWANE_NAZWY_BEDOW,
    formatuj_skrot_do_wyswietlenia,
    formatuj_wybrane_pliki,
    normalizuj_skrot,
    odmien_pliki,
    pobierz_i_rozpakuj_aktualizacje,
    rozwiaz_sciezke_folderu,
    sciezka_zapisanego_beda,
    sprawdz_aktualizacje_github,
    waliduj_pliki_wejsciowe,
    waliduj_sufiks,
)


def wydobadz_upuszczone_sciezki(mime_data, rozszerzenia=ROZSZERZENIA_WEJSCIOWE):
    """Rozdziela upuszczone lokalne ścieżki na poprawne pliki, foldery i nieobsługiwane pliki."""
    if not mime_data.hasUrls():
        return [], [], []
    pliki_ok = []
    foldery = []
    nieobslugiwane = []
    for url in mime_data.urls():
        if not url.isLocalFile():
            continue
        sciezka = os.path.abspath(url.toLocalFile())
        if os.path.isdir(sciezka):
            foldery.append(sciezka)
        elif os.path.isfile(sciezka):
            if sciezka.lower().endswith(rozszerzenia):
                pliki_ok.append(sciezka)
            else:
                nieobslugiwane.append(sciezka)
    return pliki_ok, foldery, nieobslugiwane


class DropZoneWidget(QFrame):
    """Obszar obsługujący przeciąganie plików audio, archiwów ZIP oraz folderów."""

    pliki_upuszczone = Signal(list, int)
    folder_upuszczony = Signal(str)
    blad_upuszczenia = Signal(str, str)
    kliknieto = Signal()

    def __init__(
        self,
        tekst_glowny,
        tekst_pomocniczy,
        akceptuj_foldery=True,
        rozszerzenia=ROZSZERZENIA_WEJSCIOWE,
        komunikat_folder=None,
        komunikat_format=None,
        parent=None,
    ):
        super().__init__(parent)
        self._akceptuj_foldery = akceptuj_foldery
        self._rozszerzenia = rozszerzenia
        self._komunikat_folder = (
            komunikat_folder or "Przeciągnij pliki audio lub archiwa ZIP zamiast folderu."
        )
        self._komunikat_format = (
            komunikat_format or "Obsługiwane formaty to: MP3, WAV, FLAC, OGG, M4A oraz ZIP."
        )
        self._aktywne_przeciaganie = False
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(88)

        uklad = QHBoxLayout(self)
        uklad.setContentsMargins(18, 14, 18, 14)
        uklad.setSpacing(14)

        self.ikona = IconWidget(FluentIcon.FOLDER_ADD, self)
        self.ikona.setFixedSize(28, 28)
        uklad.addWidget(self.ikona)

        kolumna = QVBoxLayout()
        kolumna.setSpacing(2)
        self.etykieta_glowna = StrongBodyLabel(tekst_glowny, self)
        self.etykieta_pomocnicza = CaptionLabel(tekst_pomocniczy, self)
        self.etykieta_pomocnicza.setWordWrap(True)
        kolumna.addWidget(self.etykieta_glowna)
        kolumna.addWidget(self.etykieta_pomocnicza)
        uklad.addLayout(kolumna, 1)

        self.odswiez_styl()

    def ustaw_tekst(self, tekst_glowny, tekst_pomocniczy):
        self.etykieta_glowna.setText(tekst_glowny)
        self.etykieta_pomocnicza.setText(tekst_pomocniczy)

    def odswiez_styl(self):
        ciemny = isDarkTheme()
        if self._aktywne_przeciaganie:
            ramka = "#4CC2FF" if ciemny else "#0067C0"
            tlo = "rgba(76, 194, 255, 0.12)" if ciemny else "rgba(0, 103, 192, 0.08)"
        else:
            ramka = "rgba(255, 255, 255, 0.16)" if ciemny else "rgba(0, 0, 0, 0.16)"
            tlo = "rgba(255, 255, 255, 0.03)" if ciemny else "rgba(0, 0, 0, 0.02)"

        self.setStyleSheet(
            f"DropZoneWidget {{"
            f"  border: 1.5px dashed {ramka};"
            f"  border-radius: 8px;"
            f"  background-color: {tlo};"
            f"}}"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.kliknieto.emit()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event):
        if not self.isEnabled():
            event.ignore()
            return
        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            event.mimeData(), rozszerzenia=self._rozszerzenia
        )
        if pliki or foldery or nieobslugiwane:
            self._aktywne_przeciaganie = True
            self.odswiez_styl()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._aktywne_przeciaganie = False
        self.odswiez_styl()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._aktywne_przeciaganie = False
        self.odswiez_styl()
        if not self.isEnabled():
            event.ignore()
            return

        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            event.mimeData(), rozszerzenia=self._rozszerzenia
        )
        if pliki:
            unikalne = sorted(dict.fromkeys(pliki), key=lambda p: os.path.basename(p))
            self.pliki_upuszczone.emit(unikalne, len(nieobslugiwane))
            event.acceptProposedAction()
            return
        if foldery:
            if self._akceptuj_foldery:
                self.folder_upuszczony.emit(foldery[0])
            else:
                self.blad_upuszczenia.emit("Nieobsługiwane źródło", self._komunikat_folder)
            event.acceptProposedAction()
            return
        if nieobslugiwane:
            self.blad_upuszczenia.emit("Nieobsługiwany format pliku", self._komunikat_format)
            event.acceptProposedAction()
            return
        event.ignore()


class DropOverlayWidget(QFrame):
    """Półprzezroczysta nakładka z ikoną sygnalizująca strefę upuszczania plików."""

    najechano = Signal()
    opuszczono = Signal()
    zakonczono_drop = Signal()

    def __init__(
        self,
        tekst_zachety,
        tekst_aktywny,
        tekst_pomocniczy,
        on_drop_mime,
        rozszerzenia=ROZSZERZENIA_WEJSCIOWE,
        parent=None,
    ):
        super().__init__(parent)
        self._tekst_zachety = tekst_zachety
        self._tekst_aktywny = tekst_aktywny
        self._on_drop_mime = on_drop_mime
        self._rozszerzenia = rozszerzenia
        self._podswietlony = False
        self.setAcceptDrops(True)

        uklad = QVBoxLayout(self)
        uklad.setAlignment(Qt.AlignmentFlag.AlignCenter)
        uklad.setContentsMargins(16, 12, 16, 12)
        uklad.setSpacing(6)

        self.ikona = IconWidget(FluentIcon.DOWNLOAD, self)
        self.ikona.setFixedSize(36, 36)
        uklad.addWidget(self.ikona, 0, Qt.AlignmentFlag.AlignHCenter)

        self.lbl_glowny = StrongBodyLabel(tekst_zachety, self)
        self.lbl_glowny.setAlignment(Qt.AlignmentFlag.AlignCenter)
        uklad.addWidget(self.lbl_glowny)

        self.lbl_pomoc = CaptionLabel(tekst_pomocniczy, self)
        self.lbl_pomoc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_pomoc.setWordWrap(True)
        uklad.addWidget(self.lbl_pomoc)

        self.odswiez_styl()
        self.hide()

    def ustaw_podswietlenie(self, aktywne):
        self._podswietlony = bool(aktywne)
        self.lbl_glowny.setText(self._tekst_aktywny if self._podswietlony else self._tekst_zachety)
        self.odswiez_styl()

    def odswiez_styl(self):
        ciemny = isDarkTheme()
        if self._podswietlony:
            ramka = "#4CC2FF" if ciemny else "#0078D4"
            tlo = "rgba(16, 52, 82, 0.93)" if ciemny else "rgba(226, 241, 255, 0.95)"
        else:
            ramka = "rgba(255, 255, 255, 0.35)" if ciemny else "rgba(0, 0, 0, 0.28)"
            tlo = "rgba(32, 32, 32, 0.90)" if ciemny else "rgba(248, 250, 252, 0.93)"

        self.setStyleSheet(
            f"DropOverlayWidget {{"
            f"  border: 2px dashed {ramka};"
            f"  border-radius: 8px;"
            f"  background-color: {tlo};"
            f"}}"
        )

    def dragEnterEvent(self, event):
        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            event.mimeData(), rozszerzenia=self._rozszerzenia
        )
        if pliki or foldery or nieobslugiwane:
            self.najechano.emit()
            self.ustaw_podswietlenie(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.ustaw_podswietlenie(False)
        self.opuszczono.emit()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self.ustaw_podswietlenie(False)
        self.zakonczono_drop.emit()
        if self._on_drop_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()


class KartaZUpuszczaniem(CardWidget):
    """CardWidget przyjmujący przeciągane pliki z pełnoobszarową nakładką i podświetleniem."""

    def __init__(
        self,
        on_pliki,
        on_folder=None,
        on_blad=None,
        tekst_zachety="Przeciągnij pliki tutaj",
        tekst_aktywny="Puść tutaj, aby dodać pliki",
        tekst_pomocniczy="Obsługiwane formaty: MP3, WAV, FLAC, OGG, M4A oraz archiwa ZIP",
        on_drag_enter_okno=None,
        on_drag_leave_okno=None,
        on_drop_zakonczony=None,
        rozszerzenia=ROZSZERZENIA_WEJSCIOWE,
        komunikat_folder=None,
        komunikat_format=None,
        parent=None,
    ):
        super().__init__(parent)
        self._on_pliki = on_pliki
        self._on_folder = on_folder
        self._on_blad = on_blad
        self._on_drag_enter_okno = on_drag_enter_okno
        self._on_drag_leave_okno = on_drag_leave_okno
        self._on_drop_zakonczony = on_drop_zakonczony
        self.rozszerzenia = rozszerzenia
        self._komunikat_folder = (
            komunikat_folder
            or "W trybie kolejki przeciągnij pliki audio lub archiwa ZIP zamiast folderu."
        )
        self._komunikat_format = (
            komunikat_format or "Obsługiwane formaty to: MP3, WAV, FLAC, OGG, M4A oraz ZIP."
        )
        self.setAcceptDrops(True)

        self.overlay = DropOverlayWidget(
            tekst_zachety=tekst_zachety,
            tekst_aktywny=tekst_aktywny,
            tekst_pomocniczy=tekst_pomocniczy,
            on_drop_mime=self.obsluz_upuszczenie_mime,
            rozszerzenia=rozszerzenia,
            parent=self,
        )
        if on_drag_enter_okno is not None:
            self.overlay.najechano.connect(on_drag_enter_okno)
        if on_drag_leave_okno is not None:
            self.overlay.opuszczono.connect(on_drag_leave_okno)
        if on_drop_zakonczony is not None:
            self.overlay.zakonczono_drop.connect(on_drop_zakonczony)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.overlay.setGeometry(self.rect())

    def pokaz_overlay(self, podswietlony=False):
        if not self.isEnabled():
            return
        self.overlay.setGeometry(self.rect())
        self.overlay.ustaw_podswietlenie(podswietlony)
        self.overlay.raise_()
        self.overlay.show()

    def ukryj_overlay(self):
        self.overlay.ustaw_podswietlenie(False)
        self.overlay.hide()

    def odswiez_styl_overlay(self):
        self.overlay.odswiez_styl()

    def obsluz_upuszczenie_mime(self, mime_data):
        if not self.isEnabled():
            return False
        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            mime_data, rozszerzenia=self.rozszerzenia
        )
        if pliki:
            unikalne = sorted(dict.fromkeys(pliki), key=lambda p: os.path.basename(p))
            self._on_pliki(unikalne, len(nieobslugiwane))
            return True
        if foldery:
            if self._on_folder is not None:
                self._on_folder(foldery[0])
            elif self._on_blad is not None:
                self._on_blad("Nieobsługiwane źródło", self._komunikat_folder)
            return True
        if nieobslugiwane:
            if self._on_blad is not None:
                self._on_blad("Nieobsługiwany format pliku", self._komunikat_format)
            return True
        return False

    def dragEnterEvent(self, event):
        if not self.isEnabled():
            event.ignore()
            return
        pliki, foldery, nieobslugiwane = wydobadz_upuszczone_sciezki(
            event.mimeData(), rozszerzenia=self.rozszerzenia
        )
        if pliki or foldery or nieobslugiwane:
            if self._on_drag_enter_okno is not None:
                self._on_drag_enter_okno()
            self.pokaz_overlay(podswietlony=True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        if not self.overlay.isVisible():
            self.ukryj_overlay()
        if self._on_drag_leave_okno is not None:
            self._on_drag_leave_okno()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        if self._on_drop_zakonczony is not None:
            self._on_drop_zakonczony()
        else:
            self.ukryj_overlay()
        if self.obsluz_upuszczenie_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()


class OknoParametrowDialog(MessageBoxBase):
    """Fluent okno z objaśnieniem parametrów detekcji."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget.setMinimumWidth(560)
        self.widget.setMaximumWidth(640)

        tytul = SubtitleLabel("Informacje o parametrach detekcji", self)
        self.viewLayout.addWidget(tytul)

        obszar = QScrollArea(self)
        obszar.setWidgetResizable(True)
        obszar.setFrameShape(QFrame.Shape.NoFrame)
        obszar.setStyleSheet("QScrollArea { background: transparent; }")
        obszar.setMinimumHeight(340)
        obszar.setMaximumHeight(440)

        kontener = QWidget()
        kontener.setStyleSheet("QWidget { background: transparent; }")
        uklad = QVBoxLayout(kontener)
        uklad.setContentsMargins(0, 4, 8, 4)
        uklad.setSpacing(12)

        for naglowek, tresc in OPIS_PARAMETROW_DETEKCJI:
            karta = CardWidget(kontener)
            uklad_karty = QVBoxLayout(karta)
            uklad_karty.setContentsMargins(14, 12, 14, 12)
            uklad_karty.setSpacing(6)

            lbl_naglowek = StrongBodyLabel(naglowek, karta)
            lbl_tresc = BodyLabel(tresc, karta)
            lbl_tresc.setWordWrap(True)

            uklad_karty.addWidget(lbl_naglowek)
            uklad_karty.addWidget(lbl_tresc)
            uklad.addWidget(karta)

        uklad.addStretch(1)
        obszar.setWidget(kontener)
        self.viewLayout.addWidget(obszar)

        self.yesButton.setText("Zamknij")
        self.cancelButton.hide()


class OknoZakonczeniaDialog(MessageBoxBase):
    """Fluent okno podsumowania po zakończeniu analizy z akcją 'Popraw w Reaper'."""

    def __init__(
        self,
        podsumowanie,
        folder_wy,
        zapisane_pliki,
        projekty_reaper,
        on_otworz_folder,
        on_popraw_reaper,
        on_otworz_plik=None,
        parent=None,
    ):
        super().__init__(parent)
        self._folder_wy = folder_wy
        self._projekty_reaper = projekty_reaper or []
        self._on_otworz_folder = on_otworz_folder
        self._on_popraw_reaper = on_popraw_reaper
        self._on_otworz_plik = on_otworz_plik
        self.przyciski_odtworz = []

        self.widget.setMinimumWidth(580)

        tytul = SubtitleLabel("Analiza zakończona", self)
        opis = BodyLabel(
            f"{podsumowanie}\nZapisano: {odmien_pliki(len(zapisane_pliki))}.", self
        )
        opis.setWordWrap(True)

        self.viewLayout.addWidget(tytul)
        self.viewLayout.addWidget(opis)

        if zapisane_pliki:
            self.lista_plikow = QListWidget(self)
            self.lista_plikow.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            self.lista_plikow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.lista_plikow.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.lista_plikow.setStyleSheet(
                "QListWidget { border-radius: 6px; padding: 4px; background: rgba(128,128,128,0.08); }"
                "QListWidget::item { border-radius: 4px; }"
                "QListWidget::item:hover { background: rgba(128,128,128,0.10); }"
            )
            wysokosc_wiersza = 40
            for sciezka in zapisane_pliki:
                element = QListWidgetItem()
                element.setData(Qt.ItemDataRole.UserRole, sciezka)
                element.setToolTip("Kliknij dwukrotnie lub użyj przycisku Odtwórz, aby odsłuchać podcast")

                wiersz = QWidget(self.lista_plikow)
                wiersz.setStyleSheet("QWidget { background: transparent; }")
                uklad_wiersza = QHBoxLayout(wiersz)
                uklad_wiersza.setContentsMargins(8, 4, 6, 4)
                uklad_wiersza.setSpacing(10)

                lbl_nazwa = BodyLabel(os.path.basename(sciezka), wiersz)
                lbl_nazwa.setToolTip(sciezka)
                lbl_nazwa.setCursor(Qt.CursorShape.PointingHandCursor)
                uklad_wiersza.addWidget(lbl_nazwa, 1)

                btn_odtworz = PushButton(FluentIcon.PLAY, "Odtwórz", wiersz)
                btn_odtworz.setFixedHeight(28)
                btn_odtworz.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_odtworz.setToolTip(f"Odtwórz '{os.path.basename(sciezka)}'")
                btn_odtworz.setEnabled(self._on_otworz_plik is not None)
                btn_odtworz.clicked.connect(
                    lambda _checked=False, sc=sciezka: self._otworz_plik(sc)
                )
                uklad_wiersza.addWidget(btn_odtworz, 0)
                self.przyciski_odtworz.append(btn_odtworz)

                element.setSizeHint(QSize(0, max(wysokosc_wiersza, wiersz.sizeHint().height())))
                self.lista_plikow.addItem(element)
                self.lista_plikow.setItemWidget(element, wiersz)

            docelowa_wys = min(172, len(zapisane_pliki) * wysokosc_wiersza + 12)
            self.lista_plikow.setFixedHeight(docelowa_wys)
            self.lista_plikow.itemDoubleClicked.connect(self._dwuklik_pliku)
            self.viewLayout.addWidget(self.lista_plikow)

            podpowiedz = CaptionLabel(
                "Kliknij 'Odtwórz' przy pliku (lub dwukrotnie na wiersz), aby odsłuchać gotowy podcast. "
                "'Popraw w Reaper' tworzy projekt .rpp z oryginalnymi nagraniami i markerami.",
                self,
            )
            podpowiedz.setWordWrap(True)
            self.viewLayout.addWidget(podpowiedz)

        # Własny zestaw przycisków w stopce dialogu
        self.yesButton.hide()
        self.cancelButton.hide()

        self.przycisk_folder = PrimaryPushButton(
            FluentIcon.FOLDER, "Otwórz w eksploratorze plików", self
        )
        self.przycisk_folder.clicked.connect(lambda: self._on_otworz_folder(self._folder_wy))

        self.przycisk_reaper = PushButton(FluentIcon.EDIT, "Popraw w Reaper", self)
        self.przycisk_reaper.setEnabled(bool(self._projekty_reaper))
        self.przycisk_reaper.clicked.connect(self._klik_reaper)

        self.przycisk_ok = PushButton("Zamknij", self)
        self.przycisk_ok.clicked.connect(self.accept)

        self.buttonLayout.addWidget(self.przycisk_folder, 2)
        self.buttonLayout.addWidget(self.przycisk_reaper, 1)
        self.buttonLayout.addWidget(self.przycisk_ok, 0)

    def _otworz_plik(self, sciezka):
        if sciezka and self._on_otworz_plik is not None:
            self._on_otworz_plik(sciezka)

    def _dwuklik_pliku(self, item):
        self._otworz_plik(item.data(Qt.ItemDataRole.UserRole))

    def _klik_reaper(self):
        self._on_popraw_reaper(self._projekty_reaper, self._folder_wy, self)


class _KlikalnyNaglowek(QWidget):
    kliknieto = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.kliknieto.emit()
        super().mouseReleaseEvent(event)


class PoleLiczbowe(DoubleSpinBox):
    """DoubleSpinBox odporny na błąd Qt 6.12 zwężający wewnętrzny QLineEdit do 1 px przy QSS + NoButtons."""

    def _dopasuj_pole_tekstu(self):
        le = self.lineEdit()
        if le is None or self.width() <= 20:
            return
        up_btn = getattr(self, "upButton", None)
        if up_btn is not None and up_btn.isVisible():
            prawy = up_btn.x() - 4 if up_btn.x() > 24 else self.width() - 75
        else:
            prawy = self.width() - 10
        szer = max(24, prawy - 10)
        wys = max(16, self.height() - 4)
        if le.geometry().x() != 10 or le.geometry().width() != szer or le.geometry().height() != wys:
            le.setGeometry(10, 2, szer, wys)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._dopasuj_pole_tekstu()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._dopasuj_pole_tekstu)

    def changeEvent(self, event):
        super().changeEvent(event)
        self._dopasuj_pole_tekstu()


class UstawieniaZaawansowaneCard(CardWidget):
    """Domyślnie zwinięta karta łącząca parametry detekcji oraz podgląd logów analizy."""

    zmieniono_rozwiniecie = Signal(bool)

    def __init__(
        self,
        prog,
        uzyj_side,
        scalaj_przerwy,
        on_prog,
        on_side,
        on_scalaj,
        on_info,
        on_kopiuj_logi,
        on_wyczysc_logi,
        parent=None,
    ):
        super().__init__(parent)
        self._rozwiniete = False

        uklad = QVBoxLayout(self)
        uklad.setContentsMargins(18, 12, 18, 12)
        uklad.setSpacing(0)

        # Nagłówek (klikalny cały wiersz)
        self.naglowek = _KlikalnyNaglowek(self)
        ukl_nagl = QHBoxLayout(self.naglowek)
        ukl_nagl.setContentsMargins(0, 2, 0, 2)
        ukl_nagl.setSpacing(12)

        ikona = IconWidget(FluentIcon.SETTING, self.naglowek)
        ikona.setFixedSize(18, 18)
        ukl_nagl.addWidget(ikona)

        kol_tytul = QVBoxLayout()
        kol_tytul.setSpacing(2)
        kol_tytul.addWidget(StrongBodyLabel("Ustawienia zaawansowane", self.naglowek))
        self.lbl_podsumowanie = CaptionLabel("", self.naglowek)
        self.lbl_podsumowanie.setWordWrap(True)
        kol_tytul.addWidget(self.lbl_podsumowanie)
        ukl_nagl.addLayout(kol_tytul, 1)

        self.btn_rozwin = TransparentToolButton(FluentIcon.CHEVRON_RIGHT_MED, self.naglowek)
        self.btn_rozwin.setToolTip("Rozwiń lub zwiń ustawienia zaawansowane")
        self.btn_rozwin.clicked.connect(self.przelacz)
        ukl_nagl.addWidget(self.btn_rozwin)

        self.naglowek.kliknieto.connect(self.przelacz)
        uklad.addWidget(self.naglowek)

        # Zawartość rozwijana (domyślnie ukryta)
        self.tresc = QWidget(self)
        ukl_tresc = QVBoxLayout(self.tresc)
        ukl_tresc.setContentsMargins(0, 12, 0, 4)
        ukl_tresc.setSpacing(12)

        ukl_tresc.addWidget(self._separator())

        # Sekcja 1: Parametry detekcji
        wiersz_nagl_param = QHBoxLayout()
        wiersz_nagl_param.addWidget(StrongBodyLabel("Parametry detekcji", self.tresc))
        wiersz_nagl_param.addStretch(1)
        btn_info = TransparentToolButton(FluentIcon.INFO, self.tresc)
        btn_info.setToolTip("Wyjaśnienie parametrów detekcji")
        btn_info.clicked.connect(on_info)
        wiersz_nagl_param.addWidget(btn_info)
        ukl_tresc.addLayout(wiersz_nagl_param)

        wiersz_param_1 = QHBoxLayout()
        wiersz_param_1.setSpacing(16)
        wiersz_param_1.addWidget(BodyLabel("Próg podobieństwa:", self.tresc))
        self.spin_prog = PoleLiczbowe(self.tresc)
        self.spin_prog.setRange(0.05, 0.95)
        self.spin_prog.setSingleStep(0.05)
        self.spin_prog.setDecimals(2)
        self.spin_prog.setValue(prog)
        self.spin_prog.setFixedWidth(150)
        self.spin_prog.valueChanged.connect(on_prog)
        wiersz_param_1.addWidget(self.spin_prog)
        wiersz_param_1.addSpacing(12)

        self.sw_side = SwitchButton(self.tresc)
        self.sw_side.setOnText("Kanał Side (L - R)")
        self.sw_side.setOffText("Kanał Side (L - R)")
        self.sw_side.setChecked(uzyj_side)
        self.sw_side.setToolTip(
            "Odejmuje kanał prawy od lewego (wycina głos mono ze środka panoramy stereo)"
        )
        self.sw_side.checkedChanged.connect(on_side)
        wiersz_param_1.addWidget(self.sw_side)
        wiersz_param_1.addStretch(1)
        ukl_tresc.addLayout(wiersz_param_1)

        wiersz_param_2 = QHBoxLayout()
        self.sw_scalaj = SwitchButton(self.tresc)
        self.sw_scalaj.setOnText("Scalaj krótkie przerwy na tym samym bedzie")
        self.sw_scalaj.setOffText("Scalaj krótkie przerwy na tym samym bedzie")
        self.sw_scalaj.setChecked(scalaj_przerwy)
        self.sw_scalaj.setToolTip(
            "Łączy przerwy do 4 s przy ciągłym podkładzie i wygładza krawędzie (150 ms + 25 ms fade)"
        )
        self.sw_scalaj.checkedChanged.connect(on_scalaj)
        wiersz_param_2.addWidget(self.sw_scalaj)
        wiersz_param_2.addStretch(1)
        ukl_tresc.addLayout(wiersz_param_2)

        ukl_tresc.addWidget(self._separator())

        # Sekcja 2: Logi analizy
        wiersz_nagl_logi = QHBoxLayout()
        wiersz_nagl_logi.addWidget(StrongBodyLabel("Logi analizy", self.tresc))
        wiersz_nagl_logi.addStretch(1)
        btn_kopiuj = PushButton(FluentIcon.COPY, "Kopiuj logi", self.tresc)
        btn_kopiuj.clicked.connect(on_kopiuj_logi)
        btn_wyczysc = PushButton(FluentIcon.BROOM, "Wyczyść", self.tresc)
        btn_wyczysc.clicked.connect(on_wyczysc_logi)
        wiersz_nagl_logi.addWidget(btn_kopiuj)
        wiersz_nagl_logi.addWidget(btn_wyczysc)
        ukl_tresc.addLayout(wiersz_nagl_logi)

        self.pole_logow = PlainTextEdit(self.tresc)
        self.pole_logow.setReadOnly(True)
        self.pole_logow.setFont(QFont("Consolas", 9))
        self.pole_logow.setMinimumHeight(190)
        self.pole_logow.setPlaceholderText(
            "Logi przetwarzania i wartości podobieństwa..."
        )
        ukl_tresc.addWidget(self.pole_logow)

        self.tresc.setVisible(False)
        uklad.addWidget(self.tresc)

        self.odswiez_podsumowanie(prog, uzyj_side, scalaj_przerwy)

    def _separator(self):
        linia = QFrame(self.tresc)
        linia.setFrameShape(QFrame.Shape.HLine)
        linia.setStyleSheet("QFrame { color: rgba(128, 128, 128, 0.22); max-height: 1px; }")
        return linia

    def odswiez_podsumowanie(self, prog, uzyj_side, scalaj_przerwy):
        side_txt = "Wł." if uzyj_side else "Wył."
        scalaj_txt = "Wł." if scalaj_przerwy else "Wył."
        self.lbl_podsumowanie.setText(
            f"Parametry detekcji (próg: {prog:.2f}, Side: {side_txt}, scalanie: {scalaj_txt}) oraz logi analizy"
        )

    def czy_rozwiniete(self):
        return self._rozwiniete

    def ustaw_rozwiniete(self, stan):
        stan = bool(stan)
        if self._rozwiniete == stan:
            return
        self._rozwiniete = stan
        self.tresc.setVisible(stan)
        self.btn_rozwin.setIcon(
            FluentIcon.CHEVRON_DOWN_MED if stan else FluentIcon.CHEVRON_RIGHT_MED
        )
        self.zmieniono_rozwiniecie.emit(stan)

    def przelacz(self):
        self.ustaw_rozwiniete(not self._rozwiniete)


class PrzyciskSkrotu(PushButton):
    """Przycisk nagrywający pojedynczy skrót klawiszowy bez zakłócania skrótów aplikacji."""

    skrot_nagrany = Signal(str)
    nagrywanie_zmienione = Signal(bool)

    _MODYFIKATORY_TYLKO = {
        Qt.Key.Key_Control,
        Qt.Key.Key_Shift,
        Qt.Key.Key_Alt,
        Qt.Key.Key_AltGr,
        Qt.Key.Key_Meta,
        Qt.Key.Key_Super_L,
        Qt.Key.Key_Super_R,
    }

    def __init__(self, sekwencja="", parent=None):
        self._nagrywanie = False
        self._sekwencja = normalizuj_skrot(sekwencja)
        super().__init__(parent)
        self.setFixedWidth(168)
        self.setFixedHeight(32)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("nagrywanie", False)

        jasny_qss = (
            'PushButton[nagrywanie="true"] {'
            "  border: 1.5px solid #0078D4;"
            "  background-color: rgba(0, 120, 212, 0.10);"
            "  color: #0067C0;"
            "}"
        )
        ciemny_qss = (
            'PushButton[nagrywanie="true"] {'
            "  border: 1.5px solid #4CC2FF;"
            "  background-color: rgba(76, 194, 255, 0.16);"
            "  color: #4CC2FF;"
            "}"
        )
        setCustomStyleSheet(self, jasny_qss, ciemny_qss)
        self.clicked.connect(self._przelacz_nagrywanie)
        self._odswiez_napis()

    def ustaw_sekwencje(self, sekwencja):
        self._sekwencja = normalizuj_skrot(sekwencja)
        if not self._nagrywanie:
            self._odswiez_napis()

    def _odswiez_napis(self):
        if self._nagrywanie:
            self.setText("Naciśnij skrót...")
        else:
            self.setText(formatuj_skrot_do_wyswietlenia(self._sekwencja))

    def _ustaw_stan_nagrywania(self, aktywne):
        aktywne = bool(aktywne)
        if self._nagrywanie == aktywne:
            return
        self._nagrywanie = aktywne
        self.setProperty("nagrywanie", aktywne)
        self.setStyle(QApplication.style())
        self._odswiez_napis()
        self.update()
        self.nagrywanie_zmienione.emit(aktywne)

    def _przelacz_nagrywanie(self):
        if self._nagrywanie:
            self._ustaw_stan_nagrywania(False)
        else:
            self.setFocus()
            self._ustaw_stan_nagrywania(True)

    def event(self, e):
        if getattr(self, "_nagrywanie", False):
            if e.type() == QEvent.Type.ShortcutOverride:
                e.accept()
                return True
            if e.type() == QEvent.Type.KeyPress:
                self.keyPressEvent(e)
                return True
        return super().event(e)

    def keyPressEvent(self, event):
        if not self._nagrywanie:
            super().keyPressEvent(event)
            return

        klawisz = event.key()
        if klawisz in self._MODYFIKATORY_TYLKO or klawisz == Qt.Key.Key_unknown:
            event.accept()
            return

        # Przechwyć dokładną kombinację (usuwając KeypadModifier, by numeryczny Enter działał spójnie)
        modyfikatory = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if klawisz == Qt.Key.Key_Backtab:
            klawisz = Qt.Key.Key_Tab
        sekwencja = QKeySequence(modyfikatory | Qt.Key(klawisz)).toString(
            QKeySequence.SequenceFormat.PortableText
        )
        norm = normalizuj_skrot(sekwencja)
        self._ustaw_stan_nagrywania(False)
        event.accept()
        if norm:
            self.skrot_nagrany.emit(norm)

    def focusOutEvent(self, event):
        if self._nagrywanie:
            self._ustaw_stan_nagrywania(False)
        super().focusOutEvent(event)

    def hideEvent(self, event):
        if self._nagrywanie:
            self._ustaw_stan_nagrywania(False)
        super().hideEvent(event)


class KartaSkrotowKlawiszowych(CardWidget):
    """Rozwijana karta w Ustawieniach pozwalająca podglądać i dostosowywać skróty klawiszowe."""

    zmieniono_rozwiniecie = Signal(bool)
    nagrywanie_aktywne = Signal(bool)

    def __init__(self, skroty, on_zmiana_skrotu, on_reset_skrotow, parent=None):
        super().__init__(parent)
        self._rozwiniete = False
        self._on_zmiana_skrotu = on_zmiana_skrotu
        self._przyciski = {}
        self._przyciski_wyczysc = {}

        uklad = QVBoxLayout(self)
        uklad.setContentsMargins(18, 12, 18, 12)
        uklad.setSpacing(0)

        # Nagłówek (klikalny cały wiersz)
        self.naglowek = _KlikalnyNaglowek(self)
        ukl_nagl = QHBoxLayout(self.naglowek)
        ukl_nagl.setContentsMargins(0, 2, 0, 2)
        ukl_nagl.setSpacing(12)

        ikona = IconWidget(FluentIcon.COMMAND_PROMPT, self.naglowek)
        ikona.setFixedSize(18, 18)
        ukl_nagl.addWidget(ikona)

        kol_tytul = QVBoxLayout()
        kol_tytul.setSpacing(2)
        kol_tytul.addWidget(StrongBodyLabel("Skróty klawiszowe", self.naglowek))
        self.lbl_podsumowanie = CaptionLabel("", self.naglowek)
        self.lbl_podsumowanie.setWordWrap(True)
        kol_tytul.addWidget(self.lbl_podsumowanie)
        ukl_nagl.addLayout(kol_tytul, 1)

        self.btn_rozwin = TransparentToolButton(FluentIcon.CHEVRON_RIGHT_MED, self.naglowek)
        self.btn_rozwin.setToolTip("Rozwiń lub zwiń konfigurację skrótów klawiszowych")
        self.btn_rozwin.clicked.connect(self.przelacz)
        ukl_nagl.addWidget(self.btn_rozwin)

        self.naglowek.kliknieto.connect(self.przelacz)
        uklad.addWidget(self.naglowek)

        # Zawartość rozwijana
        self.tresc = QWidget(self)
        ukl_tresc = QVBoxLayout(self.tresc)
        ukl_tresc.setContentsMargins(0, 12, 0, 4)
        ukl_tresc.setSpacing(10)

        linia_gora = QFrame(self.tresc)
        linia_gora.setFrameShape(QFrame.Shape.HLine)
        linia_gora.setStyleSheet("QFrame { color: rgba(128, 128, 128, 0.22); max-height: 1px; }")
        ukl_tresc.addWidget(linia_gora)

        for klucz, etykieta, _domyslny, _lokalny in DEFINICJE_SKROTOW:
            wiersz = QHBoxLayout()
            wiersz.setSpacing(8)
            lbl = BodyLabel(etykieta, self.tresc)
            lbl.setWordWrap(True)
            wiersz.addWidget(lbl, 1)

            btn_skrot = PrzyciskSkrotu(skroty.get(klucz, ""), self.tresc)
            btn_skrot.setToolTip("Kliknij, a następnie naciśnij nową kombinację klawiszy")
            btn_skrot.skrot_nagrany.connect(
                lambda seq, k=klucz: self._on_zmiana_skrotu(k, seq)
            )
            btn_skrot.nagrywanie_zmienione.connect(self.nagrywanie_aktywne.emit)
            wiersz.addWidget(btn_skrot)

            btn_wyczysc = TransparentToolButton(FluentIcon.CLOSE, self.tresc)
            btn_wyczysc.setFixedSize(28, 28)
            btn_wyczysc.setToolTip("Wyłącz ten skrót")
            btn_wyczysc.clicked.connect(
                lambda _checked=False, k=klucz: self._on_zmiana_skrotu(k, "")
            )
            wiersz.addWidget(btn_wyczysc)

            self._przyciski[klucz] = btn_skrot
            self._przyciski_wyczysc[klucz] = btn_wyczysc
            ukl_tresc.addLayout(wiersz)

        linia_dol = QFrame(self.tresc)
        linia_dol.setFrameShape(QFrame.Shape.HLine)
        linia_dol.setStyleSheet("QFrame { color: rgba(128, 128, 128, 0.22); max-height: 1px; }")
        ukl_tresc.addWidget(linia_dol)

        wiersz_stopka = QHBoxLayout()
        lbl_hint = CaptionLabel(
            "Kliknij wybrany skrót i naciśnij nową kombinację klawiszy. Duplikaty i skróty systemowe są blokowane.",
            self.tresc,
        )
        lbl_hint.setWordWrap(True)
        wiersz_stopka.addWidget(lbl_hint, 1)

        self.btn_reset_skrotow = PushButton(FluentIcon.SYNC, "Przywróć domyślne", self.tresc)
        self.btn_reset_skrotow.clicked.connect(on_reset_skrotow)
        wiersz_stopka.addWidget(self.btn_reset_skrotow)
        ukl_tresc.addLayout(wiersz_stopka)

        self.tresc.setVisible(False)
        uklad.addWidget(self.tresc)

        self.odswiez_skroty(skroty)

    def odswiez_skroty(self, skroty):
        for klucz, btn in self._przyciski.items():
            wart = normalizuj_skrot(skroty.get(klucz, ""))
            btn.ustaw_sekwencje(wart)
            self._przyciski_wyczysc[klucz].setEnabled(bool(wart))

        start_txt = formatuj_skrot_do_wyswietlenia(skroty.get("start", ""))
        esc_txt = formatuj_skrot_do_wyswietlenia(skroty.get("przerwij_lub_wroc", ""))
        del_txt = formatuj_skrot_do_wyswietlenia(skroty.get("usun_z_kolejki", ""))
        self.lbl_podsumowanie.setText(
            f"Start: {start_txt}  |  Przerwij/Wróć: {esc_txt}  |  Usuń z kolejki: {del_txt}"
        )

    def czy_rozwiniete(self):
        return self._rozwiniete

    def ustaw_rozwiniete(self, stan):
        stan = bool(stan)
        if self._rozwiniete == stan:
            return
        self._rozwiniete = stan
        self.tresc.setVisible(stan)
        self.btn_rozwin.setIcon(
            FluentIcon.CHEVRON_DOWN_MED if stan else FluentIcon.CHEVRON_RIGHT_MED
        )
        self.zmieniono_rozwiniecie.emit(stan)

    def przelacz(self):
        self.ustaw_rozwiniete(not self._rozwiniete)


class PrzelacznikSegmentowy(SegmentedWidget):
    """SegmentedWidget z szerszym, wyraźnym niebieskim podkreśleniem aktywnej opcji."""

    def paintEvent(self, e):
        QWidget.paintEvent(self, e)

        item = self.currentItem()
        if not item:
            return

        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing)

        if isDarkTheme():
            painter.setPen(QColor(255, 255, 255, 14))
            painter.setBrush(QColor(255, 255, 255, 15))
        else:
            painter.setPen(QColor(0, 0, 0, 19))
            painter.setBrush(QColor(255, 255, 255, 179))

        rect = item.rect().adjusted(1, 1, -1, -1).translated(int(self.slideAni.value()), 0)
        painter.drawRoundedRect(rect, 5, 5)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(autoFallbackThemeColor(self.lightIndicatorColor, self.darkIndicatorColor))

        szer = max(48, min(item.width() - 24, int(item.width() * 0.55)))
        x = int(item.width() / 2 - szer / 2 + self.slideAni.value())
        painter.drawRoundedRect(QRectF(x, self.height() - 3.5, szer, 3), 1.5, 1.5)


class WyborDatyPicker(CalendarPicker):
    """CalendarPicker z polskim tekstem domyślnym i bezpiecznym pozycjonowaniem popupu."""

    zresetowano = Signal()

    DOMYSLNY_TEKST = "Data audycji"
    DNI_TYGODNIA_PL = ("Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd")
    MIESIACE_SKROTY_PL = (
        "Sty", "Lut", "Mar", "Kwi", "Maj", "Cze",
        "Lip", "Sie", "Wrz", "Paź", "Lis", "Gru",
    )

    def __init__(self, parent=None, kompaktowy=False):
        super().__init__(parent)
        self.setDateFormat("yyyy.MM.dd")
        self.setResetEnabled(True)
        self.setText(self.DOMYSLNY_TEKST)
        if kompaktowy:
            self.setMinimumWidth(140)
            self.setFixedHeight(30)
        else:
            self.setMinimumWidth(155)
            self.setFixedHeight(38)
        self.setToolTip(
            "Domyślnie data jest wykrywana z nazwy pliku wejściowego (lub z jego daty modyfikacji).\n"
            "Kliknij, aby ręcznie ustawić datę audycji."
        )
        self.installEventFilter(ToolTipFilter(self, showDelay=250, position=ToolTipPosition.TOP))

    def ustaw_date_str(self, data_str):
        """Ustawia datę w formacie YYYY.MM.DD (lub resetuje dla None) bez emitowania sygnałów."""
        if data_str:
            qdate = QDate.fromString(str(data_str), "yyyy.MM.dd")
            if qdate.isValid():
                self._date = qdate
                self.setText(qdate.toString(self.dateFormat))
                self.setProperty("hasDate", True)
                self.setStyle(QApplication.style())
                self.update()
                return
        self._date = QDate()
        self.setText(self.DOMYSLNY_TEKST)
        self.setProperty("hasDate", False)
        self.setStyle(QApplication.style())
        self.update()

    def reset(self):
        self._date = QDate()
        self.setText(self.DOMYSLNY_TEKST)
        self.setProperty("hasDate", False)
        self.setStyle(QApplication.style())
        self.update()
        self.zresetowano.emit()

    def pobierz_date_str(self):
        if self.date.isValid():
            return self.date.toString("yyyy.MM.dd")
        return None

    def _spolszcz_widok_kalendarza(self, view):
        polski = QLocale(QLocale.Language.Polish, QLocale.Country.Poland)
        for widget in (view, view.dayView, view.monthView, view.yearView):
            widget.setLocale(polski)
        view.dayView._updateTitle()

        day_scroll = view.dayView.scrollView
        day_scroll.weekDays = list(self.DNI_TYGODNIA_PL)
        for idx, nazwa in enumerate(self.DNI_TYGODNIA_PL):
            element = day_scroll.weekDayLayout.itemAt(idx)
            if element is not None and element.widget() is not None:
                element.widget().setText(nazwa)

        month_scroll = view.monthView.scrollView
        month_scroll.months = list(self.MIESIACE_SKROTY_PL)
        for idx in range(month_scroll.count()):
            pozycja = month_scroll.item(idx)
            if pozycja is not None:
                pozycja.setText(self.MIESIACE_SKROTY_PL[idx % 12])

        for widok in (view.dayView, view.monthView, view.yearView):
            widok.resetButton.setToolTip("Przywróć automatyczną datę")

    def _utworz_widok_kalendarza(self):
        view = CalendarView(self.window())
        self._spolszcz_widok_kalendarza(view)
        view.setResetEnabled(self.isRestEnabled())
        view.resetted.connect(self.reset)
        view.dateChanged.connect(self._onDateChanged)

        if self.date.isValid():
            view.setDate(self.date)
        return view

    def _showCalendarView(self):
        view = self._utworz_widok_kalendarza()

        rozmiar = view.sizeHint()
        x = int(self.width() / 2 - rozmiar.width() / 2)
        global_dol = self.mapToGlobal(QPoint(x, self.height() + 4))
        ekran = QApplication.screenAt(global_dol) or QApplication.primaryScreen()

        if ekran and (global_dol.y() + rozmiar.height() > ekran.availableGeometry().bottom()):
            pozycja = self.mapToGlobal(QPoint(x, -rozmiar.height() - 6))
        else:
            pozycja = global_dol

        if ekran:
            obszar = ekran.availableGeometry()
            px = max(obszar.left() + 8, min(pozycja.x(), obszar.right() - rozmiar.width() - 8))
            py = max(obszar.top() + 8, min(pozycja.y(), obszar.bottom() - rozmiar.height() - 8))
            pozycja = QPoint(px, py)

        view.exec(pozycja)


class OknoEdycjiPozycjiKolejkiDialog(MessageBoxBase):
    """Fluent okno edycji istniejącej pozycji w kolejce (pliki, bed, sufiks, data audycji)."""

    def __init__(self, pozycja, numer_pozycji, bedy, ostatni_katalog=None, parent=None):
        super().__init__(parent)
        self._bedy = bedy
        self._ostatni_katalog = ostatni_katalog or KATALOG_SKRYPTU
        self._wybrane_pliki = list(pozycja.get("pliki") or [])
        self.wynik = None

        self.widget.setMinimumWidth(560)
        self.widget.setMaximumWidth(640)

        self.viewLayout.addWidget(SubtitleLabel(f"Edycja pozycji #{numer_pozycji}", self))

        # 1. Pliki wejściowe
        self.viewLayout.addWidget(StrongBodyLabel("Pliki audio / ZIP", self))
        wiersz_pliki = QHBoxLayout()
        wiersz_pliki.setSpacing(8)
        self.edit_pliki = LineEdit(self)
        self.edit_pliki.setReadOnly(True)
        self.edit_pliki.setText(formatuj_wybrane_pliki(self._wybrane_pliki))
        self.btn_pliki = PushButton(FluentIcon.FOLDER_ADD, "Zmień pliki...", self)
        self.btn_pliki.clicked.connect(self._wybierz_pliki)
        wiersz_pliki.addWidget(self.edit_pliki, 1)
        wiersz_pliki.addWidget(self.btn_pliki)
        self.viewLayout.addLayout(wiersz_pliki)

        # 2. Wybór beda
        self.viewLayout.addWidget(StrongBodyLabel("Wybór beda", self))
        self.seg_bed = PrzelacznikSegmentowy(self)
        self.seg_bed.addItem("zapisany", "Zapisany bed")
        self.seg_bed.addItem("custom", "Customowy bed")
        self.seg_bed.addItem("brak", "Brak beda")
        self.viewLayout.addWidget(self.seg_bed)

        self.stos_bed = QStackedWidget(self)

        # Zapisany bed
        str_zap = QWidget(self)
        ukl_zap = QHBoxLayout(str_zap)
        ukl_zap.setContentsMargins(0, 4, 0, 0)
        ukl_zap.setSpacing(10)
        self.combo_bed = ComboBox(str_zap)
        self.combo_bed.addItems(list(self._bedy.keys()))
        self.combo_bed.setMinimumWidth(220)
        self.combo_bed.currentTextChanged.connect(self._odswiez_info_beda)
        self.lbl_bed_info = CaptionLabel("", str_zap)
        self.lbl_bed_info.setWordWrap(True)
        ukl_zap.addWidget(self.combo_bed)
        ukl_zap.addWidget(self.lbl_bed_info, 1)
        self.stos_bed.addWidget(str_zap)

        # Custom bed
        str_cus = QWidget(self)
        ukl_cus = QHBoxLayout(str_cus)
        ukl_cus.setContentsMargins(0, 4, 0, 0)
        ukl_cus.setSpacing(8)
        self.edit_custom_bed = LineEdit(str_cus)
        self.edit_custom_bed.setPlaceholderText("Ścieżka do pliku customowego beda...")
        self.btn_custom_bed = PushButton(FluentIcon.FOLDER, "Wybierz...", str_cus)
        self.btn_custom_bed.clicked.connect(self._wybierz_custom_bed)
        self.edit_custom_sufiks = LineEdit(str_cus)
        self.edit_custom_sufiks.setPlaceholderText("_CUSTOM")
        self.edit_custom_sufiks.setFixedWidth(110)
        ukl_cus.addWidget(self.edit_custom_bed, 1)
        ukl_cus.addWidget(self.btn_custom_bed)
        ukl_cus.addWidget(BodyLabel("Sufiks:", str_cus))
        ukl_cus.addWidget(self.edit_custom_sufiks)
        self.stos_bed.addWidget(str_cus)

        # Brak beda
        str_brak = QWidget(self)
        ukl_brak = QHBoxLayout(str_brak)
        ukl_brak.setContentsMargins(0, 4, 0, 0)
        ukl_brak.setSpacing(10)
        ukl_brak.addWidget(
            CaptionLabel("Wykrywanie samych wypowiedzi (bez pliku podkładu).", str_brak), 1
        )
        self.edit_brak_sufiks = LineEdit(str_brak)
        self.edit_brak_sufiks.setText(DOMYSLNY_SUFIKS_BRAK_BEDA)
        self.edit_brak_sufiks.setPlaceholderText("_MOWA")
        self.edit_brak_sufiks.setFixedWidth(110)
        ukl_brak.addWidget(BodyLabel("Sufiks:", str_brak))
        ukl_brak.addWidget(self.edit_brak_sufiks)
        self.stos_bed.addWidget(str_brak)

        self.viewLayout.addWidget(self.stos_bed)
        self.seg_bed.currentItemChanged.connect(
            lambda klucz: self.stos_bed.setCurrentIndex({"zapisany": 0, "custom": 1, "brak": 2}[klucz])
        )

        # 3. Data audycji
        wiersz_data = QHBoxLayout()
        wiersz_data.setSpacing(8)
        wiersz_data.addWidget(StrongBodyLabel("Data audycji:", self))
        self.picker_daty = WyborDatyPicker(self, kompaktowy=True)
        self.picker_daty.setMinimumWidth(150)
        self.picker_daty.setFixedHeight(32)
        self.picker_daty.ustaw_date_str(pozycja.get("niestandardowa_data"))
        wiersz_data.addWidget(self.picker_daty)

        self.btn_wyczysc_date = TransparentToolButton(FluentIcon.CLOSE, self)
        self.btn_wyczysc_date.setFixedSize(28, 28)
        self.btn_wyczysc_date.setToolTip("Przywróć automatyczną datę z pliku")
        self.btn_wyczysc_date.setVisible(bool(pozycja.get("niestandardowa_data")))
        self.btn_wyczysc_date.clicked.connect(self.picker_daty.reset)
        self.picker_daty.dateChanged.connect(lambda _d: self.btn_wyczysc_date.show())
        self.picker_daty.zresetowano.connect(self.btn_wyczysc_date.hide)
        wiersz_data.addWidget(self.btn_wyczysc_date)
        wiersz_data.addStretch(1)
        self.viewLayout.addLayout(wiersz_data)

        # Komunikat błędu walidacji (ukryty, dopóki wszystko jest poprawne)
        self.lbl_blad = CaptionLabel("", self)
        self.lbl_blad.setStyleSheet("color: #D13438;")
        self.lbl_blad.setWordWrap(True)
        self.lbl_blad.hide()
        self.viewLayout.addWidget(self.lbl_blad)

        # Wypełnienie początkowego stanu beda
        sciezka_bedu = pozycja.get("sciezka_bedu")
        etykieta_beda = pozycja.get("etykieta_beda", "")
        sufiks = pozycja.get("sufiks", "")
        if sciezka_bedu is None:
            self.edit_brak_sufiks.setText(sufiks)
            self.seg_bed.setCurrentItem("brak")
        elif etykieta_beda in self._bedy:
            self.combo_bed.setCurrentText(etykieta_beda)
            self.seg_bed.setCurrentItem("zapisany")
        else:
            self.edit_custom_bed.setText(sciezka_bedu)
            self.edit_custom_sufiks.setText(sufiks)
            self.seg_bed.setCurrentItem("custom")
        self._odswiez_info_beda()

        self.yesButton.setText("Zapisz zmiany")
        self.cancelButton.setText("Anuluj")

    def _pokaz_blad(self, tekst):
        self.lbl_blad.setText(tekst)
        self.lbl_blad.show()

    def _odswiez_info_beda(self, nazwa=None):
        cel = nazwa if nazwa is not None else self.combo_bed.currentText()
        if cel not in self._bedy:
            self.lbl_bed_info.setText("")
            return
        info = self._bedy[cel]
        suf = info["sufiks"] if info["sufiks"] else "(brak)"
        self.lbl_bed_info.setText(f"Plik: {os.path.basename(info['plik'])}  |  Sufiks: {suf}")

    def _wybierz_pliki(self):
        pocz = (
            os.path.dirname(self._wybrane_pliki[0])
            if self._wybrane_pliki and os.path.isdir(os.path.dirname(self._wybrane_pliki[0]))
            else self._ostatni_katalog
        )
        pliki, _ = QFileDialog.getOpenFileNames(
            self, "Wybierz pliki audio lub archiwa ZIP", pocz, QT_FILTR_WEJSCIE
        )
        if not pliki:
            return
        poprawne, bledy = waliduj_pliki_wejsciowe(pliki)
        if not poprawne:
            self._pokaz_blad(bledy[0] if bledy else "Nie wybrano poprawnych plików audio lub ZIP.")
            return
        self._wybrane_pliki = poprawne
        self.edit_pliki.setText(formatuj_wybrane_pliki(poprawne))
        self.lbl_blad.hide()

    def _wybierz_custom_bed(self):
        sciezka, _ = QFileDialog.getOpenFileName(
            self, "Wybierz plik customowego beda", KATALOG_SKRYPTU, QT_FILTR_AUDIO
        )
        if sciezka:
            self.edit_custom_bed.setText(os.path.normpath(sciezka))
            self.seg_bed.setCurrentItem("custom")
            self.lbl_blad.hide()

    def validate(self):
        self.lbl_blad.hide()
        if not self._wybrane_pliki:
            self._pokaz_blad("Wybierz przynajmniej jeden plik audio lub archiwum ZIP.")
            return False
        for sc in self._wybrane_pliki:
            if not os.path.isfile(sc):
                self._pokaz_blad(f"Nie znaleziono pliku: {os.path.basename(sc)}")
                return False

        typ = self.seg_bed.currentRouteKey()
        if typ == "zapisany":
            nazwa = self.combo_bed.currentText()
            if nazwa not in self._bedy:
                self._pokaz_blad("Wybierz zapisanego beda z listy.")
                return False
            sciezka_bedu = sciezka_zapisanego_beda(self._bedy, nazwa)
            if not os.path.isfile(sciezka_bedu):
                self._pokaz_blad(f"Nie znaleziono pliku beda: {os.path.basename(sciezka_bedu)}")
                return False
            sufiks = self._bedy[nazwa]["sufiks"]
            etykieta_beda = nazwa
        elif typ == "brak":
            sufiks = self.edit_brak_sufiks.text().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                self._pokaz_blad(blad)
                return False
            sciezka_bedu = None
            etykieta_beda = "Brak beda"
        else:
            sciezka_bedu = self.edit_custom_bed.text().strip()
            if not sciezka_bedu or not os.path.isfile(sciezka_bedu):
                self._pokaz_blad("Wybierz poprawny plik audio dla customowego beda.")
                return False
            sufiks = self.edit_custom_sufiks.text().strip()
            poprawny, blad = waliduj_sufiks(sufiks)
            if not poprawny:
                self._pokaz_blad(blad)
                return False
            etykieta_beda = f"Custom ({os.path.basename(sciezka_bedu)})"

        self.wynik = {
            "pliki": sorted(self._wybrane_pliki, key=lambda p: os.path.basename(p)),
            "etykieta_beda": etykieta_beda,
            "sciezka_bedu": sciezka_bedu,
            "sufiks": sufiks,
            "niestandardowa_data": self.picker_daty.pobierz_date_str(),
            "status": "Oczekuje",
        }
        return True


class OknoEdycjiBedaDialog(MessageBoxBase):
    """Fluent okno edycji zapisanego własnego beda (nazwa, sufiks, plik audio)."""

    def __init__(self, nazwa, info, sciezka_pliku, istniejace_nazwy, ostatni_katalog=None, parent=None):
        super().__init__(parent)
        self._stara_nazwa = nazwa
        self._istniejace_nazwy = set(istniejace_nazwy)
        self._ostatni_katalog = ostatni_katalog or KATALOG_SKRYPTU
        self.wynik = None

        self.widget.setMinimumWidth(520)
        self.widget.setMaximumWidth(600)

        self.viewLayout.addWidget(SubtitleLabel(f"Edycja beda: {nazwa}", self))

        wiersz_dane = QHBoxLayout()
        wiersz_dane.setSpacing(12)

        kol_nazwa = QVBoxLayout()
        kol_nazwa.setSpacing(6)
        kol_nazwa.addWidget(StrongBodyLabel("Nazwa beda", self))
        self.edit_nazwa = LineEdit(self)
        self.edit_nazwa.setPlaceholderText("np. Pasmo wieczorne")
        self.edit_nazwa.setText(nazwa)
        kol_nazwa.addWidget(self.edit_nazwa)
        wiersz_dane.addLayout(kol_nazwa, 1)

        kol_sufiks = QVBoxLayout()
        kol_sufiks.setSpacing(6)
        kol_sufiks.addWidget(StrongBodyLabel("Sufiks nazwy pliku", self))
        self.edit_sufiks = LineEdit(self)
        self.edit_sufiks.setPlaceholderText("np. _WIE")
        self.edit_sufiks.setFixedWidth(140)
        self.edit_sufiks.setText(info.get("sufiks", ""))
        kol_sufiks.addWidget(self.edit_sufiks)
        wiersz_dane.addLayout(kol_sufiks)

        self.viewLayout.addLayout(wiersz_dane)

        self.viewLayout.addWidget(StrongBodyLabel("Plik audio beda", self))
        wiersz_plik = QHBoxLayout()
        wiersz_plik.setSpacing(8)
        self.edit_plik = LineEdit(self)
        self.edit_plik.setPlaceholderText("Wybierz plik MP3, WAV, FLAC, OGG lub M4A...")
        self.edit_plik.setText(os.path.normpath(sciezka_pliku) if sciezka_pliku else "")
        self.btn_plik = PushButton(FluentIcon.FOLDER, "Wybierz plik...", self)
        self.btn_plik.clicked.connect(self._wybierz_plik)
        wiersz_plik.addWidget(self.edit_plik, 1)
        wiersz_plik.addWidget(self.btn_plik)
        self.viewLayout.addLayout(wiersz_plik)

        self.lbl_info = CaptionLabel(
            f"Po zmianie pliku audio jego kopia zostanie zapisana w folderze {NAZWA_FOLDERU_BEDY} programu.",
            self,
        )
        self.lbl_info.setWordWrap(True)
        self.viewLayout.addWidget(self.lbl_info)

        self.lbl_blad = CaptionLabel("", self)
        self.lbl_blad.setStyleSheet("color: #D13438;")
        self.lbl_blad.setWordWrap(True)
        self.lbl_blad.hide()
        self.viewLayout.addWidget(self.lbl_blad)

        self.yesButton.setText("Zapisz zmiany")
        self.cancelButton.setText("Anuluj")

    def _pokaz_blad(self, tekst):
        self.lbl_blad.setText(tekst)
        self.lbl_blad.show()

    def _wybierz_plik(self):
        aktualny = self.edit_plik.text().strip()
        if aktualny and not os.path.isabs(aktualny):
            aktualny = rozwiaz_sciezke_folderu(aktualny)
        katalog_aktualny = os.path.dirname(aktualny) if aktualny else ""
        pocz = (
            katalog_aktualny
            if katalog_aktualny and os.path.isdir(katalog_aktualny)
            else self._ostatni_katalog
        )
        sciezka, _ = QFileDialog.getOpenFileName(
            self, "Wybierz plik z bedem", pocz, QT_FILTR_AUDIO
        )
        if sciezka:
            self.edit_plik.setText(os.path.normpath(sciezka))
            self.lbl_blad.hide()

    def validate(self):
        self.lbl_blad.hide()
        nazwa = self.edit_nazwa.text().strip()
        sufiks = self.edit_sufiks.text().strip()
        sciezka_tekst = self.edit_plik.text().strip()

        if not nazwa:
            self._pokaz_blad("Podaj nazwę beda.")
            self.edit_nazwa.setFocus()
            return False
        if nazwa in ZAREZERWOWANE_NAZWY_BEDOW or nazwa in DOMYSLNE_BEDY:
            self._pokaz_blad("Ta nazwa jest zarezerwowana. Wybierz inną.")
            self.edit_nazwa.setFocus()
            return False
        if nazwa != self._stara_nazwa and nazwa in self._istniejace_nazwy:
            self._pokaz_blad("Bed o tej nazwie już istnieje. Wybierz inną nazwę.")
            self.edit_nazwa.setFocus()
            return False

        if not sciezka_tekst:
            self._pokaz_blad("Wybierz poprawny plik audio z bedem.")
            self.edit_plik.setFocus()
            return False
        sciezka_rozw = (
            os.path.normpath(sciezka_tekst)
            if os.path.isabs(sciezka_tekst)
            else rozwiaz_sciezke_folderu(sciezka_tekst)
        )
        if not os.path.isfile(sciezka_rozw):
            self._pokaz_blad("Wybierz poprawny plik audio z bedem.")
            self.edit_plik.setFocus()
            return False

        poprawny, blad = waliduj_sufiks(sufiks)
        if not poprawny:
            self._pokaz_blad(blad)
            self.edit_sufiks.setFocus()
            return False

        self.wynik = {
            "nazwa": nazwa,
            "sufiks": sufiks,
            "sciezka_pliku": sciezka_rozw,
        }
        return True


class DymekPostepuAnalizy(StateToolTip):
    """StateToolTip w prawym górnym rogu: kręcące się strzałki -> ptaszek (sukces) lub X (przerwanie/błąd)."""

    def __init__(self, tytul, tresc, parent=None, podpowiedz_zamkniecia="Ukryj powiadomienie"):
        self._stan = "trwa"
        super().__init__(tytul, tresc, parent)
        self.closeButton.setToolTip(podpowiedz_zamkniecia)
        self.dopasuj_rozmiar_i_pozycje()

    def dopasuj_rozmiar_i_pozycje(self):
        self.titleLabel.adjustSize()
        self.contentLabel.adjustSize()
        szer = min(440, max(self.titleLabel.width(), self.contentLabel.width(), 220) + 72)
        self.setFixedSize(szer, 54)
        self.titleLabel.move(32, 9)
        self.contentLabel.move(12, 28)
        self.closeButton.move(self.width() - 24, 20)
        if self.parent() is not None:
            self.move(self.parent().width() - self.width() - 24, 46)

    def ustaw_tytul(self, tytul):
        self.setTitle(tytul)
        self.dopasuj_rozmiar_i_pozycje()

    def ustaw_tresc(self, tresc):
        skrot = tresc if len(tresc) <= 46 else tresc[:43] + "..."
        self.setContent(skrot)
        self.dopasuj_rozmiar_i_pozycje()

    def zakoncz_sukcesem(self, tytul, tresc):
        self._stan = "sukces"
        self.isDone = True
        self.rotateTimer.stop()
        self.setTitle(tytul)
        self.ustaw_tresc(tresc)
        self.update()
        QTimer.singleShot(1600, self._ukryj_plynnie)

    def zakoncz_przerwaniem(self, tytul="Analiza przerwana", tresc="Przetwarzanie zostało przerwane."):
        self._stan = "przerwano"
        self.isDone = True
        self.rotateTimer.stop()
        self.setTitle(tytul)
        self.ustaw_tresc(tresc)
        self.update()
        QTimer.singleShot(1800, self._ukryj_plynnie)

    def _ukryj_plynnie(self):
        self.rotateTimer.stop()
        self.animation.setDuration(220)
        self.animation.setStartValue(1)
        self.animation.setEndValue(0)
        self.animation.finished.connect(self.deleteLater)
        self.animation.start()

    def paintEvent(self, e):
        QWidget.paintEvent(self, e)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        motyw = Theme.DARK if not isDarkTheme() else Theme.LIGHT

        if self._stan == "trwa":
            painter.translate(19, 18)
            painter.rotate(self.rotateAngle)
            FluentIcon.SYNC.render(painter, QRectF(-8, -8, 16, 16), motyw)
        elif self._stan == "sukces":
            FluentIcon.COMPLETED.render(painter, QRectF(11, 10, 16, 16), motyw)
        else:
            kolor_ikony = QColor("#FFFFFF") if motyw == Theme.DARK else QColor("#000000")
            pen = QPen(kolor_ikony, 1.35)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(11.75, 10.75, 14.5, 14.5))
            painter.drawLine(QPoint(16, 15), QPoint(22, 21))
            painter.drawLine(QPoint(22, 15), QPoint(16, 21))


class WatekPrzetwarzania(QThread):
    """Wątek roboczy uruchamiający analizę standardową lub kolejkę bez blokowania GUI."""

    log_signal = Signal(str)
    postep_signal = Signal(int, int)  # (wartosc, maksimum; maksimum == -1 oznacza brak zmiany)
    status_signal = Signal(str)
    status_kolejki_signal = Signal(int, str)
    zakonczono_signal = Signal(dict)
    przerwano_signal = Signal()
    blad_signal = Signal(str)

    def __init__(self, silnik, tryb, parametry, parent=None):
        super().__init__(parent)
        self._silnik = silnik
        self._tryb = tryb
        self._parametry = parametry
        self._flaga_przerwania = threading.Event()

    def przerwij(self):
        self._flaga_przerwania.set()

    def czy_przerwano(self):
        return self._flaga_przerwania.is_set()

    def _emituj_postep(self, wartosc, maksimum=None):
        self.postep_signal.emit(int(wartosc), -1 if maksimum is None else int(maksimum))

    def run(self):
        try:
            if self._tryb == "standard":
                wynik = self._silnik.wykonaj_analize_standard(
                    **self._parametry,
                    loguj_fn=self.log_signal.emit,
                    postep_fn=self._emituj_postep,
                    status_fn=self.status_signal.emit,
                    czy_przerwano_fn=self.czy_przerwano,
                )
            else:
                wynik = self._silnik.wykonaj_kolejke(
                    **self._parametry,
                    loguj_fn=self.log_signal.emit,
                    postep_fn=self._emituj_postep,
                    status_fn=self.status_signal.emit,
                    status_pozycji_fn=self.status_kolejki_signal.emit,
                    czy_przerwano_fn=self.czy_przerwano,
                )
            self.zakonczono_signal.emit(wynik)
        except AnalizaPrzerwana:
            self.log_signal.emit("\nPrzerwano analizę na żądanie użytkownika.")
            self.przerwano_signal.emit()
        except Exception as e:
            self.log_signal.emit(f"\nBŁĄD: {e}")
            self.blad_signal.emit(str(e))


class WatekSprawdzaniaAktualizacji(QThread):
    """Lekki wątek sprawdzający w tle na GitHubie dostępność nowszej wersji aplikacji."""

    wynik_signal = Signal(dict, bool)

    def __init__(self, reczne=False, parent=None):
        super().__init__(parent)
        self._reczne = bool(reczne)

    def run(self):
        wynik = sprawdz_aktualizacje_github()
        self.wynik_signal.emit(wynik, self._reczne)


class WatekPobieraniaAktualizacji(QThread):
    """Wątek pobierający paczkę portable z GitHuba, weryfikujący SHA-256 i rozpakowujący ją w tle."""

    postep_signal = Signal(int, int)  # (pobrane_kb, calkowite_kb)
    status_signal = Signal(str)
    zakonczono_signal = Signal(dict)
    przerwano_signal = Signal()
    blad_signal = Signal(str)

    def __init__(self, parametry, parent=None):
        super().__init__(parent)
        self._parametry = parametry
        self._flaga_przerwania = threading.Event()
        self._ostatni_kb = -1

    def przerwij(self):
        self._flaga_przerwania.set()

    def czy_przerwano(self):
        return self._flaga_przerwania.is_set()

    def _emituj_postep(self, pobrane_b, calkowite_b):
        pobrane_kb = int(pobrane_b // 1024)
        calkowite_kb = int(calkowite_b // 1024) if calkowite_b else 0
        # Ogranicz częstotliwość sygnałów UI (co min. 128 KB lub na starcie/końcu)
        if pobrane_kb == 0 or pobrane_kb >= calkowite_kb or (pobrane_kb - self._ostatni_kb) >= 128:
            self._ostatni_kb = pobrane_kb
            self.postep_signal.emit(pobrane_kb, calkowite_kb)

    def run(self):
        try:
            wynik = pobierz_i_rozpakuj_aktualizacje(
                **self._parametry,
                postep_fn=self._emituj_postep,
                status_fn=self.status_signal.emit,
                czy_przerwano_fn=self.czy_przerwano,
            )
            self.zakonczono_signal.emit(wynik)
        except AnalizaPrzerwana:
            self.przerwano_signal.emit()
        except Exception as e:
            self.blad_signal.emit(str(e))


class OknoGotowejAktualizacjiDialog(MessageBoxBase):
    """Okno z przyciskiem 'Przejdź do nowszej wersji aplikacji' po pobraniu i rozpakowaniu paczki."""

    def __init__(self, nowa_wersja, wynik_pobrania, parent=None):
        super().__init__(parent)
        self.widget.setMinimumWidth(500)
        self.widget.setMaximumWidth(580)

        czy_in_place = bool(wynik_pobrania.get("czy_in_place"))
        zweryfikowano = bool(wynik_pobrania.get("zweryfikowano_sha256"))
        katalog = wynik_pobrania.get("katalog_nowej_wersji", "")
        info_sha = " i zweryfikowana (SHA-256)" if zweryfikowano else ""

        if czy_in_place:
            tytul = SubtitleLabel(f"Wersja {nowa_wersja} jest gotowa", self)
            opis = BodyLabel(
                f"Nowa wersja została pobrana{info_sha} i rozpakowana.\n\n"
                "Kliknięcie poniższego przycisku zamknie obecny program, usunie stare pliki "
                "aplikacji, podmieni je na nową wersję w tym samym folderze i uruchomi ją "
                "automatycznie. Twoje ustawienia, bedy, nagrania i wyniki zostaną zachowane.",
                self,
            )
            self.yesButton.setText("Przejdź do nowszej wersji aplikacji")
            self.cancelButton.setText("Później")
        else:
            tytul = SubtitleLabel(f"Pobrano wersję {nowa_wersja}", self)
            opis = BodyLabel(
                f"Nowa wersja została pobrana{info_sha} i rozpakowana do folderu:\n"
                f"{katalog}\n\n"
                "W trybie źródłowym lub w folderze bez praw zapisu obecny katalog nie jest "
                "automatycznie podmieniany.",
                self,
            )
            self.yesButton.setText("Otwórz folder nowej wersji")
            self.cancelButton.setText("Zamknij")

        opis.setWordWrap(True)
        self.viewLayout.addWidget(tytul)
        self.viewLayout.addWidget(opis)
