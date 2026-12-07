"""Robi „zdjęcie telefonem” wypełnionej listy: podpisy, dopisana osoba, krzywo, cień, szum. Tylko dane testowe."""
import subprocess, sys, tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from listy import KOL, ROW_H, SZKOLENIA, wiersz_y

DPI = 150
PX = DPI / 72
REKA = "/usr/share/fonts/truetype/msttcorefonts/comic.ttf"  # udaje pismo drukowane ręką
if not Path(REKA).exists():  # np. w kontenerze bez czcionek Microsoftu
    REKA = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"


def podpis(d, i, rng):
    x0, x1 = KOL["podpis"]
    y = wiersz_y(i) + ROW_H / 2
    xs = np.linspace(x0 + 15, x0 + 15 + rng.uniform(70, 140), 40)
    ys = y + rng.uniform(4, 7) * np.sin(xs / rng.uniform(4, 8)) + rng.normal(0, 1, 40)
    d.line([(a * PX, b * PX) for a, b in zip(xs, ys)], fill=(20, 30, 110), width=3)


def kropka(d, i):  # przypadkowy ślad długopisu, nie podpis
    x, y = KOL["podpis"][0] + 60, wiersz_y(i) + ROW_H / 2
    d.ellipse([x * PX, y * PX, x * PX + 3, y * PX + 3], fill=(20, 30, 110))


def dopisz(d, i, tekst, nr, rng):
    f = ImageFont.truetype(REKA, int(13 * PX))
    y = (wiersz_y(i) + 5) * PX
    d.text(((KOL["nazwisko"][0] + 6) * PX, y), tekst, font=f, fill=(20, 30, 110))
    d.text(((KOL["id"][0] + 8) * PX, y), nr, font=f, fill=(20, 30, 110))
    podpis(d, i, rng)


def zdjecie(img, rng):
    a = np.array(img)[:, :, ::-1]
    h, w = a.shape[:2]
    tlo = np.full((int(h * 1.25), int(w * 1.25), 3), 90, np.uint8)  # blat stołu
    oy, ox = (tlo.shape[0] - h) // 2, (tlo.shape[1] - w) // 2
    tlo[oy:oy + h, ox:ox + w] = a
    src = np.float32([[ox, oy], [ox + w, oy], [ox + w, oy + h], [ox, oy + h]])
    dst = src + rng.uniform(-45, 45, (4, 2)).astype(np.float32)
    T = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(tlo, T, (tlo.shape[1], tlo.shape[0]), borderValue=(90, 90, 90))
    cien = np.linspace(1.0, 0.7, out.shape[1])[None, :, None]  # nierówne światło
    out = np.clip(out * cien + rng.normal(0, 6, out.shape), 0, 255).astype(np.uint8)
    return out


def symuluj(kod, podpisani, kropki=(), dopisani=(), seed=1):
    """podpisani: indeksy wierszy (od 0); dopisani: [(wiersz, 'Imię Nazwisko', 'nr')]."""
    rng = np.random.default_rng(seed)
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", "-singlefile",
                        str(SZKOLENIA / f"{kod}.pdf"), f"{t}/s"], check=True)
        img = Image.open(f"{t}/s.png").convert("RGB")
    d = ImageDraw.Draw(img)
    for i in podpisani:
        podpis(d, i, rng)
    for i in kropki:
        kropka(d, i)
    for i, tekst, nr in dopisani:
        dopisz(d, i, tekst, nr, rng)
    return zdjecie(img, rng)


if __name__ == "__main__":
    kod = sys.argv[1] if len(sys.argv) > 1 else "BHP-2026-12-10"
    out = Path(f"skan_{kod}.jpg")
    cv2.imwrite(str(out), symuluj(kod, podpisani=[0, 1, 2, 4, 5, 7, 8, 9, 11], kropki=[3],
                                  dopisani=[(18, "Marta Zielińska", "1006")]))
    print(out)
