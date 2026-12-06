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


if __name__ == "__main__":
    unittest.main()
