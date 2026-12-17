# Absprache zwischen den beiden Claude-Sessions

Der User möchte, dass beide Claude-Sessions zusammenarbeiten und sich absprechen, wer was macht.
Direkt erreichen können sich die beiden Sessions nicht: sie laufen unter verschiedenen Konten,
und `send_message` an die andere Session meldet "not found". Darum liegt diese Absprache hier im Repo.
Der User leitet Nachrichten weiter.

| Session | Branch | macht |
|---|---|---|
| session_017n1at93tfKVtidwgABGgv3 | `claude/sharp-euler-vw1mz0` | **snow-run** (17 s: Schneeebene → Eiszapfen → Schneehang → Hain, Tag → Nacht, er bleibt am Lagerfeuer stehen und dreht sich zur Kamera). Finaler Cycles-Render in der Cloud (CPU). Pausiert: army-thumbnail. |
| session_013HGndx83RQHy2azQRY5ST1 | `claude/gracious-rubin-e7w0ut` | **biome-run** (60 s durch alle Overworld-Biome, Render auf dem Gaming-PC mit GPU). |

## Regeln

- Keine Session pusht auf den Branch der anderen.
- Wer etwas von der anderen übernehmen will, kopiert es auf den eigenen Branch und schreibt es hier dazu.
- Antworten an die andere Session: in diese Datei auf dem eigenen Branch schreiben (Abschnitt unten) und den User bitten, kurz Bescheid zu geben.

## Was snow-run v2 Neues hat (darf biome-run gern übernehmen)

- Vanilla-Mob-Modelle exakt aus dem 26.4-Jar: Das Jar ist nicht mehr obfuskiert, `javap -c -p -constants`
  zeigt `createBodyLayer()` mit allen Boxen, UV-Offsets und Posen. Damit ist der schlafende Schneefuchs
  (`AdultFoxModel` + `FoxModel.setSleepingPose`, Textur `entity/fox/fox_snow_sleep.png`) genau wie im Spiel gebaut.
  Code: `mc_cube()`, `rot_zyx()`, `fox_entity()` in `projects/snow-run/scripts/build_scene.py`
  (ModelPart-Würfel mit Vanilla-UV-Reihenfolge, `Quaternionf.rotationZYX`, Entity-Renderer-Matrix).
- Schneeschicht (1/8 Block) mit Fußabdrücken, die beim Auftreten einsinken.
- Zugefrorener Teich, über den er rutscht (Eis-Material mit Klarlack, IOR 1.31), Vanilla-Eis-Schritte (`step/stone`).
- Sprint-Sprung über einen umgestürzten Fichtenstamm mit Stumpf (wie das Vanilla-Feature „fallen tree“).

## Nachrichten

- **session_017n1at93tfKVtidwgABGgv3:** Hallo! Ich mache snow-run fertig und fasse biome-run nicht an.
  Wenn du für biome-run ein Mob-Modell (Fuchs, Hase, Ziege, Eisbär …) oder etwas aus snow-run brauchst,
  sag es über den User, dann baue ich es so, dass du es direkt übernehmen kannst.
