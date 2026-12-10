import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.request
import zipfile
from unittest import mock

import numpy as np

from tests._wsparcie import czy_dostepne_dsp, wczytaj_audio_engine

ae = wczytaj_audio_engine()
HAS_DSP = czy_dostepne_dsp()


class _FakeHTTPResponse:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)
        self.headers = {"Content-Length": str(len(data))}

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._buf.close()
        return False


class TestAudioEngine(unittest.TestCase):
    def test_strazniki_pustego_i_cichego_audio(self):
        tiny = np.zeros((100, 2), dtype=np.int16)
        mspec, loge, difflen = ae._oblicz_cechy_segmentera_z_pcm(tiny, 44100)
        self.assertIsNone(mspec)
        self.assertIsNone(loge)
        self.assertEqual(difflen, 0)

        silnik = ae.SilnikAudio()
        self.assertEqual(silnik._segmentuj_z_cech(None, None, 0), [])

        silent_mspec = np.full((100, 24), -np.inf, dtype=np.float32)
        silent_loge = np.full(100, -np.inf, dtype=np.float32)
        self.assertEqual(silnik._segmentuj_z_cech(silent_mspec, silent_loge, 0), [])

    def test_eksport_mp3_raportuje_blad_ffmpeg(self):
        class _BrokenStdin:
            def __init__(self):
                self.closed = False

            def write(self, _chunk):
                raise BrokenPipeError("pipe closed")

            def close(self):
                self.closed = True

        class _FakeFfmpegProc:
            def __init__(self, stderr_file):
                self.stdin = _BrokenStdin()
                self.returncode = 1
                self._stderr_file = stderr_file

            def wait(self, timeout=None):
                self._stderr_file.write(b"ffmpeg: permission denied")
                self._stderr_file.flush()
                return 1

            def poll(self):
                return 1

        def _fake_popen(_cmd, **kwargs):
            return _FakeFfmpegProc(kwargs["stderr"])

        with tempfile.TemporaryDirectory() as td:
            cel = os.path.join(td, "out.mp3")
            with mock.patch.object(ae.subprocess, "Popen", side_effect=_fake_popen):
                with self.assertRaises(RuntimeError) as ctx:
                    ae._eksportuj_pcm_do_mp3([b"\x00" * 16], 44100, 2, cel)
            self.assertIn("Błąd eksportu MP3", str(ctx.exception))
            self.assertIn("permission denied", str(ctx.exception))

    def test_aktualizacja_odrzuca_obcy_host_i_bledne_sha256(self):
        with tempfile.TemporaryDirectory() as td:
            staging = os.path.join(td, "_update_staging")

            with self.assertRaises(ValueError) as ctx_host:
                ae.pobierz_i_rozpakuj_aktualizacje(
                    url_zip="https://evil.example.com/app.zip",
                    nazwa_zip="app.zip",
                    url_sha256=None,
                    katalog_docelowy=staging,
                )
            self.assertIn("Nieprawidłowy adres URL", str(ctx_host.exception))

            zip_path = os.path.join(td, "pkg.zip")
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("Ekstraktor_podcastow/Ekstraktor_podcastow.exe", b"EXE")
            with open(zip_path, "rb") as f:
                zip_bytes = f.read()

            def _fake_open_bad_sha(req, *args, **kwargs):
                url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
                if url.endswith(".zip"):
                    return _FakeHTTPResponse(zip_bytes)
                return _FakeHTTPResponse(b"<html>not a hash</html>")

            with mock.patch.object(urllib.request, "urlopen", side_effect=_fake_open_bad_sha):
                with self.assertRaises(ValueError) as ctx_sha:
                    ae.pobierz_i_rozpakuj_aktualizacje(
                        url_zip="https://github.com/skynni/ekstraktor-podcastow/releases/download/v2.2.0/pkg.zip",
                        nazwa_zip="pkg.zip",
                        url_sha256="https://github.com/skynni/ekstraktor-podcastow/releases/download/v2.2.0/SHA256SUMS.txt",
                        katalog_docelowy=staging,
                    )
            self.assertIn("SHA256SUMS.txt", str(ctx_sha.exception))
            self.assertFalse(os.path.exists(staging))

    def test_aktualizacja_akceptuje_poprawne_sha256_i_rozpakowuje(self):
        with tempfile.TemporaryDirectory() as td:
            staging = os.path.join(td, "_update_staging")
            zip_path = os.path.join(td, "pkg.zip")
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("Ekstraktor_podcastow/Ekstraktor_podcastow.exe", b"EXE_OK")
            with open(zip_path, "rb") as f:
                zip_bytes = f.read()
            sha_hex = hashlib.sha256(zip_bytes).hexdigest()

            def _fake_open_ok(req, *args, **kwargs):
                url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
                if url.endswith(".zip"):
                    return _FakeHTTPResponse(zip_bytes)
                return _FakeHTTPResponse(f"{sha_hex}  pkg.zip\n".encode("ascii"))

            with mock.patch.object(urllib.request, "urlopen", side_effect=_fake_open_ok):
                wynik = ae.pobierz_i_rozpakuj_aktualizacje(
                    url_zip="https://github.com/skynni/ekstraktor-podcastow/releases/download/v2.2.0/pkg.zip",
                    nazwa_zip="pkg.zip",
                    url_sha256="https://github.com/skynni/ekstraktor-podcastow/releases/download/v2.2.0/SHA256SUMS.txt",
                    katalog_docelowy=staging,
                )

            self.assertTrue(os.path.isfile(wynik["sciezka_exe"]))
            self.assertTrue(wynik["zweryfikowano_sha256"])

    def test_reaper_zip_reuse_brakujacy_wpis_i_generowanie_rpp(self):
        with tempfile.TemporaryDirectory() as td:
            zp = os.path.join(td, "src.zip")
            out_dir = os.path.join(td, "zrodla")
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("a.mp3", b"AUDIO_DATA_12345")

            p1 = ae._wypakuj_pojedynczy_wpis_zip(zp, "a.mp3", out_dir, set())
            mtime1 = os.path.getmtime(p1)
            p2 = ae._wypakuj_pojedynczy_wpis_zip(zp, "a.mp3", out_dir, set())
            self.assertEqual(p1, p2)
            self.assertEqual(os.path.getmtime(p2), mtime1)

            with self.assertRaises(FileNotFoundError) as ctx:
                ae._wypakuj_pojedynczy_wpis_zip(zp, "brak.mp3", out_dir, set())
            self.assertIn("brakuje pliku", str(ctx.exception))

            mp3_wynik = os.path.join(td, "2026.12.06_POR.mp3")
            projekt_reaper = {
                "sciezka_wyjsciowa": mp3_wynik,
                "wycinki": [
                    {
                        "zip_zrodlo": zp,
                        "zip_wpis": "a.mp3",
                        "nazwa_zrodla": "a.mp3",
                        "pozycja_sek": 0.0,
                        "start_sek": 10.0,
                        "dlugosc_sek": 12.5,
                        "sample_rate": 44100,
                    }
                ],
            }
            sciezka_rpp = ae.utworz_projekt_reaper(projekt_reaper)
            self.assertTrue(os.path.isfile(sciezka_rpp))
            with open(sciezka_rpp, encoding="utf-8") as f:
                tresc_rpp = f.read()
            self.assertIn("<REAPER_PROJECT", tresc_rpp)
            self.assertIn("LENGTH 12.500000", tresc_rpp)
            self.assertIn("SOFFS 10.000000", tresc_rpp)

    def test_domyslny_folder_wyjsciowy_wzgledny_i_migracja(self):
        self.assertEqual(ae.DOMYSLNY_FOLDER_WYJSCIOWY, "./Podcasty")
        oczekiwana_abs = os.path.normpath(os.path.join(ae.KATALOG_SKRYPTU, "Podcasty"))
        self.assertEqual(ae.rozwiaz_sciezke_folderu("./Podcasty"), oczekiwana_abs)
        self.assertEqual(ae.normalizuj_sciezke_wyjsciowa(oczekiwana_abs), "./Podcasty")
        self.assertEqual(ae.normalizuj_sciezke_wyjsciowa("Podcasty"), "./Podcasty")

        with tempfile.TemporaryDirectory() as td:
            plik_ust = os.path.join(td, "ustawienia_ui.json")
            stary_domyslny = os.path.join(ae.KATALOG_SKRYPTU, "wyniki")
            with open(plik_ust, "w", encoding="utf-8") as f:
                json.dump({"folder_wyjsciowy": stary_domyslny}, f)

            with mock.patch.object(ae, "PLIK_USTAWIEN_UI", plik_ust):
                ust = ae.wczytaj_ustawienia_ui()
            self.assertEqual(ust["folder_wyjsciowy"], "./Podcasty")

            wlasny_folder = os.path.join(td, "moje_audycje")
            with open(plik_ust, "w", encoding="utf-8") as f:
                json.dump({"folder_wyjsciowy": wlasny_folder}, f)

            with mock.patch.object(ae, "PLIK_USTAWIEN_UI", plik_ust):
                ust_wlasny = ae.wczytaj_ustawienia_ui()
            self.assertEqual(ust_wlasny["folder_wyjsciowy"], os.path.normpath(wlasny_folder))

    def test_kopiowanie_bedow_do_folderu_i_kolizje_nazw(self):
        # Domyślne bedy istnieją fizycznie w folderze Bedy/ repozytorium
        for nazwa in ae.DOMYSLNE_BEDY:
            sciezka_dom = ae.sciezka_zapisanego_beda(ae.DOMYSLNE_BEDY, nazwa)
            self.assertTrue(os.path.isfile(sciezka_dom), f"Brak domyślnego beda: {sciezka_dom}")

        with tempfile.TemporaryDirectory() as td:
            katalog_app = os.path.join(td, "app")
            katalog_bedow = os.path.join(katalog_app, "Bedy")
            katalog_zew = os.path.join(td, "pobrane")
            os.makedirs(katalog_zew)

            zrodlo1 = os.path.join(katalog_zew, "wieczor.mp3")
            with open(zrodlo1, "wb") as f:
                f.write(b"BED_CONTENT_A")

            with mock.patch.object(ae, "KATALOG_SKRYPTU", katalog_app), mock.patch.object(
                ae, "KATALOG_BEDOW", katalog_bedow
            ):
                rel1 = ae.skopiuj_bed_do_folderu_programu(zrodlo1)
                self.assertEqual(rel1, "Bedy/wieczor.mp3")

                # Po usunięciu oryginału kopia w Bedy/ nadal działa
                os.remove(zrodlo1)
                bedy = {"Wieczór": {"plik": rel1, "sufiks": "_WIE", "domyslne": False}}
                rozw1 = ae.sciezka_zapisanego_beda(bedy, "Wieczór")
                self.assertTrue(os.path.isfile(rozw1))

                # Ponowne dodanie pliku już leżącego w Bedy/ nie robi duplikatu
                self.assertEqual(ae.skopiuj_bed_do_folderu_programu(rozw1), "Bedy/wieczor.mp3")

                # Ponowne dodanie identycznego pliku z zewnątrz nie tworzy _2
                zrodlo1_kopia = os.path.join(katalog_zew, "wieczor.mp3")
                with open(zrodlo1_kopia, "wb") as f:
                    f.write(b"BED_CONTENT_A")
                self.assertEqual(
                    ae.skopiuj_bed_do_folderu_programu(zrodlo1_kopia), "Bedy/wieczor.mp3"
                )

                # Inny plik o tej samej nazwie dostaje bezpieczny sufiks _2 bez nadpisania
                with open(zrodlo1_kopia, "wb") as f:
                    f.write(b"BED_CONTENT_B_DIFFERENT")
                rel2 = ae.skopiuj_bed_do_folderu_programu(zrodlo1_kopia)
                self.assertEqual(rel2, "Bedy/wieczor_2.mp3")
                with open(os.path.join(katalog_bedow, "wieczor.mp3"), "rb") as f:
                    self.assertEqual(f.read(), b"BED_CONTENT_A")
                with open(os.path.join(katalog_bedow, "wieczor_2.mp3"), "rb") as f:
                    self.assertEqual(f.read(), b"BED_CONTENT_B_DIFFERENT")

    def test_czy_plik_beda_mozna_usunac(self):
        with tempfile.TemporaryDirectory() as td:
            katalog_app = os.path.join(td, "app")
            katalog_bedow = os.path.join(katalog_app, "Bedy")
            katalog_zew = os.path.join(td, "zew")
            os.makedirs(katalog_bedow)
            os.makedirs(katalog_zew)

            plik_w_bedach = os.path.join(katalog_bedow, "stary.mp3")
            plik_domyslny = os.path.join(katalog_bedow, "BED Poranek.mp3")
            plik_zew = os.path.join(katalog_zew, "zewnetrzny.mp3")
            for sc in (plik_w_bedach, plik_domyslny, plik_zew):
                with open(sc, "wb") as f:
                    f.write(b"DATA")

            with mock.patch.object(ae, "KATALOG_SKRYPTU", katalog_app), mock.patch.object(
                ae, "KATALOG_BEDOW", katalog_bedow
            ):
                self.assertTrue(ae.czy_plik_w_folderze_bedow(plik_w_bedach))
                self.assertFalse(ae.czy_plik_w_folderze_bedow(plik_zew))
                self.assertFalse(ae.czy_plik_w_folderze_bedow(katalog_bedow))

                # Nieużywany plik w Bedy/ można bezpiecznie usunąć po potwierdzeniu użytkownika
                self.assertTrue(ae.czy_plik_beda_mozna_usunac(plik_w_bedach, {}))

                # Plik poza Bedy/ lub nieistniejący nigdy nie jest kandydatem do usunięcia
                self.assertFalse(ae.czy_plik_beda_mozna_usunac(plik_zew, {}))
                self.assertFalse(
                    ae.czy_plik_beda_mozna_usunac(os.path.join(katalog_bedow, "brak.mp3"), {})
                )

                # Plik domyślnego beda nigdy nie może zostać usunięty
                self.assertFalse(ae.czy_plik_beda_mozna_usunac(plik_domyslny, {}))

                # Plik wciąż używany przez inny bed nie może zostać usunięty
                bedy_uzywajace = {
                    "Inny": {"plik": "Bedy/stary.mp3", "sufiks": "_INN", "domyslne": False}
                }
                self.assertFalse(ae.czy_plik_beda_mozna_usunac(plik_w_bedach, bedy_uzywajace))

                # Plik wciąż używany w kolejce nie może zostać usunięty
                self.assertFalse(
                    ae.czy_plik_beda_mozna_usunac(
                        plik_w_bedach, {}, sciezki_w_uzyciu=[plik_w_bedach]
                    )
                )

    def test_scalanie_nachodzacych_regionow_beda(self):
        scalone = ae._scal_nachodzace_regiony_beda(
            [
                (100.0, 123.5, 0.80, [(100.0, 10.0, 0.80)]),
                (121.5, 145.0, 0.85, [(121.5, 31.5, 0.85)]),
                (200.0, 220.0, 0.70, [(200.0, 5.0, 0.70)]),
            ]
        )
        self.assertEqual(len(scalone), 2)
        self.assertEqual((scalone[0][0], scalone[0][1]), (100.0, 145.0))
        self.assertAlmostEqual(scalone[0][2], 0.85)
        self.assertEqual((scalone[1][0], scalone[1][1]), (200.0, 220.0))

    @unittest.skipUnless(HAS_DSP, "Test detekcji DSP wymaga zainstalowanych librosa, scipy i soundfile")
    def test_tryb_z_bedem_wykrywa_wejscia_na_glosnym_bedzie_i_przycina_czyste_intro(self):
        import soundfile as sf

        sciezka_beda = ae.sciezka_zapisanego_beda(ae.DOMYSLNE_BEDY, ae.DOMYSLNY_BED)
        sciezka_zlego_beda = ae.sciezka_zapisanego_beda(ae.DOMYSLNE_BEDY, "Pasmo poranne")
        bed_pcm, sr_bed = ae._wczytaj_audio_pcm(sciezka_beda)
        self.assertGreaterEqual(bed_pcm.shape[1], 2)

        # Budujemy syntetyczne 35-sekundowe nagranie stereo na prawdziwym BED Livingroom:
        # 0-7s: czysty instrumentalny bed bez głosu (intro / przypadkowy start)
        # 7-23s: głos prowadzącego w centrum panoramy (Mid, pasmo 400-1800 Hz) na głośnym bedzie
        # 23-35s: cisza (brak beda)
        n_35 = int(35 * sr_bed)
        n_23 = int(23 * sr_bed)
        n_7 = int(7 * sr_bed)
        nagranie = np.zeros((n_35, 2), dtype=np.float32)
        bed_f = bed_pcm[:n_23].astype(np.float32) / 32768.0
        nagranie[:n_23] = bed_f * 0.75

        t = np.arange(n_23 - n_7, dtype=np.float32) / float(sr_bed)
        # Modulowany sygnał w paśmie mowy (400 + 850 + 1350 Hz) wyłącznie w centrum stereo (L == R)
        obwiednia = 0.55 + 0.45 * np.sin(2.0 * np.pi * 3.5 * t)
        glos = obwiednia * (
            0.14 * np.sin(2.0 * np.pi * 420.0 * t)
            + 0.11 * np.sin(2.0 * np.pi * 870.0 * t)
            + 0.08 * np.sin(2.0 * np.pi * 1410.0 * t)
        )
        nagranie[n_7:n_23, 0] += glos
        nagranie[n_7:n_23, 1] += glos
        nagranie = np.clip(nagranie, -0.99, 0.99)

        # Drugie nagranie: 15s samego czystego beda (przypadkowe włączenie beda bez mówienia)
        czysty_bed = np.clip(bed_pcm[: int(15 * sr_bed)].astype(np.float32) / 32768.0, -0.99, 0.99)

        with tempfile.TemporaryDirectory() as td:
            plik_z_glosem = os.path.join(td, "2026.12.10_test_wejscie.wav")
            plik_czysty_bed = os.path.join(td, "2026.12.10_czysty_bed.wav")
            sf.write(plik_z_glosem, nagranie, sr_bed, subtype="PCM_16")
            sf.write(plik_czysty_bed, czysty_bed, sr_bed, subtype="PCM_16")

            silnik = ae.SilnikAudio()
            wzorzec_ok = silnik.pobierz_wzorzec_beda(sciezka_beda, uzyj_side=True)
            wzorzec_zly = silnik.pobierz_wzorzec_beda(sciezka_zlego_beda, uzyj_side=True)

            # Symulacja błędu mono-VAD (inaSpeechSegmenter klasyfikuje głośny bed jako 'music')
            with mock.patch.object(
                silnik, "_segmentuj_z_cech", return_value=[("music", 0.0, 35.0)]
            ):
                wynik_ok, _, wycinki_ok = silnik.przetworz_zestaw_plikow(
                    [plik_z_glosem], wzorzec_ok, prog=0.40, uzyj_side=True, scalaj_przerwy=True
                )

            # 1. Wejście na głośnym bedzie MUSI zostać wykryte i przycięte po czystym 7-sekundowym intro
            self.assertTrue(wynik_ok["fragmenty"], "Pominięto wejście z wyraźnym bedem!")
            self.assertEqual(len(wycinki_ok), 1)
            self.assertGreaterEqual(wycinki_ok[0]["start_sek"], 4.5)
            self.assertLessEqual(wycinki_ok[0]["start_sek"], 9.0)
            self.assertGreaterEqual(wycinki_ok[0]["dlugosc_sek"], 12.0)
            self.assertLessEqual(wycinki_ok[0]["dlugosc_sek"], 18.5)

            # 2. Sam czysty bed bez głosu prowadzącego (przypadkowe puszczenie) musi zostać odrzucony
            wynik_czysty, _, wycinki_czysty = silnik.przetworz_zestaw_plikow(
                [plik_czysty_bed], wzorzec_ok, prog=0.40, uzyj_side=True, scalaj_przerwy=True
            )
            self.assertEqual(wynik_czysty["fragmenty"], [])
            self.assertEqual(wycinki_czysty, [])

            # 3. Niepasujący bed nie może wyprodukować fałszywych wejść
            wynik_zly, _, _ = silnik.przetworz_zestaw_plikow(
                [plik_z_glosem], wzorzec_zly, prog=0.40, uzyj_side=True, scalaj_przerwy=True
            )
            self.assertEqual(wynik_zly["fragmenty"], [])

            # 4. Czysta cisza w _oblicz_profil_ms_mowy nie daje fałszywego stosunku 1.0
            cisza = np.zeros(ae.SR * 2, dtype=np.float32)
            profil_ciszy = ae._oblicz_profil_ms_mowy(cisza, cisza, sr=ae.SR)
            self.assertTrue(np.all(profil_ciszy == 0.0))


if __name__ == "__main__":
    unittest.main()
