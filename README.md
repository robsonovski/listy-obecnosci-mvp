# Listy obecności ze szkoleń → import do kadr (MVP)

**Demo online:** https://listy-obecnosci.pages.dev (bez logowania, dane testowe; kliknij „Wypróbuj na przykładowym zdjęciu”).

Prototyp na **danych testowych**. Problem: papierowe listy obecności, ręczne przepisywanie, błędy przy imporcie do systemu kadrowego.

**Pomysł:** nie czytamy pisma odręcznego. Lista jest drukowana z danych kadrowych (nazwisko + numer pracownika + kod QR szkolenia), uczestnik tylko się podpisuje. Skan sprawdza, **czy w kratce jest podpis**. Pismo odręczne zostaje tylko dla osób dopisanych, a te zawsze zatwierdza człowiek. Nic nie idzie do importu bez walidacji.

## Przepływ
1. **Wydruk**: PDF z listą aktywnych pracowników lokalizacji, 4 znaczniki w rogach, QR z kodem szkolenia.
2. **Skan / zdjęcie telefonem**: znaczniki prostują krzywe zdjęcie, QR mówi, które to szkolenie.
3. **Podpisy**: udział tuszu w kratce daje `tak` / `nie` / `niepewny`.
4. **Dopisani ręcznie**: OCR (tesseract) daje tylko podpowiedź, numer wpisuje człowiek.
5. **Walidacja przed importem**: czy numer istnieje, czy nazwisko z kartki pasuje do numeru w kadrach (dopisani ręcznie), czy osoba była zatrudniona w dniu szkolenia, duplikaty na liście, czy już zaimportowano, „obecny bez podpisu”. Każdy błąd mówi, który wiersz i co poprawić; zapis jest możliwy dopiero bez błędów.
6. **Wynik**: CSV do importu (**tylko obecni**: wiersz = „odbył szkolenie”) + **protokół** (wszystkie wiersze: nieobecni do zapisania na kolejny termin, jak potwierdzono obecność, nazwa skanu) + archiwum skanu + rejestr importów (ochrona przed podwójnym importem). Nie da się zaimportować szkolenia z datą z przyszłości.

## Uruchomienie (Linux)
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sudo apt install tesseract-ocr tesseract-ocr-pol poppler-utils   # OCR podpowiedzi + symulator skanu
.venv/bin/python test_listy.py        # samokontrola
.venv/bin/streamlit run app.py        # panel w przeglądarce
```

## Demo (1 minuta)
1. Panel otwiera się na zakładce **2**: „Wypróbuj na przykładowym zdjęciu” (lista wygenerowana z kadr, „sfotografowana” krzywo, z cieniem).
2. 9 podpisów wykrytych, kropka długopisu w wierszu 4 nie liczy się jako podpis.
3. Wiersz 19 dopisany ręcznie „Marta Zielińska 1006”: kliknij **Obecny**. Walidacja: numer 1006 to Magdalena Zielińska, która jest już w wierszu 5. **Tu łapiemy błąd, zanim trafi do kadr.**
4. Kliknij **Nieobecny**, „Zapisz plik importu”, pobierz CSV.
5. Zakładka **1**: własna lista PDF do druku.

## W środowisku Microsoft 365
Ten sam przepływ: skan na SharePoint/OneDrive → Power Automate → AI Builder lub Azure AI Document Intelligence (zaznaczenia w kratkach, OCR) → porównanie z eksportem z kadr → plik importu, a wyjątki do zatwierdzenia w Teams lub na liście SharePoint. Dane zostają w ich środowisku.

## Ograniczenia / do potwierdzenia
- Format pliku importu szkoleń do systemu kadrowego: kolumny w CSV są robocze.
- Jedna strona na szkolenie (maks. 18 osób + 3 puste wiersze).
- Progi tuszu skalibrowane na symulowanych podpisach; prawdziwe, krótkie parafki trzeba sprawdzić na kilku realnych skanach.
- OCR pisma odręcznego jest słaby, dlatego tylko podpowiada.
- Prototyp: bez logowania, ról i bazy danych (pliki na dysku); przetwarzanie zdjęć idzie po kolei, jedno naraz.

Przykład w repo: `dane/szkolenia/BHP-PRZYKLAD.pdf` (wydruk) i `skan_BHP-PRZYKLAD.jpg` (symulowane zdjęcie, `python symuluj_skan.py`).

## Docker
```bash
docker build -t listy-panel . && docker run -p 127.0.0.1:8501:8501 listy-panel
```
Kontener nasłuchuje na wszystkich interfejsach w swojej sieci. Z prawdziwymi danymi wystawiaj go na zewnątrz tylko przez reverse proxy z hasłem (np. Caddy `basic_auth`). Publiczne demo działa bez hasła, bo zawiera wyłącznie dane testowe.
