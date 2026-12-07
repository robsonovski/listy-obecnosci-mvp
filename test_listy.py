"""Samokontrola: .venv/bin/python test_listy.py  (dane testowe, nic nie trafia do wyniki/)."""
import tempfile
from pathlib import Path

import numpy as np

import listy
from symuluj_skan import symuluj

KOD = "TEST-2026-12-10"
for f in listy.SZKOLENIA.glob(f"{KOD}.*"):  # pozostałość po przerwanym teście
    f.unlink()
listy.generuj_liste(KOD, "Test", "2026-12-01", "Prowadzący Testowy", "Zakład Produkcyjny 1")  # data przeszła

# 1. Podpisy: 5 losowych „zdjęć”, zawsze dokładnie te same wiersze co narysowane.
for seed in range(5):
    rng = np.random.default_rng(seed)
    podp = sorted(rng.choice(17, size=8, replace=False).tolist())
    reszta = [i for i in range(17) if i not in podp]
    szk, w, _ = listy.przetworz(symuluj(KOD, podp, kropki=reszta[:2], seed=seed))
    wykryte = [r["wiersz"] - 1 for r in w if r["podpis"] == "tak"]
    assert wykryte == podp, (seed, wykryte, podp)
    assert not [r for r in w if r["podpis"] == "niepewny"], seed  # kropka długopisu to nie podpis
    tak = [r["tusz_%"] for r in w if r["podpis"] == "tak"]
    nie = [r["tusz_%"] for r in w if r["podpis"] == "nie"]
    print(f"seed {seed}: podpisy {min(tak):.2f}–{max(tak):.2f}% tuszu, puste ≤ {max(nie):.2f}%")

# 2. Dopisany ręcznie: zawsze do decyzji człowieka.
szk, w, _ = listy.przetworz(symuluj(KOD, [0], dopisani=[(18, "Jan Obcy", "1025")]))
dop = [r for r in w if r["typ"] == "dopisany ręcznie"]
assert len(dop) == 1 and dop[0]["decyzja"] == "?", dop

# 2b. Sam podpis w pustym wierszu: do decyzji człowieka, bez śmieci z OCR w miejscu nazwiska.
_, w, _ = listy.przetworz(symuluj(KOD, [0, 19]))
sam = [r for r in w if r["wiersz"] == 20]
assert len(sam) == 1 and sam[0]["osoba"] == "" and sam[0]["decyzja"] == "?" and "sam podpis" in sam[0]["uwagi"], sam

# 3. Walidacja: niezdecydowane, nieznany nr, zwolniony, duplikat, bez podpisu, już zaimportowany.
def r(nr, decyzja="obecny", podpis="tak", wiersz=1, typ="dopisany ręcznie", osoba=None):
    p = listy.pracownicy().get(nr)
    osoba = osoba or (f'{p["imie"]} {p["nazwisko"]}' if p else nr)
    return {"wiersz": wiersz, "osoba": osoba, "id": nr, "decyzja": decyzja, "podpis": podpis, "typ": typ}

with tempfile.TemporaryDirectory() as t:
    listy.REJESTR = Path(t) / "rejestr.csv"
    _, b = listy.waliduj(szk, [r("1001", decyzja="?")]); assert "nie wiadomo" in b[0]
    _, b = listy.waliduj(szk, [r("1001", decyzja="")]); assert "nie wiadomo" in b[0]   # wyczyszczona komórka
    _, b = listy.waliduj(szk, [r("1001", podpis="")]); assert "bez podpisu" in b[0]
    _, b = listy.waliduj(szk, [r("1018", wiersz=1, typ="z wydruku")]); assert "zmieniony" in b[0]
    imp, b = listy.waliduj(szk, [r(szk["osoby"][0], wiersz=1, typ="z wydruku")]); assert b == [] and len(imp) == 1
    _, b = listy.waliduj(szk, [r("9999")]); assert "nie istnieje" in b[0]
    _, b = listy.waliduj(szk, [r("")]); assert "brak numeru" in b[0], b
    # prawdziwe zdjęcie: „MARIA SOLSKA 1020”, a 1020 to w kadrach Łukasz Wieczorek -> blokada
    _, b = listy.waliduj(szk, [r("1020", osoba="Marua SOLSKA")]); assert "w kadrach Łukasz Wieczorek" in b[0], b
    imp, b = listy.waliduj(szk, [r("1020", osoba="WIECZOREK ŁUKASZ")]); assert b == [] and len(imp) == 1, b
    imp, b = listy.waliduj(szk, [r("1006", osoba="MAGDALENA ZIELINSKA")]); assert b == [], b  # OCR bez ogonków
    _, b = listy.waliduj(szk, [r("1005")]); assert "nie ma aktywnego zatrudnienia" in b[0]
    _, b = listy.waliduj(szk, [r("1001"), r("1001", wiersz=2)]); assert "drugi raz" in b[0]
    _, b = listy.waliduj(szk, [r("1001", podpis="nie")]); assert "bez podpisu" in b[0]
    imp, b = listy.waliduj(szk, [r("1001"), r("1002", decyzja="nieobecny", podpis="nie")])
    assert b == [] and [x["id_pracownika"] for x in imp] == ["1001"]
    listy.WYNIKI = Path(t)
    _, b = listy.waliduj({**szk, "data": "2099-01-01"}, [r("1001")]); assert "jeszcze się nie odbyło" in b[0]
    wiersze = [r("1001"), r("1002", decyzja="nieobecny", podpis="nie", wiersz=2), {**r("=HYPERLINK(1)", wiersz=3), "decyzja": "nieobecny"}]
    a = listy.zapisz_import(szk, imp, wiersze=wiersze)
    prot = listy.protokol(a).read_text(encoding="utf-8-sig").splitlines()
    assert len(prot) == 4 and ";nieobecny;" in prot[2], prot  # nieobecni są w protokole
    assert ";'=HYPERLINK(1);" in prot[3], prot[3]  # bez formuł z ręcznie wpisanych komórek
    assert "1002" not in a.read_text(encoding="utf-8-sig")  # ale nie w imporcie
    _, b = listy.waliduj(szk, [r("1001")]); assert "już w imporcie" in b[0] and len(b) == 1
    try:
        listy.zapisz_import(szk, imp); raise AssertionError("podwójny import przeszedł")
    except ValueError as e:
        assert "Już zaimportowani" in str(e)
    import time; time.sleep(1.1)
    b2 = listy.zapisz_import(szk, [{**imp[0], "id_pracownika": "1002"}])
    assert a != b2 and a.exists()  # drugi import nie nadpisał pierwszego

# 3a. Podpowiedzi z kadr dla pisma drukowanymi literami (OCR zwraca WIELKIE litery, kadry „Jan Kowalski”).
kadry = listy.pracownicy()
assert listy.sugestie("MAGDALENA ZIELINSKA", kadry)[0] == "1006 Magdalena Zielińska"
assert listy.sugestie("ZBIGNIEW UL R BU", kadry) == [] and listy.sugestie("", kadry) == []

# 3b. Wejście: kod, ponowne generowanie, formuły, złe daty w eksporcie kadr, osoba usunięta z kadr.
for zly in ["../../etc/x", "a b", ""]:
    try:
        listy.generuj_liste(zly, "T", "2026-12-10", "P", "Zakład Produkcyjny 1"); raise AssertionError(zly)
    except ValueError as e:
        assert "Kod szkolenia" in str(e)
for args in [(KOD, "T", "2026-12-10", "P"), ("NOWY-1", "=HYPERLINK(1)", "2026-12-10", "P")]:
    try:
        listy.generuj_liste(*args, "Zakład Produkcyjny 1"); raise AssertionError(args)
    except ValueError as e:
        assert "już istnieje" in str(e) or "formuły" in str(e)
assert not (listy.SZKOLENIA / "NOWY-1.json").exists()
stare = listy.pracownicy
listy.pracownicy = lambda: {k: v for k, v in stare().items() if k != szk["osoby"][0]}
_, w, _ = listy.przetworz(symuluj(KOD, [0]))
assert w[0]["osoba"] == "(brak w kadrach)"
_, b = listy.waliduj(szk, w[:1]); assert "nie istnieje" in b[0]
listy.pracownicy = stare
with tempfile.TemporaryDirectory() as t:
    listy.DANE = Path(t)
    (Path(t) / "pracownicy.csv").write_text("id;imie;nazwisko;zaklad;data_zatrudnienia;data_zwolnienia\n"
                                            "1;A;B;Z;01.03.2020;\n", encoding="utf-8")
    try:
        listy.pracownicy(); raise AssertionError("zła data przeszła")
    except ValueError as e:
        assert "RRRR-MM-DD" in str(e)

# 3c. Skan listy, której panel nie zna (np. dane usunięte przy przebudowie) -> czytelny komunikat, nie ścieżka pliku.
obcy = symuluj(KOD, [0])
(listy.SZKOLENIA / f"{KOD}.json").rename(listy.SZKOLENIA / f"{KOD}.bak")
try:
    listy.przetworz(obcy); raise AssertionError("brak błędu")
except ValueError as e:
    assert "nie zna listy" in str(e), e
finally:
    (listy.SZKOLENIA / f"{KOD}.bak").rename(listy.SZKOLENIA / f"{KOD}.json")

# 3d. Układ: między tabelą a dolnymi znacznikami musi zostać biały margines, inaczej linie zlewają się ze znacznikiem.
assert listy.wiersz_y(listy.N_WIERSZY) <= listy.H - listy.M - listy.MARKER - 15, listy.wiersz_y(listy.N_WIERSZY)

# 4. Zdjęcie bez całej kartki -> czytelny komunikat.
try:
    listy.przetworz(np.full((800, 600, 3), 200, np.uint8)); raise AssertionError("brak błędu")
except ValueError as e:
    assert "rogów kartki" in str(e)

for f in listy.SZKOLENIA.glob(f"{KOD}.*"):
    f.unlink()
print("OK")
