"""Listy obecności ze szkoleń: wydruk listy -> skan -> podpisy -> walidacja -> plik importu."""
import csv, json, re, subprocess, tempfile, difflib, unicodedata
from datetime import date, datetime
from pathlib import Path

import cv2
import numpy as np
import qrcode
from PIL import Image
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

KAT = Path(__file__).parent
DANE, SZKOLENIA, WYNIKI = KAT / "dane", KAT / "dane" / "szkolenia", KAT / "wyniki"
REJESTR = WYNIKI / "zaimportowane.csv"  # co już poszło do importu (ochrona przed duplikatami); obok plików importu

# Układ strony A4 w punktach, początek w lewym górnym rogu (y w dół).
W, H = 595.28, 841.89
M, MARKER = 24, 36                     # margines i bok znacznika ArUco
QR_X, QR_Y, QR = W - 150, 66, 84
# 21 wierszy: przy 22 dół tabeli (787 pt) wchodził w dolne znaczniki (od 781,9 pt), linie zlewały się z ich ramką
# i detektor ich nie widział. Położenie wierszy bez zmian, więc stare wydruki dalej się czytają.
TAB_Y, ROW_H, N_WIERSZY, PUSTE = 195, 26, 21, 3
KOL = {"lp": (40, 70), "nazwisko": (70, 290), "id": (290, 370), "podpis": (370, 555)}
SKALA = 2                              # px na punkt po wyprostowaniu skanu
PROG_BRAK, PROG_PODPIS = 0.006, 0.02   # udział tuszu w kratce (skalibrowane w test_listy.py)

ARUCO = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
ROGI = [(M, M), (W - M - MARKER, M), (W - M - MARKER, H - M - MARKER), (M, H - M - MARKER)]

pdfmetrics.registerFont(TTFont("DV", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DVB", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))


# ---------- dane ----------
def pracownicy():
    with open(DANE / "pracownicy.csv", encoding="utf-8") as f:
        osoby = {r["id"]: r for r in csv.DictReader(f, delimiter=";")}
    for p in osoby.values():
        for k in ("data_zatrudnienia", "data_zwolnienia"):
            try:
                p[k] and date.fromisoformat(p[k])
            except ValueError:
                raise ValueError(f'pracownicy.csv, nr {p["id"]}: data „{p[k]}” nie jest w formacie RRRR-MM-DD')
    return osoby


def aktywny(p, dzien):
    return p["data_zatrudnienia"] <= dzien and (not p["data_zwolnienia"] or p["data_zwolnienia"] >= dzien)


def sprawdz_kod(kod):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", kod or ""):
        raise ValueError(f"Kod szkolenia „{kod}”: dozwolone litery, cyfry, - i _ (maks. 40).")
    return kod


def wiersz_y(i):
    return TAB_Y + 20 + i * ROW_H


# ---------- 1. wydruk listy ----------
def generuj_liste(kod, nazwa, dzien, prowadzacy, zaklad):
    """Tworzy dane/szkolenia/<kod>.json i .pdf; na liście tylko aktywni pracownicy zakładu."""
    sprawdz_kod(kod)
    if (SZKOLENIA / f"{kod}.json").exists():
        # wydrukowane kartki wskazują wiersze po kolejności, nowa lista przypisałaby podpisy innym osobom
        raise ValueError(f"Lista {kod} już istnieje. Użyj nowego kodu albo pobierz istniejący PDF.")
    if any(str(v).startswith(("=", "+", "-", "@")) for v in (nazwa, prowadzacy)):
        raise ValueError("Nazwa szkolenia i prowadzący nie mogą zaczynać się od = + - @ (formuły w Excelu).")
    osoby = [p for p in pracownicy().values() if p["zaklad"] == zaklad and aktywny(p, dzien)]
    if len(osoby) > N_WIERSZY - PUSTE:
        # shortcut: jedna strona na szkolenie, przy większych grupach dodać numer strony w QR
        raise ValueError(f"Za dużo osób ({len(osoby)}) na jedną stronę, maks. {N_WIERSZY - PUSTE}")
    szk = {"kod": kod, "nazwa": nazwa, "data": dzien, "prowadzacy": prowadzacy, "zaklad": zaklad,
           "osoby": [p["id"] for p in osoby]}
    SZKOLENIA.mkdir(parents=True, exist_ok=True)
    (SZKOLENIA / f"{kod}.json").write_text(json.dumps(szk, ensure_ascii=False, indent=1), encoding="utf-8")

    pdf = SZKOLENIA / f"{kod}.pdf"
    c = canvas.Canvas(str(pdf), pagesize=(W, H))
    rl = lambda y: H - y  # reportlab liczy y od dołu
    for i, (x, y) in enumerate(ROGI):
        img = cv2.aruco.generateImageMarker(ARUCO, i, 200)
        c.drawImage(ImageReader(Image.fromarray(img)), x, rl(y + MARKER), MARKER, MARKER)
    c.drawImage(ImageReader(qrcode.make(f"SZK:{kod}").get_image()), QR_X, rl(QR_Y + QR), QR, QR)

    c.setFont("DVB", 15); c.drawString(75, rl(50), "LISTA OBECNOŚCI")
    c.setFont("DV", 10)
    for k, t in enumerate([f"Szkolenie: {nazwa}", f"Kod: {kod}    Data: {dzien}",
                           f"Prowadzący: {prowadzacy}", f"Lokalizacja: {zaklad}"]):
        c.drawString(75, rl(78 + k * 17), t)
    c.setFont("DV", 8)
    c.drawString(75, rl(160), "Podpisz się w kratce przy swoim nazwisku. Jeśli Cię nie ma na liście,")
    c.drawString(75, rl(171), "wpisz drukowanymi literami imię, nazwisko i numer pracownika w pustym wierszu.")

    c.setFont("DVB", 9)
    for k, t in [("lp", "Lp."), ("nazwisko", "Imię i nazwisko"), ("id", "Nr prac."), ("podpis", "Podpis")]:
        c.drawString(KOL[k][0] + 4, rl(TAB_Y + 14), t)
    c.setFont("DV", 10)
    for i in range(N_WIERSZY):
        y = wiersz_y(i)
        c.drawString(KOL["lp"][0] + 6, rl(y + 17), str(i + 1))
        if i < len(osoby):
            p = osoby[i]
            c.drawString(KOL["nazwisko"][0] + 4, rl(y + 17), f'{p["imie"]} {p["nazwisko"]}')
            c.drawString(KOL["id"][0] + 4, rl(y + 17), p["id"])
    c.setLineWidth(0.6)
    xs = [KOL["lp"][0]] + [v[1] for v in KOL.values()]
    dol = wiersz_y(N_WIERSZY)
    for x in xs:
        c.line(x, rl(TAB_Y), x, rl(dol))
    for y in [TAB_Y] + [wiersz_y(i) for i in range(N_WIERSZY + 1)]:
        c.line(xs[0], rl(y), xs[-1], rl(y))
    c.save()
    return pdf


# ---------- 2. skan -> wyprostowana strona ----------
def wyprostuj(obraz_bgr):
    """Znajduje 4 znaczniki w rogach i prostuje zdjęcie do układu strony."""
    szary = cv2.cvtColor(obraz_bgr, cv2.COLOR_BGR2GRAY)
    znalezione = {}
    # druga próba z wyrównanym kontrastem: cień albo linia dotykająca znacznika (stare wydruki z 22 wierszami)
    for obraz in (szary, cv2.createCLAHE(2.0, (8, 8)).apply(szary)):
        rogi, ids, _ = cv2.aruco.ArucoDetector(ARUCO).detectMarkers(obraz)
        znalezione = {**({} if ids is None else {int(i): r[0] for i, r in zip(ids.ravel(), rogi)}), **znalezione}
        if all(i in znalezione for i in range(4)):
            break
    if not all(i in znalezione for i in range(4)):
        brak = [i for i in range(4) if i not in znalezione]
        raise ValueError(f"Nie widać rogów kartki (brak znaczników {brak}). Zrób zdjęcie całej strony.")
    src = np.float32([znalezione[i][i] for i in range(4)])  # zewnętrzny róg każdego znacznika
    dst = np.float32([(M, M), (W - M, M), (W - M, H - M), (M, H - M)]) * SKALA
    T = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(obraz_bgr, T, (int(W * SKALA), int(H * SKALA)), borderValue=(255, 255, 255))


def czytaj_kod(strona):
    tekst, _, _ = cv2.QRCodeDetector().detectAndDecode(strona)
    if not tekst.startswith("SZK:"):
        raise ValueError("Nie udało się odczytać kodu QR szkolenia.")
    return sprawdz_kod(tekst[4:])


def _kratka(binarna, i, kol):
    x0, x1 = KOL[kol]
    y0 = wiersz_y(i)
    m = 5  # pomijamy linie tabeli
    return binarna[int((y0 + m) * SKALA):int((y0 + ROW_H - m) * SKALA), int((x0 + m) * SKALA):int((x1 - m) * SKALA)]


def tusz(binarna, i, kol):
    return float((_kratka(binarna, i, kol) > 0).mean())


def ocr(wycinek, cyfry=False):
    """Podpowiedź z tesseracta; pismo odręczne czyta słabo, więc wynik zawsze sprawdza człowiek."""
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        cv2.imwrite(f.name, 255 - wycinek)
        cmd = ["tesseract", f.name, "-", "--psm", "7", "-l", "pol"]
        if cyfry:
            cmd += ["-c", "tessedit_char_whitelist=0123456789"]
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return ""


def _proste(t):
    return unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()  # „SOWĄ” == „sowa”


def pasuje_nazwisko(nazwisko, tekst):
    """Czy nazwisko z kadr jest (z tolerancją na OCR) w tekście z kartki."""
    n = _proste(nazwisko)
    return any(difflib.SequenceMatcher(None, n, s).ratio() >= 0.75 for s in _proste(tekst).split())


def sugestie(tekst, osoby, n=3):
    # kartka prosi o drukowane litery, kadry mają „Jan Kowalski”: porównujemy bez wielkości liter.
    # 0,6: prawdziwe trafienia z OCR mają 0,95-1,0, przypadkowe imiona 0,4-0,5 (zmierzone na danych testowych)
    nazwy = {f'{p["imie"]} {p["nazwisko"]}'.lower(): (i, f'{p["imie"]} {p["nazwisko"]}') for i, p in osoby.items()}
    trafione = difflib.get_close_matches(tekst.lower(), nazwy, n=n, cutoff=0.6) if tekst else []
    return [" ".join(nazwy[t]) for t in trafione]


# ---------- 3. odczyt skanu ----------
def przetworz(obraz_bgr):
    """Zwraca (szkolenie, wiersze, wyprostowana_strona). Wiersz: dict z podpisem i propozycją decyzji."""
    strona = wyprostuj(obraz_bgr)
    kod = czytaj_kod(strona)
    if not (SZKOLENIA / f"{kod}.json").exists():
        raise ValueError(f"panel nie zna listy {kod}. Skan pasuje tylko do list wydrukowanych z tego samego panelu; "
                         "jeśli lista stąd pochodzi, jej dane zostały usunięte.")
    szk = json.loads((SZKOLENIA / f"{kod}.json").read_text(encoding="utf-8"))
    osoby = pracownicy()
    szary = cv2.medianBlur(cv2.cvtColor(strona, cv2.COLOR_BGR2GRAY), 3)
    binarna = cv2.adaptiveThreshold(szary, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15)

    wiersze = []
    for i in range(N_WIERSZY):
        t = tusz(binarna, i, "podpis")
        podpis = "tak" if t >= PROG_PODPIS else "nie" if t < PROG_BRAK else "niepewny"
        w = {"wiersz": i + 1, "tusz_%": round(t * 100, 2), "podpis": podpis, "uwagi": ""}
        if i < len(szk["osoby"]):
            pid = szk["osoby"][i]
            p = osoby.get(pid)
            w.update(typ="z wydruku", id=pid, osoba=f'{p["imie"]} {p["nazwisko"]}' if p else "(brak w kadrach)")
        else:
            ma_nazwisko = tusz(binarna, i, "nazwisko") >= PROG_BRAK
            if not ma_nazwisko and podpis == "nie":
                continue  # pusty wiersz
            # OCR tylko na polach z tuszem: na pustym polu tesseract zgaduje szum („pPoppp[Ź[]”)
            nazwa = ocr(_kratka(binarna, i, "nazwisko")) if ma_nazwisko else ""
            nr = ocr(_kratka(binarna, i, "id"), cyfry=True) if tusz(binarna, i, "id") >= PROG_BRAK else ""
            prop = sugestie(nazwa, osoby)
            uwagi = ("OCR: " + (", ".join(prop) if prop else "brak podpowiedzi") + " (sprawdź!)" if nazwa
                     else "sam podpis, bez nazwiska i numeru: zapytaj prowadzącego, kto to był")
            w.update(typ="dopisany ręcznie", id=nr if nr in osoby else "", osoba=nazwa, uwagi=uwagi)
        # Decyzję o obecności podejmuje system tylko przy jednoznacznym podpisie z wydruku.
        w["decyzja"] = {"tak": "obecny", "nie": "nieobecny"}.get(podpis, "?") if w["typ"] == "z wydruku" else "?"
        wiersze.append(w)
    return szk, wiersze, strona


# ---------- 4. walidacja przed importem ----------
def waliduj(szk, wiersze):
    """Zwraca (do_importu, bledy). Import tylko gdy bledy == []."""
    osoby, bledy, do_importu, widziane, juz_wiersze = pracownicy(), [], [], {}, []  # widziane: numer -> wiersz
    if date.fromisoformat(szk["data"]) > date.today():
        bledy.append(f"Szkolenie ma datę {date.fromisoformat(szk['data']):%d.%m.%Y}, czyli jeszcze się nie odbyło. "
                     "Plik importu zapiszesz od tego dnia: kadry nie przyjmują obecności na szkoleniu z przyszłości.")
    juz = zaimportowane()
    for w in wiersze:
        kto = f'Wiersz {w["wiersz"]} ({w.get("osoba") or "bez nazwiska"})'
        if w.get("decyzja") not in ("obecny", "nieobecny"):  # pusta komórka też = brak decyzji
            bledy.append(f"{kto}: nie wiadomo, czy ta osoba była na szkoleniu (podpis: {w.get('podpis')}). Sprawdź skan i wybierz.")
            continue
        if w["decyzja"] != "obecny":
            continue
        pid = str(w.get("id") or "").strip()
        p = osoby.get(pid)
        wydruk = szk["osoby"][w["wiersz"] - 1] if w.get("typ") == "z wydruku" else None
        if wydruk and pid != wydruk:
            bledy.append(f"{kto}: numer zmieniony z wydrukowanego {wydruk} na „{pid}”. Na wydruku numer jest stały.")
        elif w.get("podpis") not in ("tak", "niepewny", "potwierdzony"):
            bledy.append(f"{kto}: obecność zaznaczona, ale bez podpisu. Potwierdź z prowadzącym "
                         "i zmień podpis na „potwierdzony”.")
        elif not pid:
            bledy.append(f"{kto}: brak numeru pracownika. Wpisz go w tabeli „Wszystkie wiersze”, kolumna „nr prac.”.")
        elif not p:
            bledy.append(f"{kto}: numer pracownika „{pid}” nie istnieje w kadrach.")
        elif w.get("typ") == "dopisany ręcznie" and not pasuje_nazwisko(p["nazwisko"], w.get("osoba") or ""):
            # numer przepisany z kartki może być cudzy: bez tej kontroli szkolenie zaliczyłby ktoś inny
            bledy.append(f"{kto}: numer {pid} to w kadrach {p['imie']} {p['nazwisko']} ({p['zaklad']}), "
                         "a nazwisko z kartki jest inne. Popraw numer albo wpisz w kolumnie „osoba” nazwisko z kadr.")
        elif not aktywny(p, szk["data"]):
            bledy.append(f"{kto}: {p['imie']} {p['nazwisko']} nie ma aktywnego zatrudnienia w dniu szkolenia {szk['data']}.")
        elif pid in widziane:
            bledy.append(f"{kto}: numer {pid} to {p['imie']} {p['nazwisko']}, a ta osoba jest już obecna "
                         f"w wierszu {widziane[pid]} (na liście drugi raz).")
        elif (szk["kod"], pid) in juz:
            juz_wiersze.append(w["wiersz"])  # jedna zbiorcza linia zamiast kilkunastu takich samych
        else:
            widziane[pid] = w["wiersz"]
            do_importu.append({"id_pracownika": pid, "nazwisko": p["nazwisko"], "imie": p["imie"],
                               "kod_szkolenia": szk["kod"], "nazwa_szkolenia": szk["nazwa"],
                               "data_szkolenia": szk["data"], "prowadzacy": szk["prowadzacy"]})
    if juz_wiersze:
        bledy.append(f"Wiersze {', '.join(map(str, juz_wiersze))}: te osoby są już w imporcie szkolenia {szk['kod']} "
                     f"({len(juz_wiersze)}). Lista była już zapisana, drugi import zdublowałby wpisy w kadrach.")
    return do_importu, bledy


def protokol(plik_importu):
    return plik_importu.with_name(plik_importu.name.replace("import_", "protokol_", 1))


def zaimportowane():
    if not REJESTR.exists():
        return set()
    with open(REJESTR, encoding="utf-8") as f:
        return {(r["kod_szkolenia"], r["id_pracownika"]) for r in csv.DictReader(f, delimiter=";")}


def _komorka(v):  # tekst wpisany ręcznie w panelu nie może stać się formułą w Excelu
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v


def zapisz_import(szk, do_importu, strona=None, wiersze=()):
    """Plik importu (tylko obecni) + protokół (wszystkie wiersze) + archiwum skanu + wpis do rejestru.

    Import ma tylko obecnych: wiersz w nim = „odbył szkolenie”. Nieobecni i sposób potwierdzenia
    obecności idą do protokołu, żeby import nie zaliczył szkolenia komuś, kogo nie było."""
    # shortcut: kolumny zgadnięte, układ pliku importu do uzgodnienia z kadrami / formatem enova365
    # shortcut: rejestr w CSV bez blokady, przy kilku równoczesnych użytkownikach -> baza z kluczem unikalnym
    juz = zaimportowane() & {(szk["kod"], r["id_pracownika"]) for r in do_importu}
    if juz:
        raise ValueError(f"Już zaimportowani w tym szkoleniu: {', '.join(sorted(i for _, i in juz))}.")
    kat = WYNIKI / szk["kod"]
    kat.mkdir(parents=True, exist_ok=True)
    znacznik = datetime.now().strftime("%Y%m%d-%H%M%S")  # kolejny import nie nadpisuje poprzedniego ani skanu
    pola = list(do_importu[0]) if do_importu else ["id_pracownika"]
    plik = kat / f'import_{szk["kod"]}_{znacznik}.csv'
    with open(plik, "x", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, pola, delimiter=";"); w.writeheader(); w.writerows(do_importu)
    skan = f"skan_{znacznik}.jpg" if strona is not None else ""
    if skan:
        cv2.imwrite(str(kat / skan), strona)
    if wiersze:
        kol = ["wiersz", "typ", "osoba", "id", "podpis", "decyzja", "tusz_%"]
        with open(protokol(plik), "x", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["kod_szkolenia", "data_szkolenia", *kol, "plik_skanu"])
            w.writerows([[szk["kod"], szk["data"], *(_komorka(r.get(k, "")) for k in kol), skan] for r in wiersze])
    nowy = not REJESTR.exists()
    with open(REJESTR, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if nowy:
            w.writerow(["kod_szkolenia", "id_pracownika", "data_importu"])
        w.writerows([[szk["kod"], r["id_pracownika"], str(date.today())] for r in do_importu])
    return plik
