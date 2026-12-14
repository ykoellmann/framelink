# Backlog

Ideen und Entscheidungen, die noch nicht gebaut sind. Stand: 2026-12-12.

## Robustheit des Rahmens

| Idee | Stand | Notiz |
|---|---|---|
| **Schreibgeschütztes System** (Weg A) | gemerkt | Das Hauptsystem wird nur gelesen, geschrieben wird nur auf eine eigene kleine Datenpartition (`/var/lib/framelink`, `/etc/framelink`, WLAN-Profile, Tailscale-Zustand). `/tmp` und `/var/log` im Arbeitsspeicher. `framelink-update` schaltet das System kurz auf schreibbar. Die Karte ist komplett vom System belegt, die Partition entsteht nur durch einmaliges Neubespielen und Verkleinern des Systems auf einem Linux-Rechner (zum Beispiel ein Linux-Rechner mit Kartenleser). |
| Wenig schreiben, Abrufe und Updates nachts | offen | Der kleine Weg (B). Dazu eine Sicherung der Config auf dem Registry-Server, damit ein Kartenwechsel in Minuten erledigt ist. |
| Setup-WLAN, wenn kein bekanntes WLAN da ist | offen | Sonst kommt man beim Umzug zu den Eltern nicht mehr an den Rahmen. Bis dahin: das WLAN der Eltern vorher auf dem Pi eintragen. |
| Automatisches Update, nur Framelink-Software | offen | Nachts, nur freigegebene Versionen, bei einem Fehler zurück auf die alte Version. Betriebssystem-Updates bewusst nicht. |
| PIN für die Weboberfläche | offen | Sie ist im ganzen WLAN ohne Anmeldung erreichbar. |
| Zusätzliche Header an die Registry mitschicken | offen | Nötig, wenn Cloudflare Access für die Registry eingeschaltet wird. Der Kurzbefehl schickt sie schon mit, die Registry prüft sie noch nicht. |
| Registry: Fortschrittsmeldungen im Docker-Log | offen | Das Logging zeigt nur Warnungen. |

## Anzeige

| Idee | Stand | Notiz |
|---|---|---|
| **An diesem Tag** | gewünscht | Fotos vom heutigen Datum aus früheren Jahren bevorzugen, wie die Jahreszeiten-Gewichtung. Unten „vor 4 Jahren". Einstellbar in der Weboberfläche. |
| **Wetter und Kopfbereich** | gebaut (v0.6.0) | Tageszeilen (Symbol und Höchstwert am Zeilenende, danach „in N T.“), Heute-Zeile mit Zustand, Regen, Wind und Uhrzeit, Höhe stufenlos gefüllt, Rand überall 1,2 u. Daten von Open-Meteo, mit dem Kalender alle 30 Minuten, Ort in der Web-UI. Ohne Wetter bleibt die Uhr als Pille im Foto. |
| Uhr | gebaut | `overlay.clock`, ein Schalter in der Weboberfläche. |

## Personen

| Idee | Stand | Notiz |
|---|---|---|
| **Bestimmte Personen erkennen** | gemerkt | Phase 3 in `plan-people-share.md`. Biometrische Daten der Familie: nur auf dem Registry-Server, mit Einverständnis, löschbar. |

## Quellen

| Idee | Stand | Notiz |
|---|---|---|
| **Weitere Fotoquellen** (Ordner, SMB, WebDAV, SFTP, Cloud-Speicher) | geplant | Plan: `plan-sources.md`. Grundlage ist rclone, Framelink liest nur einen Ordner. Google Fotos geht nicht (Googles Schnittstelle seit 31.03.2025). |

## Überwachung (zurückgestellt, später)

| Idee | Stand | Notiz |
|---|---|---|
| **Tailscale auf dem Pi** | später | Der Installer richtet es mit `TS_AUTHKEY` ein (siehe README). Danach Speicher nachmessen und in der Tailscale-Verwaltung das Ablaufen des Schlüssels für das Gerät ausschalten. |
| **Uptime-Monitor** | später | `GET /api/frames/health?max_age_minutes=180` (Registry ab 0.5.1) liefert 200, wenn sich der Rahmen gemeldet hat. Monitor (zum Beispiel Uptime Kuma): HTTP(s), Header `X-API-Key`, Intervall 5 Minuten, gültig ist Status 200. |

## Bewusst weggelassen

Videos, zentrale Einstellungen pro Rahmen (erst bei einem zweiten Rahmen).
