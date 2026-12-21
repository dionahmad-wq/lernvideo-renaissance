"""Wiederverwendbare Lernvideo-Engine.

Liest einen Ordner mit skript.md (+ bilder/, optional quellen.md) und erzeugt ein MP4:
Folien (Pillow) mit Ken-Burns-Effekt, nacheinander eingeblendeten Elementen, Animationen,
Untertiteln und Überblendungen; Stimme per edge-tts, Piper oder espeak-ng; leise Musik; Schnitt mit ffmpeg.

Aufruf (aus dem Repo-Hauptordner):
    python3 make_video.py <ordner> [--voice-dir DIR] [--nur 3 4 5] [--entwurf]
"""
import argparse, hashlib, math, os, re, shutil, subprocess, sys, wave
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

from . import animationen as A
from .stil import *  # noqa: F401,F403  (Farben, Schriften, Größen)

# ====================================================================== Parser


def parse_skript(path):
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    meta = {}
    m = re.match(r"\s*---\n(.*?)\n---\n", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[m.end():]
    slides = []
    cur = None
    para = []

    def flush_para():
        if para and cur is not None:
            cur["paras"].append(" ".join(para))
        para.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            flush_para()
            head = line[3:]
            typ, _, title = head.partition("|")
            typ = typ.strip().split()
            cur = dict(typ=typ[0].lower(), arg=typ[1] if len(typ) > 1 else None, title=title.strip(),
                       opts={}, elems=[], rows=[], paras=[])
            slides.append(cur)
            continue
        if cur is None:
            continue
        if not line.strip():
            flush_para()
            continue
        mo = re.match(r"^(bild|fokus|animation|info|text|dauer|zoom|untertitel|layout|einpassen):\s*(.*)$", line)
        if mo and not para:
            cur["opts"][mo.group(1)] = mo.group(2).strip()
            continue
        if line.startswith("- ") and not para:
            cur["elems"].append(line[2:].strip())
            continue
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                cur["rows"].append(cells)
            continue
        para.append(line.strip())
    flush_para()
    return meta, slides


def split_sentences(paragraph):
    """Absatz -> Liste (anzahl_neuer_einblendungen, satz). Trennt an [+] und Satzende."""
    out = []
    parts = re.split(r"(\[\+\])", paragraph)
    pending = 0
    for p in parts:
        if p == "[+]":
            pending += 1
            continue
        p = p.strip()
        if not p:
            continue
        sents = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ0-9„\"])", p)
        for s in sents:
            s = s.strip()
            if not s:
                continue
            # sehr lange Sätze für die Untertitel an Kommas teilen
            while len(s) > 120:
                cut = s.rfind(", ", 0, 110)
                if cut < 40:
                    break
                out.append((pending, s[:cut + 1]))
                pending = 0
                s = s[cut + 2:]
            out.append((pending, s))
            pending = 0
    if pending:  # [+] ganz am Ende eines Absatzes
        out.append((pending, ""))
    return out


def parse_quellen(folder):
    p = os.path.join(folder, "quellen.md")
    res = {}
    if not os.path.exists(p):
        return res
    for line in open(p, encoding="utf-8"):
        if line.startswith("|") and not line.startswith("|---"):
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if len(c) >= 5 and c[0] != "Datei":
                res[c[0]] = dict(motiv=c[1], autor=c[3], lizenz=c[4])
    return res


# ====================================================================== Stimme


class Stimme:
    def __init__(self, meta, voice_dir, cache):
        self.cache = cache
        self.repl = []
        for pair in meta.get("aussprache", "").split("|"):
            if "=" in pair:
                a, b = pair.split("=", 1)
                self.repl.append((a.strip(), b.strip()))
        self.repl.sort(key=lambda x: -len(x[0]))
        self.tempo = float(meta.get("tempo", "1.0"))
        self.name = meta.get("stimme", "de_DE-thorsten-high")
        self.voice_dir = voice_dir
        self.engine = None
        self.piper = None

    def aussprache(self, t):
        for a, b in self.repl:
            t = re.sub(r"(?<![\wÄÖÜäöüß])" + re.escape(a) + r"(?![\wÄÖÜäöüß])", b, t)
        t = t.replace("–", ",").replace("&", "und")
        return t

    def _choose(self):
        if self.engine:
            return
        # 1) edge-tts
        if shutil.which("edge-tts"):
            test = os.path.join(self.cache, "_edge_test.mp3")
            cmd = ["edge-tts", "--voice", "de-DE-ConradNeural", "--text", "Test", "--write-media", test]
            px = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
            if px:
                cmd[1:1] = ["--proxy", px]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=30)
                if r.returncode == 0 and os.path.getsize(test) > 1000:
                    self.engine, self.edge_cmd = "edge", cmd
                    print("Stimme: edge-tts (de-DE-ConradNeural)")
                    return
            except Exception:
                pass
        # 2) Piper
        onnx = os.path.join(self.voice_dir, self.name + ".onnx")
        if os.path.exists(onnx):
            try:
                from piper import PiperVoice, SynthesisConfig
                self.piper = PiperVoice.load(onnx)
                self.syn = SynthesisConfig(length_scale=1.0 / self.tempo)
                self.engine = "piper"
                print(f"Stimme: Piper ({self.name})")
                return
            except Exception as e:
                print("Piper nicht nutzbar:", e)
        # 3) espeak-ng
        if shutil.which("espeak-ng"):
            self.engine = "espeak"
            print("Stimme: espeak-ng (de)")
            return
        sys.exit("Keine Sprachausgabe verfügbar (edge-tts, Piper oder espeak-ng installieren).")

    def wav(self, text):
        """Erzeugt (gecacht) eine WAV-Datei und gibt (samplerate, int16-array) zurück."""
        self._choose()
        spoken = self.aussprache(text)
        h = hashlib.md5(f"{self.engine}|{self.name}|{self.tempo}|{spoken}".encode()).hexdigest()[:16]
        out = os.path.join(self.cache, h + ".wav")
        if not os.path.exists(out):
            if self.engine == "piper":
                with wave.open(out, "wb") as w:
                    self.piper.synthesize_wav(spoken, w, syn_config=self.syn)
            elif self.engine == "edge":
                mp3 = out[:-4] + ".mp3"
                cmd = [c for c in self.edge_cmd]
                i = cmd.index("--text")
                cmd[i + 1] = spoken
                cmd[cmd.index("--write-media") + 1] = mp3
                subprocess.run(cmd, check=True, capture_output=True)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ac", "1", "-ar", "24000", out],
                               check=True)
            else:
                subprocess.run(["espeak-ng", "-v", "de", "-s", str(int(165 * self.tempo)), "-w", out, spoken],
                               check=True)
        with wave.open(out) as w:
            sr = w.getframerate()
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        # Stille am Anfang/Ende kappen
        nz = np.nonzero(np.abs(data) > 300)[0]
        if len(nz):
            data = data[max(0, nz[0] - int(0.03 * sr)): nz[-1] + int(0.08 * sr)]
        return sr, data


# ====================================================================== Musik


def synth_music(seconds, sr=44100):
    """Ruhiger, lizenzfreier Ambient-Teppich (selbst synthetisiert): Am – F – C – G."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    out = np.zeros(n)
    bar = 4 * 60 / 76
    chords = [[57, 60, 64, 69], [53, 57, 60, 65], [48, 55, 60, 64], [55, 59, 62, 67]]
    f = lambda m: 440 * 2 ** ((m - 69) / 12)
    nb = int(seconds / bar) + 2
    for b in range(nb):
        ch = chords[b % 4]
        s0 = int(b * bar * sr)
        s1 = min(n, int((b + 1.25) * bar * sr))
        if s0 >= n:
            break
        tt = t[s0:s1] - b * bar
        L = (s1 - s0) / sr
        env = np.minimum(1, tt / 1.2) * np.minimum(1, np.maximum(0, (L - tt) / 1.2))
        pad = sum(np.sin(2 * np.pi * f(m) * tt + 0.3 * np.sin(2 * np.pi * 0.2 * tt)) for m in ch)
        out[s0:s1] += 0.04 * env * pad
        out[s0:s1] += 0.06 * env * np.sin(2 * np.pi * f(ch[0] - 12) * tt)
        for k in range(8):  # weiches Glocken-Arpeggio
            a0 = s0 + int(k * bar / 8 * sr)
            ln = min(int(0.9 * sr), n - a0)
            if ln <= 0:
                continue
            ta = np.arange(ln) / sr
            note = ch[(k * 3) % 4] + 12
            out[a0:a0 + ln] += 0.025 * np.sin(2 * np.pi * f(note) * ta) * np.exp(-ta * 4)
    fade = int(3 * sr)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.5


# ====================================================================== Zeitplan


PAUSE_SATZ, PAUSE_ABSATZ, PAUSE_START, PAUSE_ENDE = 0.16, 0.32, 0.3, 0.4


def build_timeline(slides, stimme, quellen):
    """Erzeugt Audio-Samples und pro Folie eine Liste von Segmenten (Frames, Untertitel, Einblendungen)."""
    sr = None
    audio = []
    plan = []
    frame = 0
    for si, s in enumerate(slides):
        segs = []
        shown = 0
        start = frame
        pre = PAUSE_START + (0.3 if s["typ"] == "kapitel" else 0)

        def silence(sec, sub="", sh=None):
            nonlocal frame
            n = max(1, round(sec * FPS))
            segs.append(dict(f0=frame, n=n, sub=sub, shown=shown if sh is None else sh))
            audio.append(("sil", n))
            frame += n

        silence(pre)
        for pi, para in enumerate(s["paras"]):
            for ri, (rev, sent) in enumerate(split_sentences(para)):
                shown += rev
                if not sent:
                    continue
                r, data = stimme.wav(sent)
                sr = sr or r
                n = math.ceil(len(data) / sr * FPS)
                segs.append(dict(f0=frame, n=n, sub=sent, shown=shown))
                audio.append(("pcm", n, data, r))
                frame += n
                silence(PAUSE_SATZ, "", shown)
            silence(PAUSE_ABSATZ - PAUSE_SATZ, "", shown)
        extra = float(s["opts"].get("dauer", 0))
        if extra:
            silence(extra)
        silence(PAUSE_ENDE + (0.5 if s["typ"] in ("kapitel", "titel", "merksatz") else 0))
        total_el = n_elements(s)
        if shown < total_el:
            # alles, was nie per [+] eingeblendet wurde, ist von Anfang an sichtbar
            for g in segs:
                g["shown"] += total_el - shown
        plan.append(dict(si=si, f0=start, n=frame - start, segs=segs))
    return plan, audio, sr or 22050


def n_elements(s):
    n = len(s["elems"]) if s["typ"] != "tabelle" else max(0, len(s["rows"]) - 1)
    if s["opts"].get("info"):
        n += 1
    return n


def render_audio(audio, sr, total_frames):
    spf = sr / FPS
    out = np.zeros(int(total_frames * spf) + sr, dtype=np.float32)
    pos = 0
    for item in audio:
        if item[0] == "sil":
            pos += item[1]
            continue
        _, n, data, r = item
        if r != sr:
            idx = np.linspace(0, len(data) - 1, int(len(data) * sr / r))
            data = np.interp(idx, np.arange(len(data)), data)
        s0 = int(round(pos * spf))
        out[s0:s0 + len(data)] += data.astype(np.float32) / 32768
        pos += n
    return out[:int(total_frames * spf)]


def write_wav(path, arr, sr):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(arr, -1, 1) * 32767).astype("<i2").tobytes())


# ====================================================================== Zeichnen: Grundlagen

G = {}  # globale Daten für die Render-Prozesse (per fork geerbt)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def wrap(d, text, fnt, maxw):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=fnt) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def make_background():
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    base = np.zeros((H, W, 3))
    for c in range(3):
        base[..., c] = BG1[c] + (BG2[c] - BG1[c]) * (0.6 * y + 0.4 * x)
    glow = np.exp(-(((x - 0.92) / 0.35) ** 2 + ((y - 0.05) / 0.45) ** 2))
    glow2 = np.exp(-(((x - 0.05) / 0.3) ** 2 + ((y - 0.95) / 0.35) ** 2))
    base += glow[..., None] * np.array([10, 50, 40]) + glow2[..., None] * np.array([5, 35, 40])
    img = Image.fromarray(np.clip(base, 0, 255).astype("uint8")).convert("RGBA")
    # dezente "Zell"-Kreise
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    rng = np.random.RandomState(3)
    for _ in range(14):
        cx, cy, r = rng.randint(0, W), rng.randint(0, H), rng.randint(40, 160)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(80, 220, 180, 14), width=3)
    img.alpha_composite(lay)
    return img


def load_pic(name):
    if name in G["pics"]:
        return G["pics"][name]
    p = os.path.join(G["folder"], "bilder", name)
    im = Image.open(p)
    im = ImageOps.exif_transpose(im).convert("RGB")
    G["pics"][name] = im
    return im


def is_diagram(im):
    """Weißer Rand -> Diagramm (wird eingepasst statt beschnitten)."""
    a = np.asarray(im.resize((64, 64)))
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    return border.mean() > 235


def kenburns(im, w, h, t, dur, focus=(0.5, 0.5), zmax=1.10, contain=False, bg=(255, 255, 255)):
    """Bildausschnitt w×h mit langsamem Zoom (und Schwenk zum Fokuspunkt)."""
    p = ease(t / max(dur, 0.1)) if dur else 0
    p = 0.15 * (t / max(dur, 0.1)) + 0.85 * p  # nie ganz stillstehen
    z = 1 + (zmax - 1) * p
    iw, ih = im.size
    if contain:
        s = min(w / iw, h / ih) * 0.93
        cw, ch = w / (s * z), h / (s * z)
    else:
        s = max(w / iw, h / ih)
        cw, ch = w / (s * z), h / (s * z)
    fx = 0.5 + (focus[0] - 0.5) * p
    fy = 0.5 + (focus[1] - 0.5) * p
    cx = fx * iw
    cy = fy * ih
    if cw <= iw:
        cx = min(max(cx, cw / 2), iw - cw / 2)
    else:
        cx = iw / 2
    if ch <= ih:
        cy = min(max(cy, ch / 2), ih - ch / 2)
    else:
        cy = ih / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    if contain and (cw > iw or ch > ih):
        # Bild ist kleiner als der Rahmen: auf Hintergrund setzen
        sc = w / cw
        tw, th = max(1, int(iw * sc)), max(1, int(ih * sc))
        x0 = box[0] if cw <= iw else 0
        y0 = box[1] if ch <= ih else 0
        crop = im.crop((int(max(0, box[0])), int(max(0, box[1])),
                        int(min(iw, box[2])), int(min(ih, box[3]))))
        crop = crop.resize((min(w, int(crop.width * sc)), min(h, int(crop.height * sc))), Image.BICUBIC)
        out = Image.new("RGB", (w, h), bg)
        out.paste(crop, ((w - crop.width) // 2, (h - crop.height) // 2))
        tf = lambda px, py: ((px - max(0, box[0])) * sc + (w - crop.width) / 2,
                             (py - max(0, box[1])) * sc + (h - crop.height) / 2)
        return out, tf
    out = im.resize((w, h), Image.BICUBIC, box=box)
    sc = w / cw
    tf = lambda px, py: ((px - box[0]) * sc, (py - box[1]) * sc)
    return out, tf


def paste_rounded(img, pic, x, y, radius=26, shadow=True):
    w, h = pic.size
    if shadow:
        sh = Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([40, 48, w + 40, h + 48], radius=radius, fill=(0, 0, 0, 150))
        sh = sh.filter(ImageFilter.GaussianBlur(18))
        img.alpha_composite(sh, (x - 40, y - 40))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    img.paste(pic, (x, y), mask)


def layer_in(img, fn, a, dx=-60, dy=0):
    """Element auf eigener Ebene zeichnen und mit Slide-in einblenden (a: 0..1)."""
    if a <= 0:
        return
    if a >= 1:
        fn(ImageDraw.Draw(img), 0, 0)
        return
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    e = ease(a)
    fn(ImageDraw.Draw(lay), int(dx * (1 - e)), int(dy * (1 - e)))
    al = lay.getchannel("A").point(lambda v: int(v * e))
    lay.putalpha(al)
    img.alpha_composite(lay)


def draw_pill(d, text, x, y, color, fnt=None, fill=None, txt=None):
    fnt = fnt or F_TAG
    tw = d.textlength(text, font=fnt)
    hgt = fnt.size + 22
    d.rounded_rectangle([x, y, x + tw + 40, y + hgt], radius=hgt // 2, fill=fill, outline=color, width=3)
    d.text((x + 20, y + hgt / 2), text, font=fnt, fill=txt or color, anchor="lm")
    return tw + 40


def draw_header(img, s):
    d = ImageDraw.Draw(img)
    tag = s.get("tag")
    y = 52
    if tag:
        draw_pill(d, tag.upper(), 90, y, TEAL)
    title = s["title"]
    f = F_TITLE
    while d.textlength(title, font=f) > W - 200 and f.size > 44:
        f = font("Black", f.size - 4)
    d.text((90, 168), title, font=f, fill=WHITE, anchor="ls")
    d.rounded_rectangle([90, 186, 90 + 120, 194], radius=4, fill=GREEN)


def draw_subtitle(img, text):
    if not text:
        return
    d = ImageDraw.Draw(img)
    lines = wrap(d, text, F_SUB, 1600)
    lh = 52
    bh = lh * len(lines) + 30
    top = H - 34 - bh
    maxw = max(d.textlength(l_, font=F_SUB) for l_ in lines)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.rounded_rectangle([W / 2 - maxw / 2 - 34, top, W / 2 + maxw / 2 + 34, top + bh], radius=16,
                         fill=(0, 0, 0, 200))
    for i, l_ in enumerate(lines):
        od.text((W / 2, top + 15 + lh * i + lh / 2), l_, font=F_SUB, fill=WHITE, anchor="mm")
    img.alpha_composite(ov)


def draw_credit(img, name, x, y, right=False, dark=False):
    q = G["quellen"].get(name)
    if not q:
        return
    txt = f"Bild: {q['autor']} · {q['lizenz']} · Wikimedia Commons"
    d = ImageDraw.Draw(img)
    tw = d.textlength(txt, font=F_CREDIT)
    x0 = x - tw - 16 if right else x
    d.rounded_rectangle([x0, y - 16, x0 + tw + 16, y + 16], radius=8, fill=(0, 0, 0, 150))
    d.text((x0 + 8, y), txt, font=F_CREDIT, fill=(220, 225, 230), anchor="lm")


def bullets(img, items, shown, rts, t, x0, y0, maxw, fnt=None, lh=None, gap=34, badge=True):
    """Nummerierte Stichpunkte; Element i erscheint zur Zeit rts[i] mit Animation."""
    fnt = fnt or F_BULLET
    d = ImageDraw.Draw(img)
    avail = maxw - (90 if badge else 0)
    longest = max((d.textlength(wd, font=fnt) for b in items for wd in b.split()), default=0)
    if longest > avail:  # einzelnes langes Wort: Schrift verkleinern
        fnt = font("Bold", int(fnt.size * avail / longest))
    lh = lh or int(fnt.size * 1.22)
    y = y0
    for i, b in enumerate(items):
        lines = wrap(d, b, fnt, maxw - (90 if badge else 0))
        hgt = lh * len(lines)
        if i < shown:
            a = (t - rts[i]) / 0.45 if rts[i] is not None else 1

            def fn(dd, dx, dy, i=i, y=y, lines=lines, hgt=hgt):
                cx = x0 + 30 + dx
                cy = y + min(hgt, lh) / 2
                if badge:
                    dd.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=GREEN if i % 2 == 0 else TEAL)
                    dd.text((cx, cy), str(i + 1), font=F_BADGE, fill=BG1, anchor="mm")
                tx = x0 + (82 if badge else 0) + dx
                for j, l_ in enumerate(lines):
                    dd.text((tx, y + lh * j + lh / 2), l_, font=fnt, fill=WHITE, anchor="lm")
            layer_in(img, fn, a)
        y += hgt + gap
    return y


# ====================================================================== Folien


def render_slide(si, t, shown, sub, rts):
    s = G["slides"][si]
    dur = G["plan"][si]["n"] / FPS
    key = (si, "static")
    if key not in G["cache"]:
        G["cache"].clear()
        base = G["bg"].copy()
        if s["typ"] not in ("titel", "kapitel"):
            draw_header(base, s)
        G["cache"][key] = base
    img = G["cache"][key].copy()
    fn = SLIDE_FUNCS.get(s["typ"], slide_punkte)
    fn(img, s, t, dur, shown, rts)
    draw_subtitle(img, sub)
    # Fortschrittsbalken
    d = ImageDraw.Draw(img)
    prog = (G["plan"][si]["f0"] + t * FPS) / G["total"]
    d.rectangle([0, H - 7, int(W * prog), H], fill=GREEN)
    return img


def slide_titel(img, s, t, dur, shown, rts):
    name = s["opts"].get("bild")
    if name:
        pic, _ = kenburns(load_pic(name), W, H, t, dur, zmax=1.15)
        pic = pic.filter(ImageFilter.GaussianBlur(2))
        img.paste(pic)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        g = np.linspace(235, 120, W)[None, :].repeat(H, 0)
        ov.putalpha(Image.fromarray(g.astype("uint8")))
        dark = Image.new("RGBA", (W, H), BG1 + (255,))
        dark.putalpha(ov.getchannel("A"))
        img.alpha_composite(dark)
        draw_credit(img, name, W - 30, 40, right=True)
    m = G["meta"]
    a1 = ease(t / 0.8)

    def head(d, dx, dy):
        draw_pill(d, m.get("fach", "Lernvideo").upper(), 120 + dx, 300, GREEN)
    layer_in(img, head, t / 0.6)

    def title(d, dx, dy):
        f = F_HUGE
        lines = wrap(d, s["title"] or m.get("titel", ""), f, 1500)
        for i, l_ in enumerate(lines):
            d.text((120 + dx, 400 + i * 130 + dy), l_, font=f, fill=WHITE, anchor="lt")
        y = 400 + len(lines) * 130 + 20
        d.rounded_rectangle([120 + dx, y, 300 + dx, y + 10], radius=5, fill=GREEN)
        d.text((120 + dx, y + 50), m.get("untertitel", ""), font=F_LEAD, fill=(200, 230, 225), anchor="lt")
    layer_in(img, title, (t - 0.3) / 0.8, dy=30, dx=0)


def slide_kapitel(img, s, t, dur, shown, rts):
    d = ImageDraw.Draw(img)
    e = ease(t / 0.7)
    num = s["arg"] or ""
    r = int(150 * (0.6 + 0.4 * e))
    cx, cy = 560, 470
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    for k in range(3):  # pulsierende Ringe
        rr = r + 30 + k * 34 + 10 * math.sin(t * 2 + k)
        ld.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=GREEN + (int(90 - k * 25),), width=4)
    ld.ellipse([cx - r, cy - r, cx + r, cy + r], fill=GREEN + (255,))
    ld.text((cx, cy + 8), num, font=font("Black", int(190 * (0.6 + 0.4 * e))), fill=BG1, anchor="mm")
    lay.putalpha(lay.getchannel("A").point(lambda v: int(v * e)))
    img.alpha_composite(lay)

    def txt(dd, dx, dy):
        dd.text((820 + dx, 395), f"KAPITEL {num}", font=F_TAGBIG, fill=TEAL, anchor="ls")
        lines = wrap(dd, s["title"], F_CHAP, 1000)
        for i, l_ in enumerate(lines):
            dd.text((820 + dx, 420 + i * 108), l_, font=F_CHAP, fill=WHITE, anchor="lt")
    layer_in(img, txt, (t - 0.2) / 0.6, dx=80)


def slide_bild(img, s, t, dur, shown, rts):
    name = s["opts"]["bild"]
    src = load_pic(name)
    diag = is_diagram(src) or s["opts"].get("einpassen", "").startswith("j")
    focus = tuple(float(v) for v in s["opts"].get("fokus", "0.5,0.5").split(","))
    items = s["elems"]
    wide = src.width / src.height > 2.0 and items and s["opts"].get("layout") != "normal"
    if wide:
        bw, bh, bx, by = 1740, min(560, int(1740 * src.height / src.width) + 40), 90, 240
        pic, _ = kenburns(src, bw, bh, t, dur, focus, zmax=1.06, contain=diag)
        paste_rounded(img, pic, bx, by)
        draw_credit(img, name, bx + bw - 14, by + bh - 26, right=True)
        # Stichpunkte als Chips darunter
        d = ImageDraw.Draw(img)
        x = 90
        y = by + bh + 40
        for i, b in enumerate(items):
            w_ = d.textlength(b, font=F_CHIP) + 90
            if x + w_ > W - 90:
                x = 90
                y += 84
            if i < shown:
                a = (t - rts[i]) / 0.45 if rts[i] is not None else 1

                def fn(dd, dx, dy, x=x, y=y, b=b, i=i, w_=w_):
                    dd.rounded_rectangle([x, y + dy, x + w_, y + 66 + dy], radius=33, fill=CARD,
                                         outline=GREEN if i % 2 == 0 else TEAL, width=3)
                    dd.ellipse([x + 16, y + 21 + dy, x + 40, y + 45 + dy], fill=GREEN if i % 2 == 0 else TEAL)
                    dd.text((x + 56, y + 33 + dy), b, font=F_CHIP, fill=WHITE, anchor="lm")
                layer_in(img, fn, a, dx=0, dy=30)
            x += w_ + 20
        return
    bw, bh, bx, by = 1060, 640, 90, 232
    if not items:
        bw, bx = 1740, 90
    pic, _ = kenburns(src, bw, bh, t, dur, focus, zmax=1.08 if diag else 1.14, contain=diag)
    paste_rounded(img, pic, bx, by)
    draw_credit(img, name, bx + bw - 14, by + bh - 26, right=True)
    if items:
        bullets(img, items, shown, rts, t, 1210, 270, 640)


def label_positions(targets, top=236, bottom=870, h=70):
    n = len(targets)
    if not n:
        return []
    order = sorted(range(n), key=lambda i: targets[i])
    span = bottom - top - h
    step = min(h + 40, span / max(1, n - 1)) if n > 1 else 0
    used = n * h + (n - 1) * (step - h) if n > 1 else h
    start = max(top, min(bottom - used, (sum(targets) / n) - used / 2))
    pos = [0] * n
    for k, i in enumerate(order):
        pos[i] = start + k * step
    return pos


def slide_beschriftung(img, s, t, dur, shown, rts):
    name = s["opts"]["bild"]
    src = load_pic(name)
    labels = []
    for e in s["elems"]:
        m = re.match(r"(.*?)\s*@\s*([\d.]+)\s*,\s*([\d.]+)", e)
        txt = m.group(1) if m else e
        name_, _, desc = txt.partition("|")
        labels.append(dict(name=name_.strip(), desc=desc.strip(),
                           pt=(float(m.group(2)), float(m.group(3))) if m else None))
    bh = 600
    bw = min(980, int(bh * src.width / src.height))
    bx, by = (W - bw) // 2, 250
    focus = tuple(float(v) for v in s["opts"].get("fokus", "0.5,0.4").split(","))
    pic, tf = kenburns(src, bw, bh, t, dur, focus, zmax=1.05, contain=is_diagram(src))
    paste_rounded(img, pic, bx, by)
    draw_credit(img, name, bx + bw - 14, by + bh - 26, right=True)
    pts = [(bx + tf(l_["pt"][0] * src.width, l_["pt"][1] * src.height)[0],
            by + tf(l_["pt"][0] * src.width, l_["pt"][1] * src.height)[1]) for l_ in labels]
    left = [i for i in range(len(labels)) if pts[i][0] < bx + bw / 2]
    right = [i for i in range(len(labels)) if i not in left]
    info = s["opts"].get("info")
    lw = bx - 90
    ys = {}
    for side in (left, right):
        pos = label_positions([pts[i][1] - 35 for i in side])
        for k, i in enumerate(side):
            ys[i] = pos[k]
    d = ImageDraw.Draw(img)
    for i, l_ in enumerate(labels):
        if i >= shown:
            continue
        a = (t - rts[i]) / 0.5 if rts[i] is not None else 1
        is_left = i in left
        y = ys[i]
        hgt = 70 if l_["desc"] else 54
        x0 = 45 if is_left else bx + bw + 45
        x1 = x0 + lw
        px, py = pts[i]

        def fn(dd, dx, dy, x0=x0, x1=x1, y=y, hgt=hgt, l_=l_, px=px, py=py, is_left=is_left):
            ax = x1 if is_left else x0
            ay = y + hgt / 2
            dd.line([(ax, ay), (px, py)], fill=YELLOW, width=4)
            dd.ellipse([px - 11, py - 11, px + 11, py + 11], fill=YELLOW, outline=BG1, width=3)
            dd.rounded_rectangle([x0 + dx, y, x1 + dx, y + hgt], radius=14, fill=CARD, outline=YELLOW, width=3)
            if l_["desc"]:
                fs = F_LABEL_S
                while dd.textlength(l_["desc"], font=fs) > x1 - x0 - 30 and fs.size > 16:
                    fs = font("SemiBold", fs.size - 1)
                dd.text((x0 + 18 + dx, y + 24), l_["name"], font=F_LABEL, fill=WHITE, anchor="lm")
                dd.text((x0 + 18 + dx, y + 52), l_["desc"], font=fs, fill=(185, 225, 215), anchor="lm")
            else:
                dd.text((x0 + 18 + dx, y + hgt / 2), l_["name"], font=F_LABEL, fill=WHITE, anchor="lm")
        layer_in(img, fn, a, dx=-30 if is_left else 30)
    if info and shown > len(labels):
        a = (t - rts[len(labels)]) / 0.5 if rts[len(labels)] is not None else 1
        nm, _, ds = info.partition("|")
        side_left = len(left) <= len(right)
        x0 = 45 if side_left else bx + bw + 45
        y = 700

        def fn(dd, dx, dy, x0=x0):
            dd.rounded_rectangle([x0, y + dy, x0 + lw, y + 160 + dy], radius=16, fill=GREEN)
            dd.text((x0 + 20, y + 36 + dy), nm.strip(), font=F_LABEL, fill=BG1, anchor="lm")
            for j, ln in enumerate(wrap(dd, ds.strip(), F_LABEL_S, lw - 40)):
                dd.text((x0 + 20, y + 80 + j * 32 + dy), ln, font=F_LABEL_S, fill=BG1, anchor="lm")
        layer_in(img, fn, a, dx=0, dy=30)


def slide_animation(img, s, t, dur, shown, rts):
    name = s["opts"]["animation"]
    spec = A.ANIMATIONEN[name]
    inner = spec.get("labels_inside")
    items = s["elems"]
    if inner or not items:
        box = (90, 232, 1830, 872)
    else:
        box = (90, 232, 1170, 872)
    x0, y0, x1, y1 = box
    lay = Image.new("RGBA", (x1 - x0, y1 - y0), CARD + (255,))
    spec["fn"](lay, t, dur, shown, rts, items)
    mask = Image.new("L", lay.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, lay.width - 1, lay.height - 1], radius=26, fill=255)
    sh = Image.new("RGBA", (lay.width + 80, lay.height + 80), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([40, 48, lay.width + 40, lay.height + 48], radius=26, fill=(0, 0, 0, 150))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)), (x0 - 40, y0 - 40))
    img.paste(lay, (x0, y0), mask)
    if items and not inner:
        bullets(img, items, shown, rts, t, 1220, 270, 620)


def slide_tabelle(img, s, t, dur, shown, rts):
    rows = s["rows"]
    head, body = rows[0], rows[1:]
    cols = [560, 250, 930]
    x0, y0 = 90, 240
    rh = 88
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x0 + sum(cols), y0 + 76], radius=16, fill=GREEN)
    x = x0
    for c, w_ in zip(head, cols):
        d.text((x + 28, y0 + 38), c, font=F_TH, fill=BG1, anchor="lm")
        x += w_
    for i, r in enumerate(body):
        y = y0 + 90 + i * rh
        if i >= shown:
            d.rounded_rectangle([x0, y, x0 + sum(cols), y + rh - 10], radius=14, fill=(255, 255, 255, 10))
            continue
        a = (t - rts[i]) / 0.45 if rts[i] is not None else 1

        def fn(dd, dx, dy, y=y, r=r, i=i):
            dd.rounded_rectangle([x0 + dx, y, x0 + sum(cols) + dx, y + rh - 10], radius=14,
                                 fill=CARD if i % 2 == 0 else CARD2)
            xx = x0 + dx
            dd.text((xx + 28, y + (rh - 10) / 2), r[0], font=F_TD_B, fill=WHITE, anchor="lm")
            xx += cols[0]
            ja = r[1].lower().startswith("j")
            col = ORANGE if ja else GREEN
            dd.rounded_rectangle([xx + 24, y + 14, xx + 174, y + rh - 24], radius=22, fill=col)
            dd.text((xx + 99, y + (rh - 10) / 2), r[1], font=F_TD_B, fill=BG1, anchor="mm")
            xx += cols[1]
            dd.text((xx + 28, y + (rh - 10) / 2), r[2], font=F_TD, fill=WHITE, anchor="lm")
        layer_in(img, fn, a)


def slide_begriffe(img, s, t, dur, shown, rts):
    items = [e.partition("=") for e in s["elems"]]
    n = len(items)
    rows = math.ceil(n / 2)
    cw, gap = 855, 30
    chh = min(196, (640 - (rows - 1) * 20) / rows)
    d = ImageDraw.Draw(img)
    for i, (term, _, expl) in enumerate(items):
        col, row = i % 2, i // 2
        x = 90 + col * (cw + gap)
        y = 236 + row * (chh + 20)
        if i >= shown:
            d.rounded_rectangle([x, y, x + cw, y + chh], radius=18, fill=(255, 255, 255, 10))
            continue
        a = (t - rts[i]) / 0.45 if rts[i] is not None else 1

        def fn(dd, dx, dy, x=x, y=y, term=term.strip(), expl=expl.strip(), i=i):
            dd.rounded_rectangle([x, y + dy, x + cw, y + chh + dy], radius=18, fill=CARD)
            dd.rounded_rectangle([x, y + dy, x + 12, y + chh + dy], radius=6, fill=GREEN if i % 2 == 0 else TEAL)
            dd.text((x + 40, y + 46 + dy), term, font=F_TERM, fill=GREEN if i % 2 == 0 else TEAL, anchor="lm")
            for j, ln in enumerate(wrap(dd, expl, F_EXPL, cw - 80)[:2]):
                dd.text((x + 40, y + 102 + j * 44 + dy), ln, font=F_EXPL, fill=WHITE, anchor="lm")
        layer_in(img, fn, a, dx=0, dy=30)


def slide_merksatz(img, s, t, dur, shown, rts):
    text = s["opts"].get("text", "")
    d = ImageDraw.Draw(img)
    e = ease(t / 0.8)
    x0, y0, x1, y1 = 190, 280, 1730, 800
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rounded_rectangle([x0, y0, x1, y1], radius=30, fill=CARD + (255,), outline=GREEN + (255,), width=5)
    # Glühbirne
    cx, cy = x0 + 130, y0 + 140
    glow = 0.5 + 0.5 * math.sin(t * 3)
    ld.ellipse([cx - 60 - 10 * glow, cy - 60 - 10 * glow, cx + 60 + 10 * glow, cy + 60 + 10 * glow],
               fill=YELLOW + (60,))
    ld.ellipse([cx - 48, cy - 56, cx + 48, cy + 40], fill=YELLOW + (255,))
    ld.rectangle([cx - 24, cy + 36, cx + 24, cy + 70], fill=(200, 200, 210, 255))
    ld.line([(cx - 24, cy + 48), (cx + 24, cy + 48)], fill=BG1 + (255,), width=4)
    ld.line([(cx - 24, cy + 60), (cx + 24, cy + 60)], fill=BG1 + (255,), width=4)
    lines = wrap(ld, text, F_MERK, x1 - x0 - 380)
    ty = (y0 + y1) / 2 - len(lines) * 40
    for i, l_ in enumerate(lines):
        ld.text((x0 + 280, ty + i * 80), l_, font=F_MERK, fill=WHITE, anchor="lt")
    lay.putalpha(lay.getchannel("A").point(lambda v: int(v * e)))
    img.alpha_composite(lay, (0, int(40 * (1 - e))))


def slide_punkte(img, s, t, dur, shown, rts):
    bullets(img, s["elems"], shown, rts, t, 120, 270, 1650, fnt=F_BULLET_L, gap=40)


def slide_quellen(img, s, t, dur, shown, rts):
    d = ImageDraw.Draw(img)
    y = 236
    items = list(G["quellen"].items())
    colw = 860
    for i, (fn, q) in enumerate(items):
        col = i % 2
        row = i // 2
        x = 90 + col * (colw + 20)
        yy = y + row * 98
        d.rounded_rectangle([x, yy, x + colw, yy + 86], radius=12, fill=CARD)
        d.text((x + 20, yy + 28), q["motiv"], font=F_Q_B, fill=GREEN, anchor="lm")
        d.text((x + 20, yy + 62), f"{q['autor']} · {q['lizenz']} · Wikimedia Commons", font=F_Q,
               fill=(210, 220, 225), anchor="lm")
    rows = math.ceil(len(items) / 2)
    d.text((90, y + rows * 98 + 30), "Animationen & Grafiken ohne Quellenangabe: selbst erstellt · "
           "Details und Links in quellen.md", font=F_Q, fill=(170, 185, 190), anchor="lm")


SLIDE_FUNCS = dict(titel=slide_titel, kapitel=slide_kapitel, bild=slide_bild, beschriftung=slide_beschriftung,
                   animation=slide_animation, tabelle=slide_tabelle, begriffe=slide_begriffe,
                   merksatz=slide_merksatz, punkte=slide_punkte, quellen=slide_quellen)

# ====================================================================== Frame-Renderer

XFADE = 14  # Frames Überblendung


def slide_state(si, lf):
    """Zustand einer Folie bei lokalem Frame lf: (t, shown, sub, reveal_times)."""
    p = G["plan"][si]
    lf = max(0, min(p["n"] - 1, lf))
    shown, sub = 0, ""
    for g in p["segs"]:
        if g["f0"] - p["f0"] <= lf:
            shown, sub = g["shown"], g["sub"]
            if lf < g["f0"] - p["f0"] + g["n"]:
                break
        else:
            break
    return lf / FPS, shown, sub, G["reveal"][si]


def frame_at(fi):
    for si, p in enumerate(G["plan"]):
        if fi < p["f0"] + p["n"]:
            break
    p = G["plan"][si]
    lf = fi - p["f0"]
    t, shown, sub, rts = slide_state(si, lf)
    xf = si > 0 and lf < XFADE
    img = render_slide(si, t, shown, "" if xf else sub, rts)
    if xf:
        pp = G["plan"][si - 1]
        t2, sh2, _, rts2 = slide_state(si - 1, pp["n"] - 1)
        prev = render_slide(si - 1, t2 + lf / FPS, sh2, "", rts2)
        G["cache"].clear()
        a = ease((lf + 1) / (XFADE + 1))
        img = Image.blend(prev, img, a)
        draw_subtitle(img, sub)
    return img.convert("RGB").tobytes()


def init_worker(g):
    G.update(g)
    G["cache"] = {}
    G["pics"] = {}


# ====================================================================== Hauptprogramm


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lernvideo aus skript.md + bilder/ erzeugen")
    ap.add_argument("ordner")
    ap.add_argument("--voice-dir", default=os.environ.get("PIPER_VOICES", "voices"),
                    help="Ordner mit Piper-Stimmen (.onnx + .onnx.json)")
    ap.add_argument("--nur", type=int, nargs="*", help="nur diese Folien (Nummern ab 0) – zum Testen")
    ap.add_argument("--entwurf", action="store_true", help="schneller Testlauf (ultrafast)")
    ap.add_argument("--frames", type=float, nargs="*", help="nur Standbilder zu diesen Sekunden speichern")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args(argv)

    folder = os.path.abspath(a.ordner)
    meta, slides = parse_skript(os.path.join(folder, "skript.md"))
    chapter = None
    for s in slides:
        if s["typ"] == "kapitel":
            chapter = f"Kapitel {s['arg']} · {s['title']}"
        elif s["typ"] in ("quellen",):
            s["tag"] = "Abspann"
        elif s["typ"] == "punkte" and chapter is None:
            s["tag"] = "Überblick"
        else:
            s["tag"] = chapter or meta.get("fach", "")
        if s["typ"] == "punkte" and s["title"].lower().startswith("fazit"):
            s["tag"] = "Fazit"
    if a.nur:
        slides = [slides[i] for i in a.nur]
    work = os.path.join(folder, "build")
    cache = os.path.join(work, "audio")
    os.makedirs(cache, exist_ok=True)

    stimme = Stimme(meta, a.voice_dir, cache)
    quellen = parse_quellen(folder)
    plan, audio, sr = build_timeline(slides, stimme, quellen)
    total = sum(p["n"] for p in plan)
    # Einblendezeiten je Element (Sekunden ab Folienstart)
    reveal = []
    for p in plan:
        rts = []
        prev = 0
        for g in p["segs"]:
            while len(rts) < g["shown"]:
                rts.append((g["f0"] - p["f0"]) / FPS if g["shown"] > prev and g["f0"] > p["f0"] else None)
            prev = g["shown"]
        rts += [None] * 50
        reveal.append(rts)
    print(f"{len(slides)} Folien, Dauer {total / FPS:.1f} s ({total / FPS / 60:.2f} min)")

    voice = render_audio(audio, sr, total)
    vpath = os.path.join(work, "stimme.wav")
    write_wav(vpath, voice, sr)
    inputs = ["-i", vpath]
    fc = "[1:a]aresample=48000,pan=stereo|c0=c0|c1=c0[v];"
    if meta.get("musik", "ja").lower().startswith("j"):
        mpath = os.path.join(work, "musik.wav")
        write_wav(mpath, synth_music(total / FPS + 1), 44100)
        inputs += ["-i", mpath]
        fc = ("[1:a]aresample=48000,pan=stereo|c0=c0|c1=c0,asplit=2[v][vsc];"
              "[2:a]aresample=48000,pan=stereo|c0=c0|c1=c0,volume=0.22[m0];"
              "[m0][vsc]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=600[m];"
              "[v][m]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
    else:
        fc += "[v]loudnorm=I=-16:TP=-1.5[aout]"

    g = dict(slides=slides, plan=plan, total=total, reveal=reveal, folder=folder, meta=meta,
             quellen=quellen, bg=make_background())
    init_worker(g)

    if a.frames:
        os.makedirs(os.path.join(work, "frames"), exist_ok=True)
        for sec in a.frames:
            fi = min(total - 1, int(sec * FPS))
            im = Image.frombytes("RGB", (W, H), frame_at(fi))
            p = os.path.join(work, "frames", f"frame_{sec:07.2f}.png")
            im.save(p)
            print(p)
        return 0

    out = os.path.join(folder, meta.get("ausgabe", "lernvideo.mp4"))
    if a.nur:
        out = os.path.join(work, "test.mp4")
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-"] + inputs +
        ["-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
         "-c:v", "libx264", "-preset", "ultrafast" if a.entwurf else "slow", "-crf", "23", "-tune", "animation",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS * 4),
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", "-shortest", out],
        stdin=subprocess.PIPE)
    with Pool(a.jobs, initializer=init_worker, initargs=(g,)) as pool:
        for k, buf in enumerate(pool.imap(frame_at, range(total), chunksize=8)):
            ff.stdin.write(buf)
            if k % (FPS * 20) == 0:
                print(f"  {k / total * 100:5.1f} %", flush=True)
    ff.stdin.close()
    ff.wait()
    mb = os.path.getsize(out) / 1e6
    print(f"Fertig: {out} ({mb:.1f} MB)")
    return 0
