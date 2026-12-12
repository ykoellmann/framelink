# Backlog

Ideen und Entscheidungen, die noch nicht gebaut sind. Stand: 2026-12-12.

## Robustheit des Rahmens

| Idee | Stand | Notiz |
|---|---|---|
| **Schreibgeschütztes System** (Weg A) | gemerkt | Das Hauptsystem wird nur gelesen, geschrieben wird nur auf eine eigene kleine Datenpartition (`/var/lib/framelink`, `/etc/framelink`, WLAN-Profile, Tailscale-Zustand). `/tmp` und `/var/log` im Arbeitsspeicher. `framelink-update` schaltet das System kurz auf schreibbar. Die Karte ist komplett vom System belegt, die Partition entsteht nur durch einmaliges Neubespielen und Verkleinern des Systems auf einem Linux-Rechner (zum Beispiel centre mit Kartenleser). |
| Wenig schreiben, Abrufe und Updates nachts | offen | Der kleine Weg (B). Dazu eine Sicherung der Config auf centre, damit ein Kartenwechsel in Minuten erledigt ist. |
| Setup-WLAN, wenn kein bekanntes WLAN da ist | offen | Sonst kommt man beim Umzug zu den Eltern nicht mehr an den Rahmen. Bis dahin: das WLAN der Eltern vorher auf dem Pi eintragen. |
| Automatisches Update, nur Framelink-Software | offen | Nachts, nur freigegebene Versionen, bei einem Fehler zurück auf die alte Version. Betriebssystem-Updates bewusst nicht. |
| PIN für die Weboberfläche | offen | Sie ist im ganzen WLAN ohne Anmeldung erreichbar. |
| Zusätzliche Header an die Registry mitschicken | offen | Nötig, wenn Cloudflare Access für die Registry eingeschaltet wird. Der Kurzbefehl schickt sie schon mit, die Registry prüft sie noch nicht. |
| Registry: Fortschrittsmeldungen im Docker-Log | offen | Das Logging zeigt nur Warnungen. |

## Anzeige

| Idee | Stand | Notiz |
|---|---|---|
| **An diesem Tag** | gewünscht | Fotos vom heutigen Datum aus früheren Jahren bevorzugen, wie die Jahreszeiten-Gewichtung. Unten „vor 4 Jahren". Einstellbar in der Weboberfläche. |
| **Wetter** | im Entwurf | Eine Zeile in der Kopfzeile der Kalender-Leiste oder eine kleine Vorschau. Kostenloser Dienst ohne Schlüssel (Open-Meteo), alle 30 Minuten, Ort der Eltern in der Config. Erst gestalten, dann bauen. |
| Uhr | gebaut | `overlay.clock`, ein Schalter in der Weboberfläche. |

## Personen

| Idee | Stand | Notiz |
|---|---|---|
| **Bestimmte Personen erkennen** | gemerkt | Phase 3 in `plan-people-share.md`. Biometrische Daten der Familie: nur auf centre, mit Einverständnis, löschbar. |

## Überwachung

| Idee | Stand | Notiz |
|---|---|---|
| Tailscale auf dem Pi | läuft an | Fernzugriff per SSH. Speicherbedarf nach dem Einrichten messen. |
| Uptime Kuma | läuft an | Prüft `GET /api/frames/health` der Registry. Der Pi muss dafür nichts Zusätzliches tun. |

## Bewusst weggelassen

Videos, zentrale Einstellungen pro Rahmen (erst bei einem zweiten Rahmen).
