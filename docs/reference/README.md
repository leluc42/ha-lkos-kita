# Entwicklerdokumentation `lkos_kita`

Referenzdokumentation der Home-Assistant-Custom-Integration `lkos_kita`
(inoffizielle Anbindung der Kita-App „LK Osnabrück Kita“, Assemble/Nembørn,
HACS). Zielgruppe sind Entwickler. Nutzer-Anleitung, Installation und
Änderungen stehen in [`../../README.md`](../../README.md) und
[`../../CHANGELOG.md`](../../CHANGELOG.md).

Prüfstand dieser Referenz: Quellcode Version 0.32.0. Bei Widerspruch zwischen
Dokumentation und Code gilt der Code. Aussagen sind mit dem Status
`live`, `App-Analyse` oder `Dry-Run` markiert, wenn sie die API betreffen;
Unbelegtes steht ausdrücklich als „nicht bestätigt“ da.

## Inhaltsverzeichnis

| Datei | Inhalt |
|---|---|
| [README.md](README.md) | diese Seite: Überblick, Architektur, Verzeichnisbaum |
| [api.md](api.md) | HTTP-API: Header, Auth-Abfolge, alle Endpunkte mit Client-Methode und Aufrufer |
| [variables.md](variables.md) | Konstanten, Konfiguration, Coordinator-Daten, Cache, Registry, Entity-Keys, Sensorzustände, Zeitzonenregeln |
| [functions.md](functions.md) | alle Klassen, Funktionen und Methoden je Modul |
| [entities-and-services.md](entities-and-services.md) | Tabellen aller Entities und Services inklusive Reset- und Dry-Run-Verhalten |
| [`../API.md`](../API.md) | kurze Endpunkt-Übersicht (Einstieg, verweist hierher) |
| [`../recon/`](../recon/) | Recon-Berichte (Herleitung der API aus APK und Live-Tests) |

## Architekturüberblick

### Datenfluss

```text
Kita-API (apilkos.nemborn.com)
      │  HTTP/JSON, Header Assemble-Metadata
      ▼
LkosKitaApiClient (api.py)           ← Statuscodes → Ausnahmen, BOM, Schwärzung
      │  roher JSON-Baum
      ▼
LkosKitaCoordinator (coordinator.py) ← Poll alle 5–240 Min (Standard 15), fail-open,
      │                                 Cache 1 h / 15 min, Re-Logon bei Auth-Fehler
      │  coordinator.data  (flach = Legacy-Kind, "children" = alle Kinder)
      ▼
Plattformen: sensor, binary_sensor, calendar, select, date, text, time, button
      │       reine Logikmodule bereiten Daten auf
      │       (bulletin, holidays, openinghours, pickups, absences, common)
      ▼
Home-Assistant-Entities    ──►   Services/Button (services.py): nur Dry-Run
```

1. **Setup** (`__init__.async_setup_entry`): Client aus den Config-Entry-Daten
   bauen, Coordinator starten (erster Refresh loggt ein, holt Eltern-Id und
   Kinder), Services registrieren, Plattformen weiterleiten.
2. **Poll** (`LkosKitaCoordinator._async_update_data`): Kalender für heute,
   Essensplan und Tagesbericht über die Item-Ids, ungelesene Mails, je Kind
   Nachrichten, Anwesenheit, Bulletin und die selten ändernden Daten. Der
   Kalender-Abruf wird für das Tagesjournal wiederverwendet. Ablauf mit
   Aufrufen: [api.md, Abschnitt 6](api.md#6-aufrufe-pro-poll-zyklus).
3. **Aufbereitung:** Sensoren lesen nur `coordinator.data`; die Logikmodule
   (`summarize_*`, `merge_absence_details`) sind reine Funktionen ohne
   Netzwerk und ohne Ausnahmen.
4. **Kalender:** Die `calendar`-Entity liest nicht aus `coordinator.data`,
   sondern ruft für jeden Zeitraum `coordinator.async_fetch_calendar_range`
   auf und ergänzt Abwesenheitsgründe aus der gecachten Historie.
5. **Schreibwege:** Es gibt keinen echten Schreibzugriff. Button und Service
   bauen den Request mit `build_request_preview` und zeigen ihn als
   persistente Benachrichtigung (Status Dry-Run).

### Mehrkind-Modell

`coordinator.children` enthält alle nicht archivierten Kinder in API-Reihenfolge.
`children[0]` ist das **Legacy-Kind**: Es behält `unique_id`s und Gerät der
Einzelkind-Zeit (`{entry_id}…`), und seine Daten stehen zusätzlich flach in
`coordinator.data`. Weitere Kinder erhalten `{entry_id}_{child_id}…` und lesen
`data["children"][str(child_id)]`. Dazu kommt ein Aggregat-Gerät
`{entry_id}_aggregate`. Details: [entities-and-services.md](entities-and-services.md#geräte-und-anlage).

### Helper-Registry

Die Krankmeldungs- und Abholungs-Helfer (Select, Date, Text) sind reine
lokale Eingabefelder. Jede Helfer-Entity trägt sich im Konstruktor in
`hass.data["lkos_kita"]["krankmeldung_helpers"]` unter
`(entry_id, device_identifier)` und ihrer Art (`typ`, `grund`, `von`, `bis`,
`kommentar`, `abholung_*`) ein (`entity.register_krankmeldung_helper`). Der
Button liest beim Drücken die aktuellen Werte direkt aus den Entity-Objekten
(`get_krankmeldung_helpers`), ohne Entity-Registry oder State-Machine, ruft
die gemeinsame Dry-Run-Logik aus `services.py` auf und setzt bei Erfolg alle
Helfer über `async_reset_to_default()` zurück. Schlüsselliste:
[variables.md](variables.md#5-helper-registry).

### Caches und fail-open-Regeln

| Daten | Regel |
|---|---|
| Ferien/Urlaub, Öffnungszeiten, Abholpersonen | `_cached_slow`: 3600 s gültig; nach Fehler Retry nach 600 s mit dem letzten guten Wert |
| Abwesenheits-Historie | gleiche Mechanik, 900 s |
| Bulletin | pro Poll, jede Ausnahme → `None` |
| Mealplan, Diary, Nachrichten, Anwesenheit, Mails | pro Poll, `_safe_call`: API-Fehler außer Auth → `None` |
| Auth-Fehler (251/401/406/410) | ein Re-Logon, danach `ConfigEntryAuthFailed` |
| 403 auf Datenendpunkt | nicht fatal (`LkosKitaForbiddenError`) |
| Logikmodule, Parser | unerwartete Formen → `None`/leer, nie Ausnahmen |

Der Grundsatz: Optionale Zusatzdaten dürfen weder jeden Poll verlängern noch
einen Re-Logon oder Auth-Fehler auslösen. Genaue Stellen:
[variables.md](variables.md#cache-und-fail-open-regeln).

## Verzeichnisbaum

```text
.
├── README.md                          # Nutzer-Dokumentation
├── CHANGELOG.md                       # Änderungsprotokoll
├── LICENSE                            # MIT-Lizenz
├── hacs.json                          # HACS-Metadaten
├── pyproject.toml                     # Projekt-/Testkonfiguration
├── requirements_test.txt              # Testabhängigkeiten
├── .github/workflows/tests.yml        # CI-Workflow für die Tests
├── custom_components/lkos_kita/
│   ├── __init__.py                    # Setup/Unload, Reload bei Optionen, Geräte-Entfernung
│   ├── api.py                         # HTTP-Client, Ausnahmen, Kalender-/Journal-Parser
│   ├── const.py                       # Konstanten
│   ├── coordinator.py                 # DataUpdateCoordinator, Caches, Re-Logon
│   ├── config_flow.py                 # Login-Flow (Passwort, OTP) und Options-Flow
│   ├── entity.py                      # Geräte-Kontext und Helper-Registry
│   ├── common.py                      # gemeinsame Parser (parse_dt, text, local_today, html_to_text)
│   ├── absences.py                    # Cause/Comment aus Historie in Kalender-Items mergen
│   ├── bulletin.py                    # Bulletin-Zusammenfassung
│   ├── holidays.py                    # Ferien/Urlaubszeiten-Zusammenfassung
│   ├── openinghours.py                # Öffnungszeiten-Zusammenfassung
│   ├── careschedule.py                # Betreuungsplan-Zusammenfassung (0.48.0)
│   ├── messenger.py                   # Messenger-Zusammenfassung (Thread-Liste, Zähler)
│   ├── mails.py                       # Postfach-Zusammenfassung (GET /mails)
│   ├── checkin_message.py             # Tagesmitteilung: heute, Verlauf, Body
│   ├── pickups.py                     # Abholpersonen (nur Namen), Name → ProxyId
│   ├── sensor.py                      # Sensor-Plattform
│   ├── calendar.py                    # Kalender-Plattform
│   ├── select.py                      # Select-Plattform (Typ, Grund, Abholperson)
│   ├── date.py                        # Date-Plattform (von, bis, Abholdatum)
│   ├── text.py                        # Text-Plattform (Kommentar, Abholung-Freitext/-Kommentar)
│   ├── time.py                        # Time-Plattform (Abholung Bringzeit/Abholzeit, seit 0.46.1)
│   ├── binary_sensor.py               # Binary-Sensor-Plattform (Kita geöffnet)
│   ├── button.py                      # Button-Plattform (Dry-Run-Auslöser)
│   ├── services.py                    # Service krankmeldung_dry_run-Logik
│   ├── services.yaml                  # Service-Felder für die HA-Oberfläche
│   ├── strings.json                   # Quell-Texte (Config Flow, Entity-Namen, Zustände)
│   ├── manifest.json                  # Integrations-Manifest (Version)
│   ├── translations/de.json           # deutsche Übersetzung
│   ├── translations/en.json           # englische Übersetzung
│   └── brand/                         # Icons und Logos (icon.png, icon@2x.png, logo.png, logo@2x.png)
├── docs/
│   ├── API.md                         # kurze API-Übersicht
│   ├── recon/                         # Recon-Berichte (sechs Dateien)
│   └── reference/                     # diese Entwicklerdokumentation
│       ├── README.md                  # Überblick (diese Datei)
│       ├── api.md                     # HTTP-API-Referenz
│       ├── variables.md               # Variablen-Referenz
│       ├── functions.md               # Funktions-Referenz
│       └── entities-and-services.md   # Entities und Services
└── tests/
    ├── conftest.py                    # handgebaute HA-Mocks, Modul-Ladereihenfolge
    ├── fixtures/real_calendar_sample_2026-12-09.json  # Kalender-Beispielantwort vom 2026-12-09 (Testdaten)
    ├── test_api.py                    # Client, Statuscodes, Header, Parser
    ├── test_e2e_flow.py               # Ende-zu-Ende: Config Flow, dann Coordinator-Refresh
    ├── test_options_flow.py           # Options-Flow, Poll-Intervall
    ├── test_sensor.py                 # strukturierte Feldextraktion (_extract_structured)
    ├── test_attendance_status_sensor.py   # Anwesenheitsstatus
    ├── test_sensor_timestamps.py      # _parse_timestamp, HA-Tag
    ├── test_tagesmitteilung_verlauf.py  # Tagesmitteilung: Verlauf, Gruppe, last_message-Bereinigung
    ├── test_last_journal_event_sensor.py  # Letztes Tagesjournal-Ereignis
    ├── test_messenger.py              # Messenger: API, Logik, Coordinator, Sensoren
    ├── test_bulletin_sensor.py        # Bulletin
    ├── test_diary_text.py             # Tagesbericht: html_to_text, lesbarer Text, kein doppeltes HTML
    ├── test_holidays_sensor.py        # Ferien/Urlaub
    ├── test_holidays_fallback.py      # Ferien-Fallback (Kalender, Anwesenheit)
    ├── test_opening_hours_sensor.py   # Öffnungszeiten
    ├── test_open_now_binary_sensor.py # Kita geöffnet
    ├── test_calendar_holidays.py      # Ferien/Urlaub im Kalender
    ├── test_mailbox_sensor.py         # Postfach
    ├── test_pickup_persons_sensor.py  # Abholpersonen
    ├── test_pickup_persons_live_shape.py  # Abholpersonen, PascalCase-Felder
    ├── test_redaction.py              # Log-Schwärzung
    ├── test_calendar.py               # Kalender-Entity
    ├── test_absence_details.py        # Grund/Kommentar aus der Abwesenheits-Historie
    ├── test_absence_allday.py         # Abwesenheiten ganztägig
    ├── test_multichild.py             # Mehrkind-Verhalten
    ├── test_device_removal.py         # Geräte-Entfernung
    ├── test_krankmeldung_helpers.py   # Krankmeldung-Helfer (Select, Date, Text, Button)
    ├── test_checkin_message.py        # Check-in Nachricht: Sensor, Helfer, Button, Service (Dry-Run)
    ├── test_abholung_helpers.py       # Abholung-Helfer, Button und Service
    ├── test_services.py               # Service krankmeldung_dry_run
    └── test_orphaned_entities_doc.py  # Regressionsschutz für die Doku zu verwaisten Entities
```

Hinweis: `.venv/`, `.pytest_cache/` und `uv.lock` liegen lokal vor, sind aber
nicht im Git-Index (`uv.lock` steht in `.gitignore`) und fehlen daher oben.

## Weiterführende Quellen

- Recon: [`../recon/lkos-kita-api-recon-decompiled.md`](../recon/lkos-kita-api-recon-decompiled.md),
  [`../recon/lkos-kita-apk-gaps-recon.md`](../recon/lkos-kita-apk-gaps-recon.md),
  [`../recon/lkos-kita-instance-trust-analysis.md`](../recon/lkos-kita-instance-trust-analysis.md),
  [`../recon/lkos-kita-api-auth-verified.md`](../recon/lkos-kita-api-auth-verified.md),
  [`../recon/lkos-kita-pickup-recon.md`](../recon/lkos-kita-pickup-recon.md),
  [`../recon/lkos-kita-tagesjournal-recon.md`](../recon/lkos-kita-tagesjournal-recon.md).
- Tests: `.venv/bin/python3 -m pytest -q` im Repo-Wurzelverzeichnis. Die
  Suite nutzt handgebaute HA-Mocks (`tests/conftest.py`); sie ersetzen kein
  echtes Home Assistant (zwei Live-Fehler blieben dadurch zunächst
  unentdeckt, siehe Docstring von `calendar._parse_dt`).
