#!/usr/bin/env python3
"""Erzeugt das Lernvideo: Folien (Pillow) + Stimme (Piper) + Schnitt (ffmpeg).

Aufruf: python3 make_video.py --voice PFAD/de_DE-thorsten-high.onnx
"""
import argparse, math, os, re, subprocess, sys, wave
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from inhalt import SLIDES, SPEAK

W, H, FPS = 1920, 1080, 25
BG1, BG2 = (14, 17, 30), (24, 28, 48)
YELLOW, TEAL, WHITE, GREY = (255, 210, 63), (46, 196, 182), (245, 245, 250), (150, 156, 180)
FONTDIR = "/usr/share/fonts/opentype/inter/"
TRANS = 6  # Frames für Einblend-Übergänge


def font(weight, size):
    return ImageFont.truetype(FONTDIR + f"Inter-{weight}.otf", size)


F_TAG, F_TITLE, F_BULLET = font("Bold", 30), font("Black", 80), font("Bold", 50)
F_SUB, F_BADGE, F_SUM = font("SemiBold", 40), font("Black", 32), font("Bold", 40)


# ---------------------------------------------------------------- Audio
def speak_text(t):
    for a, b in SPEAK:
        t = t.replace(a, b)
    return t


def tts(text, path, voice):
    if os.path.exists(path):
        return
    subprocess.run([sys.executable, "-m", "piper", "-m", voice, "-f", path,
                    "--length-scale", "1.05"],
                   input=speak_text(text).encode(), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def read_wav(path):
    with wave.open(path) as w:
        return w.getframerate(), w.readframes(w.getnframes())


# ---------------------------------------------------------------- Grafik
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
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    from PIL import ImageChops
    return ImageChops.add(img, glow)


BG = None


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


def draw_subtitle(d, img, text):
    if not text:
        return
    lines = wrap(d, text, F_SUB, 1560)
    lh = 54
    bh = lh * len(lines) + 34
    top = H - 40 - bh
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    maxw = max(d.textlength(l, font=F_SUB) for l in lines)
    od.rounded_rectangle([W / 2 - maxw / 2 - 36, top, W / 2 + maxw / 2 + 36, top + bh],
                         radius=18, fill=(0, 0, 0, 190))
    img.alpha_composite(ov)
    d2 = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d2.text((W / 2, top + 17 + lh * i + lh / 2), l, font=F_SUB, fill=WHITE, anchor="mm")


def render(slide, shown, sub, progress):
    img = BG.copy().convert("RGBA")
    d = ImageDraw.Draw(img)
    k = slide["kind"]
    if k == "title":
        draw_tag(d, "Geschichte · Lernvideo", 160, 250, TEAL)
        d.text((150, 330), slide["title"], font=font("Black", 140), fill=YELLOW)
        d.rectangle([160, 535, 560, 549], fill=TEAL)
        d.text((160, 590), slide["subtitle"], font=font("Bold", 50), fill=WHITE)
        d.text((160, 670), "Renaissance  ·  Humanismus  ·  Kunst  ·  Wissenschaft  ·  Reformation",
               font=font("Medium", 34), fill=GREY)
    elif k == "chapter":
        num = str(slide["num"])
        d.text((W - 120, H / 2 - 20), num, font=font("Black", 620), fill=(32, 38, 62), anchor="rm")
        d.text((160, 360), f"KAPITEL {num}", font=font("Black", 60), fill=TEAL)
        d.text((155, 440), slide["title"], font=font("Black", 130), fill=WHITE)
        d.rectangle([160, 610, 460, 626], fill=YELLOW)
    elif k == "content":
        draw_tag(d, slide["chapter"], 120, 70)
        d.text((120, 150), slide["title"], font=F_TITLE, fill=WHITE)
        d.rectangle([122, 265, 302, 275], fill=YELLOW)
        y = 330
        for i, b in enumerate(slide["bullets"]):
            lines = wrap(d, b, F_BULLET, 1500)
            if i < shown:
                cx, cy = 165, y + 33
                d.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=YELLOW if i % 2 == 0 else TEAL)
                d.text((cx, cy), str(i + 1), font=F_BADGE, fill=BG1, anchor="mm")
                for j, l in enumerate(lines):
                    d.text((230, y + 33 + j * 64), l, font=F_BULLET, fill=WHITE, anchor="lm")
            y += 64 * len(lines) + 50
    elif k == "summary":
        d.text((120, 90), slide["title"], font=font("Black", 96), fill=YELLOW)
        d.rectangle([122, 222, 362, 233], fill=TEAL)
        y = 290
        for i, b in enumerate(slide["bullets"]):
            if i < shown:
                cx, cy = 150, y + 26
                d.rounded_rectangle([cx - 24, cy - 24, cx + 24, cy + 24], radius=10, fill=TEAL)
                d.line([(cx - 11, cy + 1), (cx - 3, cy + 10), (cx + 12, cy - 10)], fill=BG1, width=7)
                d.text((200, cy), b, font=F_SUM, fill=WHITE, anchor="lm")
            y += 88
    draw_subtitle(d, img, sub)
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 8, W, H], fill=(40, 45, 70))
    d.rectangle([0, H - 8, int(W * progress), H], fill=YELLOW)
    return img.convert("RGB")


# ---------------------------------------------------------------- Untertitel-Aufteilung
def split_sub(text, maxlen=95):
    parts = re.split(r"(?<=[.!?:])\s+", text)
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
    ap.add_argument("--work", default="build")
    ap.add_argument("--out", default="renaissance_lernvideo.mp4")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    BG = make_background()

    # 1) Sprachaufnahmen erzeugen und Zeitplan berechnen
    sr = None
    pcm = bytearray()
    timeline = []  # (slide_idx, shown, subtitle, n_frames)
    for si, s in enumerate(SLIDES):
        for li, (shown, text) in enumerate(s["lines"]):
            p = os.path.join(a.work, f"s{si:02d}_{li:02d}.wav")
            tts(text, p, a.voice)
            rate, data = read_wav(p)
            sr = sr or rate
            spf = sr // FPS
            last = li == len(s["lines"]) - 1
            pause = 0.35 if not last else (1.0 if s["kind"] in ("chapter", "title") else 0.7)
            speech_frames = math.ceil(len(data) / 2 / spf)
            total = speech_frames + round(pause * FPS)
            pcm += data + b"\x00\x00" * (total * spf - len(data) // 2)
            chunks = split_sub(text)
            lens = [len(c) for c in chunks]
            acc = 0
            for ci, c in enumerate(chunks):
                if ci < len(chunks) - 1:
                    n = round(speech_frames * lens[ci] / sum(lens))
                else:
                    n = total - acc
                timeline.append((si, shown, c, n))
                acc += n
    total_frames = sum(t[3] for t in timeline)
    with wave.open(os.path.join(a.work, "voice.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(bytes(pcm))
    print(f"Dauer: {total_frames / FPS:.1f} s, Audio: {len(pcm) / 2 / sr:.2f} s, Zustände: {len(timeline)}")

    # 2) Frames rendern und direkt an ffmpeg übergeben
    ff = subprocess.Popen([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", os.path.join(a.work, "voice.wav"),
        "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage", "-crf", "22",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-af", "loudnorm=I=-16:TP=-1.5", "-movflags", "+faststart", "-shortest", a.out],
        stdin=subprocess.PIPE)
    done, prev_img, prev_key = 0, None, None
    for si, shown, sub, n in timeline:
        img = render(SLIDES[si], shown, sub, (done + n) / total_frames)
        key = (si, shown)
        start = 0
        if prev_img is not None and key != prev_key and n > TRANS:
            for f in range(1, TRANS + 1):
                ff.stdin.write(Image.blend(prev_img, img, f / TRANS).tobytes())
            start = TRANS
        raw = img.tobytes()
        for _ in range(n - start):
            ff.stdin.write(raw)
        done += n
        prev_img, prev_key = img, key
        print(f"\r{done}/{total_frames} Frames", end="", flush=True)
    ff.stdin.close()
    ff.wait()
    print("\nFertig:", a.out)


if __name__ == "__main__":
    main()
