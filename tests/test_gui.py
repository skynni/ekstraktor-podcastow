import os
import tempfile
import unittest
from unittest import mock

from tests._wsparcie import KATALOG_REPO, czy_dostepne_pyside6  # noqa: F401

HAS_PYSIDE6 = czy_dostepne_pyside6()


@unittest.skipUnless(HAS_PYSIDE6, "Testy GUI wymagają zainstalowanego PySide6 i qfluentwidgets")
class TestGuiOknoGlowne(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        import Ekstraktor_podcastow

        cls._ep = Ekstraktor_podcastow
        cls._app = QApplication.instance() or QApplication([])

    def test_domyslna_zakladka_i_zabezpieczenia(self):
        with mock.patch.object(self._ep.OknoGlowne, "sprawdz_aktualizacje"):
            okno = self._ep.OknoGlowne()
            try:
                self.assertEqual(okno.seg_std_zrodlo.currentRouteKey(), "pliki")
                self.assertEqual(okno.stos_std_zrodlo.currentIndex(), 0)

                okno.seg_std_zrodlo.setCurrentItem("folder")
                self.assertEqual(okno.stos_std_zrodlo.currentIndex(), 1)

                okno.seg_std_zrodlo.setCurrentItem("pliki")
                self.assertEqual(okno.stos_std_zrodlo.currentIndex(), 0)

                okno._pobieranie_aktualizacji_aktywne = True
                with mock.patch.object(okno, "_pokaz_ostrzezenie") as m_warn, mock.patch.object(
                    okno, "_startuj_watek"
                ) as m_start:
                    okno.uruchom_analize_standard()
                    m_warn.assert_called_once()
                    m_start.assert_not_called()
                okno._pobieranie_aktualizacji_aktywne = False

                with mock.patch.object(
                    self._ep, "zapisz_bedy_do_pliku", side_effect=PermissionError("RO")
                ), mock.patch.object(okno, "_pokaz_blad_okno") as m_err:
                    self.assertFalse(okno._zapisz_bedy_bezpiecznie())
                    m_err.assert_called_once()

                widok_kal = okno.picker_daty._utworz_widok_kalendarza()
                try:
                    day_layout = widok_kal.dayView.scrollView.weekDayLayout
                    dni = [
                        day_layout.itemAt(i).widget().text()
                        for i in range(day_layout.count())
                    ]
                    self.assertEqual(dni, ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"])
                    miesiace = [
                        widok_kal.monthView.scrollView.item(i).text() for i in range(12)
                    ]
                    self.assertEqual(
                        miesiace,
                        ["Sty", "Lut", "Mar", "Kwi", "Maj", "Cze", "Lip", "Sie", "Wrz", "Paź", "Lis", "Gru"],
                    )
                finally:
                    widok_kal.close()

                okno._ustaw_folder_wyjsciowy(self._ep.DOMYSLNY_FOLDER_WYJSCIOWY, zapisz=False)
                self.assertEqual(okno._folder_wyjsciowy, "./Podcasty")
                self.assertEqual(okno.karta_ust_wyjscie.contentLabel.text(), "./Podcasty")

                import audio_engine as ae

                with tempfile.TemporaryDirectory() as td:
                    kat_app = os.path.join(td, "app")
                    kat_bedy = os.path.join(kat_app, "Bedy")
                    plik_konf = os.path.join(kat_app, "bedy_uzytkownika.json")
                    os.makedirs(kat_app)
                    plik_zrodlo = os.path.join(td, "moj_nowy.mp3")
                    with open(plik_zrodlo, "wb") as f:
                        f.write(b"TEST_BED_MP3")

                    with mock.patch.object(ae, "KATALOG_SKRYPTU", kat_app), mock.patch.object(
                        ae, "KATALOG_BEDOW", kat_bedy
                    ), mock.patch.object(ae, "PLIK_KONFIGURACJI", plik_konf), mock.patch.object(
                        self._ep, "PLIK_KONFIGURACJI", plik_konf
                    ), mock.patch.object(okno, "_pokaz_sukces"):
                        okno.edit_nowy_bed_nazwa.setText("Audycja testowa")
                        okno.edit_nowy_bed_sufiks.setText("_TST")
                        okno.edit_nowy_bed_plik.setText(plik_zrodlo)
                        okno.dodaj_wlasnego_beda()

                        self.assertEqual(okno.bedy["Audycja testowa"]["plik"], "Bedy/moj_nowy.mp3")
                        os.remove(plik_zrodlo)
                        self.assertTrue(
                            os.path.isfile(ae.sciezka_zapisanego_beda(okno.bedy, "Audycja testowa"))
                        )
            finally:
                okno.close()

    def test_dialog_edycji_beda_walidacja(self):
        from PySide6.QtWidgets import QWidget
        from ui_widgets import OknoEdycjiBedaDialog

        with tempfile.TemporaryDirectory() as td:
            plik_ok = os.path.join(td, "bed_ok.mp3")
            with open(plik_ok, "wb") as f:
                f.write(b"AUDIO")

            rodzic = QWidget()
            rodzic.resize(800, 600)
            dialog = OknoEdycjiBedaDialog(
                nazwa="Audycja A",
                info={"plik": "Bedy/bed_ok.mp3", "sufiks": "_AUD", "domyslne": False},
                sciezka_pliku=plik_ok,
                istniejace_nazwy=["Pasmo poranne", "Audycja A", "Audycja B"],
                parent=rodzic,
            )
            try:
                self.assertEqual(dialog.edit_nazwa.text(), "Audycja A")
                self.assertEqual(dialog.edit_sufiks.text(), "_AUD")
                self.assertEqual(dialog.edit_plik.text(), os.path.normpath(plik_ok))

                # Pusta nazwa
                dialog.edit_nazwa.setText("   ")
                self.assertFalse(dialog.validate())

                # Zarezerwowana nazwa
                dialog.edit_nazwa.setText("Custom")
                self.assertFalse(dialog.validate())
                dialog.edit_nazwa.setText("Pasmo poranne")
                self.assertFalse(dialog.validate())

                # Duplikat istniejącego beda
                dialog.edit_nazwa.setText("Audycja B")
                self.assertFalse(dialog.validate())

                # Nieistniejący plik
                dialog.edit_nazwa.setText("Audycja A")
                dialog.edit_plik.setText(os.path.join(td, "nie_ma.mp3"))
                self.assertFalse(dialog.validate())

                # Niepoprawny sufiks
                dialog.edit_plik.setText(plik_ok)
                dialog.edit_sufiks.setText("_ZLY/SUF")
                self.assertFalse(dialog.validate())

                # Poprawne dane
                dialog.edit_nazwa.setText("Audycja Nowa")
                dialog.edit_sufiks.setText("_NOW")
                self.assertTrue(dialog.validate())
                self.assertEqual(
                    dialog.wynik,
                    {
                        "nazwa": "Audycja Nowa",
                        "sufiks": "_NOW",
                        "sciezka_pliku": os.path.normpath(plik_ok),
                    },
                )
            finally:
                dialog.close()
                rodzic.close()

    def test_edycja_wlasnego_beda_i_pytanie_o_usuniecie_starego_pliku(self):
        import audio_engine as ae
        from qfluentwidgets import TransparentToolButton

        with mock.patch.object(self._ep.OknoGlowne, "sprawdz_aktualizacje"):
            okno = self._ep.OknoGlowne()
            try:
                with tempfile.TemporaryDirectory() as td:
                    kat_app = os.path.join(td, "app")
                    kat_bedy = os.path.join(kat_app, "Bedy")
                    kat_zew = os.path.join(td, "zew")
                    plik_konf = os.path.join(kat_app, "bedy_uzytkownika.json")
                    os.makedirs(kat_app)
                    os.makedirs(kat_zew)

                    pliki_zew = {}
                    for nazwa_pl, dane in (
                        ("bed_a.mp3", b"AUDIO_A"),
                        ("bed_b.mp3", b"AUDIO_B"),
                        ("bed_c.mp3", b"AUDIO_C"),
                        ("bed_d.mp3", b"AUDIO_D"),
                    ):
                        sc = os.path.join(kat_zew, nazwa_pl)
                        with open(sc, "wb") as f:
                            f.write(dane)
                        pliki_zew[nazwa_pl] = sc

                    def _fake_dialog(wynik):
                        dlg = mock.MagicMock()
                        dlg.exec.return_value = True
                        dlg.wynik = wynik
                        return dlg

                    with mock.patch.object(ae, "KATALOG_SKRYPTU", kat_app), mock.patch.object(
                        ae, "KATALOG_BEDOW", kat_bedy
                    ), mock.patch.object(ae, "PLIK_KONFIGURACJI", plik_konf), mock.patch.object(
                        self._ep, "PLIK_KONFIGURACJI", plik_konf
                    ), mock.patch.object(
                        okno, "_zapisz_ustawienia_trwale"
                    ), mock.patch.object(okno, "_pokaz_sukces"):
                        # Dodanie własnego beda
                        okno.edit_nowy_bed_nazwa.setText("Audycja A")
                        okno.edit_nowy_bed_sufiks.setText("_AUD")
                        okno.edit_nowy_bed_plik.setText(pliki_zew["bed_a.mp3"])
                        okno.dodaj_wlasnego_beda()

                        self.assertEqual(okno.bedy["Audycja A"]["plik"], "Bedy/bed_a.mp3")
                        sciezka_a = os.path.join(kat_bedy, "bed_a.mp3")
                        self.assertTrue(os.path.isfile(sciezka_a))

                        # Sprawdzenie przycisków w tabeli: domyślny ma 1 (Play), własny ma 3 (Play, Edytuj, Usuń)
                        wiersz_dom = okno.tabela_bedow.cellWidget(0, 4)
                        wiersz_wlasny = okno.tabela_bedow.cellWidget(
                            list(okno.bedy.keys()).index("Audycja A"), 4
                        )
                        self.assertEqual(len(wiersz_dom.findChildren(TransparentToolButton)), 1)
                        self.assertEqual(len(wiersz_wlasny.findChildren(TransparentToolButton)), 3)

                        # Dodanie pozycji w kolejce korzystającej z tego beda
                        okno.kolejka.append(
                            {
                                "pliki": [pliki_zew["bed_a.mp3"]],
                                "etykieta_beda": "Audycja A",
                                "sciezka_bedu": sciezka_a,
                                "sufiks": "_AUD",
                                "niestandardowa_data": None,
                                "status": "Oczekuje",
                            }
                        )

                        # 1. Edycja tylko nazwy i sufiksu (bez podmiany pliku) -> brak pytania o usunięcie
                        with mock.patch.object(
                            self._ep,
                            "OknoEdycjiBedaDialog",
                            return_value=_fake_dialog(
                                {
                                    "nazwa": "Audycja B",
                                    "sufiks": "_BBB",
                                    "sciezka_pliku": sciezka_a,
                                }
                            ),
                        ), mock.patch.object(okno, "_zapytaj_tak_nie") as m_pyt:
                            okno.edytuj_wlasnego_beda("Audycja A")
                            m_pyt.assert_not_called()

                        self.assertNotIn("Audycja A", okno.bedy)
                        self.assertEqual(okno.bedy["Audycja B"]["sufiks"], "_BBB")
                        self.assertEqual(okno.bedy["Audycja B"]["plik"], "Bedy/bed_a.mp3")
                        self.assertEqual(okno.combo_std_bed.currentText(), "Audycja B")
                        self.assertEqual(okno.kolejka[0]["etykieta_beda"], "Audycja B")
                        self.assertEqual(okno.kolejka[0]["sufiks"], "_BBB")
                        self.assertTrue(os.path.isfile(sciezka_a))

                        # 2. Podmiana pliku audio + wybór "Zostaw plik" (False)
                        with mock.patch.object(
                            self._ep,
                            "OknoEdycjiBedaDialog",
                            return_value=_fake_dialog(
                                {
                                    "nazwa": "Audycja B",
                                    "sufiks": "_BBB",
                                    "sciezka_pliku": pliki_zew["bed_b.mp3"],
                                }
                            ),
                        ), mock.patch.object(okno, "_zapytaj_tak_nie", return_value=False) as m_pyt:
                            okno.edytuj_wlasnego_beda("Audycja B")
                            m_pyt.assert_called_once()

                        sciezka_b = os.path.join(kat_bedy, "bed_b.mp3")
                        self.assertEqual(okno.bedy["Audycja B"]["plik"], "Bedy/bed_b.mp3")
                        self.assertTrue(os.path.isfile(sciezka_b))
                        self.assertTrue(os.path.isfile(sciezka_a))
                        self.assertEqual(
                            os.path.normcase(okno.kolejka[0]["sciezka_bedu"]),
                            os.path.normcase(sciezka_b),
                        )

                        # 3. Podmiana pliku audio + wybór "Usuń stary plik" (True)
                        with mock.patch.object(
                            self._ep,
                            "OknoEdycjiBedaDialog",
                            return_value=_fake_dialog(
                                {
                                    "nazwa": "Audycja B",
                                    "sufiks": "_BBB",
                                    "sciezka_pliku": pliki_zew["bed_c.mp3"],
                                }
                            ),
                        ), mock.patch.object(okno, "_zapytaj_tak_nie", return_value=True) as m_pyt:
                            okno.edytuj_wlasnego_beda("Audycja B")
                            m_pyt.assert_called_once()

                        sciezka_c = os.path.join(kat_bedy, "bed_c.mp3")
                        self.assertEqual(okno.bedy["Audycja B"]["plik"], "Bedy/bed_c.mp3")
                        self.assertTrue(os.path.isfile(sciezka_c))
                        self.assertFalse(os.path.isfile(sciezka_b))

                        # 4. Stary plik współdzielony przez inny bed -> brak pytania i plik zachowany
                        okno.bedy["Audycja Druga"] = {
                            "plik": "Bedy/bed_c.mp3",
                            "sufiks": "_DRU",
                            "domyslne": False,
                        }
                        with mock.patch.object(
                            self._ep,
                            "OknoEdycjiBedaDialog",
                            return_value=_fake_dialog(
                                {
                                    "nazwa": "Audycja B",
                                    "sufiks": "_BBB",
                                    "sciezka_pliku": pliki_zew["bed_d.mp3"],
                                }
                            ),
                        ), mock.patch.object(okno, "_zapytaj_tak_nie") as m_pyt:
                            okno.edytuj_wlasnego_beda("Audycja B")
                            m_pyt.assert_not_called()

                        sciezka_d = os.path.join(kat_bedy, "bed_d.mp3")
                        self.assertEqual(okno.bedy["Audycja B"]["plik"], "Bedy/bed_d.mp3")
                        self.assertTrue(os.path.isfile(sciezka_d))
                        self.assertTrue(os.path.isfile(sciezka_c))

                        # 5. Błąd zapisu konfiguracji -> wycofanie zmian i brak usunięcia starego pliku
                        with mock.patch.object(
                            self._ep,
                            "OknoEdycjiBedaDialog",
                            return_value=_fake_dialog(
                                {
                                    "nazwa": "Audycja Nieudana",
                                    "sufiks": "_ERR",
                                    "sciezka_pliku": pliki_zew["bed_a.mp3"],
                                }
                            ),
                        ), mock.patch.object(
                            okno, "_zapisz_bedy_bezpiecznie", return_value=False
                        ), mock.patch.object(okno, "_zapytaj_tak_nie") as m_pyt:
                            okno.edytuj_wlasnego_beda("Audycja B")
                            m_pyt.assert_not_called()

                        self.assertIn("Audycja B", okno.bedy)
                        self.assertNotIn("Audycja Nieudana", okno.bedy)
                        self.assertTrue(os.path.isfile(sciezka_d))
            finally:
                okno.close()

    def test_przeciaganie_pliku_beda_przy_tworzeniu(self):
        from PySide6.QtCore import QMimeData, QUrl

        with mock.patch.object(self._ep.OknoGlowne, "sprawdz_aktualizacje"):
            okno = self._ep.OknoGlowne()
            try:
                with tempfile.TemporaryDirectory() as td:
                    plik_mp3 = os.path.join(td, "nowy_bed.mp3")
                    plik_wav = os.path.join(td, "drugi_bed.wav")
                    plik_zip = os.path.join(td, "archiwum.zip")
                    podfolder = os.path.join(td, "katalog")
                    os.makedirs(podfolder)
                    for sc in (plik_mp3, plik_wav, plik_zip):
                        with open(sc, "wb") as f:
                            f.write(b"DATA")

                    def _mime(*sciezki):
                        mime = QMimeData()
                        mime.setUrls([QUrl.fromLocalFile(s) for s in sciezki])
                        return mime

                    # Na stronie Ustawień aktywną kartą upuszczania jest karta dodawania beda
                    okno.stackedWidget.setCurrentWidget(okno.strona_ustawien)
                    self.assertIs(okno._aktywna_karta_upuszczania(), okno.karta_dodaj_beda)

                    # Upuszczenie pliku audio ustawia ścieżkę i aktualizuje strefę drop
                    with mock.patch.object(okno, "_pokaz_sukces") as m_ok:
                        self.assertTrue(okno.karta_dodaj_beda.obsluz_upuszczenie_mime(_mime(plik_mp3)))
                        m_ok.assert_called_once()
                    self.assertEqual(okno.edit_nowy_bed_plik.text(), os.path.normpath(plik_mp3))
                    self.assertIn("nowy_bed.mp3", okno.drop_nowy_bed_plik.etykieta_glowna.text())

                    # Wyczyszczenie pola resetuje komunikat w strefie drop
                    okno.edit_nowy_bed_plik.clear()
                    self.assertEqual(
                        okno.drop_nowy_bed_plik.etykieta_glowna.text(),
                        "Przeciągnij tutaj plik audio beda",
                    )

                    # Upuszczenie pliku ZIP jest odrzucane jako nieobsługiwany format dla beda
                    with mock.patch.object(self._ep.InfoBar, "error") as m_err:
                        self.assertTrue(okno.karta_dodaj_beda.obsluz_upuszczenie_mime(_mime(plik_zip)))
                        m_err.assert_called_once()
                    self.assertEqual(okno.edit_nowy_bed_plik.text(), "")

                    # Upuszczenie folderu jest odrzucane
                    with mock.patch.object(self._ep.InfoBar, "error") as m_err:
                        self.assertTrue(okno.karta_dodaj_beda.obsluz_upuszczenie_mime(_mime(podfolder)))
                        m_err.assert_called_once()
                    self.assertEqual(okno.edit_nowy_bed_plik.text(), "")

                    # Upuszczenie kilku plików audio wybiera pierwszy alfabetycznie i informuje użytkownika
                    with mock.patch.object(okno, "_pokaz_info") as m_info:
                        self.assertTrue(
                            okno.karta_dodaj_beda.obsluz_upuszczenie_mime(_mime(plik_mp3, plik_wav))
                        )
                        m_info.assert_called_once()
                    self.assertEqual(okno.edit_nowy_bed_plik.text(), os.path.normpath(plik_wav))
            finally:
                okno.close()

    def test_okno_zakonczenia_przycisk_eksploratora_i_odtwarzania(self):
        from PySide6.QtWidgets import QWidget
        from ui_widgets import OknoZakonczeniaDialog

        rodzic = QWidget()
        rodzic.resize(800, 600)
        otwarte_foldery = []
        otwarte_pliki = []
        pliki = [r"C:\Podcasty\2026.12.09_POR.mp3", r"C:\Podcasty\2026.12.09_POP.mp3"]

        dialog = OknoZakonczeniaDialog(
            podsumowanie="Zakończono przetwarzanie.",
            folder_wy=r"C:\Podcasty",
            zapisane_pliki=pliki,
            projekty_reaper=[],
            on_otworz_folder=otwarte_foldery.append,
            on_popraw_reaper=lambda *_args: None,
            on_otworz_plik=otwarte_pliki.append,
            parent=rodzic,
        )
        try:
            self.assertEqual(dialog.przycisk_folder.text(), "Otwórz w eksploratorze plików")
            dialog.przycisk_folder.click()
            self.assertEqual(otwarte_foldery, [r"C:\Podcasty"])

            self.assertEqual(len(dialog.przyciski_odtworz), 2)
            self.assertEqual(dialog.przyciski_odtworz[0].text(), "Odtwórz")
            dialog.przyciski_odtworz[0].click()
            dialog.przyciski_odtworz[1].click()
            self.assertEqual(otwarte_pliki, pliki)

            # Dwuklik na wierszu nadal działa jako dodatkowy skrót
            dialog._dwuklik_pliku(dialog.lista_plikow.item(0))
            self.assertEqual(otwarte_pliki[-1], pliki[0])
        finally:
            dialog.close()
            rodzic.close()

    def test_brak_plikow_wyjsciowych_pokazuje_komunikat_o_braku_mowy(self):
        with mock.patch.object(self._ep.OknoGlowne, "sprawdz_aktualizacje"):
            okno = self._ep.OknoGlowne()
            try:
                # 1. Tryb z bedem, 0 zapisanych plików -> brak pozytywnego okna, sugestia sprawdzenia beda / bez beda
                dymek = mock.MagicMock()
                okno.dymek_postepu = dymek
                with mock.patch.object(self._ep, "OknoZakonczeniaDialog") as m_okno_sukces, mock.patch.object(
                    okno, "_pokaz_blad_okno"
                ) as m_blad:
                    okno._po_zakonczeniu_pracy(
                        {
                            "folder_wy": r"C:\Podcasty",
                            "zapisane_pliki": [],
                            "projekty_reaper": [],
                            "podsumowanie": "Zakończono przetwarzanie nagrania.",
                            "uzyto_beda": True,
                            "liczba_bledow": 0,
                            "liczba_brak_mowy": 1,
                        }
                    )
                    m_okno_sukces.assert_not_called()
                    dymek.zakoncz_sukcesem.assert_not_called()
                    dymek.zakoncz_przerwaniem.assert_called_once()
                    m_blad.assert_called_once()
                    tytul, tresc = m_blad.call_args[0]
                    self.assertIn("mowy", tytul.lower())
                    self.assertIn("bedem", tresc.lower())
                    self.assertIn("bez beda", tresc.lower())

                # 2. Tryb bez beda, 0 zapisanych plików -> brak sugestii zmiany beda, sugestia progu detekcji
                dymek_bez = mock.MagicMock()
                okno.dymek_postepu = dymek_bez
                with mock.patch.object(self._ep, "OknoZakonczeniaDialog") as m_okno_sukces, mock.patch.object(
                    okno, "_pokaz_blad_okno"
                ) as m_blad:
                    okno._po_zakonczeniu_pracy(
                        {
                            "folder_wy": r"C:\Podcasty",
                            "zapisane_pliki": [],
                            "projekty_reaper": [],
                            "podsumowanie": "Zakończono przetwarzanie nagrania.",
                            "uzyto_beda": False,
                            "liczba_bledow": 0,
                            "liczba_brak_mowy": 1,
                        }
                    )
                    m_okno_sukces.assert_not_called()
                    dymek_bez.zakoncz_sukcesem.assert_not_called()
                    dymek_bez.zakoncz_przerwaniem.assert_called_once()
                    m_blad.assert_called_once()
                    _, tresc_bez = m_blad.call_args[0]
                    self.assertIn("Próg detekcji", tresc_bez)
                    self.assertNotIn("właściwego beda", tresc_bez)

                # 3. Kolejka zakończona wyłącznie błędami (0 zapisanych plików, 0 brak_mowy)
                with mock.patch.object(self._ep, "OknoZakonczeniaDialog") as m_okno_sukces, mock.patch.object(
                    okno, "_pokaz_blad_okno"
                ) as m_blad:
                    okno._po_zakonczeniu_pracy(
                        {
                            "folder_wy": r"C:\Podcasty",
                            "zapisane_pliki": [],
                            "projekty_reaper": [],
                            "podsumowanie": "Zakończono przetwarzanie kolejki (2 poz., błędów: 2).",
                            "uzyto_beda": True,
                            "liczba_bledow": 2,
                            "liczba_brak_mowy": 0,
                        }
                    )
                    m_okno_sukces.assert_not_called()
                    m_blad.assert_called_once()
                    _, tresc_err = m_blad.call_args[0]
                    self.assertIn("błędów: 2", tresc_err)

                # 4. Zapisano >= 1 plik -> pojawia się normalne okno sukcesu
                dymek_ok = mock.MagicMock()
                okno.dymek_postepu = dymek_ok
                with mock.patch.object(self._ep, "OknoZakonczeniaDialog") as m_okno_sukces, mock.patch.object(
                    okno, "_pokaz_blad_okno"
                ) as m_blad:
                    okno._po_zakonczeniu_pracy(
                        {
                            "folder_wy": r"C:\Podcasty",
                            "zapisane_pliki": [r"C:\Podcasty\2026.12.09_POR.mp3"],
                            "projekty_reaper": [],
                            "podsumowanie": "Zakończono przetwarzanie nagrania.",
                            "uzyto_beda": True,
                            "liczba_bledow": 0,
                            "liczba_brak_mowy": 0,
                        }
                    )
                    m_blad.assert_not_called()
                    dymek_ok.zakoncz_sukcesem.assert_called_once()
                    m_okno_sukces.assert_called_once()
            finally:
                okno.close()


if __name__ == "__main__":
    unittest.main()
