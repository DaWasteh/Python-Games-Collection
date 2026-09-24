# Changelog

Alle wesentlichen Änderungen dieses Projekts werden hier dokumentiert.

## [1.2.0] - 2026-09-24

### Gemeinsam

- Launcher grafisch überarbeitet: animierter Hintergrund, Live-Vorschaubilder je Spiel und hervorgehobene Auswahl.
- Launcher startet ein Spiel nicht mehr doppelt, wenn zwei Bestätigungen im selben Frame eintreffen, und meldet einen Fehlercode, wenn sich das Fenster nach einem Spiel nicht wieder öffnen lässt.
- Python 3.13 und 3.14 offiziell unterstützt; unter 3.14 wird automatisch `pygame-ce` installiert.
- GitHub Actions auf v7, PyInstaller 6.22.3, Ruff 0.16 und Flake8 7.4 aktualisiert.

### Psykanoid

- Komplett neue Neon-Optik: additive Glows, Glanz-Steine mit Tiefe, animierter Synthwave-Boden, Schockwellen, Splitter, Screen-Shake und Punkte-Popups.
- Sechs Level-Layouts (Neon-Wand, Pyramide, Invader, Diamant, Säulen, Schachbrett) mit Einflug-Animation und gepanzerten Drei-Treffer-Steinen.
- Combo-System: jeder weitere Stein ohne Paddle-Kontakt bringt 25 Bonuspunkte (bis +200) und einen höheren Ton.
- Game-Over-Screen mit Statistik pro Spieler und Sitzungsrekord.
- Schnelle Bälle tunneln nicht mehr durch Stein-Ecken (Substep-Kollision).
- Eck-Abpraller können den Ball nicht mehr endlos waagerecht zwischen den Wänden pendeln lassen.
- Bälle unterhalb der Paddle-Oberkante werden nicht mehr auf das Paddle „gerettet“.
- HUD überdeckt weder Ball noch Paddle; die Leertaste überspringt den Game-Over-Screen nicht mehr.

### PyTank

- Panzer als rotierte Sprites mit animierten Ketten, drehendem Turm und eigener Silhouette je Gegnertyp (Scout, Gunner, Brute mit Doppelrohr).
- Wände mit Pseudo-3D-Front, Schattenwurf, nahtlosen Materialien je Karte; Kettenspuren, Brandflecken und Schutt bleiben auf dem Boden.
- Mündungsfeuer, Explosionen mit Lichtblitz und Druckwelle, additive Leuchtspuren, Trümmerpartikel, schwebende Powerups und eine neue Adlerbasis mit Schutzkuppel.
- Neues HUD: Spielerkarten mit Status-Chips statt überlaufender Texte, Wellen-Ansagen, Endscreens mit Statistik; Panels werden transparent, sobald ein Panzer darunter fährt.
- Animiertes Hauptmenü und echte Kartenvorschau in der Levelauswahl.
- Gegner bleiben in der Patrouille nicht mehr minutenlang hängen und rücken in der Horde auf die Basis vor.
- Nach einem Lebensverlust ist der Panzer nur kurz eingefroren und danach 2,5 Sekunden geschützt beweglich.
- Feuertasten überspringen Sieg- und Game-Over-Screen nicht mehr.
- Missionsstart immer mit Sicherheitsabstand zu den Story-Gegnern; FFA- und Horde-Spawns halten mehr Abstand zu Spielern.
- Die letzte Horde-Welle zahlt Bonus und Reparatur aus; die Horde hat kein Zeitlimit mehr.
- Kanone und erster Schuss zeigen beim Start in dieselbe Richtung.
- Lautstärkeänderungen erzeugen keine Ruckler mehr: Sounds werden einmal synthetisiert und über die Kanal-Lautstärke geregelt.
- Boden wird pro Karte gecacht statt nach jeder zerstörten Wand neu gezeichnet.
- `F` schaltet im laufenden Spiel nicht mehr versehentlich in den Vollbildmodus (liegt neben `D`); `F11` bleibt.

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

[1.2.0]: https://github.com/DaWasteh/Python-Games-Collection/compare/v1.1...v1.2
[1.1.0]: https://github.com/DaWasteh/Python-Games-Collection/compare/v1.0...v1.1
[1.0.0]: https://github.com/DaWasteh/Python-Games-Collection/releases/tag/v1.0
