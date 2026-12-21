#!/usr/bin/env python3
"""Bereitet die heruntergeladenen Wikimedia-Originale für das Video vor.

- SVG -> PNG (cairosvg)
- englische Beschriftungen entfernen bzw. abdecken, damit im Video deutsche Labels
  animiert eingeblendet werden können
- zuschneiden

Aufruf: python3 bilder_vorbereiten.py <ordner_mit_originalen>
Die fertigen Bilder landen in bilder/ (neben diesem Skript).
"""
import os, re, sys
import cairosvg
from PIL import Image, ImageDraw, ImageStat

SRC = sys.argv[1] if len(sys.argv) > 1 else "originale"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bilder")


def svg_png(name, width, svg_text=None):
    path = os.path.join(SRC, name) if name else None
    tmp = os.path.join(OUT, "_tmp.png")
    if svg_text is None:
        cairosvg.svg2png(url=path, write_to=tmp, output_width=width, background_color="white")
    else:
        cairosvg.svg2png(bytestring=svg_text.encode(), write_to=tmp, output_width=width,
                         background_color="white")
    im = Image.open(tmp).convert("RGB")
    os.remove(tmp)
    return im


def trim(im, pad=20):
    """Weißen Rand abschneiden."""
    g = im.convert("L").point(lambda v: 255 if v < 245 else 0)
    x0, y0, x1, y1 = g.getbbox()
    return im.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))


def cover_boxes(im, boxes, white=True):
    """Rechtecke mit der Umgebungsfarbe übermalen (entfernt englischen Text)."""
    d = ImageDraw.Draw(im)
    for b in boxes:
        x0, y0, x1, y1 = b
        ring = [im.getpixel((min(im.width - 1, max(0, x)), min(im.height - 1, max(0, y))))
                for x in range(x0 - 3, x1 + 4, 4) for y in (y0 - 3, y1 + 3)]
        ring.sort(key=sum)
        col = (255, 255, 255) if white else ring[len(ring) // 2]
        d.rectangle(b, fill=col)
    return im


def tierzelle():
    """Animal_cell_structure_en.svg: Texte und Hinweislinien entfernen, Zielpunkte ausgeben."""
    s = open(os.path.join(SRC, "Animal_cell_structure_en.svg"), encoding="utf-8").read()
    vb = [float(v) for v in re.search(r'viewBox="([^"]+)"', s).group(1).split()]
    s = re.sub(r"<switch.*?</switch>", "", s, flags=re.S)
    s = re.sub(r"<(polyline|line)[^>]*class=\"leader\".*?</\1>", "", s, flags=re.S)
    s = re.sub(r"<(polyline|line)[^>]*class=\"leader\"[^>]*/>", "", s, flags=re.S)
    width = 2000
    im = svg_png(None, width, s)
    sc = width / vb[2]
    g = im.convert("L").point(lambda v: 255 if v < 245 else 0)
    x0, y0, x1, y1 = g.getbbox()
    pad = 20
    box = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    im = im.crop(box)
    im.save(os.path.join(OUT, "tierzelle.png"))
    # Zielpunkte (viewBox-Koordinaten aus den Hinweislinien des Originals)
    pts = {"Zellmembran": (74.1, 105.2), "Golgi-Apparat": (142.7, 137.2), "Ribosomen": (172.6, 164.9),
           "Raues ER": (183.3, 172.7), "Glattes ER": (167.4, 201.2), "Zellkern": (233, 140),
           "Kernpore": (244.1, 121.2), "Kernkörperchen": (230.5, 151.5), "Mitochondrium": (392.4, 142.2),
           "Lysosom": (386.6, 119.4), "Mikrotubuli": (348.5, 117.2), "Zellplasma": (352.1, 183.8),
           "Sekretvesikel": (364.3, 234.0), "Zentriol": (313.4, 207.8)}
    for k, (x, y) in pts.items():
        px = (x - vb[0]) * sc - box[0]
        py = (y - vb[1]) * sc - box[1]
        print(f"  {k:15s} @ {px / im.width:.3f},{py / im.height:.3f}")


FONT = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"
FONT_B = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"


def uebersetze(im, labels, scale, size=None, bold=False, white=True):
    """labels: (box bei 900 px Breite, deutscher Text, Ausrichtung l/r/c, Farbe).
    Englischen Text abdecken und deutschen Text an dieselbe Stelle schreiben."""
    from PIL import ImageFont
    d = ImageDraw.Draw(im)
    for lab in labels:
        box, text = lab[0], lab[1]
        align = lab[2] if len(lab) > 2 else "l"
        col = lab[3] if len(lab) > 3 else (20, 20, 20)
        b = [int(v * scale) for v in box]
        cover_boxes(im, [b], white)
        if not text:
            continue
        lines = text.split("\n")
        fs = size or int((b[3] - b[1]) / len(lines) * 0.95)
        f = ImageFont.truetype(FONT_B if bold else FONT, int(fs * scale / 2) if size else fs)
        lh = f.size * 1.15
        y = (b[1] + b[3]) / 2 - lh * len(lines) / 2
        for ln in lines:
            w = d.textlength(ln, font=f)
            x = b[0] if align == "l" else (b[2] - w if align == "r" else (b[0] + b[2]) / 2 - w / 2)
            d.rounded_rectangle([x - 6, y - 2, x + w + 6, y + lh + 2], radius=6, fill=(255, 255, 255))
            d.text((x, y + lh / 2), ln, font=f, fill=col, anchor="lm")
            y += lh
    return im


def zellkern():
    im = svg_png("Diagram_human_cell_nucleus.svg", 1800)
    o = (227, 150, 30)
    uebersetze(im, [
        ((100, 50, 262, 72), "Kernmembran (Kernhülle)", "r", o),
        ((112, 78, 272, 100), "äußere Membran", "r"),
        ((115, 104, 270, 126), "innere Membran", "r"),
        ((122, 187, 218, 209), "Kernkörperchen", "r"),
        ((88, 226, 213, 248), "Kernplasma", "r"),
        ((30, 280, 128, 302), "Chromatin", "l", o),
        ((48, 303, 205, 325), "Heterochromatin", "r"),
        ((50, 330, 172, 353), "Euchromatin", "r"),
        ((85, 404, 190, 428), "Ribosomen", "r"),
        ((124, 500, 247, 524), "Kernpore", "r"),
    ], 2 / 0.8832, size=36)
    trim(im).save(os.path.join(OUT, "zellkern_schema.png"))


def membran():
    im = svg_png("Cell_membrane_detailed_diagram_en.svg", 1800)
    r = (150, 20, 20)
    uebersetze(im, [
        ((102, 17, 200, 49), "Kanalprotein\n(Transportprotein)", "l"),
        ((129, 53, 231, 69), "Protein", "l"),
        ((292, 53, 373, 69), "Glykoprotein", "l"),
        ((370, 9, 496, 27), "Zellaußenraum", "c", r),
        ((606, 14, 694, 31), "Kohlenhydrat", "r"),
        ((718, 34, 832, 51), "hydrophile Köpfe", "l"),
        ((765, 172, 893, 190), "Phospholipid-\nDoppelschicht", "l"),
        ((720, 229, 804, 264), "Phospholipid", "l"),
        ((8, 249, 82, 265), "Cholesterin", "l"),
        ((38, 276, 103, 292), "Glykolipid", "l"),
        ((232, 249, 330, 281), "integrales\nProtein", "c"),
        ((375, 265, 472, 281), "Protein", "c"),
        ((66, 306, 182, 322), "peripheres Protein", "r"),
        ((274, 301, 356, 334), "Zellskelett", "c"),
        ((418, 301, 539, 331), "integrales Protein", "c"),
        ((553, 307, 664, 323), "hydrophobe Schwänze", "l"),
        ((366, 342, 443, 359), "Zellplasma (innen)", "c", r),
    ], 2, size=30)
    trim(im).save(os.path.join(OUT, "biomembran_schema.png"))


def osmose():
    im = svg_png("Osmose_en.svg", 1800)
    uebersetze(im, [
        ((110, 0, 275, 28), "Vorher", "c"),
        ((560, 0, 715, 28), "Nachher", "c"),
        ((28, 82, 78, 122), ""), ((288, 82, 342, 122), ""),
        ((481, 82, 535, 122), ""), ((743, 82, 798, 122), ""),
        ((225, 628, 590, 668), "selektiv permeable Membran", "c"),
        ((712, 566, 780, 598), "Wasser", "l"),
        ((712, 630, 850, 660), "gelöste Stoffe", "l"),
    ], 2, size=40, bold=True)
    trim(im).save(os.path.join(OUT, "osmose_schema.png"))


def endozytose():
    im = svg_png("Endocytosis_types.svg", 1800)
    o = (230, 120, 0)
    uebersetze(im, [
        ((12, 45, 134, 72), "Große Teilchen", "l"),
        ((322, 47, 426, 72), "Flüssigkeit", "l"),
        ((392, 78, 526, 102), "Zellaußenraum", "c", (60, 170, 200)),
        ((185, 118, 287, 142), "Teilchen", "l"),
        ((28, 210, 118, 254), "Zell-\nmembran", "l", o),
        ((34, 263, 152, 287), "", "l"),
        ((146, 376, 262, 422), "Bläschen\n(Vesikel)", "c"),
        ((485, 383, 545, 405), "Vesikel", "l"),
        ((410, 414, 494, 438), "Zellplasma", "c", o),
    ], 2, size=32, white=False)
    im = im.crop((0, 40 * 2, 606 * 2, im.height))
    trim(im).save(os.path.join(OUT, "endozytose_schema.png"))


def pumpe():
    im = svg_png("Scheme_sodium-potassium_pump-en.svg", 1800)
    br = (160, 90, 40)
    uebersetze(im, [
        ((6, 3, 228, 34), "Zellaußenraum", "l", br),
        ((196, 46, 280, 102), "Natrium\nNa+", "l"),
        ((681, 42, 792, 98), "Kalium\nK+", "l"),
        ((10, 156, 170, 186), "Zellmembran", "l"),
        ((6, 367, 220, 400), "Zellinnenraum", "l", br),
        ((862, 125, 888, 270), ""),
    ], 2, size=38)
    trim(im).save(os.path.join(OUT, "natrium_kalium_pumpe.png"))


def fotos():
    for src, dst in [("HeLa_cells_stained_with_Hoechst_33258.jpg", "zellkerne_mikroskop.jpg"),
                     ("Mitochondria,_mammalian_lung_-_TEM.jpg", "mitochondrien_tem.jpg"),
                     ("Plagiomnium_affine_laminazellen.jpeg", "pflanzenzellen_mikroskop.jpg")]:
        im = Image.open(os.path.join(SRC, src)).convert("RGB")
        im.thumbnail((2000, 2000))
        im.save(os.path.join(OUT, dst), quality=90)
    svg_png("Diffusion.svg", 1600).save(os.path.join(OUT, "diffusion_schema.png"))


def main():
    os.makedirs(OUT, exist_ok=True)
    tierzelle()
    zellkern()
    membran()
    osmose()
    endozytose()
    pumpe()
    fotos()


if __name__ == "__main__":
    main()
