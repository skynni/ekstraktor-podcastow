import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from tests._wsparcie import KATALOG_REPO  # noqa: F401 - konfiguruje sys.path

import aktualizator


class TestAktualizator(unittest.TestCase):
    def test_zatrzymuje_aktualizacje_gdy_brak_miejsca_na_dysku(self):
        with tempfile.TemporaryDirectory() as td:
            app_dir = os.path.join(td, "app")
            staging = os.path.join(app_dir, aktualizator.NAZWA_FOLDERU_STAGING)
            os.makedirs(os.path.join(app_dir, "_internal"))
            os.makedirs(os.path.join(staging, "_internal"))
            with open(os.path.join(app_dir, aktualizator.NAZWA_EXE_APLIKACJI), "wb") as f:
                f.write(b"OLD")
            with open(os.path.join(staging, aktualizator.NAZWA_EXE_APLIKACJI), "wb") as f:
                f.write(b"NEW" * 1000)

            fake_usage = SimpleNamespace(total=100, used=100, free=0)
            with mock.patch.object(shutil, "disk_usage", return_value=fake_usage):
                ok = aktualizator.zastosuj_aktualizacje_z_staging(
                    staging, app_dir, uruchom_nowa=False, pokaz_okno_bledu=False
                )

            self.assertFalse(ok)
            with open(os.path.join(app_dir, aktualizator.NAZWA_EXE_APLIKACJI), "rb") as f:
                self.assertEqual(f.read(), b"OLD")

    def test_zachowuje_dane_uzytkownika_podczas_aktualizacji(self):
        with tempfile.TemporaryDirectory() as td:
            app_dir = os.path.join(td, "app")
            staging = os.path.join(app_dir, aktualizator.NAZWA_FOLDERU_STAGING)
            os.makedirs(os.path.join(app_dir, "_internal"))
            os.makedirs(os.path.join(app_dir, "nagrania"))
            os.makedirs(os.path.join(app_dir, "Podcasty"))
            os.makedirs(os.path.join(app_dir, "Bedy"))
            os.makedirs(os.path.join(app_dir, "wyniki"))
            os.makedirs(os.path.join(staging, "_internal"))
            os.makedirs(os.path.join(staging, "Bedy"))

            with open(os.path.join(app_dir, aktualizator.NAZWA_EXE_APLIKACJI), "wb") as f:
                f.write(b"OLD_EXE")
            with open(os.path.join(app_dir, "ustawienia_ui.json"), "w", encoding="utf-8") as f:
                f.write('{"motyw": "dark"}')
            with open(os.path.join(app_dir, "prywatny_bed.mp3"), "wb") as f:
                f.write(b"USER_BED")
            with open(os.path.join(app_dir, "Bedy", "wlasny_bed.mp3"), "wb") as f:
                f.write(b"USER_BED_IN_DIR")
            with open(os.path.join(app_dir, "Podcasty", "nowy_podcast.mp3"), "wb") as f:
                f.write(b"PODCAST_NEW")
            with open(os.path.join(app_dir, "wyniki", "podcast.mp3"), "wb") as f:
                f.write(b"PODCAST")

            with open(os.path.join(staging, aktualizator.NAZWA_EXE_APLIKACJI), "wb") as f:
                f.write(b"NEW_EXE")
            with open(os.path.join(staging, "Bedy", "BED Poranek.mp3"), "wb") as f:
                f.write(b"DEFAULT_BED_NEW")
            with open(os.path.join(staging, "ustawienia_ui.json"), "w", encoding="utf-8") as f:
                f.write('{"motyw": "light"}')

            ok = aktualizator.zastosuj_aktualizacje_z_staging(
                staging, app_dir, uruchom_nowa=False, pokaz_okno_bledu=False
            )

            self.assertTrue(ok)
            with open(os.path.join(app_dir, aktualizator.NAZWA_EXE_APLIKACJI), "rb") as f:
                self.assertEqual(f.read(), b"NEW_EXE")
            with open(os.path.join(app_dir, "ustawienia_ui.json"), "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), '{"motyw": "dark"}')
            self.assertTrue(os.path.isfile(os.path.join(app_dir, "prywatny_bed.mp3")))
            self.assertTrue(os.path.isfile(os.path.join(app_dir, "Bedy", "wlasny_bed.mp3")))
            self.assertTrue(os.path.isfile(os.path.join(app_dir, "Bedy", "BED Poranek.mp3")))
            self.assertTrue(os.path.isfile(os.path.join(app_dir, "Podcasty", "nowy_podcast.mp3")))
            self.assertTrue(os.path.isfile(os.path.join(app_dir, "wyniki", "podcast.mp3")))

    def test_odrzuca_niekompletny_staging_bez_exe(self):
        with tempfile.TemporaryDirectory() as td:
            app_dir = os.path.join(td, "app")
            staging = os.path.join(app_dir, aktualizator.NAZWA_FOLDERU_STAGING)
            os.makedirs(staging)

            ok = aktualizator.zastosuj_aktualizacje_z_staging(
                staging, app_dir, uruchom_nowa=False, pokaz_okno_bledu=False
            )
            self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
