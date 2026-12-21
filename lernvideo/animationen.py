"""Selbst gezeichnete Animationen (Pillow) für Biologie-Lernvideos.

Jede Animation ist eine Funktion fn(lay, t, dur, shown, rts, items):
  lay   – RGBA-Fläche, auf die gezeichnet wird
  t     – Sekunden seit Folienbeginn, dur – Foliendauer
  shown – Anzahl eingeblendeter Elemente, rts[i] – Einblendezeit von Element i (oder None)
  items – die Elemente aus skript.md
Neue Animationen einfach unten in ANIMATIONEN eintragen.
"""
import math

import numpy as np
from PIL import Image, ImageDraw

from .stil import (GREEN, TEAL, WHITE, YELLOW, ORANGE, RED, BLUE, PURPLE, BG1, CARD, GREY,
                   F_ANIM, F_ANIM_S, F_ANIM_B)

HEAD = (255, 120, 80)
TAIL = (255, 214, 120)
WATER = (70, 150, 255)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def alpha_of(i, shown, rts, t, d=0.5):
    if i >= shown:
        return 0.0
    if rts[i] is None:
        return 1.0
    return ease((t - rts[i]) / d)


def overlay(lay, a, fn):
    """fn(draw) auf eigener Ebene zeichnen und mit Deckkraft a einblenden."""
    if a <= 0:
        return
    if a >= 1:
        fn(ImageDraw.Draw(lay))
        return
    o = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    fn(ImageDraw.Draw(o))
    o.putalpha(o.getchannel("A").point(lambda v: int(v * a)))
    lay.alpha_composite(o)


def jig(i, t, amp=8):
    return (amp * math.sin(1.7 * t + i * 1.31) + amp * 0.5 * math.sin(3.1 * t + i * 0.7),
            amp * math.cos(1.3 * t + i * 2.17) + amp * 0.5 * math.sin(2.7 * t + i * 1.9))


def arrow(d, p0, p1, color, width=12, head=30):
    x0, y0 = p0
    x1, y1 = p1
    ang = math.atan2(y1 - y0, x1 - x0)
    bx, by = x1 - head * math.cos(ang), y1 - head * math.sin(ang)
    d.line([(x0, y0), (bx, by)], fill=color, width=width)
    left = (bx + head * 0.6 * math.cos(ang + math.pi / 2), by + head * 0.6 * math.sin(ang + math.pi / 2))
    right = (bx + head * 0.6 * math.cos(ang - math.pi / 2), by + head * 0.6 * math.sin(ang - math.pi / 2))
    d.polygon([(x1, y1), left, right], fill=color)


def ball(d, x, y, r, color, plus=False):
    d.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=tuple(int(c * 0.6) for c in color[:3]), width=2)
    d.ellipse([x - r * 0.55, y - r * 0.6, x - r * 0.05, y - r * 0.15], fill=(255, 255, 255, 110))
    if plus:
        d.line([(x - r * 0.45, y), (x + r * 0.45, y)], fill=BG1, width=3)
        d.line([(x, y - r * 0.45), (x, y + r * 0.45)], fill=BG1, width=3)


def pill(d, x, y, text, color, fnt=None, anchor="l", fill=None, txt=None):
    fnt = fnt or F_ANIM
    tw = d.textlength(text, font=fnt)
    h = fnt.size + 20
    if anchor == "r":
        x -= tw + 36
    elif anchor == "c":
        x -= (tw + 36) / 2
    d.rounded_rectangle([x, y - h / 2, x + tw + 36, y + h / 2], radius=h / 2, fill=fill or (10, 20, 24, 230),
                        outline=color, width=3)
    d.text((x + 18, y), text, font=fnt, fill=txt or color, anchor="lm")
    return x, x + tw + 36


def bilayer(d, x0, x1, ym, t, gaps=(), r=10, sp=24, tail=30, alpha=255, wiggle=True):
    """Waagerechte Phospholipid-Doppelschicht. gaps: Liste (xa, xb) ohne Lipide."""
    n = int((x1 - x0) / sp)
    for k in range(n + 1):
        x = x0 + k * sp
        if any(a <= x <= b for a, b in gaps):
            continue
        w = 2.5 * math.sin(t * 2 + k * 0.6) if wiggle else 0
        for sgn in (-1, 1):
            hy = ym + sgn * (tail + r + 4)
            for off in (-4, 4):
                pts = []
                for j in range(6):
                    yy = hy - sgn * (r + j * tail / 5)
                    pts.append((x + off + w * 0.4 + 2.2 * math.sin(j * 1.6 + k), yy))
                d.line(pts, fill=TAIL + (alpha,), width=3)
            d.ellipse([x - r + w * 0.4, hy - r, x + r + w * 0.4, hy + r], fill=HEAD + (alpha,),
                      outline=(160, 60, 40, alpha), width=2)


def bilayer_halfheight(r=10, tail=30):
    return tail + 2 * r + 4


def path_pos(pts, u):
    """Position entlang eines Polygonzugs, u in 0..1."""
    u = max(0.0, min(1.0, u))
    segs = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    tot = sum(segs) or 1
    s = u * tot
    for i, L in enumerate(segs):
        if s <= L or i == len(segs) - 1:
            f = s / L if L else 0
            return (pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f)
        s -= L
    return pts[-1]


# ------------------------------------------------------------------ Transport-Szenen


def transport_scene(lay, t, dur, mode):
    """Gemeinsame Szene für Diffusion, erleichterte Diffusion und aktiven Transport."""
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    ym = h * 0.5
    hh = bilayer_halfheight()
    rng = np.random.RandomState({"diff": 1, "erl": 2, "akt": 3}[mode])
    xl, xr = 60, w - 230
    if mode == "diff":
        gate_xs = [xl + (xr - xl) * f for f in (0.2, 0.5, 0.8)]
        gaps = [(gx - 22, gx + 22) for gx in gate_xs]
    else:
        gate_xs = [xl + (xr - xl) * 0.5]
        gaps = [(gate_xs[0] - 70, gate_xs[0] + 70)]
    top = (30, ym - hh - 30)
    bot = (ym + hh + 30, h - 30)
    # Hintergrund-Färbung: hohe Konzentration kräftiger
    d.rectangle([0, 0, w, ym - hh], fill=(40, 80, 90, 255) if mode != "akt" else (60, 70, 100, 255))
    d.rectangle([0, ym + hh, w, h], fill=(26, 44, 50, 255))
    bilayer(d, 0, w, ym, t, gaps)
    color = {"diff": (255, 120, 170), "erl": GREEN, "akt": (255, 190, 60)}[mode]
    n_hi, n_lo, n_cross = 22, 5, 8
    first, last = 1.0, max(2.0, dur - 2.6)
    tcs = np.linspace(first, last, n_cross) + rng.uniform(-0.3, 0.3, n_cross)
    parts = []
    hi_reg, lo_reg = (top, bot) if mode != "akt" else (top, bot)
    for i in range(n_hi + n_lo):
        reg = hi_reg if i < n_hi else lo_reg
        parts.append([rng.uniform(xl + 20, xr - 20), rng.uniform(reg[0] + 15, reg[1] - 15)])
    # Teilchen, die die Membran durchqueren
    cross_idx = list(range(n_cross)) if mode != "akt" else list(range(n_hi, n_hi + n_lo))[:n_cross]
    if mode == "akt":
        n_cross = len(cross_idx)
        tcs = tcs[:n_cross]
    dur_c = 1.8
    active_pulse = 0
    for k, i in enumerate(cross_idx):
        gx = gate_xs[k % len(gate_xs)]
        start = parts[i]
        if mode == "akt":  # von unten (wenig) nach oben (viel)
            end = (rng.uniform(xl + 20, xr - 20), rng.uniform(top[0] + 15, top[1] - 15))
            via = [(gx, ym + hh + 20), (gx, ym - hh - 20)]
        else:
            end = (rng.uniform(xl + 20, xr - 20), rng.uniform(bot[0] + 15, bot[1] - 15))
            via = [(gx, ym - hh - 20), (gx, ym + hh + 20)]
        u = (t - tcs[k]) / dur_c
        if u <= 0:
            continue
        if u >= 1:
            parts[i] = list(end)
            continue
        p = path_pos([tuple(start), via[0], via[1], end], smooth(u))
        parts[i] = [p[0], p[1], "x"]
        if mode == "akt" and 0.15 < u < 0.6:
            active_pulse = max(active_pulse, 1 - abs(u - 0.35) / 0.25)
    # Bounce-Teilchen bei erleichterter Diffusion (prallen ab)
    for i, p in enumerate(parts):
        if len(p) == 3:
            x, y = p[0], p[1]
        else:
            jx, jy = jig(i, t, 7)
            x, y = p[0] + jx, p[1] + jy
            if mode == "erl" and i in (12, 15, 18):
                ph = (t * 0.45 + i * 0.3) % 1
                yy = top[1] - 10 - 70 * abs(math.sin(math.pi * ph))
                x, y = p[0], yy
        ball(d, x, y, 15, color, plus=(mode == "erl"))
    # Proteine
    if mode == "erl":
        gx = gate_xs[0]
        for sx in (-1, 1):
            d.rounded_rectangle([gx + sx * 30 - 24, ym - hh - 18, gx + sx * 30 + 24, ym + hh + 18], radius=22,
                                fill=(40, 150, 220, 255), outline=(20, 90, 140, 255), width=3)
        pill(d, gx, ym - hh - 60, "Kanalprotein", BLUE, F_ANIM_S, anchor="c")
    if mode == "akt":
        gx = gate_xs[0]
        d.rounded_rectangle([gx - 62, ym - hh - 24, gx + 62, ym + hh + 24], radius=30, fill=(170, 100, 50, 255),
                            outline=(110, 60, 30, 255), width=4)
        d.rounded_rectangle([gx - 16, ym - hh - 10, gx + 16, ym + hh + 10], radius=14, fill=(70, 40, 20, 255))
        pill(d, gx + 75, ym + 18, "Transportprotein", ORANGE, F_ANIM_S)
        # ATP-Blitz
        ax, ay = gx - 150, ym + hh + 70
        g = 0.4 + 0.6 * active_pulse
        rr = 46 + 14 * active_pulse
        d.ellipse([ax - rr - 12, ay - rr - 12, ax + rr + 12, ay + rr + 12], fill=(255, 230, 80, int(90 * g)))
        d.ellipse([ax - rr, ay - rr, ax + rr, ay + rr], fill=(255, 210, 60, 255))
        d.text((ax, ay), "ATP", font=F_ANIM_B, fill=BG1, anchor="mm")
        bolt = [(ax + 52, ay - 20), (ax + 86, ay - 20), (ax + 72, ay), (ax + 96, ay), (ax + 60, ay + 40),
                (ax + 70, ay + 10), (ax + 50, ay + 10)]
        d.polygon(bolt, fill=(255, 230, 80, int(255 * g)))
    # Beschriftung & Richtungspfeil
    pill(d, 24, 40, "hohe Konzentration", WHITE, F_ANIM_S)
    pill(d, 24, h - 40, "niedrige Konzentration", WHITE, F_ANIM_S)
    axx = w - 110
    pulse = 0.5 + 0.5 * math.sin(t * 3)
    if mode == "akt":
        arrow(d, (axx, h - 70), (axx, 70), (255, 120, 80, 255), width=22, head=48)
        pill(d, axx - 40, h * 0.72, "gegen das Gefälle", (255, 120, 80), F_ANIM_S, anchor="r")
    else:
        arrow(d, (axx, 70), (axx, h - 70), GREEN + (int(200 + 55 * pulse),), width=22, head=48)


def anim_diffusion(lay, t, dur, shown, rts, items):
    transport_scene(lay, t, dur, "diff")


def anim_erleichtert(lay, t, dur, shown, rts, items):
    transport_scene(lay, t, dur, "erl")


def anim_aktiv(lay, t, dur, shown, rts, items):
    transport_scene(lay, t, dur, "akt")


def anim_selektiv(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    ym = h * 0.55
    hh = bilayer_halfheight()
    gxs = [w * 0.2, w * 0.45, w * 0.7]
    d.rectangle([0, 0, w, ym - hh], fill=(34, 62, 72, 255))
    bilayer(d, 0, w, ym, t, [(g - 20, g + 20) for g in gxs])
    rng = np.random.RandomState(9)
    # kleine Teilchen (dürfen durch)
    period = 4.0
    for i in range(9):
        gx = gxs[i % 3]
        ph = ((t + i * period / 9) % period) / period
        sx = gx + rng.uniform(-140, 140)
        ex = gx + rng.uniform(-140, 140)
        p = path_pos([(sx, 40), (gx, ym - hh - 10), (gx, ym + hh + 10), (ex, h - 40)], smooth(ph))
        a = min(1, ph * 6, (1 - ph) * 6)
        ball(d, p[0], p[1], 13, GREEN + (int(255 * a),))
    # große Teilchen (prallen ab)
    for i in range(5):
        x = w * (0.1 + 0.17 * i) + 20
        ph = (t * 0.5 + i * 0.37) % 1
        y = ym - hh - 34 - 150 * abs(math.sin(math.pi * ph))
        ball(d, x, y, 30, RED)
    # Legende
    x0 = w - 330
    d.rounded_rectangle([x0, 26, w - 24, 166], radius=16, fill=(10, 20, 24, 230))
    ball(d, x0 + 40, 66, 13, GREEN)
    d.line([(x0 + 70, 66), (x0 + 82, 78), (x0 + 104, 52)], fill=GREEN, width=6)
    d.text((x0 + 120, 66), "kommt durch", font=F_ANIM_S, fill=WHITE, anchor="lm")
    ball(d, x0 + 40, 126, 22, RED)
    d.line([(x0 + 72, 114), (x0 + 98, 140)], fill=RED, width=6)
    d.line([(x0 + 98, 114), (x0 + 72, 140)], fill=RED, width=6)
    d.text((x0 + 120, 126), "bleibt draußen", font=F_ANIM_S, fill=WHITE, anchor="lm")
    pill(d, 24, h - 40, "Zellinneres", WHITE, F_ANIM_S)
    pill(d, 24, 40, "außen", WHITE, F_ANIM_S)


def anim_parfuem(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    # Raum
    d.rectangle([0, h - 70, w, h], fill=(40, 52, 58, 255))
    d.rectangle([w - 250, 60, w - 120, 250], outline=(90, 120, 130, 255), width=6)  # Fenster
    d.line([(w - 185, 60), (w - 185, 250)], fill=(90, 120, 130, 255), width=4)
    # Flasche
    bx, by = 150, h - 70
    d.rounded_rectangle([bx - 55, by - 170, bx + 55, by], radius=22, fill=(200, 120, 220, 230),
                        outline=(240, 200, 255, 255), width=4)
    d.rectangle([bx - 18, by - 205, bx + 18, by - 170], fill=(220, 220, 230, 255))
    d.rounded_rectangle([bx - 26, by - 235, bx + 26, by - 205], radius=8, fill=(240, 180, 255, 255))
    nx, ny = bx + 30, by - 222
    # Person rechts
    px, py = w - 230, h - 70
    d.ellipse([px - 45, py - 330, px + 45, py - 240], fill=(255, 205, 160, 255))
    d.rounded_rectangle([px - 70, py - 235, px + 70, py], radius=40, fill=(60, 150, 200, 255))
    smell = ease((t - dur * 0.55) / 0.6)
    if smell > 0:
        overlay(lay, smell, lambda dd: (dd.rounded_rectangle([px - 190, py - 440, px + 10, py - 370], radius=30,
                                                              fill=(255, 255, 255, 255)),
                                         dd.text((px - 90, py - 405), "Mmh, Parfüm!", font=F_ANIM_S,
                                                 fill=BG1, anchor="mm")))
    # Sprühstoß
    rng = np.random.RandomState(4)
    n = 70
    spray_t = 0.5
    for i in range(n):
        t0 = spray_t + rng.uniform(0, 2.5)
        tx, ty = rng.uniform(60, w - 60), rng.uniform(40, h - 110)
        u = (t - t0) / 5.5
        if u <= 0:
            continue
        e = 1 - (1 - min(1, u)) ** 2
        x = nx + (tx - nx) * e
        y = ny + (ty - ny) * e
        jx, jy = jig(i, t, 10 * e)
        r = 7 + 3 * (i % 3)
        col = [(255, 120, 200), (200, 140, 255), (255, 170, 220)][i % 3]
        ball(d, x + jx, y + jy, r, col + (230,))
    if t < spray_t + 0.6 and t > spray_t - 0.1:
        for k in range(5):
            ang = -0.5 + k * 0.25
            d.line([(nx + 10, ny), (nx + 10 + 60 * math.cos(ang), ny + 60 * math.sin(ang))],
                   fill=(255, 255, 255, 180), width=3)
    pill(d, 24, 40, "Duftteilchen verteilen sich im Raum", (255, 150, 220), F_ANIM_S)


def anim_osmose(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    cx = w / 2
    x0, x1 = 70, w - 70
    bottom = h - 90
    p = smooth((t - 1.0) / max(1, dur - 2.5))
    lvl0 = 230
    dl = 110 * p
    levels = (lvl0 + dl, lvl0 - dl)  # links sinkt, rechts steigt
    rng = np.random.RandomState(5)
    for side, (a, b) in enumerate(((x0, cx - 8), (cx + 8, x1))):
        lv = levels[side]
        d.rectangle([a, lv, b, bottom], fill=(50, 120, 220, 150))
        d.line([(a, lv), (b, lv)], fill=(150, 200, 255, 255), width=4)
    # Gefäß
    d.line([(x0, 120), (x0, bottom), (x1, bottom), (x1, 120)], fill=(220, 230, 235, 255), width=8)
    # Membran (gestrichelt)
    for y in range(130, int(bottom), 26):
        d.line([(cx, y), (cx, y + 14)], fill=YELLOW, width=8)
    # Wasserteilchen
    for i in range(46):
        side = 0 if i < 26 else 1
        a, b = ((x0 + 15, cx - 25), (cx + 25, x1 - 15))[side]
        xn, yn = rng.uniform(0, 1), rng.uniform(0.05, 0.95)
        lv = levels[side]
        x = a + (b - a) * xn
        y = lv + (bottom - lv) * yn
        jx, jy = jig(i, t, 6)
        ball(d, x + jx, y + jy, 7, (120, 200, 255, 255))
    # Wasserteilchen, die nach rechts wandern
    for k in range(10):
        tc = 0.8 + k * max(0.5, (dur - 3) / 10)
        u = (t - tc) / 1.4
        if 0 < u < 1:
            y = bottom - 60 - (k % 4) * 60
            xs = path_pos([(cx - 120, y), (cx, y - 10), (cx + 120, y)], smooth(u))
            ball(d, xs[0], xs[1], 8, (150, 220, 255, 255))
    # gelöste Stoffe (groß, passen nicht durch)
    for i in range(14):
        side = 0 if i < 3 else 1
        a, b = ((x0 + 40, cx - 50), (cx + 50, x1 - 40))[side]
        xn, yn = rng.uniform(0, 1), rng.uniform(0.15, 0.9)
        lv = levels[side]
        jx, jy = jig(i + 50, t, 5)
        ball(d, a + (b - a) * xn + jx, lv + (bottom - lv) * yn + jy, 20, YELLOW)
    arrow(d, (cx - 110, 70), (cx + 110, 70), (120, 200, 255, 255), width=14, head=34)
    d.text((cx, 30), "Wasser", font=F_ANIM, fill=(150, 210, 255), anchor="mm")
    pill(d, x0 + 10, h - 40, "wenig gelöste Stoffe", WHITE, F_ANIM_S)
    pill(d, x1 - 10, h - 40, "viele gelöste Stoffe", YELLOW, F_ANIM_S, anchor="r")
    pill(d, cx + 18, 150, "Membran", YELLOW, F_ANIM_S)


def anim_rosine(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    # Glas mit Wasser
    gx0, gx1, gy0, gy1 = w / 2 - 330, w / 2 + 330, 90, h - 40
    d.rectangle([gx0, gy0 + 40, gx1, gy1], fill=(50, 120, 220, 120))
    d.line([(gx0, gy0), (gx0, gy1), (gx1, gy1), (gx1, gy0)], fill=(220, 235, 240, 255), width=8)
    cx, cy = w / 2, (gy0 + gy1) / 2 + 30
    p = smooth((t - 0.8) / max(1.0, dur - 2.2))
    R = 78 + 82 * p
    amp = 0.13 * (1 - p) + 0.012
    col = tuple(int(a + (b - a) * p) for a, b in zip((85, 45, 40), (150, 60, 95)))
    pts = []
    for k in range(120):
        th = 2 * math.pi * k / 120
        rr = R * (1 + amp * math.sin(7 * th + 1) + amp * 0.7 * math.sin(13 * th + 2) + amp * 0.4 * math.sin(23 * th))
        pts.append((cx + 1.25 * rr * math.cos(th), cy + rr * math.sin(th)))
    d.polygon(pts, fill=col + (255,), outline=tuple(int(c * 0.6) for c in col) + (255,))
    # Falten
    nf = int(6 * (1 - p))
    for k in range(nf):
        a0 = k * 1.1
        d.arc([cx - R * 0.8, cy - R * 0.5 + k * 8, cx + R * 0.6, cy + R * 0.4 + k * 6], 200 + a0 * 20, 260 + a0 * 20,
              fill=tuple(int(c * 0.55) for c in col) + (255,), width=4)
    d.ellipse([cx - R * 0.7, cy - R * 0.7, cx - R * 0.2, cy - R * 0.35], fill=(255, 255, 255, int(40 + 80 * p)))
    # Wassertropfen strömen hinein
    for i in range(16):
        ang = 2 * math.pi * i / 16 + 0.2
        ph = ((t * 0.6 + i * 0.37) % 1)
        rad = R * 1.25 + 160 * (1 - ph)
        x = cx + 1.25 * rad * math.cos(ang) * 0.85
        y = cy + rad * math.sin(ang) * 0.85
        if gx0 + 20 < x < gx1 - 20 and gy0 + 50 < y < gy1 - 10:
            ball(d, x, y, 8, (140, 210, 255, int(255 * min(1, (1 - ph) * 4))))
    a1 = 1 - ease((t - dur * 0.55) / 0.6)
    a2 = ease((t - dur * 0.55) / 0.6)
    overlay(lay, a1, lambda dd: pill(dd, 30, 40, "vorher: klein und schrumpelig", WHITE, F_ANIM_S))
    overlay(lay, a2, lambda dd: pill(dd, 30, 40, "nachher: hat Wasser aufgenommen, größer", GREEN, F_ANIM_S))


def membrane_curve(xs, ym, cx, depth, width):
    return [(x, ym + depth * math.exp(-((x - cx) / width) ** 2)) for x in xs]


def draw_mem_line(d, pts):
    d.line(pts, fill=(255, 160, 50, 255), width=30, joint="curve")
    d.line(pts, fill=(255, 220, 140, 255), width=10, joint="curve")


def vesicle_scene(lay, t, dur, exo):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    ym = h * 0.36
    cx = w * 0.45
    P = 6.0
    t0 = 0.5
    u = 0 if t < t0 else ((t - t0) % P) / P
    if exo:
        u = 1 - u
    # Zellinneres
    d.rectangle([0, ym, w, h], fill=(70, 60, 30, 255))
    xs = list(np.linspace(-20, w + 20, 160))
    cargo_r = 40
    if u < 0.2:
        depth, width, ves = 0, 110, None
        cy = ym - 190 + (130 * smooth(u / 0.2))
    elif u < 0.55:
        k = smooth((u - 0.2) / 0.35)
        depth, width, ves = 170 * k, 110, None
        cy = ym - 60 + 175 * k
    elif u < 0.7:
        k = smooth((u - 0.55) / 0.15)
        depth, width, ves = 170 * (1 - k), 110 - 30 * k, None
        cy = ym + 115
        ves = (cx, ym + 115, k)
    else:
        k = smooth((u - 0.7) / 0.3)
        depth, width = 0, 110
        cy = ym + 115 + 150 * k
        ves = (cx, cy, 1)
    pts = membrane_curve(xs, ym, cx, depth, width)
    if ves:
        vx, vy, k = ves
        rr = cargo_r + 34
        al = int(255 * min(1, k * 2))
        d.ellipse([vx - rr, vy - rr, vx + rr, vy + rr], outline=(255, 160, 50, al), width=30)
        d.ellipse([vx - rr + 10, vy - rr + 10, vx + rr - 10, vy + rr - 10], outline=(255, 220, 140, al), width=10)
    draw_mem_line(d, pts)
    # Fracht
    for j, (ox, oy, c) in enumerate(((-16, -10, (120, 220, 255)), (18, -8, (90, 240, 160)), (0, 18, (255, 120, 170)))):
        ball(d, cx + ox, cy + oy, 17, c)
    if ves and ves[2] >= 1:
        lx = cx + 130
        d.line([(cx + 80, ves[1]), (lx, ves[1])], fill=WHITE, width=3)
        pill(d, lx, ves[1], "Vesikel (Bläschen)", WHITE, F_ANIM_S)
    pill(d, 24, 40, "außerhalb der Zelle", WHITE, F_ANIM_S)
    pill(d, 24, h - 40, "Zellinneres", YELLOW, F_ANIM_S)
    pill(d, w - 190, ym - 50, "Zellmembran", ORANGE, F_ANIM_S, anchor="r")
    ax = w - 110
    if exo:
        arrow(d, (ax, h - 60), (ax, 110), GREEN, width=22, head=48)
        d.text((ax, h * 0.6), "raus", font=F_ANIM_B, fill=WHITE, anchor="mm", stroke_width=6, stroke_fill=GREEN)
    else:
        arrow(d, (ax, 110), (ax, h - 60), GREEN, width=22, head=48)
        d.text((ax, h * 0.6), "rein", font=F_ANIM_B, fill=WHITE, anchor="mm", stroke_width=6, stroke_fill=GREEN)


def anim_endozytose(lay, t, dur, shown, rts, items):
    vesicle_scene(lay, t, dur, exo=False)


def anim_exozytose(lay, t, dur, shown, rts, items):
    vesicle_scene(lay, t, dur, exo=True)


# ------------------------------------------------------------------ Membran-Aufbau


def big_lipid(d, cx, cy, scale, alpha, t, hl_head=0.0, hl_tail=0.0):
    r = 70 * scale
    a = int(255 * alpha)
    if a <= 0:
        return
    # Schwänze
    for off in (-0.45, 0.45):
        pts = []
        for j in range(12):
            yy = cy + r + 10 * scale + j * 26 * scale
            pts.append((cx + off * r + 10 * scale * math.sin(j * 1.2 + t * 2 + off * 3), yy))
        col = TAIL if hl_tail <= 0 else tuple(int(c + (255 - c) * 0.3 * hl_tail) for c in TAIL)
        d.line(pts, fill=col + (a,), width=int(16 * scale), joint="curve")
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=HEAD + (a,), outline=(160, 60, 40, a), width=int(5 * scale))
    if hl_head > 0:
        rr = r + 14 + 6 * math.sin(t * 4)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=WATER + (int(a * hl_head),), width=6)
    if hl_tail > 0:
        d.rounded_rectangle([cx - r * 0.9, cy + r + 4, cx + r * 0.9, cy + r + 310 * scale],
                            radius=20, outline=YELLOW + (int(a * hl_tail * (0.6 + 0.4 * math.sin(t * 4))),), width=5)


def anim_phospholipid(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    a1, a2, a3 = (alpha_of(i, shown, rts, t, 0.7) for i in range(3))
    mol_alpha = 1 - a3
    # Wassertropfen um den Kopf
    cx, cy = 420, 150
    if mol_alpha > 0:
        big_lipid(d, cx, cy, 1.0, mol_alpha, t, hl_head=a1 * (1 - a2 * 0.6), hl_tail=a2)
        for k in range(8):
            ang = k * 2 * math.pi / 8 + t * 0.6
            x, y = cx + 120 * math.cos(ang), cy + 105 * math.sin(ang)
            if y < cy + 60:
                ball(d, x, y, 10, WATER + (int(255 * a1 * mol_alpha),))
        if a1 > 0:
            overlay(lay, a1 * mol_alpha, lambda dd: (
                dd.line([(cx + 95, cy), (720, cy)], fill=WATER, width=4),
                pill(dd, 730, cy - 26, "hydrophiler Kopf", WATER, F_ANIM_B),
                dd.text((750, cy + 34), "= wasserliebend", font=F_ANIM, fill=WHITE, anchor="lm")))
        if a2 > 0:
            overlay(lay, a2 * mol_alpha, lambda dd: (
                dd.line([(cx + 75, 400), (720, 400)], fill=YELLOW, width=4),
                pill(dd, 730, 374, "hydrophobe Schwänze", YELLOW, F_ANIM_B),
                dd.text((750, 434), "= wasserabweisend", font=F_ANIM, fill=WHITE, anchor="lm")))
    if a3 > 0:
        def lay3(dd):
            ym = h / 2 + 10
            hh = bilayer_halfheight(14, 44)
            dd.rectangle([0, 0, w, ym - hh - 10], fill=(40, 90, 160, 255))
            dd.rectangle([0, ym + hh + 10, w, h], fill=(40, 90, 160, 255))
            for k in range(14):
                x = (k * 130 + t * 25) % (w + 40) - 20
                ball(dd, x, 40 + (k % 3) * 40, 8, (140, 200, 255, 255))
                ball(dd, (x * 1.3 + 60) % w, h - 40 - (k % 3) * 40, 8, (140, 200, 255, 255))
            bilayer(dd, 0, w - 520, ym, t, r=14, sp=34, tail=44)
            dd.text((40, ym - hh - 60), "Wasser", font=F_ANIM_B, fill=WHITE, anchor="lm")
            dd.text((40, ym + hh + 60), "Wasser", font=F_ANIM_B, fill=WHITE, anchor="lm")
            x0 = w - 480
            dd.rounded_rectangle([x0, ym - 150, w - 30, ym + 150], radius=20, fill=(10, 20, 24, 235),
                                 outline=GREEN, width=3)
            dd.text((x0 + 30, ym - 95), "Doppelschicht", font=F_ANIM_B, fill=GREEN, anchor="lm")
            dd.text((x0 + 30, ym - 20), "Köpfe → zum Wasser", font=F_ANIM, fill=WHITE, anchor="lm")
            dd.text((x0 + 30, ym + 40), "Schwänze → nach innen", font=F_ANIM, fill=WHITE, anchor="lm")
            arrow(dd, (w - 560, ym - hh + 4), (w - 560, ym - hh - 70), WATER, width=8, head=22)
            arrow(dd, (w - 560, ym + hh - 4), (w - 560, ym + hh + 70), WATER, width=8, head=22)
        overlay(lay, a3, lay3)


MEM_PROTEINS = ["Kanalprotein", "Carrierprotein", "integrales Protein", "peripheres Protein", "Glykoprotein",
                "Cholesterin"]


def anim_membran(lay, t, dur, shown, rts, items):
    d = ImageDraw.Draw(lay)
    w, h = lay.size
    ym = h * 0.52
    r, sp, tail = 12, 28, 40
    hh = bilayer_halfheight(r, tail)
    d.rectangle([0, 0, w, ym - hh], fill=(30, 58, 70, 255))
    d.rectangle([0, ym + hh, w, h], fill=(48, 44, 30, 255))
    xs = dict(kanal=230, carrier=520, integral=820, peripher=1100, glyko=1390)
    gaps = [(xs["kanal"] - 70, xs["kanal"] + 70), (xs["carrier"] - 75, xs["carrier"] + 75),
            (xs["integral"] - 60, xs["integral"] + 60), (xs["glyko"] - 55, xs["glyko"] + 55)]
    bilayer(d, 0, w, ym, t, gaps, r=r, sp=sp, tail=tail)
    labels = items or MEM_PROTEINS
    hl = [alpha_of(i, shown, rts, t, 0.6) for i in range(len(labels))]
    cur = shown - 1
    glow = lambda i: (0.5 + 0.5 * math.sin(t * 5)) if i == cur else 0

    def outline_glow(box, i, radius=30):
        g = glow(i)
        if g > 0:
            dd = d
            dd.rounded_rectangle([box[0] - 10, box[1] - 10, box[2] + 10, box[3] + 10], radius=radius,
                                 outline=(255, 255, 255, int(200 * g)), width=5)
    # Kanalprotein
    x = xs["kanal"]
    for sx in (-1, 1):
        d.rounded_rectangle([x + sx * 34 - 26, ym - hh - 20, x + sx * 34 + 26, ym + hh + 20], radius=24,
                            fill=(40, 150, 220, 255), outline=(20, 90, 140, 255), width=3)
    outline_glow((x - 64, ym - hh - 20, x + 64, ym + hh + 20), 0)
    # Carrierprotein
    x = xs["carrier"]
    d.rounded_rectangle([x - 70, ym - hh - 26, x + 70, ym + hh + 26], radius=50, fill=(150, 100, 220, 255),
                        outline=(90, 50, 150, 255), width=3)
    d.ellipse([x - 24, ym - 50, x + 24, ym - 2], fill=(60, 30, 100, 255))
    ball(d, x, ym - 26 + 8 * math.sin(t * 2), 14, YELLOW)
    outline_glow((x - 70, ym - hh - 26, x + 70, ym + hh + 26), 1, 50)
    # integrales Protein
    x = xs["integral"]
    d.rounded_rectangle([x - 55, ym - hh - 34, x + 55, ym + hh + 34], radius=44, fill=(30, 180, 170, 255),
                        outline=(10, 110, 100, 255), width=3)
    outline_glow((x - 55, ym - hh - 34, x + 55, ym + hh + 34), 2, 44)
    # peripheres Protein (innen aufliegend)
    x = xs["peripher"]
    d.ellipse([x - 70, ym + hh - 14, x + 70, ym + hh + 70], fill=(90, 200, 110, 255), outline=(40, 120, 60, 255),
              width=3)
    outline_glow((x - 70, ym + hh - 14, x + 70, ym + hh + 70), 3, 40)
    # Glykoprotein mit Zuckerkette
    x = xs["glyko"]
    d.rounded_rectangle([x - 50, ym - hh - 24, x + 50, ym + hh + 24], radius=40, fill=(30, 180, 170, 255),
                        outline=(10, 110, 100, 255), width=3)
    chain = [(x, ym - hh - 24), (x, ym - hh - 60), (x - 26, ym - hh - 92), (x + 24, ym - hh - 96),
             (x - 40, ym - hh - 128), (x + 40, ym - hh - 132)]
    d.line([chain[0], chain[1], chain[2], chain[4]], fill=(120, 190, 255, 255), width=5)
    d.line([chain[1], chain[3], chain[5]], fill=(120, 190, 255, 255), width=5)
    for p in chain[1:]:
        d.regular_polygon((p[0], p[1], 15), 6, fill=(90, 170, 255, 255), outline=(40, 90, 160, 255))
    outline_glow((x - 50, ym - hh - 150, x + 50, ym + hh + 24), 4, 40)
    # Cholesterin
    chol = [380, 680, 960, 1240, 1560, 1640]
    for k, cxx in enumerate(chol):
        for sgn in (-1, 1):
            yy = ym + sgn * (tail / 2 + 6)
            d.rounded_rectangle([cxx - 9, yy - 22, cxx + 9, yy + 22], radius=9, fill=(255, 240, 60, 255),
                                outline=(170, 150, 0, 255), width=2)
    if glow(5) > 0:
        for cxx in chol:
            d.ellipse([cxx - 26, ym - 52, cxx + 26, ym + 52], outline=(255, 255, 255, int(200 * glow(5))), width=4)
    # Beschriftungen (nacheinander)
    lab_pos = [(xs["kanal"], 50, ym - hh - 20), (xs["carrier"], 50, ym - hh - 26),
               (xs["integral"], 50, ym - hh - 34), (xs["peripher"], h - 50, ym + hh + 70),
               (xs["glyko"], 50, ym - hh - 150), (chol[-2], h - 50, ym + tail / 2 + 28)]
    for i, lab in enumerate(labels[:6]):
        a = hl[i]
        if a <= 0:
            continue
        lx, ly, ty = lab_pos[i]

        def fn(dd, lx=lx, ly=ly, ty=ty, lab=lab, i=i):
            col = [BLUE, PURPLE, TEAL, GREEN, (120, 190, 255), YELLOW][i]
            dd.line([(lx, ly), (lx, ty)], fill=col, width=4)
            dd.ellipse([lx - 8, ty - 8, lx + 8, ty + 8], fill=col)
            pill(dd, lx, ly, lab, col, F_ANIM, anchor="c")
        overlay(lay, a, fn)
    pill(d, w - 24, ym - hh - 60, "außen", WHITE, F_ANIM_S, anchor="r")
    pill(d, w - 24, ym + hh + 60, "innen", YELLOW, F_ANIM_S, anchor="r")


ANIMATIONEN = {
    "diffusion": dict(fn=anim_diffusion),
    "erleichtert": dict(fn=anim_erleichtert),
    "aktiv": dict(fn=anim_aktiv),
    "selektiv": dict(fn=anim_selektiv),
    "parfuem": dict(fn=anim_parfuem),
    "osmose": dict(fn=anim_osmose),
    "rosine": dict(fn=anim_rosine),
    "endozytose": dict(fn=anim_endozytose),
    "exozytose": dict(fn=anim_exozytose),
    "phospholipid": dict(fn=anim_phospholipid, labels_inside=True),
    "membran": dict(fn=anim_membran, labels_inside=True),
}
