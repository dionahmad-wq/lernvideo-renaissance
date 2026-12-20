# Lernvideo: Mythos Renaissance? – Renaissance & Reformation

**Video:** [`renaissance_lernvideo.mp4`](renaissance_lernvideo.mp4) (1920×1080, H.264 + AAC, ca. 6:40 Min.)

Kapitel: 1 Zwei Meinungen (Flammarion vs. Schilling, mit Bildern + Quiz) · 2 Neues Menschenbild · 3 Kunst ·
4 Wissenschaft & Technik · 5 Reformation · 6 Fazit · Zusammenfassung „Das musst du wissen“

Extras: Quizfragen mit Countdown, Fun Facts, Hintergrundmusik und Soundeffekte (selbst synthetisiert).

Bilder in `bilder/` (gemeinfrei, Wikimedia Commons): Flammarion-Holzstich (1888), Luther von Lucas Cranach (1529),
Landung des Kolumbus von John Vanderlyn, Astrolabium.

## Selbst neu bauen
- `inhalt.py` – Folientexte und Sprechtext
- `make_video.py` – Folien (Pillow), Stimme (Piper, `de_DE-thorsten-high`), Schnitt (ffmpeg)

```bash
pip install pillow numpy piper-tts
python3 make_video.py --voice de_DE-thorsten-high.onnx --images bilder
```
