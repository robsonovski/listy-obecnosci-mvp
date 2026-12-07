"""Panel: .venv/bin/streamlit run app.py"""
import datetime as dt
from html import escape

import io
import threading

import cv2
import numpy as np
import pandas as pd
import pillow_heif
import streamlit as st
from PIL import Image

import listy
from symuluj_skan import symuluj

st.set_page_config(page_title="Listy obecności → import", page_icon=":material/fact_check:", layout="wide")

# Kierunek „kartka na biurku”: chłodny blat, białe karty, granat długopisu. Kolory statusów zawsze z tekstem.
st.html("""<style>
:root{--ink:#0B1F3A;--ink2:#1E3A8A;--accent:#2563EB;--bg:#EAEFF6;--card:#FFFFFF;--line:#D6DEEA;
--txt:#0F172A;--muted:#475569;--neu:#334155;--r:14px;
--sh:0 1px 2px rgba(15,23,42,.06),0 10px 28px rgba(15,23,42,.07)}
.stApp{background:radial-gradient(1200px 500px at 85% -10%,#DCE6F5 0%,transparent 60%),var(--bg)}
[data-testid="stHeader"]{background:transparent}
[data-testid="stDecoration"]{display:none}
.block-container{padding-top:1.6rem;max-width:1320px}
.hero{background:linear-gradient(135deg,var(--ink) 0%,var(--ink2) 70%,#2B4BB0 100%);color:#F8FAFC;
 border-radius:20px;padding:28px 32px;box-shadow:var(--sh);position:relative;overflow:hidden}
.hero:after{content:"";position:absolute;right:-60px;top:-60px;width:260px;height:260px;border-radius:50%;
 background:rgba(255,255,255,.06)}
.hero .eyebrow{font-size:.75rem;letter-spacing:.12em;text-transform:uppercase;color:#BFDBFE;font-weight:600}
.hero h1{color:#fff;font-size:2rem;line-height:1.2;margin:.35rem 0 .4rem;padding:0}
.hero p{color:#DBEAFE;margin:0;max-width:760px;line-height:1.55}
.steps{display:flex;gap:10px;flex-wrap:wrap;margin-top:18px}
.step{display:flex;align-items:center;gap:10px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.18);
 border-radius:999px;padding:6px 14px 6px 6px;font-size:.9rem;color:#F1F5F9}
.step b{display:inline-grid;place-items:center;width:26px;height:26px;border-radius:50%;background:#fff;color:var(--ink2)}
[role="tablist"]{gap:6px;background:var(--card);padding:6px;border-radius:12px;box-shadow:var(--sh);width:fit-content}
[role="tablist"] > :not([role="tab"]){display:none}
[data-testid="stTab"]{border-radius:9px;padding:8px 16px;height:auto}
[data-testid="stTab"][aria-selected="true"]{background:var(--ink2)}
[data-testid="stTab"][aria-selected="true"] p{color:#fff}
[class*="st-key-karta"]{background:var(--card);border-color:var(--line)!important;border-radius:var(--r);box-shadow:var(--sh);padding:20px 22px}
.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:2px 0 6px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;border-left:5px solid var(--c)}
.kpi .l{font-size:.8rem;color:var(--muted);font-weight:600}
.kpi .v{font-size:1.9rem;font-weight:700;color:var(--txt);line-height:1.1}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:4px 0 10px}
.chip{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:3px 12px;font-size:.85rem;color:var(--neu)}
.title{font-size:1.45rem;font-weight:700;color:var(--txt);margin:6px 0 0}
.empty h3{margin:0 0 .4rem;color:var(--txt)} .empty ol{color:var(--muted);margin:.2rem 0 0;padding-left:1.2rem;line-height:1.7}
.hint{color:var(--muted);font-size:.9rem;line-height:1.55}
[data-testid="stFileUploaderDropzone"]{background:#F8FAFD;border:2px dashed #9DB4DA;border-radius:12px}
[data-testid="stBaseButton-primary"]{box-shadow:0 6px 16px rgba(37,99,235,.28)}
[data-testid="stImageCaption"]{color:var(--muted)}
@media (max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.hero h1{font-size:1.5rem}}
</style>""")

st.html("""<div class="hero"><div class="eyebrow">Prototyp · dane testowe</div>
<h1>Listy obecności ze szkoleń → import do kadr</h1>
<p>Lista drukowana z danych kadrowych, skan sprawdza tylko podpisy w kratkach, wątpliwe wiersze zatwierdza
człowiek, a import powstaje dopiero po walidacji.</p>
<div class="steps"><span class="step"><b>1</b>Wydruk z kadr</span><span class="step"><b>2</b>Zdjęcie kartki</span>
<span class="step"><b>3</b>Sprawdzenie i import</span></div></div>""")


def kpi(etykieta, wartosc, kolor):
    return f'<div class="kpi" style="--c:{kolor}"><div class="l">{etykieta}</div><div class="v">{wartosc}</div></div>'


pillow_heif.register_heif_opener()  # zdjęcia HEIC z iPhone'ów i części Androidów
MAKS_PIKSELI = 60_000_000  # jak OPENCV_IO_MAX_IMAGE_PIXELS w Dockerfile


def dekoduj(dane):
    try:
        img = cv2.imdecode(np.frombuffer(dane, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:  # ponad limit OPENCV_IO_MAX_IMAGE_PIXELS (Dockerfile) albo uszkodzony plik
        return None
    if img is not None:
        return img
    try:  # OpenCV nie czyta HEIC
        im = Image.open(io.BytesIO(dane))
        if im.width * im.height > MAKS_PIKSELI:
            return None
        return cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2BGR)
    except Exception:  # dowolny nieobrazek lub uszkodzony plik = komunikat dla użytkownika, nie wyjątek
        return None


INSTRUKCJA = """
**Krok po kroku**
1. Kliknij **„Wypróbuj na przykładowym zdjęciu”** albo wgraj zdjęcie całej listy wydrukowanej w zakładce
   „1 · Wydruk listy”. Na zdjęciu muszą być widoczne 4 czarne kwadraty w rogach kartki.
2. Podpisy przy nazwiskach z wydruku panel odczytuje sam. Osoby **dopisane ręcznie** zawsze trafiają do sekcji
   „Do sprawdzenia przez człowieka”: porównaj wycinek z kartki i kliknij **„Obecny”** albo **„Nieobecny”**.
3. Przy osobie dopisanej i obecnej wpisz numer pracownika w tabeli „Wszystkie wiersze”, w kolumnie **„nr prac.”**.
   Nazwisko w kolumnie „osoba” musi pasować do osoby o tym numerze w kadrach.
4. Gdy nie ma błędów, pojawi się przycisk **„Zapisz plik importu”**. Po zapisie pobierzesz dwa pliki:
   **CSV do importu** (tylko obecni) i **protokół** (wszystkie wiersze, także nieobecni).

**Zapisu nie będzie, dopóki:**
- data szkolenia jest w przyszłości: listę można wydrukować i zeskanować wcześniej, a import zapisać od dnia szkolenia;
- przy którymś wierszu nie wybrano „Obecny” albo „Nieobecny”;
- osoba oznaczona jako obecna nie ma podpisu: po rozmowie z prowadzącym zmień „podpis” na „potwierdzony”;
- numer pracownika jest pusty, nie ma go w kadrach, należy do kogoś o innym nazwisku
  albo do osoby bez zatrudnienia w dniu szkolenia;
- ta sama osoba jest na liście dwa razy;
- obecność z tej listy jest już zapisana w imporcie: drugi zapis zdublowałby wpisy w kadrach.

Każdy powód pokazuje się w czerwonej ramce z numerem wiersza i tym, co poprawić.

**Przykład w minutę:** „Wypróbuj” → przy wierszu 19 kliknij „Obecny” → walidacja wykryje, że to ta sama
osoba co w wierszu 5 → kliknij „Nieobecny” → „Zapisz plik importu”.
"""


@st.cache_resource
def kolejka():
    # jeden ciężki obraz naraz na cały serwer: 3 zdjęcia HEIC + 3 przykłady równocześnie przekroczyły 1 GB (OOM kill)
    return threading.Lock()


def wczytaj(img, zrodlo):
    try:
        if img is None:
            raise ValueError("plik nie jest obrazem, jest uszkodzony albo ma za dużo pikseli (maks. ok. 60 Mpx).")
        with st.spinner("Odczytuję skan i podpisy…"):
            st.session_state.update(zrodlo=zrodlo, wynik=listy.przetworz(img), zapisany=None)
    except (ValueError, FileNotFoundError) as e:
        st.session_state.update(zrodlo=zrodlo, wynik=None)
        st.error(f"Nie da się odczytać listy: {e}")


def ustaw(rows, i, decyzja):
    rows[i]["decyzja"] = decyzja  # nowe dane = nowa tabela, więc wcześniejsze edycje są już w rows
    szk, _, strona = st.session_state["wynik"]
    st.session_state["wynik"] = (szk, rows, strona)


def demo():
    # shortcut: każde demo tworzy nową listę w dane/szkolenia (~50 KB), sprzątać ręcznie przy długim działaniu
    kod = f"DEMO-{dt.datetime.now():%Y%m%d-%H%M%S-%f}"  # panel publiczny: dwie osoby w tej samej sekundzie
    with st.spinner("Przygotowuję przykład…"), kolejka():
        listy.generuj_liste(kod, "Szkolenie okresowe BHP", str(dt.date.today()), "Jan Testowy", "Zakład Produkcyjny 1")
        wczytaj(symuluj(kod, podpisani=[0, 1, 2, 4, 5, 7, 8, 9, 11], kropki=[3],
                        dopisani=[(18, "Marta Zielińska", "1006")]), kod)


kadry = listy.pracownicy()
zaklady = sorted({p["zaklad"] for p in kadry.values()})
st.write("")
ZAKLADKI = ["1 · Wydruk listy", "2 · Skan → sprawdzenie → import"]
t1, t2 = st.tabs(ZAKLADKI, default=ZAKLADKI[1])  # odwiedzający od razu widzi przykład

with t1:
    lewa, prawa = st.columns([3, 2], gap="large")
    with lewa.container(border=True, key="karta_form"):
        st.markdown("#### Nowa lista obecności")
        with st.form("lista", border=False):
            nazwa = st.text_input("Szkolenie", "Szkolenie okresowe BHP")
            a, b = st.columns(2)
            dzien = a.date_input("Data", dt.date.today(), format="DD.MM.YYYY",
                                 help="Wydruk działa z każdą datą, ale plik importu zapiszesz dopiero od dnia szkolenia.")
            prow = b.text_input("Prowadzący", "Jan Testowy")
            zaklad = st.selectbox("Lokalizacja", zaklady)
            kod = st.text_input("Kod szkolenia", f"BHP-{dt.datetime.now():%Y%m%d-%H%M%S}",
                                help="Litery, cyfry, - i _. Kod trafia do kodu QR na kartce.")
            ok = st.form_submit_button("Generuj listę PDF", type="primary", width="stretch")
        if ok:
            try:
                pdf = listy.generuj_liste(kod, nazwa, str(dzien), prow, zaklad)
                st.success(f"Lista gotowa: {pdf.name}")
                if dzien > dt.date.today():
                    st.info(f"Szkolenie jest {dzien:%d.%m.%Y}. Listę możesz wydrukować i zeskanować już teraz, "
                            "ale plik importu zapiszesz dopiero od tego dnia.", icon=":material/event:")
                st.download_button("Pobierz PDF do druku", pdf.read_bytes(), pdf.name, "application/pdf",
                                   type="primary", icon=":material/download:")
                st.session_state["ostatni_kod"] = kod
            except ValueError as e:
                st.error(str(e))
        kod_demo = st.session_state.get("ostatni_kod")
        if kod_demo and st.button("Zrób przykładowe „zdjęcie” tej listy", icon=":material/photo_camera:"):
            with kolejka():
                img = symuluj(kod_demo, podpisani=[0, 1, 2, 4, 5, 7, 8, 9, 11], kropki=[3],
                              dopisani=[(18, "Marta Zielińska", "1006")])
            st.download_button("Pobierz zdjęcie testowe", cv2.imencode(".jpg", img)[1].tobytes(),
                               f"skan_{kod_demo}.jpg", "image/jpeg", icon=":material/download:")
    with prawa.container(border=True, key="karta_info"):
        st.markdown("#### Co jest na kartce")
        st.html("""<div class="hint"><ul style="padding-left:1.1rem;margin:0;line-height:1.8">
<li>aktywni pracownicy lokalizacji w dniu szkolenia, z numerem z kadr,</li>
<li>kratka na podpis przy każdym nazwisku,</li>
<li>3 puste wiersze dla osób spoza listy,</li>
<li>kod QR szkolenia i 4 znaczniki w rogach, dzięki którym krzywe zdjęcie z telefonu da się wyprostować.</li>
</ul><p style="margin:.8rem 0 0">Raz wydrukowanej listy nie da się wygenerować ponownie pod tym samym kodem:
podpisy są przypisane do wierszy.</p></div>""")

with t2:
    plik = st.file_uploader("Zdjęcie lub skan listy", type=["jpg", "jpeg", "png", "heic", "heif"],
                            key=f'skan_{st.session_state.get("nr_listy", 0)}',
                            help="Cała kartka, 4 czarne kwadraty w rogach muszą być widoczne.")
    st.caption("Prototyp na danych testowych: nie wgrywaj zdjęć prawdziwych list z nazwiskami.")
    if plik and st.session_state.get("zrodlo") != plik.file_id:
        with st.spinner("Odczytuję skan i podpisy…"), kolejka():
            wczytaj(dekoduj(plik.getvalue()), plik.file_id)

    if not st.session_state.get("wynik"):
        a, b = st.columns(2, gap="large")
        with b.container(border=True, key="karta_jak"):
            st.markdown("#### Instrukcja")
            st.markdown(INSTRUKCJA)
        with a.container(border=True, key="karta_demo"):  # pierwsza: na telefonie widać ją bez przewijania
            st.html("""<div class="empty"><h3>Nie masz zdjęcia pod ręką?</h3>
<p class="hint">Przykład: 9 podpisów, ślad długopisu, który nie jest podpisem, i osoba dopisana ręcznie
z numerem, który już jest na liście. Oznacz ją jako obecną i zobacz, co zrobi walidacja.</p></div>""")
            if st.button("Wypróbuj na przykładowym zdjęciu", type="primary", icon=":material/play_arrow:"):
                demo()
                st.rerun()
    else:
        szk, wiersze, strona = st.session_state["wynik"]
        st.html(f'<div class="title">{escape(szk["nazwa"])}</div><div class="chips">'
                f'<span class="chip">{escape(szk["data"])}</span><span class="chip">{escape(szk["zaklad"])}</span>'
                f'<span class="chip">prowadzący: {escape(szk["prowadzacy"])}</span>'
                f'<span class="chip">kod {escape(szk["kod"])}</span></div>')
        with st.expander("Instrukcja: co kliknąć i kiedy da się zapisać import", icon=":material/help:"):
            st.markdown(INSTRUKCJA)
        lewa, prawa = st.columns([2, 3], gap="large")
        with lewa.container(border=True, key="karta_skan"):
            st.image(strona[:, :, ::-1], caption="Wyprostowany skan", width="stretch")
        with prawa:
            stan = st.container()  # liczniki, błędy i zapis; wypełniane po walidacji tabeli poniżej
            karta = st.container()  # wiersze do sprawdzenia; też po tabeli, żeby widziały jej bieżący stan

        with st.container(border=True, key="karta_tabela"):
            st.markdown("##### Wszystkie wiersze")
            df = st.data_editor(
                pd.DataFrame(wiersze)[["wiersz", "typ", "osoba", "id", "podpis", "decyzja", "tusz_%", "uwagi"]],
                hide_index=True, width="stretch", height=36 * (len(wiersze) + 1),
                disabled=["wiersz", "typ", "tusz_%", "uwagi"],
                column_config={
                    "wiersz": st.column_config.NumberColumn("wiersz", help="Numer wiersza na kartce", width="small"),
                    "osoba": st.column_config.TextColumn("osoba", help="Dla dopisanych ręcznie nazwisko musi pasować do numeru w kadrach"),
                    "id": st.column_config.TextColumn("nr prac.", help="Dla dopisanych ręcznie wpisz numer z kadr"),
                    "podpis": st.column_config.SelectboxColumn(
                        options=["tak", "nie", "niepewny", "potwierdzony"],
                        help="„potwierdzony” = brak podpisu, ale prowadzący potwierdził obecność"),
                    "decyzja": st.column_config.SelectboxColumn(
                        options=["obecny", "nieobecny", "?"], help="„?” blokuje import, wybierz obecny lub nieobecny"),
                    "tusz_%": st.column_config.NumberColumn(
                        "tusz %", format="%.1f", help="Ile kratki zajmuje tusz: od 2 = podpis, poniżej 0,6 = pusto"),
                    "uwagi": st.column_config.TextColumn("uwagi", width="large"),
                })

        rows = df.fillna("").to_dict("records")
        do_importu, bledy = listy.waliduj(szk, rows)
        decyzje = df["decyzja"].fillna("").tolist()
        zapisany = st.session_state.get("zapisany")
        sprawdz = [i for i, w in enumerate(rows) if w["typ"] == "dopisany ręcznie" or w["podpis"] == "niepewny"
                   or w["decyzja"] not in ("obecny", "nieobecny")]
        if sprawdz and not zapisany:
            with karta.container(border=True, key="karta_decyzja"):
                st.markdown(f"##### Do sprawdzenia przez człowieka ({len(sprawdz)})")
                for i in sprawdz:
                    w = rows[i]
                    y = int(listy.wiersz_y(w["wiersz"] - 1) * listy.SKALA)
                    x0, x1 = listy.KOL["lp"][0] * listy.SKALA, listy.KOL["podpis"][1] * listy.SKALA
                    st.image(strona[y:y + listy.ROW_H * listy.SKALA, x0:x1, ::-1], width="stretch",
                             caption=f'Wiersz {w["wiersz"]} · {w["typ"]} · podpis: {w["podpis"]} · '
                                     f'nr prac. w tabeli: {w["id"] or "brak"}'
                                     # numer z kartki może należeć do kogoś innego: człowiek porównuje z wycinkiem
                                     + (f' = w kadrach {kadry[w["id"]]["imie"]} {kadry[w["id"]]["nazwisko"]}, '
                                        f'{kadry[w["id"]]["zaklad"]}' if w["id"] in kadry else "")
                                     + (f' · {w["uwagi"]}' if w["uwagi"] else "")
                                     + '. Czy ta osoba była na szkoleniu? Numer pracownika wpisz w tabeli poniżej.')
                    c1, c2 = st.columns(2)
                    for kol, d in ((c1, "obecny"), (c2, "nieobecny")):
                        kol.button(d.capitalize(), key=f"dec_{i}_{d}", width="stretch",
                                   type="primary" if w["decyzja"] == d else "secondary",
                                   on_click=ustaw, args=(rows, i, d))
        # po zapisie walidacja zgłasza „już zaimportowany” dla każdej osoby, to nie jest błąd do poprawy
        stan.html('<div class="kpis">'
                  + kpi("Obecni", decyzje.count("obecny"), "#16A34A")
                  + kpi("Nieobecni", decyzje.count("nieobecny"), "#64748B")
                  + kpi("Do decyzji", sum(d not in ("obecny", "nieobecny") for d in decyzje), "#D97706")
                  + kpi("Do poprawy", "–" if zapisany else len(bledy), "#DC2626") + "</div>")
        if zapisany:
            prot = listy.protokol(zapisany)
            stan.success(f"Zapisano. Import: {decyzje.count('obecny')} obecnych (tylko oni zaliczają szkolenie). "
                         f"Protokół: wszystkie wiersze, także {decyzje.count('nieobecny')} nieobecnych do zapisania "
                         "na kolejny termin, ze sposobem potwierdzenia obecności i nazwą skanu.",
                         icon=":material/check_circle:")
            k1, k2, k3 = stan.columns(3)
            k1.download_button("CSV do importu", zapisany.read_bytes(), zapisany.name, "text/csv",
                               type="primary", icon=":material/download:", width="stretch")
            if prot.exists():
                k2.download_button("Protokół", prot.read_bytes(), prot.name, "text/csv",
                                   icon=":material/fact_check:", width="stretch")
            if k3.button("Wgraj kolejną listę", icon=":material/upload:", width="stretch"):
                st.session_state.update(nr_listy=st.session_state.get("nr_listy", 0) + 1, wynik=None,
                                        zrodlo=None, zapisany=None)
                st.rerun()
        elif bledy:
            stan.error(f"Do poprawy przed importem ({len(bledy)}):\n\n" + "\n".join(f"- {b}" for b in bledy)
                       + "\n\nPrzycisk „Zapisz plik importu” pojawi się, gdy ta lista będzie pusta.",
                       icon=":material/error:")
        else:
            stan.success(f"Gotowe do importu: {len(do_importu)} osób.", icon=":material/task_alt:")
            if stan.button("Zapisz plik importu", type="primary", icon=":material/save:", width="stretch"):
                try:
                    st.session_state["zapisany"] = listy.zapisz_import(szk, do_importu, strona, rows)
                    st.rerun()
                except ValueError as e:
                    stan.error(str(e))
