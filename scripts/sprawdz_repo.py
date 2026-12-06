"""Szybka weryfikacja mechanicznych reguł repozytorium (stdlib, < 1 s).

Uruchamiana lokalnie w hooku pre-commit oraz w GitHub Actions CI.
"""

import ast
import os
import py_compile
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

KATALOG_REPO = Path(__file__).resolve().parent.parent
KATALOGI_POMIJANE = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "build",
    "dist",
    "release",
    "nagrania",
    "Podcasty",
    "Bedy",
    "wyniki",
    "_update_staging",
}
MODULY_BEZ_PRINT = {
    "aktualizator.py",
    "audio_engine.py",
    "ui_widgets.py",
    "Ekstraktor_podcastow.py",
}
ZAKAZANE_PAUZY = {
    "\u2013": "półpauza (U+2013)",
    "\u2014": "pauza (U+2014)",
}


def zbierz_pliki(rozszerzenia):
    wynik = []
    for korzen, podkatalogi, pliki in os.walk(KATALOG_REPO):
        podkatalogi[:] = sorted(d for d in podkatalogi if d not in KATALOGI_POMIJANE)
        for nazwa in sorted(pliki):
            sciezka = Path(korzen) / nazwa
            if sciezka.suffix.lower() in rozszerzenia:
                wynik.append(sciezka)
    return wynik


def sprawdz_kompilacje(pliki_py):
    bledy = []
    for sciezka in pliki_py:
        try:
            py_compile.compile(str(sciezka), doraise=True)
        except py_compile.PyCompileError as exc:
            bledy.append(f"[składnia] {sciezka.relative_to(KATALOG_REPO)}: {exc.msg}")
    return bledy


def sprawdz_typografie(pliki_tekstowe):
    bledy = []
    for sciezka in pliki_tekstowe:
        tresc = sciezka.read_text(encoding="utf-8")
        for nr_linii, linia in enumerate(tresc.splitlines(), start=1):
            for znak, nazwa in ZAKAZANE_PAUZY.items():
                if znak in linia:
                    rel = sciezka.relative_to(KATALOG_REPO).as_posix()
                    bledy.append(f"[typografia] {rel}:{nr_linii}: znaleziono {nazwa}; użyj zwykłego '-'")
    return bledy


def sprawdz_brak_print(pliki_py):
    bledy = []
    for sciezka in pliki_py:
        rel = sciezka.relative_to(KATALOG_REPO).as_posix()
        if rel not in MODULY_BEZ_PRINT:
            continue
        drzewo = ast.parse(sciezka.read_text(encoding="utf-8"), filename=rel)
        for wezel in ast.walk(drzewo):
            if (
                isinstance(wezel, ast.Call)
                and isinstance(wezel.func, ast.Name)
                and wezel.func.id == "print"
            ):
                bledy.append(f"[print] {rel}:{wezel.lineno}: usuń wywołanie print() z modułu aplikacji")
    return bledy


def main():
    pliki_py = zbierz_pliki({".py"})
    pliki_tekstowe = zbierz_pliki({".py", ".md"})

    bledy = []
    bledy.extend(sprawdz_kompilacje(pliki_py))
    bledy.extend(sprawdz_typografie(pliki_tekstowe))
    bledy.extend(sprawdz_brak_print(pliki_py))

    if bledy:
        sys.stderr.write("Weryfikacja repozytorium wykryła problemy:\n")
        for blad in bledy:
            sys.stderr.write(f"  - {blad}\n")
        return 1

    sys.stdout.write(
        f"OK: zweryfikowano {len(pliki_py)} plików .py i {len(pliki_tekstowe)} plików .py/.md.\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
