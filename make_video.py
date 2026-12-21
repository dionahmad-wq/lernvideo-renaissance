#!/usr/bin/env python3
"""Erzeugt das Lernvideo: Folien (Pillow) + Stimme (Piper) + Musik/Effekte (numpy) + Schnitt (ffmpeg).

Aufruf: python3 make_video.py --voice de_DE-thorsten-high.onnx --images bilder/
"""
import argparse, math, os, re, subprocess, sys, wave

# Wiederverwendbarer Modus für neue Videos: python3 make_video.py <ordner mit skript.md und bilder/>
# (siehe lernvideo/engine.py). Ohne Ordner-Argument wird wie bisher das Renaissance-Video gebaut.
if len(sys.argv) > 1 and os.path.isfile(os.path.join(sys.argv[1], "skript.md")):
    from lernvideo.engine import main as _lernvideo_main
    sys.exit(_lernvideo_main(sys.argv[1:]))
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops, ImageOps

from inhalt import SLIDES, SPEAK, IMAGES

W, H, FPS = 1920, 1080, 25
BG1, BG2 = (14, 17, 30), (24, 28, 48)
YELLOW, TEAL, WHITE, GREY = (255, 210, 63), (46, 196, 182), (245, 245, 250), (150, 156, 180)
GREEN, CARD = (80, 220, 120), (30, 35, 58)
FONTDIR = "/usr/share/fonts/opentype/inter/"
XFADE, ANIM = 8, 9          # Frames: Folien-Überblendung, Stichpunkt-Animation
SR = 44100                  # Samplerate für Musik/Effekte


def font(weight, size):
    return ImageFont.truetype(FONTDIR + f"Inter-{weight}.otf", size)


F_TAG, F_TITLE, F_BULLET = font("Bold", 30), font("Black", 80), font("Bold", 50)
F_SUB, F_BADGE, F_SUM = font("SemiBold", 40), font("Black", 32), font("Bold", 40)
F_SMALL = font("Medium", 22)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


# ---------------------------------------------------------------- Audio: Stimme
def speak_text(t):
    for a, b in SPEAK:
        t = t.replace(a, b)
    return t


def tts(text, path, voice):
    if os.path.exists(path):
        return
    subprocess.run([sys.executable, "-m", "piper", "-m", voice, "-f", path, "--length-scale", "1.0"],
                   input=speak_text(text).encode(), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def read_wav(path):
    with wave.open(path) as w:
        return w.getframerate(), w.readframes(w.getnframes())


# ---------------------------------------------------------------- Audio: Musik & Effekte
def synth_music(seconds):
    """Lockerer Lo-Fi-Loop: Am – F – C – G, 90 BPM."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    beat = 60 / 90
    bar = 4 * beat
    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]  # MIDI
    f = lambda m: 440 * 2 ** ((m - 69) / 12)
    nbars = int(seconds / bar) + 1
    for b in range(nbars):
        ch = chords[b % 4]
        s0, s1 = int(b * bar * SR), min(n, int((b + 1) * bar * SR))
        if s0 >= n:
            break
        tt = t[s0:s1] - b * bar
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.4)
        pad = sum(np.sin(2 * np.pi * f(m) * tt) + 0.3 * np.sin(2 * np.pi * 2 * f(m) * tt) for m in ch)
        out[s0:s1] += 0.05 * env * pad
        bass = np.sin(2 * np.pi * f(ch[0] - 12) * tt)
        out[s0:s1] += 0.10 * bass * np.exp(-((tt % (2 * beat)) * 2.5))
        # Arpeggio (Achtel)
        for k in range(8):
            a0 = s0 + int(k * beat / 2 * SR)
            ln = int(0.35 * SR)
            if a0 + ln > n:
                break
            m = ch[[0, 1, 2, 1, 2, 0, 1, 2][k]] + 12
            ta = np.arange(ln) / SR
            out[a0:a0 + ln] += 0.035 * np.sin(2 * np.pi * f(m) * ta) * np.exp(-ta * 9)
        # Kick auf 1 und 3, Hi-Hat auf den Offbeats
        for k in range(4):
            k0 = s0 + int(k * beat * SR)
            if k % 2 == 0 and k0 + 6000 < n:
                tk = np.arange(6000) / SR
                out[k0:k0 + 6000] += 0.18 * np.sin(2 * np.pi * (50 + 60 * np.exp(-tk * 30)) * tk) * np.exp(-tk * 18)
            h0 = k0 + int(beat / 2 * SR)
            if h0 + 1500 < n:
                out[h0:h0 + 1500] += 0.015 * np.diff(np.random.randn(1501)) * np.exp(-np.arange(1500) / 250)
    fade = np.minimum(1, np.minimum(t / 2, (seconds - t) / 3))
    return out * np.clip(fade, 0, 1)


def bandnoise(length, lo, hi):
    x = np.random.randn(length)
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(length, 1 / SR)
    X[(fr < lo) | (fr > hi)] = 0
    y = np.fft.irfft(X, length)
    return y / (np.abs(y).max() + 1e-9)


def sfx(kind):
    if kind == "whoosh":
        ln = int(0.45 * SR); ta = np.linspace(0, 1, ln)
        return 0.22 * bandnoise(ln, 300, 4000) * np.sin(np.pi * ta) ** 2
    if kind == "boom":
        ln = int(0.9 * SR); ta = np.arange(ln) / SR
        w = 0.25 * bandnoise(ln, 200, 3000) * np.sin(np.pi * np.minimum(ta / 0.5, 1)) ** 2 * (ta < 0.5)
        return w + 0.35 * np.sin(2 * np.pi * (45 + 40 * np.exp(-ta * 8)) * ta) * np.exp(-ta * 4)
    if kind == "pop":
        ln = int(0.09 * SR); ta = np.arange(ln) / SR
        return 0.16 * np.sin(2 * np.pi * (700 + 900 * ta / 0.09) * ta) * np.exp(-ta * 45)
    if kind == "tick":
        ln = int(0.06 * SR); ta = np.arange(ln) / SR
        return 0.25 * np.sin(2 * np.pi * 1500 * ta) * np.exp(-ta * 80)
    if kind == "ding":
        ln = int(1.0 * SR); ta = np.arange(ln) / SR
        a = np.sin(2 * np.pi * 1046.5 * ta) * np.exp(-ta * 4)
        b = np.sin(2 * np.pi * 1568 * ta) * np.exp(-np.maximum(ta - 0.12, 0) * 4) * (ta > 0.12)
        return 0.2 * (a + b)
    raise ValueError(kind)


# ---------------------------------------------------------------- Grafik-Helfer
def make_background():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3)))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse([1450, -350, 2250, 450], fill=(20, 70, 75))
    g.ellipse([-300, 700, 350, 1350], fill=(70, 60, 20))
    return ImageChops.add(img, glow.filter(ImageFilter.GaussianBlur(160)))


BG, PICS = None, {}


def load_images(folder):
    for key, info in IMAGES.items():
        for fn in (info["file"], info.get("alt")):
            if not fn:
                continue
            p = os.path.join(folder, fn)
            try:
                im = Image.open(p)
                im.load()
                PICS[key] = ImageOps.exif_transpose(im).convert("RGB")
                break
            except Exception:
                pass
        if key not in PICS:
            print(f"WARNUNG: Bild '{key}' fehlt – Platzhalter wird verwendet")


def cover(img, w, h, focus=(0.5, 0.5), zoom=1.0):
    """Ausschnitt im Seitenverhältnis w:h, Zoom um den Fokuspunkt (Ken-Burns)."""
    iw, ih = img.size
    scale = max(w / iw, h / ih) * zoom
    cw, ch = w / scale, h / scale
    cx = min(max(focus[0] * iw, cw / 2), iw - cw / 2)
    cy = min(max(focus[1] * ih, ch / 2), ih - ch / 2)
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return img.resize((w, h), Image.BICUBIC, box=box)


def picture(key, w, h, zoom=1.0, radius=24):
    if key in PICS:
        info = IMAGES[key]
        # Fokus wandert beim Zoomen von der Bildmitte zum Fokuspunkt
        z = (zoom - 1) / 0.25 if zoom > 1 else 0
        fx = 0.5 + (info["focus"][0] - 0.5) * min(1, z)
        fy = 0.5 + (info["focus"][1] - 0.5) * min(1, z)
        im = cover(PICS[key], w, h, (fx, fy), zoom)
    else:  # Ersatzgrafik: Krone (Politik)
        im = Image.new("RGB", (w, h), (40, 46, 78))
        dd = ImageDraw.Draw(im)
        cx, cy, s = w / 2, h / 2 + 20, min(w, h) / 320
        pts = [(-110, 60), (-130, -70), (-60, -10), (0, -95), (60, -10), (130, -70), (110, 60)]
        dd.polygon([(cx + x * s, cy + y * s) for x, y in pts], fill=YELLOW)
        dd.rectangle([cx - 112 * s, cy + 68 * s, cx + 112 * s, cy + 100 * s], fill=YELLOW)
        for x, y in [(-130, -70), (0, -95), (130, -70)]:
            dd.ellipse([cx + (x - 14) * s, cy + (y - 14) * s, cx + (x + 14) * s, cy + (y + 14) * s], fill=WHITE)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    return im, mask


def wrap(draw, text, fnt, maxw):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        test = (cur + " " + w_).strip()
        if draw.textlength(test, font=fnt) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def draw_tag(d, text, x, y, color=TEAL):
    text = text.upper()
    tw = d.textlength(text, font=F_TAG)
    d.rounded_rectangle([x, y, x + tw + 44, y + 52], radius=26, outline=color, width=3)
    d.text((x + 22, y + 26), text, font=F_TAG, fill=color, anchor="lm")


def draw_subtitle(img, text):
    if not text:
        return
    d = ImageDraw.Draw(img)
    lines = wrap(d, text, F_SUB, 1560)
    lh = 54
    bh = lh * len(lines) + 34
    top = H - 40 - bh
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    maxw = max(d.textlength(l, font=F_SUB) for l in lines)
    od.rounded_rectangle([W / 2 - maxw / 2 - 36, top, W / 2 + maxw / 2 + 36, top + bh],
                         radius=18, fill=(0, 0, 0, 195))
    for i, l in enumerate(lines):
        od.text((W / 2, top + 17 + lh * i + lh / 2), l, font=F_SUB, fill=WHITE, anchor="mm")
    img.alpha_composite(ov)


def animated_layer(img, draw_fn, a):
    """Zeichnet ein Element auf eigene Ebene und blendet es mit Slide-in (a: 0..1) ein."""
    if a >= 1:
        draw_fn(ImageDraw.Draw(img), 0)
        return
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(lay), -int(70 * (1 - ease(a))))
    al = lay.getchannel("A").point(lambda v: int(v * ease(a)))
    lay.putalpha(al)
    img.alpha_composite(lay)


def bullet_list(img, bullets, shown, anim, x0=120, y0=330, maxw=1500, fnt=F_BULLET, lh=64, gap=50):
    d = ImageDraw.Draw(img)
    y = y0
    for i, b in enumerate(bullets):
        lines = wrap(d, b, fnt, maxw)
        if i < shown:
            a = anim if i == shown - 1 else 1.0

            def fn(dd, dx, i=i, y=y, lines=lines):
                cx, cy = x0 + 45 + dx, y + 33
                dd.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=YELLOW if i % 2 == 0 else TEAL)
                dd.text((cx, cy), str(i + 1), font=F_BADGE, fill=BG1, anchor="mm")
                for j, l in enumerate(lines):
                    dd.text((x0 + 110 + dx, y + 33 + j * lh), l, font=fnt, fill=WHITE, anchor="lm")
            animated_layer(img, fn, a)
        y += lh * len(lines) + gap


def header(d, slide):
    draw_tag(d, slide["chapter"], 120, 70, YELLOW if slide["kind"] == "quiz" else TEAL)
    if slide.get("title"):
        d.text((120, 150), slide["title"], font=F_TITLE, fill=WHITE)
        d.rectangle([122, 265, 302, 275], fill=YELLOW)


# ---------------------------------------------------------------- Folien rendern
def render(slide, st, anim, slide_t):
    """st: Zustand (shown, sub, countdown, progress); anim: 0..1 für neues Element; slide_t: 0..1 Folienfortschritt"""
    img = BG.copy().convert("RGBA")
    d = ImageDraw.Draw(img)
    k, shown = slide["kind"], st["shown"]
    if k == "title":
        draw_tag(d, "Geschichte · Lernvideo", 160, 250, TEAL)
        d.text((150, 330), slide["title"], font=font("Black", 140), fill=YELLOW)
        d.rectangle([160, 535, 160 + int(400 * ease(slide_t * 4)), 549], fill=TEAL)
        d.text((160, 590), slide["subtitle"], font=font("Bold", 50), fill=WHITE)
        d.text((160, 670), "Renaissance  ·  Humanismus  ·  Kunst  ·  Wissenschaft  ·  Reformation",
               font=font("Medium", 34), fill=GREY)
    elif k == "chapter":
        num = str(slide["num"])
        d.text((W - 120 + int(80 * (1 - ease(slide_t * 2.5))), H / 2 - 20), num,
               font=font("Black", 620), fill=(32, 38, 62), anchor="rm")
        d.text((160, 360), f"KAPITEL {num}", font=font("Black", 60), fill=TEAL)
        d.text((155, 440), slide["title"], font=font("Black", 130), fill=WHITE)
        d.rectangle([160, 610, 160 + int(300 * ease(slide_t * 2.5)), 626], fill=YELLOW)
    elif k == "content":
        header(d, slide)
        bullet_list(img, slide["bullets"], shown, anim)
    elif k == "image":
        header(d, slide)
        bullet_list(img, slide["bullets"], shown, anim, maxw=760, fnt=font("Bold", 46), lh=58, gap=44)
        pw, ph, px, py = 800, 560, 1000, 300
        pic, mask = picture(slide["image"], pw, ph, zoom=1.0 + 0.25 * slide_t)
        sh = Image.new("RGBA", (pw + 80, ph + 80), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([40, 50, pw + 40, ph + 50], radius=24, fill=(0, 0, 0, 160))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)), (px - 40, py - 40))
        img.paste(pic, (px, py), mask)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([px - 4, py - 4, px + pw + 4, py + ph + 4], radius=27, outline=YELLOW, width=4)
        d.text((px + pw, py + ph + 18), IMAGES[slide["image"]]["credit"], font=F_SMALL, fill=GREY, anchor="ra")
    elif k == "compare":
        header(d, slide)
        x0, x1 = 160, 1760
        rows = [("Bruch?", 330, True), ("Wandel!", 450, False)]
        for label, y, hard in rows:
            d.text((x0, y + 40), label, font=font("Black", 40), fill=GREY if hard else TEAL, anchor="lm")
            bx0, bw = x0 + 220, x1 - x0 - 220
            bar = Image.new("RGB", (bw, 80))
            bd = ImageDraw.Draw(bar)
            for xx in range(bw):
                r = xx / bw
                if hard:
                    v = 0.0 if r < 0.5 else 1.0
                else:
                    v = 0.5 - 0.5 * math.cos(math.pi * r)
                col = tuple(int(c0 + (c1 - c0) * v) for c0, c1 in zip((40, 44, 70), YELLOW))
                bd.line([(xx, 0), (xx, 80)], fill=col)
            m = Image.new("L", (bw, 80), 0)
            ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, 79], radius=40, fill=255)
            img.paste(bar, (bx0, y), m)
            d = ImageDraw.Draw(img)
            d.text((bx0 + 30, y + 40), "Mittelalter", font=font("Bold", 32), fill=WHITE, anchor="lm")
            d.text((bx0 + bw - 30, y + 40), "Neuzeit", font=font("Bold", 32), fill=BG1, anchor="rm")
            if hard:
                cx = bx0 + bw // 2
                d.polygon([(cx + 10, y - 20), (cx - 22, y + 42), (cx + 2, y + 42), (cx - 12, y + 100),
                           (cx + 26, y + 30), (cx + 2, y + 30), (cx + 22, y - 20)], fill=WHITE)
                if shown >= 1:  # Bruch wird durchgestrichen und abgedunkelt
                    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                    ImageDraw.Draw(ov).rounded_rectangle([bx0, y - 25, bx0 + bw, y + 105], radius=40,
                                                         fill=(14, 17, 30, 150))
                    img.alpha_composite(ov)
                    d = ImageDraw.Draw(img)
                    lw = d.textlength(label, font=font("Black", 40))
                    d.line([(x0 - 8, y + 42), (x0 + lw + 8, y + 42)], fill=(235, 80, 80), width=7)
        bullet_list(img, slide["bullets"], shown, anim, y0=590, fnt=font("Bold", 44), lh=56, gap=26)
    elif k == "cards":
        header(d, slide)
        cw, ch, gap, x0, y0 = 395, 330, 40, 120, 320
        for i, (head, sub, key) in enumerate(slide["cards"]):
            if i >= shown:
                continue
            a = anim if i == shown - 1 else 1.0
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dy = int(60 * (1 - ease(a)))
            x = x0 + i * (cw + gap)
            ld = ImageDraw.Draw(lay)
            ld.rounded_rectangle([x, y0 + dy, x + cw, y0 + dy + ch + 150], radius=24, fill=CARD)
            zoom = 1.0 + (0.12 * slide_t if i == shown - 1 else 0.0)
            pic, mask = picture(key, cw, ch, zoom=zoom)
            lay.paste(pic.convert("RGBA"), (x, y0 + dy), mask)
            ld = ImageDraw.Draw(lay)
            col = YELLOW if i % 2 == 0 else TEAL
            ld.rectangle([x, y0 + dy + ch - 6, x + cw, y0 + dy + ch], fill=col)
            ld.text((x + 24, y0 + dy + ch + 48), head, font=font("Black", 42), fill=col, anchor="lm")
            ld.text((x + 24, y0 + dy + ch + 105), "→ " + sub, font=font("Bold", 32), fill=WHITE, anchor="lm")
            if a < 1:
                lay.putalpha(lay.getchannel("A").point(lambda v, a=a: int(v * ease(a))))
            img.alpha_composite(lay)
    elif k == "quiz":
        header(d, slide)
        qf = font("Black", 64)
        qlines = wrap(d, slide["question"], qf, 1680)
        for j, l in enumerate(qlines):
            d.text((120, 150 + j * 78), l, font=qf, fill=WHITE)
        oy = 150 + len(qlines) * 78 + 50
        for i, opt in enumerate(slide["options"]):
            if shown < 1:
                break
            y = oy + i * 140
            reveal = shown >= 2
            good = reveal and i == slide["correct"]
            a = anim if (shown == 1) else 1.0

            def fn(dd, dx, i=i, y=y, opt=opt, good=good, reveal=reveal):
                fill = (30, 90, 60) if good else CARD
                outline = GREEN if good else ((60, 66, 95) if reveal else TEAL)
                dd.rounded_rectangle([120 + dx, y, 1300 + dx, y + 120], radius=24, fill=fill, outline=outline, width=4)
                dd.ellipse([150 + dx, y + 25, 220 + dx, y + 95], fill=GREEN if good else YELLOW)
                dd.text((185 + dx, y + 60), "ABC"[i], font=font("Black", 40), fill=BG1, anchor="mm")
                dd.text((250 + dx, y + 60), opt, font=font("Bold", 46),
                        fill=GREY if (reveal and not good) else WHITE, anchor="lm")
                if good:
                    dd.line([(1220 + dx, y + 62), (1240 + dx, y + 85), (1272 + dx, y + 38)], fill=GREEN, width=10)
            animated_layer(img, fn, a)
        if st.get("countdown"):
            c = st["countdown"]
            cx, cy, r = 1600, 560, 150
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=YELLOW, width=12)
            frac = st.get("cd_frac", 0)
            d.arc([cx - r, cy - r, cx + r, cy + r], -90, -90 + 360 * frac, fill=(40, 45, 70), width=14)
            d.text((cx, cy), str(c), font=font("Black", 170), fill=YELLOW, anchor="mm")
            d.text((cx, cy + r + 50), "Denk kurz nach …", font=font("Bold", 36), fill=GREY, anchor="mm")
    elif k == "funfact":
        s = 0.85 + 0.15 * ease(slide_t * 4)
        bw, bh = int(1400 * s), int(520 * s)
        x, y = (W - bw) // 2, (H - bh) // 2 - 60
        d.rounded_rectangle([x, y, x + bw, y + bh], radius=36, fill=CARD, outline=YELLOW, width=6)
        tag = "FUN FACT"
        d.rounded_rectangle([x + 60, y - 45, x + 60 + 360, y + 45], radius=45, fill=YELLOW)
        d.text((x + 240, y), tag, font=font("Black", 48), fill=BG1, anchor="mm")
        fnt = font("Black", int(62 * s))
        lines = wrap(d, slide["text"], fnt, bw - 160)
        for j, l in enumerate(lines):
            d.text((W / 2, y + bh / 2 + (j - (len(lines) - 1) / 2) * int(80 * s)), l, font=fnt, fill=WHITE, anchor="mm")
    elif k == "summary":
        d.text((120, 90), slide["title"], font=font("Black", 96), fill=YELLOW)
        d.rectangle([122, 222, 362, 233], fill=TEAL)
        for i, b in enumerate(slide["bullets"]):
            if i >= shown:
                continue
            y = 290 + i * 88

            def fn(dd, dx, y=y, b=b):
                cx, cy = 150 + dx, y + 26
                dd.rounded_rectangle([cx - 24, cy - 24, cx + 24, cy + 24], radius=10, fill=TEAL)
                dd.line([(cx - 11, cy + 1), (cx - 3, cy + 10), (cx + 12, cy - 10)], fill=BG1, width=7)
                dd.text((200 + dx, cy), b, font=F_SUM, fill=WHITE, anchor="lm")
            animated_layer(img, fn, anim if i == shown - 1 else 1.0)
    draw_subtitle(img, st["sub"])
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 8, W, H], fill=(40, 45, 70))
    d.rectangle([0, H - 8, int(W * st["progress"]), H], fill=YELLOW)
    return img.convert("RGB")


# ---------------------------------------------------------------- Untertitel-Aufteilung
def split_sub(text, maxlen=95):
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for p in parts:
        while len(p) > maxlen:
            cut = p.rfind(", ", 0, maxlen)
            if cut < 30:
                cut = p.rfind(" ", 0, maxlen)
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            if out and len(out[-1]) + len(p) < 45:
                out[-1] += " " + p
            else:
                out.append(p)
    return out


# ---------------------------------------------------------------- Hauptprogramm
def main():
    global BG
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", required=True)
    ap.add_argument("--images", default="bilder")
    ap.add_argument("--work", default="build")
    ap.add_argument("--out", default="renaissance_lernvideo.mp4")
    ap.add_argument("--only", type=int, nargs="*", help="nur diese Folien (Test)")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    BG = make_background()
    load_images(a.images)
    slides = [(i, s) for i, s in enumerate(SLIDES) if not a.only or i in a.only]

    # 1) Sprachaufnahmen + Zeitplan
    vsr = None
    pcm = bytearray()
    timeline, events = [], []   # timeline: Zustände; events: (frame, sfx)
    frame = 0
    for si, s in slides:
        events.append((frame, "boom" if s["kind"] == "chapter" else "whoosh"))
        prev_shown = 0
        for li, line in enumerate(s["lines"]):
            last = li == len(s["lines"]) - 1
            if line[0] == "countdown":
                for c in range(line[1], 0, -1):
                    timeline.append(dict(si=si, shown=1, sub="", n=FPS, countdown=c))
                    events.append((frame, "tick"))
                    frame += FPS
                if vsr:
                    pcm += b"\x00\x00" * (line[1] * (vsr // FPS) * FPS)
                continue
            shown, text = line
            if shown > prev_shown and s["kind"] != "content" or shown > prev_shown:
                if not (s["kind"] == "quiz" and shown == 2):
                    events.append((frame, "pop"))
                else:
                    events.append((frame, "ding"))
            prev_shown = shown
            p = os.path.join(a.work, f"s{si:02d}_{li:02d}.wav")
            tts(text, p, a.voice)
            rate, data = read_wav(p)
            vsr = vsr or rate
            spf = vsr // FPS
            pause = 0.3 if not last else (0.9 if s["kind"] in ("chapter", "title", "funfact") else 0.6)
            speech = math.ceil(len(data) / 2 / spf)
            total = speech + round(pause * FPS)
            pcm += data + b"\x00\x00" * (total * spf - len(data) // 2)
            chunks = split_sub(text)
            lens = [len(c) for c in chunks]
            acc = 0
            for ci, c in enumerate(chunks):
                n = round(speech * lens[ci] / sum(lens)) if ci < len(chunks) - 1 else total - acc
                timeline.append(dict(si=si, shown=shown, sub=c, n=n))
                acc += n
            frame += total
    total_frames = sum(t["n"] for t in timeline)
    dur = total_frames / FPS
    voice_path = os.path.join(a.work, "voice.wav")
    with wave.open(voice_path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(vsr)
        w.writeframes(bytes(pcm))

    # 2) Musik + Effekte
    np.random.seed(7)
    bed = synth_music(dur) * 0.35
    fx = np.zeros_like(bed)
    for fr, kind in events:
        s0 = int(fr / FPS * SR)
        snd = sfx(kind)
        e = min(len(fx), s0 + len(snd))
        fx[s0:e] += snd[:e - s0]
    for name, arr in (("music.wav", bed), ("fx.wav", fx)):
        with wave.open(os.path.join(a.work, name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((np.clip(arr, -1, 1) * 32767).astype("<i2").tobytes())
    print(f"Dauer: {dur:.1f} s, Stimme: {len(pcm) / 2 / vsr:.2f} s, Zustände: {len(timeline)}")

    # 3) Frames rendern -> ffmpeg (Musik wird unter der Stimme automatisch leiser)
    fc = ("[1:a]aresample=44100,asplit=2[v][vsc];"
          "[2:a][vsc]sidechaincompress=threshold=0.015:ratio=8:attack=30:release=500[m];"
          "[v][m][3:a]amix=inputs=3:normalize=0,loudnorm=I=-16:TP=-1.5[aout]")
    ff = subprocess.Popen([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", voice_path, "-i", os.path.join(a.work, "music.wav"), "-i", os.path.join(a.work, "fx.wav"),
        "-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-movflags", "+faststart", "-shortest", a.out],
        stdin=subprocess.PIPE)

    slide_frames = {}
    for t in timeline:
        slide_frames[t["si"]] = slide_frames.get(t["si"], 0) + t["n"]
    done, prev_img, prev_si, prev_shown, slide_start = 0, None, None, 0, 0
    for t in timeline:
        s = SLIDES[t["si"]]
        new_slide = t["si"] != prev_si
        if new_slide:
            slide_start, prev_shown = done, 0
        st = dict(shown=t["shown"], sub=t["sub"], countdown=t.get("countdown"),
                  progress=(done + t["n"]) / total_frames)
        appear = t["shown"] > prev_shown
        dynamic = s["kind"] in ("image", "title", "chapter", "funfact", "cards") or t.get("countdown")
        cached = None
        for f in range(t["n"]):
            sl_t = (done - slide_start) / max(1, slide_frames[t["si"]])
            anim = (f + 1) / ANIM if appear else 1.0
            if t.get("countdown"):
                st["cd_frac"] = f / t["n"]
            if dynamic or anim < 1 or cached is None:
                img = render(s, st, min(anim, 1.0), sl_t)
                if not dynamic and anim >= 1:
                    cached = img
            else:
                img = cached
            if new_slide and prev_img is not None and f < XFADE:
                img = Image.blend(prev_img, img, ease((f + 1) / XFADE))
            ff.stdin.write(img.tobytes())
            last_img = img
            done += 1
        prev_img, prev_si = last_img, t["si"]
        prev_shown = max(prev_shown, t["shown"])
        print(f"\r{done}/{total_frames} Frames", end="", flush=True)
    ff.stdin.close()
    ff.wait()
    print("\nFertig:", a.out)


if __name__ == "__main__":
    main()
