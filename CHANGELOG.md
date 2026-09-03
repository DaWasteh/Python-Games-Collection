# Changelog

Alle wesentlichen Änderungen dieses Projekts werden hier dokumentiert.

## [1.1.0] - 2026-09-03

### Gemeinsam

- Gemeinsamen grafischen Launcher mit Prozessisolierung, letterbox-korrekter Touch-/Mausbedienung und belastbaren Exitcodes modernisiert.
- Python 3.10 bis 3.12 und Pygame 2.6 als getestete Laufzeitbasis vereinheitlicht.
- Reproduzierbare Ruff-, Flake8-, Unittest- und Windows-PyInstaller-Pipeline ergänzt.
- Laufzeit-, Entwicklungs- und Build-Abhängigkeiten voneinander getrennt.
- Projektweite MIT-Lizenz eindeutig dokumentiert.

### Psykanoid

- Ball-Lebensbesitz und Punktezuordnung getrennt; Mehrspieler-Deadlock behoben.
- Kreis-gegen-Rechteck-Kollisionen inklusive Penetrationsauflösung implementiert.
- NumPy aus der Audiosynthese entfernt und Mixerformat korrigiert.
- Feste 60-Hz-Simulation, 30-FPS-Idle-Limit und begrenzte Partikel eingeführt.
- Menüs, HUD, Maussteuerung, Fullscreen-Fallback und Fokusverlust-Pause überarbeitet.
- Regressionstests für Geometrie, Lebenszyklen, Reset, Rendering und Audio ergänzt.

### PyTank

- Mixerkanäle und echte interleavte 16-Bit-Stereo-Puffer korrigiert.
- Exakte Mute-Wiederherstellung und unabhängige Nutzereinstellungen implementiert.
- Subpixel-Bewegung für Spieler, Gegner, Projektile und Partikel ergänzt.
- Screen-Shake aus der Weltphysik entfernt und Tank-gegen-Tank-Kollisionen ergänzt.
- Co-op-Game-over korrigiert: ausgeschiedene Spieler beenden das Match nicht vorzeitig.
- Karten-Vorschauen von der globalen Zufallsquelle isoliert.
- Briefings pausieren die Simulation und lassen sich sofort überspringen.
- Font-, Text-, Panel-, Glow-, Hintergrund- und Welt-Layer-Caches eingeführt.
- Partikel, Projektile, Soundcache und gleichzeitige Gegner begrenzt.
- Sound-LRU threadsicher gemacht und Audio-/Effekt-Zufall vom Gameplay-RNG isoliert.
- UI/HUD, Eingabe, Touchschutz, Spawnwarnungen und Trefferfeedback überarbeitet.
- 35 Headless-Regressionstests für Gameplay, Karten, Audio und Rendering ergänzt.

## [1.0.0] - 2026-07-14

- Erster stabiler Stand mit gemeinsamem Launcher, Psykanoid und PyTank.
- Grundlegende Gameplay-, Grafik- und Soundkorrekturen für beide Spiele veröffentlicht.

[1.1.0]: https://github.com/DaWasteh/Python-Games-Collection/compare/v1.0...v1.1
[1.0.0]: https://github.com/DaWasteh/Python-Games-Collection/releases/tag/v1.0
