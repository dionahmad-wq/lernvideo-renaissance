# Lernvideo: Die Zelle, die Biomembran und der Transport durch die Membran

**Video:** [`zelle_membran_lernvideo.mp4`](zelle_membran_lernvideo.mp4) – 1920×1080, 30 fps, H.264 + AAC, ca. 6:40 Min.

Kapitel: Intro · 1 Aufbau einer Zelle · 2 Aufbau der Biomembran · 3 Passiver Transport ·
4 Aktiver Transport & Vesikeltransport · 5 Vergleichstabelle · 6 Fachbegriffe („Das musst du wissen“) · Fazit · Bildquellen

## Dateien
- `skript.md` – Sprechtext + Folienaufbau (das ist die einzige Datei, die man für ein neues Thema schreiben muss)
- `bilder/` – Bilder (Wikimedia Commons, deutsch beschriftet), Quellen in `quellen.md`
- `bilder_vorbereiten.py` – lädt nichts herunter, sondern bearbeitet die Wikimedia-Originale
  (SVG → PNG, englische Beschriftung entfernen/übersetzen)

## Neu bauen
```bash
pip install pillow numpy piper-tts cairosvg edge-tts
# Piper-Stimme (falls edge-tts nicht erreichbar ist):
mkdir -p voices && cd voices
curl -LO https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/de/de_DE/thorsten/high/de_DE-thorsten-high.onnx
curl -LO https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/de/de_DE/thorsten/high/de_DE-thorsten-high.onnx.json
cd ..
python3 make_video.py bio_zelle_membran --voice-dir voices
```
Stimme: zuerst edge-tts (de-DE-ConradNeural), sonst Piper, sonst espeak-ng – automatisch.

## Neues Thema
Ordner anlegen (z. B. `chemie_atome/`) mit `skript.md`, `bilder/` und `quellen.md`, dann
`python3 make_video.py chemie_atome`. Folientypen in `skript.md`:
`titel`, `punkte`, `kapitel N`, `bild`, `beschriftung` (Labels mit `@ x,y` als Anteil der Bildgröße),
`animation` (siehe `lernvideo/animationen.py`), `tabelle`, `begriffe`, `merksatz`, `quellen`.
`[+]` im Sprechtext blendet das nächste Element genau an dieser Stelle ein.
Testen: `--frames 10 60 120` speichert nur Standbilder, `--nur 3 4` rendert nur einzelne Folien.
