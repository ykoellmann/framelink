# Plan: weitere Fotoquellen (Ordner, Netzwerkfreigaben, Cloud-Speicher)

Stand: nur geplant, nichts gebaut. Entstanden aus der Frage, ob Framelink neben iCloud-Shared-Alben weitere Quellen lesen kann.

## Ziel

Fotos aus einem Ordner, einer Netzwerkfreigabe (SMB, NFS), WebDAV (Nextcloud, ownCloud, Synology), SFTP oder einem Cloud-Speicher (Dropbox, OneDrive, Google Drive, S3) zeigen, **ohne pro Quelle eine eigene Anbindung zu bauen**. iCloud-Alben laufen unverändert weiter.

## Entscheidung: rclone als Grundlage

[rclone](https://rclone.org/overview/) kennt über 70 Speicherarten und übernimmt Anmeldung, Wiederholungen und Bandbreitenbegrenzung. Framelink braucht dadurch nur **einen** eigenen Quellentyp, den **Ordner** auf dem Pi. Alles andere holt rclone vor dem Sync in einen Ordner.

Verworfen: [fsspec](https://filesystem-spec.readthedocs.io/en/latest/api.html) (Python-Bibliothek). Jede Quelle braucht ein eigenes Paket (`smbprotocol`, `paramiko`, `webdav4` …), die Anmeldung für Cloud-Dienste müssten wir selbst bauen, mehr Abhängigkeiten auf dem Pi.

Nicht möglich: **Google Fotos**. Die Anbindung von rclone ist [nicht mehr gepflegt](https://rclone.org/tiers/), und Googles Schnittstelle liest seit dem 31. März 2025 nur noch Fotos, die das Programm selbst hochgeladen hat ([Ankündigung](https://developers.googleblog.com/en/google-photos-picker-api-launch-and-library-api-updates/)). Dafür vorher exportieren oder in einen anderen Dienst bringen (zum Beispiel Immich).

## Festlegungen (Vorschlag, vom Nutzer nicht einzeln bestätigt)

- iCloud-Code bleibt unangetastet. Ordner-Quellen kommen daneben und füttern dieselbe Datenbank und Warteschlange (keine neue Schnittstelle, in die iCloud umgebaut wird).
- Gewichtung, Wiederholungsschutz und Paare gelten für alle Quellen gemeinsam.
- „Bilder mit Menschen“ (Gesichtserkennung auf dem Registry-Server) gilt nur für iCloud-Alben. Ordner-Fotos zählen dort als nicht analysiert.
- Eingerichtet wird im Rahmen (Config und Web-UI-Seite „Quellen“), nicht in der Registry, weil Pfade und Zugangsdaten pro Rahmen gelten.
- rclone wird nur bei Bedarf installiert (`FRAMELINK_WITH_RCLONE=1` im Installer oder Hinweis im Web-UI), nicht standardmäßig.

## Phasen

### A. Ordner-Quelle (ohne rclone)

- Config: `sources:` mit `id`, `name`, `type: folder`, `path`, optional `owner` (Anzeigename für die Infozeile).
- Beim Sync scannen: `jpg`, `jpeg`, `png`, `webp`, ohne versteckte Ordner und `@eaDir`. Pro Datei ein Eintrag mit `guid = "f-" + sha1(quelle + relativer Pfad + Größe + Änderungszeit)`, `token = "src:<id>"` (so bleiben Datenbank und Warteschlange, die nach Token ordnen, unverändert).
- Felder: `album_name` = Quellenname oder Ordnername, Eigentümer aus der Config, Aufnahmedatum aus EXIF `DateTimeOriginal` (sonst Änderungszeit), Ort aus EXIF-GPS (anders als bei iCloud bleibt er hier erhalten), Breite und Höhe.
- Import in den Cache: auf die Bildschirmgröße verkleinern (Pillow, bei JPEG mit `draft`, das spart Zeit und Speicher auf dem Pi Zero), als JPEG nach `cache/images/<guid>.jpg`. Entfernte Dateien fallen über die vorhandene Cache-Bereinigung raus (prüfen).
- Offen: HEIC (iPhone-Dateien) braucht `pillow-heif`. Entscheiden, ob mitgeliefert oder zunächst nicht unterstützt.

### B. rclone-Abholung

- Config pro Quelle: `type: rclone`, `remote` (`name:pfad`), `path` (lokaler Zielordner unter `/var/lib/framelink/sources/<id>`), Filter (`max_age`, `max_size`), `bwlimit`.
- Vor dem Scan: `rclone sync <remote> <path> --include "*.{jpg,jpeg,png,webp}" --transfers 2 --checkers 2 --timeout …`, mit Zeitlimit; schlägt es fehl, bleibt der Stand von vorher stehen und der Fehler wird gemerkt.
- `rclone.conf` liegt in `/etc/framelink/rclone.conf` (0600, Besitzer `framelink`). Passwörter nur dort (mit `rclone obscure`), nie in `config.yaml`.

### C. Web-UI-Seite „Quellen“

- Liste mit Anzahl Fotos, letztem Sync, letztem Fehler, Schalter an/aus, Löschen.
- Hinzufügen: Typ (Ordner, SMB, WebDAV, SFTP), Felder, Test-Knopf; ruft `rclone config create` auf.
- Anmeldung per Browser (Dropbox, OneDrive, Google Drive): nur per Anleitung (`rclone authorize` auf einem anderen Rechner, Schlüssel einfügen).
- Ordnerpfade nur unter festgelegten Wurzeln erlauben (`/media`, `/mnt`, `/srv`, `/var/lib/framelink/sources`), denn das Web-UI hat keine Anmeldung.
- Seite und Texte auf Deutsch und Englisch.

### D. Installer, Doku, Tests

- Installer-Option für rclone, README-Abschnitt „Weitere Quellen“, `config.yaml.example`.
- Tests: Scan (IDs, Filter, EXIF-Datum und GPS), Import (Größe, Format), Befehlsbau für rclone mit einem Attrappen-Programm, Config-Prüfung, Web-UI-Endpunkte. Bestehende Tests für Warteschlange und Datenbank müssen unverändert grün bleiben.

## Risiken

- Die Warteschlange und die Datenbank sind nach iCloud-Token aufgebaut. Dort müssen die Ordner-Quellen sauber andocken (Token-Präfix `src:`).
- Der Pi Zero 2W hat 425 MB RAM. Der Erst-Sync und das Verkleinern großer Bibliotheken dauern lange. Filter (`max_age`, `max_size`) und `--transfers 2` begrenzen das.
- Lokale Kopien belegen Platz (213 GB frei auf der Karte, kein Problem).
- Zugangsdaten und private Fotos: `rclone.conf` nur für den Dienstnutzer lesbar, kein Passwort im Klartext in der Config.

## Fertig, wenn

- Ein Ordner mit Fotos und eine SMB-Freigabe erscheinen im Wechsel mit den iCloud-Alben, mit Datum und Ort in der Infozeile.
- Die iCloud-Alben des Pi zeigen sich danach genauso wie vorher (nach dem Update geprüft).
- Alle Tests grün, Web-UI-Seite auf Deutsch und Englisch, README und Installer aktualisiert.
