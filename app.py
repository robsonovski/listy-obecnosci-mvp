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
            st.download_button("Pobierz PDF do druku", pdf.read_bytes(), pdf.name, "application/pdf")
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
    plik = st.file_uploader("Zdjęcie lub skan listy", type=["jpg", "jpeg", "png"])
    if plik:
        if st.session_state.get("plik_id") != plik.file_id:
            img = cv2.imdecode(np.frombuffer(plik.getvalue(), np.uint8), cv2.IMREAD_COLOR)
            try:
                if img is None:
                    raise ValueError("plik nie jest obrazem albo jest uszkodzony.")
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
                                caption=f'Wiersz {w["wiersz"]}: dopisany ręcznie, wpisz numer pracownika')
            df = prawa.data_editor(
                pd.DataFrame(wiersze)[["wiersz", "typ", "osoba", "id", "podpis", "decyzja", "tusz_%", "uwagi"]],
                hide_index=True, width="stretch", height=36 * (len(wiersze) + 1),
                disabled=["wiersz", "typ", "tusz_%", "uwagi"],
                column_config={
                    "podpis": st.column_config.SelectboxColumn(options=["tak", "nie", "niepewny", "potwierdzony"]),
                    "decyzja": st.column_config.SelectboxColumn(options=["obecny", "nieobecny", "?"]),
                    "id": st.column_config.TextColumn("nr prac."),
                })
            do_importu, bledy = listy.waliduj(szk, df.fillna("").to_dict("records"))
            if st.session_state.get("zapisany"):
                prawa.success("Zapisano. Ta lista jest już w rejestrze importów.")
            elif bledy:
                prawa.error(f"Do poprawy przed importem ({len(bledy)}):\n\n" + "\n".join(f"- {b}" for b in bledy))
            else:
                prawa.success(f"Gotowe do importu: {len(do_importu)} osób.")
                if prawa.button("Zapisz plik importu"):
                    try:
                        st.session_state["zapisany"] = listy.zapisz_import(szk, do_importu, strona)
                        st.rerun()
                    except ValueError as e:
                        prawa.error(str(e))
            if st.session_state.get("zapisany"):
                p = st.session_state["zapisany"]
                prawa.download_button("Pobierz CSV do importu", p.read_bytes(), p.name, "text/csv")
