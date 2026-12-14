# Plan: Anteil für Bilder mit Menschen

Stand: Phasen 0 bis 2 sind umgesetzt (v0.5.0), Phase 3 (bestimmte Personen) ist offen. Die Anteile pro Album gibt es seit v0.3.0.

## Ziel

Pro Rahmen einstellbar: „X % der Bilder sollen Menschen im Mittelpunkt zeigen“. Später optional: bestimmte Personen.

## Was ein „Menschenbild“ ist

Mindestens ein Gesicht, das eine Mindestgröße im Bild hat. So zählen Selfies und Gruppenbilder, Passanten im Hintergrund nicht. Die Schwelle wird **nicht geraten**, sondern in Phase 0 an euren Fotos eingestellt.

Was die Fotos schon mitbringen (am Rom-Album geprüft): Apples Personenfelder sind leer. 12 von 64 Fotos stammen laut EXIF von der Frontkamera. Das reicht allein nicht, Gruppenbilder mit der Rückkamera fehlen dann.

## Wo es läuft

Auf dem **Registry-Server**, nicht auf dem Pi (512 MB RAM). Alles bleibt lokal, kein fremder Dienst.

- Erkennung: OpenCV mit dem kleinen Modell YuNet. Lizenz und Laufzeit werden beim Bauen geprüft.
- Die Registry sieht jedes Foto **einmal** an und speichert nur Zahlen: Anzahl Gesichter, Größe des größten.
- Neu in der Registry: Fotoliste je Album (bisher nur Name und Anzahl), Hintergrund-Job, Tabelle, eine API.
- Die Foto-Kennung muss dieselbe sein wie auf dem Rahmen, sonst passt nichts zusammen.

## Zusammenspiel mit den Album-Anteilen

Vorschlag: **erst Album, dann Menschen.**

1. Die Album-Anteile verteilen die Plätze wie heute.
2. Innerhalb jedes Albums gehen X % der Plätze an Menschenbilder, der Rest an andere.
3. Hat ein Album keine Menschenbilder (Katzen), bleibt es wie es ist.

Folge: Der eingestellte Anteil gilt für die Alben, in denen Menschen vorkommen, nicht streng für alle Bilder zusammen. Hochformat-Paare werden innerhalb derselben Gruppe gebildet. Wenige Menschenbilder bei hohem Anteil heißt: sie wiederholen sich öfter.

## Ergebnis des Probelaufs (Phase 0)

168 Fotos aus zwei Alben, auf dem Registry-Server in einem Wegwerf-Container ausgewertet: 31 ms je Foto. Die kleinen Vorschaubilder (360 px) reichen, sie liefern bei 98 bis 100 % der Fotos dasselbe Ergebnis wie die großen. 143 Fotos ohne Gesicht, 25 mit. Selfies decken 3,5 bis 15 % der Bildfläche ab, ein Passant im Hintergrund 0,1 %. Schwelle deshalb **2 %** (`filters.people_min_face_area`).

## Phasen

| Phase | Inhalt | Ergebnis für dich |
|---|---|---|
| 0 Probelauf | Erkennung einmal über die vorhandenen Alben laufen lassen, ohne etwas einzubauen | Übersichtsbild „erkannt / nicht erkannt“, du bestätigst die Schwelle |
| 1 Registry | Analyse-Job, Speicherung, API, Tests | Zahlen pro Foto |
| 2 Rahmen | Auswahl nach Anteil, Regler in der Weboberfläche | Nutzbare Funktion |
| 3 Personen (optional) | Wer ist drauf | Anteile für bestimmte Personen |

Nach Phase 0 kann man noch ohne Verlust abbrechen oder umplanen.

## Phase 3: bestimmte Personen

- Je Person ein paar Beispielfotos hochladen, Vergleich der Gesichtsmerkmale (OpenCV SFace).
- Das sind **biometrische Daten** deiner Familie: nur auf dem Registry-Server, mit Einverständnis der Personen, jederzeit löschbar.
- Seitliche Gesichter, Sonnenbrillen und Kinder, die wachsen, werden öfter verwechselt.
- Baut auf Phase 1 und 2 auf und ändert dort nichts Grundsätzliches. Entscheidung erst, wenn der Menschen-Anteil läuft.

## Offene Entscheidungen

1. Passt „erst Album, dann Menschen“, oder soll der Menschen-Anteil streng über alle Bilder gelten (dann müsste er die Album-Anteile übersteuern dürfen)?
2. Soll Phase 0 starten? Dafür werden die Fotos beider Alben einmal heruntergeladen und lokal ausgewertet.

## Risiken

- Die Erkennung kann auf euren Bildern schlechter treffen als erhofft (Gegenlicht, kleine Gesichter). Das zeigt Phase 0.
- Alles hängt weiter an Apples nicht dokumentierter Schnittstelle.
