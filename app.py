"""Panel: .venv/bin/streamlit run app.py"""
import datetime as dt

import cv2
import numpy as np
import pandas as pd
import streamlit as st

import listy
from symuluj_skan import symuluj

st.set_page_config(page_title="Listy obecności → import", layout="wide")
st.title("Listy obecności ze szkoleń → import do kadr")
st.caption("Prototyp na danych testowych. Lista drukowana z danych, skan sprawdza tylko podpisy, "
           "wyjątki zatwierdza człowiek, import dopiero po walidacji.")

zaklady = sorted({p["zaklad"] for p in listy.pracownicy().values()})
t1, t2 = st.tabs(["1. Wydruk listy", "2. Skan → sprawdzenie → import"])

with t1:
    with st.form("lista"):
        nazwa = st.text_input("Szkolenie", "Szkolenie okresowe BHP")
        dzien = st.date_input("Data", dt.date(2026, 12, 10))
        prow = st.text_input("Prowadzący", "Jan Testowy")
        zaklad = st.selectbox("Lokalizacja", zaklady)
        kod = st.text_input("Kod szkolenia", f"BHP-{dt.datetime.now():%Y%m%d-%H%M}")
        ok = st.form_submit_button("Generuj listę PDF")
    if ok:
        try:
            pdf = listy.generuj_liste(kod, nazwa, str(dzien), prow, zaklad)
            st.success(f"Lista gotowa: {pdf.name}")
            st.download_button("Pobierz PDF do druku", pdf.read_bytes(), pdf.name, "application/pdf", type="primary")
            st.session_state["ostatni_kod"] = kod
        except ValueError as e:
            st.error(str(e))
    kod_demo = st.session_state.get("ostatni_kod")
    if kod_demo and st.button("Demo: zrób „zdjęcie” wypełnionej listy"):
        img = symuluj(kod_demo, podpisani=[0, 1, 2, 4, 5, 7, 8, 9, 11], kropki=[3],
                      dopisani=[(18, "Marta Zielińska", "1006")])
        st.download_button("Pobierz zdjęcie testowe", cv2.imencode(".jpg", img)[1].tobytes(),
                           f"skan_{kod_demo}.jpg", "image/jpeg")

with t2:
    st.caption("Wgraj zdjęcie całej kartki (4 czarne kwadraty w rogach muszą być widoczne). "
               "Sprawdź wiersze „do decyzji”, popraw to, co pokazuje czerwona ramka, zapisz plik importu.")
    plik = st.file_uploader("Zdjęcie lub skan listy", type=["jpg", "jpeg", "png"],
                            key=f'skan_{st.session_state.get("nr_listy", 0)}')
    if plik:
        if st.session_state.get("plik_id") != plik.file_id:
            img = cv2.imdecode(np.frombuffer(plik.getvalue(), np.uint8), cv2.IMREAD_COLOR)
            try:
                if img is None:
                    raise ValueError("plik nie jest obrazem albo jest uszkodzony.")
                with st.spinner("Odczytuję skan i podpisy…"):
                    st.session_state.update(plik_id=plik.file_id, wynik=listy.przetworz(img), zapisany=None)
            except (ValueError, FileNotFoundError) as e:
                st.session_state.update(plik_id=plik.file_id, wynik=None)
                st.error(f"Nie da się odczytać listy: {e}")
        if st.session_state.get("wynik"):
            szk, wiersze, strona = st.session_state["wynik"]
            st.subheader(f'{szk["nazwa"]} · {szk["data"]} · {szk["zaklad"]}')
            lewa, prawa = st.columns([1, 2])
            lewa.image(strona[:, :, ::-1], caption="Wyprostowany skan", width="stretch")

            for w in wiersze:
                if w["typ"] == "dopisany ręcznie":
                    y = int(listy.wiersz_y(w["wiersz"] - 1) * listy.SKALA)
                    prawa.image(strona[y:y + listy.ROW_H * listy.SKALA,
                                       listy.KOL["lp"][0] * listy.SKALA:listy.KOL["podpis"][1] * listy.SKALA, ::-1],
                                caption=f'Wiersz {w["wiersz"]}: dopisany ręcznie. Sprawdź numer pracownika w tabeli '
                                        'i wybierz decyzję.')
            stan = prawa.container()  # podsumowanie i błędy nad tabelą, wypełniane po walidacji
            df = prawa.data_editor(
                pd.DataFrame(wiersze)[["wiersz", "typ", "osoba", "id", "podpis", "decyzja", "tusz_%", "uwagi"]],
                hide_index=True, width="stretch", height=36 * (len(wiersze) + 1),
                disabled=["wiersz", "typ", "tusz_%", "uwagi"],
                column_config={
                    "wiersz": st.column_config.NumberColumn("wiersz", help="Numer wiersza na kartce", width="small"),
                    "osoba": st.column_config.TextColumn("osoba", help="Do importu liczy się numer pracownika, nie nazwisko"),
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
            do_importu, bledy = listy.waliduj(szk, df.fillna("").to_dict("records"))
            decyzje = df["decyzja"].fillna("").tolist()
            m = stan.columns(4)
            m[0].metric("Obecni", decyzje.count("obecny"))
            m[1].metric("Nieobecni", decyzje.count("nieobecny"))
            m[2].metric("Do decyzji", sum(d not in ("obecny", "nieobecny") for d in decyzje))
            # po zapisie walidacja zgłasza „już zaimportowany” dla każdej osoby, to nie jest błąd do poprawy
            m[3].metric("Do poprawy", "–" if st.session_state.get("zapisany") else len(bledy))
            if st.session_state.get("zapisany"):
                p = st.session_state["zapisany"]
                stan.success(f"Zapisano {p.name}. Ta lista jest już w rejestrze importów.")
                k1, k2 = stan.columns(2)
                k1.download_button("Pobierz CSV do importu", p.read_bytes(), p.name, "text/csv", type="primary")
                if k2.button("Wgraj kolejną listę"):
                    st.session_state.update(nr_listy=st.session_state.get("nr_listy", 0) + 1, wynik=None,
                                            plik_id=None, zapisany=None)
                    st.rerun()
            elif bledy:
                stan.error(f"Do poprawy przed importem ({len(bledy)}):\n\n" + "\n".join(f"- {b}" for b in bledy))
            else:
                stan.success(f"Gotowe do importu: {len(do_importu)} osób.")
                if stan.button("Zapisz plik importu", type="primary"):
                    try:
                        st.session_state["zapisany"] = listy.zapisz_import(szk, do_importu, strona)
                        st.rerun()
                    except ValueError as e:
                        stan.error(str(e))
