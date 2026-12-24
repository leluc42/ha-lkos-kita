# HA LKOS Kita (inoffiziell)

Home-Assistant-Custom-Integration für die Kita-App **"LK Osnabrück Kita"**
(Betreiber: LK Osnabrück, technische Basis: Assemble/Nemborn) – bildet
Essensplan, Tagesbericht, Tagesjournal, Nachrichten, Anwesenheit und
Kalendertermine als HA-Entities ab.

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![GitHub Release](https://img.shields.io/github/v/release/leluc42/ha-lkos-kita)](https://github.com/leluc42/ha-lkos-kita/releases)
[![Tests](https://github.com/leluc42/ha-lkos-kita/actions/workflows/tests.yml/badge.svg)](https://github.com/leluc42/ha-lkos-kita/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> ⚠️ **Rechtlicher Disclaimer**
>
> Dies ist eine **inoffizielle, reverse-engineerte Integration**, die nicht von
> LK Osnabrück, Assemble oder Nemborn autorisiert, unterstützt oder geprüft
> wurde. Sie spricht eine **private, nicht öffentlich dokumentierte REST-API**
> (`https://apilkos.nemborn.com`) an, die ausschließlich für die offizielle
> mobile App gedacht ist. Die Endpunkte und Datenstrukturen wurden durch
> statische Analyse (Dekompilierung) der Android-APK ermittelt, **nicht**
> über eine offizielle API-Dokumentation.
>
> - Diese Integration kann bei jedem App-/Backend-Update **ohne Vorwarnung
>   brechen**.
> - Nutze sie **ausschließlich für den Zugriff auf deine eigenen Daten**
>   (bzw. die deines eigenen Kita-Accounts), nicht für fremde Konten.
> - Es besteht **keine Garantie** für Funktion, Verfügbarkeit oder
>   Datenkorrektheit. Nutzung auf eigenes Risiko.
> - Der Autor steht in keiner Verbindung zu LK Osnabrück, Assemble oder
>   Nemborn.

## Inhaltsverzeichnis

- [Was macht die Integration?](#was-macht-die-integration)
  - [Entities pro Kind](#entities-pro-kind)
  - [Untergeräte je Funktionsgruppe](#untergeräte-je-funktionsgruppe-seit-0450)
  - [Entities account-weit / Aggregat](#entities-account-weit--aggregat)
  - [Kalender-Entität](#kalender-entität)
  - [Mehrkind-Support](#mehrkind-support)
- [Installation](#installation)
  - [Über HACS (empfohlen)](#über-hacs-empfohlen)
  - [Manuell](#manuell)
- [Einrichtung](#einrichtung)
- [Was beim ersten echten Setup noch zu verifizieren ist](#was-beim-ersten-echten-setup-noch-zu-verifizieren-ist)
- [Icon / Logo](#icon--logo)
- [Experimentelle Krankmeldung (Dry-Run)](#experimentelle-krankmeldung-dry-run)
- [Experimentelle abweichende Abholung (Dry-Run)](#experimentelle-abweichende-abholung-dry-run)
- [Experimentelle Check-in Nachricht (Dry-Run)](#experimentelle-check-in-nachricht-dry-run)
  - [Zwei Bedienwege](#zwei-bedienwege)
- [Breaking Changes / Migration-Hinweise](#breaking-changes--migration-hinweise)
- [Entwicklung / Tests](#entwicklung--tests)
- [Architektur](#architektur)
- [Verwaiste Entities nach dem Archiv-Filter-Fix manuell entfernen](#verwaiste-entities-nach-dem-archiv-filter-fix-05x--aktuell-manuell-entfernen)
- [Verwaistes Gerät über die HA-UI löschen](#verwaistes-gerät-über-die-ha-ui-löschen)
- [Entwicklerdokumentation](#entwicklerdokumentation)
- [Lizenz](#lizenz)

## Was macht die Integration?

Sie meldet sich mit deinen bestehenden App-Zugangsdaten an der privaten API
an und bildet Essensplan, Tagesbericht, Tagesjournal, Nachrichten,
Anwesenheit und Kalendertermine als HA-Entities ab. Die Daten werden alle
30 Minuten per `DataUpdateCoordinator` abgefragt (cloud_polling, kein
Push/FCM-Empfang, siehe Recon).

### Entities pro Kind

Für **jedes** aktive (nicht-archivierte) Kind wird ein eigenes HA-Device
mit folgenden Entities angelegt (siehe [Mehrkind-Support](#mehrkind-support)
unten):

| Entity | Beschreibung | Seit |
| --- | --- | --- |
| `mealplan_today` ("Essensplan heute") | State `verfügbar`/`unknown` je nachdem, ob für heute ein Essensplan-Eintrag existiert; strukturierte Details (Titel, Mahlzeiten, Anhänge, …) im `extra_state_attributes`, voller Payload im Attribut `raw`. | – |
| `diary_today` ("Tagesbericht heute") | Analog zu `mealplan_today`, für den freitextlichen Tagesbericht (Diary) der Erzieher:innen. Attribut `text` ist seit 0.41.2 lesbarer Klartext (der Bericht kommt als HTML); `raw` enthält `Content` nicht mehr. | – |
| `essensplan_text` ("Essensplan Text") | State ist der heutige Menütext selbst (auf 255 Zeichen gekürzt), voller Text im Attribut `full_text` (`truncated: true/false`). Ergänzt `mealplan_today`, ohne dessen State-Vertrag zu ändern (siehe [Breaking Changes](#breaking-changes--migration-hinweise)). | 0.14.0 |
| `tagesbericht_text` ("Text") | Dasselbe Muster für den Tagesbericht-Inhalt. Zustand: Titel; `full_text`: bereinigter Text aus dem HTML-`Content` (seit 0.41.2). | 0.14.0 |
| `daily_journal` ("Tagesjournal") | State = Anzahl der Tagesjournal-Ereignisse (Wickeln/Essen/Schlafen/Temperatur/Kommentar via `HealthStatus`/`SleepRegistration`), volle Liste im Attribut `events`. Eigenständiges Feature, überschneidet sich nicht mit `diary_today`. | 0.8.0 |
| `last_journal_event` ("Letztes Tagesjournal-Ereignis") | Kurze, lesbare Zusammenfassung des zeitlich neuesten Tagesjournal-Ereignisses (z.B. `Frühstück - gut`, `Wickeln (Stuhlgang) - gut`). | 0.11.0 |
| `daily_messages` ("Verlauf", Untergerät „Tagesmitteilung“, bis 0.46.x "Tagesmitteilungen" am Kind-Gerät) | State = die letzten 5 Tagesmitteilungen als Text „TT.MM. Text · TT.MM. Text …“, neueste zuerst, Zeilenumbrüche als Leerzeichen, auf 255 Zeichen gekürzt (mit „…“); ohne Mitteilung `keine`. Attribute `items` (die letzten 5 mit `date` YYYY-MM-DD und vollem `text`) und `count` (Gesamtzahl). Keine Absender-/Einrichtungs-Ids. Bis 0.46.x war der State die Anzahl. | 0.47.0 (Zähler seit 0.6.0) |
| `checkin_message_today` ("Heute", Untergerät „Tagesmitteilung“) | State = Text der heutigen Tagesmitteilung an die Kita (die „Check-in Nachricht“ der App, HA-Zeit, auf 255 Zeichen gekürzt), sonst `keine`. Attribute `message_date`, `full_text` (nur mit Nachricht). Quelle sind die ohnehin geholten `dailymessages`, kein zusätzlicher Abruf. | 0.43.0 |
| `unread_mail` ("Ungelesene Nachrichten") | Anzahl ungelesener Nachrichten. | – |
| `attendance_status` ("Anwesenheitsstatus") | Status des Kindes (`Child.State`). Der State bleibt der Rohwert (`CheckedIn`, `CheckedOut`, `CheckedOutTrip`, `Sleeping`, `Vacationing`, `Sick`, `Unknown`, ...) und wird in der Oberfläche auf Deutsch angezeigt (z.B. "Eingecheckt"); unbekannte Werte erscheinen unverändert. `CheckedIn` und `Sleeping` zählen als anwesend. | Übersetzung seit 0.25.0 |
| `bulletin` ("Bulletin ungelesen") | State = Anzahl ungelesener Bulletin-Beiträge (Aushänge/News/Aktivitäten, ausgewertet werden die 10 neuesten). Attribute: `latest_title`, `latest_type`, `latest_published` sowie `items` (alle abgerufenen Beiträge, bis zu 10, gelesen und ungelesen, mit Typ, Titel, auf 200 Zeichen gekürztem Teaser, Veröffentlichungsdatum, gelesen-Flag). Schlägt der Abruf fehl, zeigt der Sensor `unknown`; der Rest der Integration ist nicht betroffen. Endpunkt bisher nur aus der App-Analyse abgeleitet, nicht live bestätigt. | 0.26.0 (`items` mit allen 10 seit 0.42.1) |
| `messenger_unread` ("Messenger ungelesen") | State = ungelesene Messenger-Nachrichten des Kindes (Summe der Zähler der Threads, sonst Anzahl Threads mit ungelesener Nachricht; ohne Daten `0`). Attribut `unread_source`. Nur lesend; der Thread-Verlauf wird nicht abgerufen, damit keine Lesebestätigung an die Erzieherinnen geht. Endpunkte nur aus der App-Analyse, nicht live bestätigt; hat die Kita den Messenger nicht aktiviert, bleibt der Sensor bei `0`. | 0.42.0 |
| `messenger_last_message` ("Messenger letzte Nachricht") | State = Text der neuesten Messenger-Nachricht (auf 255 Zeichen gekürzt), `unknown` ohne Daten. Attribute: `message_date`, `sender`, `sender_is_staff`, `unread`, `full_text` und `threads` (neueste 10, Text auf 200 Zeichen gekürzt, ohne Ids). Threads ohne Kind-Zuordnung (Gruppen) erscheinen bei jedem Kind. `sender`/`sender_is_staff` bleiben leer, solange die Option „Messenger-Absender abrufen“ aus ist (seit 0.49.0). Nicht live bestätigt. | 0.42.0 |
| `holidays` ("Ferien und Urlaubszeiten") | State = Anzahl kommender (noch nicht beendeter) Ferien- und Urlaubszeiträume. Attribute: `next_title`, `next_from`, `next_to` (nächster Zeitraum) sowie `items` (die nächsten 5 mit Titel, von, bis, Art `holiday`/`vacation`). Abruf höchstens einmal pro Stunde; schlägt er fehl, zeigt der Sensor `unknown`. Endpunkte (`/users/{id}/holidayperiods`, `/vacationperiods`) nur aus der App-Analyse abgeleitet. Liefern sie live eine leere Liste, nutzt der Sensor seit 0.39.0 stattdessen Kalender-Items `InstitutionHoliday` (Titel aus `AdditionalInformation`) und zusammengefasste `Attendance_Vacation`-Tage der Anwesenheitswochen (Titel „Urlaub“) – ohne zusätzlichen Abruf. | 0.28.0 |
| `opening_hours` ("Öffnungszeiten") | State = heutige Öffnungszeit der Einrichtung als Kurztext (z. B. `07:00-16:00`, sonst `geschlossen`). Attribut `week` = Wochenübersicht (Montag bis Sonntag). Abruf höchstens einmal pro Stunde; bei Fehler `unknown`. Endpunkt `/institutions/{id}/openinghours` nur aus der App-Analyse abgeleitet, nicht live bestätigt. | 0.29.0 |
| `care_schedule` ("Betreuungsplan", Gerät „Kita“) | State = heutige Betreuungszeit laut Wochenplan als `HH:MM-HH:MM` (eine Zeit: `ab HH:MM`/`bis HH:MM`; Tag ohne Zeiten: der Wochentag), ohne Eintrag `keine`. Attribut `week` = Liste mit `wochentag`, `beginn`, `ende` (Montag zuerst), bei mehreren Wochen `rotation_weeks`. Nur lesend `GET /users/{id}/schedule`, Abruf höchstens alle 6 h, bei Fehler Wiederholung nach 10 min (verdoppelnd bis 6 h), sonst `unknown`. Endpunkt und Felder nur aus der App-Analyse, **nicht live bestätigt**; Annahmen: `DayOfWeek` ist ein englischer oder deutscher Wochentagsname, mehrere Wochen wechseln wöchentlich ab `FromDate`. Abholpersonen, Freitext und Kommentare aus dem Plan werden nie angezeigt. Seit **0.49.4 standardmäßig deaktiviert** (bestehende Installationen einmalig, ein später wieder aktivierter Sensor bleibt aktiv); `/schedule` wird nur abgerufen, solange der Sensor des Kindes aktiviert ist. Aktivieren: Einstellungen → Entitäten → Betreuungsplan → Aktivieren. | 0.48.0 |
| `binary_sensor.*` `open_now` ("Geöffnet") | An, solange die Einrichtung laut Öffnungszeiten jetzt geöffnet ist (HA-Zeitzone), sonst aus; `unknown` ohne Öffnungszeiten. Attribute `next_open`, `next_close`. Ferien/Schließtage werden nicht berücksichtigt. Datenbasis wie `opening_hours`, nicht live bestätigt. | 0.36.0 |
| `pickup_persons` ("Abholpersonen") | State = Anzahl der hinterlegten Abholpersonen. Attribut `persons` = Liste mit **Namen** (aus Datenschutzgründen keine Telefonnummern, Ids oder sonstige Kontaktdaten; die App-Daten enthalten zudem keine Beziehungsangabe). Die Liste gehört zum Elternkonto und ist daher bei jedem Kind gleich. Abruf höchstens einmal pro Stunde; bei Fehler `unknown`. Endpunkt `/users/{id}/GetPickupPersons` live bestätigt (Felder `Id`, `Name`, `ProfileImageId`). | 0.30.0 |
| `pickup_person_names` ("Abholpersonen Namen") | State = Namen kommagetrennt (auf 255 Zeichen gekürzt, `…`), ohne Personen `keine`. Attribut `names` = Liste der Namen (keine Ids). Gleiche Daten wie „Abholpersonen“, kein zusätzlicher Abruf. Der Sensor „Abholpersonen“ hat zusätzlich das Attribut `names_text`. | 0.40.0 |
| `pickup_preview` ("Vorschau", Gerät „Abholung“) | State = deutscher Klartext dessen, was **Melden** senden würde (Datum, Abholperson oder Freitext, Bring-/Abholzeit, Kommentar; höchstens 255 Zeichen, sonst mit `…` gekürzt). Attribut `payload` = Dry-Run-Body (`ProxyId` verdeckt). Fehlen Datum oder Abholperson bzw. bei „Andere Person“ der Freitext: State `unvollständig`, Attribut `fehlend` (z. B. `["Abholperson"]` oder `["Freitext"]`, seit 0.47.1). Aktualisiert sich bei jeder Eingabe; sendet nichts. | 0.46.2 |
| `calendar.*` | Siehe [Kalender-Entität](#kalender-entität) unten. Seit 0.37.0 zusätzlich ganztägige Ereignisse „Ferien: …“/„Urlaub: …“ aus den Ferien-Daten des Kindes. Abwesenheiten sind seit 0.40.1 ganztägig. | 0.4.0 |

### Untergeräte je Funktionsgruppe (seit 0.45.0)

Die Geräteseite zeigt je Kind Kacheln pro Funktionsgruppe. Seit 0.46.4 heißen die Untergeräte nur noch wie die Gruppe (z. B. „Abwesenheit“): Home Assistant stellt bei Child Devices den Namen des Kind-Geräts selbst voran, der volle Name lautet also z. B. „Max Abwesenheit Zeitraum Beginn“, neu angelegte Entities bekommen Entity-IDs wie `sensor.max_abholung_vorschau` (bestehende Entity-IDs bleiben). Im Fallback ohne Child Devices (ältere HA-Version, `via_device`) bleibt der Name „<Kind> <Gruppe>“.

**Mehrere Kinder (geprüft 0.49.1):** Laut HA-Entwicklerdoku zu Child Devices
setzt das Frontend den Namen des Elterngeräts bei Bedarf selbst vor den
Anzeigenamen („the frontend can compose the parent name into the display
name“); die Doku verlangt deshalb, kein Elternpräfix in den Namen des
Untergeräts zu schreiben. In der Oberfläche sind gleichnamige Entities zweier
Kinder (z. B. „Abholung Datum“) damit unterscheidbar; es bleibt bei den
Namen. Das ältere Zustandsattribut `friendly_name` (z. B. in Templates)
enthält nur Untergerät + Entity, nicht den Kindnamen; dort hilft die
Entity-ID, die den Kindnamen trägt.

Entity-IDs mit doppeltem Kindnamen (z. B. `time.max_max_abholung_bringzeit`, angelegt unter 0.46.1 bis 0.46.3) korrigiert die Integration beim Setup einmalig auf `time.max_abholung_bringzeit`, wenn diese ID frei ist; sonst bleibt die alte ID und es gibt eine Warnung im Log. Andere Entity-IDs ändern sich nicht.

| Untergerät (Name) | Identifier | Entities (Schlüssel) |
|---|---|---|
| `Abholung` | `<kind_id>_abholung` | `abholung_datum`, `abholung_person`, `abholung_freitext`, `abholung_kommentar`, `abholung_ankunft`, `abholung_abholzeit`, `abholung_dry_run_senden`, `pickup_persons`, `pickup_person_names`, `pickup_preview` |
| `Abwesenheit` | `<kind_id>_abwesenheit` | `krankmeldung_typ`, `krankmeldung_grund`, `krankmeldung_von`, `krankmeldung_bis`, `krankmeldung_kommentar`, `krankmeldung_dry_run_senden` |
| `Tagesmitteilung` (bis 0.46.x „Check-in Nachricht“) | `<kind_id>_checkin_nachricht` | `checkin_message_today` (Heute), `daily_messages` (Verlauf), `checkin_message_text` (Text), `checkin_message_datum` (Datum), `checkin_message_dry_run_senden` (Melden) |
| `Nachrichten` | `<kind_id>_nachrichten` | `messenger_last_message`, `messenger_unread`, `bulletin`, `mailbox` (Postfach, Konto-Sensor; liegt beim ersten Kind) |
| `Tagesbericht` | `<kind_id>_tagesbericht` | `daily_journal`, `last_journal_event`, `tagesbericht_text`, `essensplan_text` |
| `Kita` | `<kind_id>_kita` | `open_now`, `opening_hours`, `holidays`, `care_schedule` |

Seit 0.45.1 sind die Untergeräte echte Child Devices (HA-Doku „Child
devices“, ab Core 2026.9): `parent_device_id` = Registry-Id des Kind-Geräts,
eine Ebene tief, ohne `via_device`, Hersteller und Modell. Sie werden beim
Setup über das Device-Registry angelegt (zuerst das Kind-Gerät, dann je
Gruppe `async_get_or_create_child`); die Identifier bleiben wie in 0.45.0,
HA wandelt die vorhandenen Geräte dadurch unter gleicher Geräte-Id um.
Fehlt `ChildDeviceInfo` (ältere HA-Version), legt die Integration sie wie in
0.45.0 per `via_device` an und schreibt eine Warnung ins Log. Am
Kind-Gerät bleiben Kalender, `mealplan_today`, `diary_today`,
`attendance_status` und (nur erstes Kind) `unread_mail`; die Aggregat-Sensoren
bleiben am Gerät „Alle Kinder (Übersicht)“. Einen „Betreuungsplan“-Sensor gibt
es derzeit nicht (die Wochenanwesenheit enthält keine Zeiten). Entity-IDs und
unique_ids sind unverändert.

Das Kind-Gerät bleibt bestehen. Nach dem Update wandern die Entities in die Untergeräte; die Bereichszuordnung (Area) des Kind-Geräts wird **nicht** automatisch auf die Untergeräte übertragen. Entity-IDs, unique_ids, Services und Zustände bleiben gleich, Dashboards und Automationen laufen weiter. Rückweg: Version 0.44.1 (für die Child Devices: 0.45.0). Der Bereich (Area) des Kind-Geräts wird laut HA-Doku an Child Devices vererbt, solange sie keinen eigenen haben; bei Problemen die Geräte unter Einstellungen > Geräte & Dienste prüfen.

### Entities account-weit / Aggregat

Das **Aggregat-Device "Alle Kinder (Übersicht)"** fasst über alle aktuell
aktiven Kinder zusammen, auch schon sinnvoll bei nur einem Kind:

| Entity | Beschreibung | Seit |
| --- | --- | --- |
| `active_children_count` ("Anzahl aktiver Kinder") | Anzahl der aktuell aktiven (nicht-archivierten) Kinder im Account. | 0.6.0 |
| `total_daily_messages` ("Gesamt Tagesmitteilungen (alle Kinder)") | Summe aller Tagesmitteilungen über alle Kinder hinweg. | 0.6.0 |
| `checked_in_children_count` ("Anzahl eingecheckter Kinder") | Anzahl der Kinder, die aktuell eingecheckt sind. | 0.6.0 |
| `mailbox` ("Postfach") | Kontoweit: Anzahl ungelesener interner Mails (`GET /mails`, sonst `/mailsunread`). Attribute `total`, `unread_source` und `mails` = die letzten 5 mit Betreff, Datum, `read` und ggf. Kürzel des Absenders – nie der Inhalt. Struktur der Antwort **nicht live bestätigt** (Felder werden defensiv gelesen); Abruf höchstens einmal pro Poll-Intervall, fail-open. | 0.38.0 |

`mealplan_today`/`diary_today`/`essensplan_text`/`tagesbericht_text` sind
inhaltlich account-weit identisch (die zugrunde liegende API kennt für
diese Endpunkte keine Kind-ID), werden aber trotzdem pro Kind als eigene
Entität auf dessen eigenem Device angelegt – konsistent mit dem übrigen
Pro-Kind-Muster.

### Kalender-Entität

Seit **0.4.0** gibt es pro Kind eine `calendar.*`-Entität, die echte
Termine aus `GET /calendar/calendaritems/{start}/{end}` als HA-Kalender-
ereignisse abbildet: `Activity`, `Invitation`, `Playdate`, `ParentDialog`,
`InstitutionHoliday` sowie – seit **0.12.0** – `Absence` (z.B. ein
gemeldeter Abwesenheitstag, Titel `"Abwesend: Frei"` bei
`AbsenceType: "DayOff"`). `MealPlan`/`Diary` bleiben bewusst Sensoren,
alle übrigen `ItemType`-Werte werden von der Kalender-Entität ignoriert.
Ein per API gemeldeter **"Day-Wrapper"**-Bug, durch den die Kalender-API
nie echte Termine lieferte, wurde in **0.9.0** behoben (siehe
`CHANGELOG.md`) – mit einer Version vor 0.9.0 war die Kalender-Entität
praktisch immer leer.

Seit **0.31.0** zeigen Krankheits-Abwesenheiten zusätzlich **Grund und
Kommentar**: Das Kalender-Item selbst enthält beides nicht, deshalb wird
die Abwesenheits-Historie (`GET /users/{id}/absence?type=Illness|DayOff`)
nur dann abgerufen, wenn der angefragte Zeitraum mindestens eine
Abwesenheit enthält (Ergebnis 15 Minuten gecacht, ein Abruf pro Kind und
Typ). Die Zuordnung erfolgt über die Id, ersatzweise über Kind, Typ und
Datum; ist sie nicht eindeutig, bleibt das Ereignis unverändert (Titel
`Abwesend: Krankheit (Grund)`, Beschreibung mit `Kommentar: ...`). Schlägt
der Abruf fehl, bleibt der Kalender unberührt. Endpunkt und Id-Zuordnung
sind nur aus der App-Analyse abgeleitet, nicht live bestätigt.

Hinweis (0.41.1): Die Einzelabfrage `GET /absence/{Id}` antwortet live mit
HTTP 405 (nur PUT/DELETE) und wird nicht verwendet; Grund und Kommentar
erscheinen nur, wenn die Historie Daten liefert.

### Mehrkind-Support

Seit **0.5.0** löst der Coordinator alle nicht-archivierten Kinder aus
`/users/me → Children[]` auf (vorher wurde nur das erste Kind verwendet)
und legt pro Kind ein eigenes Sensor-Set sowie eine eigene `calendar.*`-
Entität mit eigenem HA-Device und Kind-Namen an. Das erste/Legacy-Kind
behält dabei seine bisherigen Entity-/`unique_id`s (kein Breaking Change);
zusätzliche Kinder bekommen neue Entities mit `{entry_id}_{child_id}_...`.
Archivierte Kinder werden zuverlässig ausgeschlossen.

## Installation

### Über HACS (empfohlen)

1. HACS → die drei Punkte oben rechts → **Benutzerdefinierte Repositories**
2. Repository-URL hinzufügen: `https://github.com/leluc42/ha-lkos-kita`
   Kategorie: **Integration**
3. "LK Osnabrück Kita" installieren, Home Assistant neu starten.

### Manuell

1. Diesen Ordner `custom_components/lkos_kita/` in dein HA-Config-Verzeichnis
   unter `custom_components/` kopieren.
2. Home Assistant neu starten.

**Mindestanforderung:** Home Assistant Core **≥ 2024.1.0** (siehe
`hacs.json`). Für das lokale Integrations-Icon/Logo (Brands Proxy API,
siehe Abschnitt [Icon / Logo](#icon--logo) unten) wird zusätzlich
Core **≥ 2026.3** benötigt – auf älteren, aber noch unterstützten
2024.1+-Versionen funktioniert die Integration selbst weiterhin, nur ohne
lokales Icon.

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → "LK Osnabrück Kita"**

1. **Schritt 1**: Benutzername + Passwort deines Kita-App-Accounts eingeben.
2. **Schritt 2 (nur beim allerersten Login auf dieser HA-Instanz)**: Home
   Assistant ist für den Server ein neues "Gerät" und muss per SMS- oder
   E-Mail-Code bestätigt werden ("Instance Trust"). Du erhältst einen Code
   und gibst ihn im zweiten Formular ein.
3. Danach ist die Instanz dauerhaft freigegeben - künftige Neustarts/Reloads
   brauchen keinen erneuten Code.

Das Abfrageintervall (Standard: 15 Minuten) lässt sich anschließend unter
**Einstellungen → Geräte & Dienste → LK Osnabrück Kita → Konfigurieren**
zwischen 5 und 240 Minuten anpassen; bestehende Installationen bleiben ohne
weiteres Zutun beim bisherigen 15-Minuten-Standard.

Im selben Formular gibt es seit 0.49.0 den Schalter **„Messenger-Absender
abrufen (kann Nachrichten in der App als gelesen markieren)“** (Standard
**aus**). Ist er an, ruft die Integration je neuer Messenger-Nachricht genau
einmal lesend den Verlauf des Threads ab (`GET /ContactBook/GetContactBookByChatId`)
und füllt bei „Messenger letzte Nachricht“ die Attribute `sender` und
`sender_is_staff`. Dieser Abruf kann die Nachricht in der App als gelesen
markieren (Lesebestätigung für die Kita); Endpunkt und Felder sind nur aus der
App-Analyse bekannt, nicht live bestätigt. Ist er aus, wird der Verlauf nie
abgerufen. Nach einem Neustart wird die jeweils letzte Nachricht einmal neu
abgerufen.

## Was beim ersten echten Setup noch zu verifizieren ist

> ⚠️ Diese Integration basiert auf **statischer Code-Analyse** der Android-APK
> und einem einzigen Live-Testlauf, der den Login nicht vollständig
> durchlaufen konnte (siehe `docs/recon/` für die vollständigen
> Recon-Notizen).

Konkret offen:

1. **Header vs. Cookie für den `SessionToken`** (größte Unsicherheit): Die
   App setzt nie einen expliziten `Authorization`-Header; der Client in
   `api.py` behandelt das defensiv - er nutzt automatisch das
   Cookie-Jar der `aiohttp.ClientSession` UND sendet den Token zusätzlich im
   `Assemble-Metadata`-Header sowie einem spekulativen `X-SessionToken`-
   Header. **Wenn nach dem ersten echten Login Folgeaufrufe (`/users/me` etc.)
   mit 401 fehlschlagen**, obwohl Logon/Challenge erfolgreich waren, ist das
   der erste Verdachtspunkt - am besten mit `mitmproxy` während eines echten
   App-Logins mitschneiden und `api.py::_build_headers()` anpassen.
2. **`UseEmail=False` → SMS, `UseEmail=True` → E-Mail**: ungeklärt, ob der
   Account überhaupt eine Telefonnummer hinterlegt hat. Der Config-Flow
   versucht zuerst SMS und fällt bei einem Fehler automatisch auf E-Mail
   zurück - falls das in der Praxis nicht passt, bitte als Issue melden.
3. **Response-Shapes** von `/calendar/details/{itemId}/mealplan`,
   `.../diary`, `/users/{childId}/dailymessages`, `/mailsunread` sind aus
   Modellklassen-Feldnamen rekonstruiert, nicht aus echten JSON-Antworten.
   `sensor.py::_summarize()` ist deshalb bewusst sehr defensiv (mehrere
   mögliche Feldnamen, nie ein Crash bei unbekannter Struktur) - nach dem
   ersten echten Abruf lohnt es sich, die Sensor-Attribute (`raw`) zu prüfen
   und ggf. gezieltere Felder zu mappen.
   **Korrigiert in 0.2.1:** Ein Live-Testlauf zeigte 404 auf
   `/calendar/details/{date}/mealplan`/`.../diary` mit einem rohen
   `yyyy-MM-dd`-Datum. Erneute APK-Analyse ergab: `CalendarDetailsFragment`
   übergibt dort `this.bci.Id` - die **`Id` eines Kalender-Items** aus
   `/calendar/calendaritems/{start}/{end}` (`BaseCalendarItem.Id`, ein
   String, KEIN Datum). `api.py`/`coordinator.py` holen jetzt zuerst die
   Kalender-Items für heute und suchen darin den Eintrag mit
   `ItemType == "MealPlan"`/`"Diary"`, bevor der Detail-Call erfolgt. Fehlt
   ein solcher Eintrag (kein Essensplan/Tagesbericht an dem Tag), bleibt der
   Sensor einfach leer statt einen Fehler zu werfen - **aber auch das ist
   noch nicht live gegen eine echte `/calendar/calendaritems`-Antwort
   verifiziert** (siehe "Noch offen" unten).
   Ebenfalls per APK-Recon gefunden: `DailyMessageFragment.fetchData()`
   ruft `getDailyMessages` mit der **Kind-Id** (`Child.id` aus
   `/users/me` → `Children[]`) auf, nicht mit der eigenen Parent-User-Id.
   Ein Live-Test mit der User-Id lieferte **403**; der Coordinator holt die
   Kind-Id jetzt aus `/users/me` und nutzt sie für diesen Call.
4. **Token-TTL / Refresh**: es gibt keinen dokumentierten Refresh-Endpoint.
   Bei Session-Ablauf meldet die Integration `ConfigEntryAuthFailed`, wodurch
   HA zur Reauth auffordert (erneuter Username/Passwort-Login, ggf. erneut
   mit 2FA, falls die Instanz serverseitig invalidiert wurde).
5. **Korrigiert in 0.2.1:** Ein 403 auf einem einzelnen Endpunkt (live
   beobachtet bei `/users/{id}/dailymessages`, unmittelbar nach einem
   frischen, erfolgreichen Re-Login mit funktionierendem `/users/me`) wurde
   vorher pauschal wie ein 401 als `LkosKitaAuthError` behandelt und riss
   dadurch die **gesamte** Integration mit `ConfigEntryAuthFailed` ab, obwohl
   die Session gültig war. `api.py` unterscheidet jetzt 401/406/410/251
   (`LkosKitaAuthError`, löst Re-Login/Reauth aus) von einem generischen 403
   außerhalb des OTP-Flows (neue `LkosKitaForbiddenError`, Subklasse von
   `LkosKitaApiError`) - letzteres wird vom Coordinator wie die 404-Fälle
   bei mealplan/diary als "Non-fatal endpoint error" geloggt, die übrigen
   Sensoren laufen weiter. Die OTP-spezifische Bedeutung von 403 auf
   `/auth/challenge` ("SMS-Code falsch") bleibt unverändert erhalten.
6. **Noch offen / nächste Schritte:** Ein echter Login-Testlauf sollte
   bestätigen, dass `/calendar/calendaritems/{start}/{end}` tatsächlich
   Items mit `ItemType: "MealPlan"`/`"Diary"` liefert (Feldnamen-Casing,
   ob `Id` wirklich als `item_id` in `/calendar/details/{id}/...`
   funktioniert) und dass `/users/{childId}/dailymessages` mit der
   tatsächlichen Kind-Id kein 403 mehr liefert.

## Icon / Logo

`custom_components/lkos_kita/brand/icon.png` ist ein lokales Integrations-Icon
(192×192, PNG, extrahiert aus dem offiziellen App-Launcher-Icon der APK -
`res/mipmap-xxxhdpi-v4/ic_launcher.webp`, höchste in der APK verfügbare
Auflösung, nach PNG konvertiert).

### Was seit 0.7.0 technisch wirklich funktioniert

- Seit **Home Assistant Core 2026.3** gibt es die ["Brands Proxy
  API"](https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/):
  eine Custom-Integration kann ihr Icon/Logo direkt im eigenen Repo mitliefern,
  in einem `brand/`-Unterordner **innerhalb** von
  `custom_components/<domain>/` - **nicht** direkt im Integrations-Ordner
  selbst. HA serviert sie über `/api/brands/integration/{domain}/{image}`
  (authentifiziert, der Frontend-Helper `brandsUrl()` hängt automatisch ein
  Access-Token über den `brands/access_token`-WebSocket-Befehl an).
  Lokale Bilder haben **Vorrang** vor dem zentralen Brands-Repo.
- Deshalb liegt das Icon jetzt unter `custom_components/lkos_kita/brand/icon.png`
  (vorher fälschlich direkt im Integrations-Ordner - das wurde von HA **nie**
  aufgegriffen, siehe unten).
- **Voraussetzung:** Die HA-Instanz muss **Core ≥ 2026.3** laufen. Auf älteren
  Versionen bleibt das Icon unsichtbar, ganz unabhängig davon, wo die Datei
  liegt - es gibt dafür keinen Workaround ohne Core-Update.
- Damit HA das neue Bild tatsächlich auflöst, muss zusätzlich `manifest.json`
  (`version`) hochgezählt werden (bereits in 0.7.0 geschehen) - sonst wird ein
  evtl. gecachter Integrationsstand ohne das Bild weiterverwendet.

### Warum ein `icon.png` direkt im Integrations-Ordner (vor 0.7.0) nie aufgegriffen wurde

Das war kein Bug, sondern erwartetes Verhalten vor 2026.3:

- Vor der Brands-Proxy-API bezog HA Integrations-Icons ausschließlich aus dem
  zentralen, separat gepflegten
  [`home-assistant/brands`](https://github.com/home-assistant/brands)-Repository
  (CDN unter `brands.home-assistant.io`), per `domain`-Verzeichnis unter
  `custom_integrations/<domain>/`. Eine beliebige Datei im eigenen
  Integrations-Ordner hatte darauf keinen Einfluss.
- Für HA-Instanzen auf **älterem Core (< 2026.3)** gilt das nach wie vor: dort
  bleibt eine Einreichung als Pull Request gegen `home-assistant/brands`
  (neuer Ordner `custom_integrations/lkos_kita/` mit `icon.png`, optional
  `logo.png`/`icon@2x.png`/`dark_icon.png`, siehe das Repo-README für das
  exakte Dateiformat) **der einzige Weg**, das Icon dort sichtbar zu machen.
  Das ist unabhängig vom Code dieses Repos, braucht kein Release hier und
  wurde für dieses Projekt (Stand 0.7.0) **nicht** eingereicht, weil die
  lokale `brand/`-Lösung für aktuelle Core-Versionen bereits ausreicht.
- HACS' eigenes Marketplace-Listing (das Icon **vor** der Installation) nutzt
  einen separaten Pfad (`https://brands.home-assistant.io/marketplace/[domain]/icon.png`),
  der weiterhin nur über Daten aus dem Brands-Repo bzw. aus einem veröffentlichten
  Release des Projekts befüllt wird - das `brand/`-Ordner-Bild hilft erst
  **nach** der Installation (Geräte-/Integrations-Ansicht).

Rechtlicher Hinweis: Das Icon stammt aus der offiziellen, proprietären App
und wird hier ausschließlich zur **Wiedererkennung innerhalb von Home
Assistant** für Nutzer der inoffiziellen Integration verwendet - siehe den
Disclaimer oben.

## Experimentelle Krankmeldung (Dry-Run)

> ⚠️ **EXPERIMENTELL, DRY-RUN-ONLY — es wird NICHTS an die echte API gesendet.**

Seit Version 0.16.0 gibt es den Service `lkos_kita.krankmeldung_dry_run`. Er
baut den vollständigen Request, den eine neue Krankmeldung (`POST
/users/{UserId}/absence`, DTO `AbsenceData`) an die echte LKOS-Kita-API
auslösen würde — Methode, URL (mit der echten `UserId` des gewählten
Kindes), Headers (inkl. der gleichen Auth-/Session-Token-Vorbereitung wie
bei normalen Lesezugriffen) und JSON-Body — und zeigt ihn nur als
`persistent_notification` an. Der eigentliche Versand
(`await client._request(...)`/ein echter `aiohttp`-Call) ist in diesem
Service **absichtlich nicht vorhanden**, nicht nur auskommentiert — es gibt
aktuell schlicht keinen Code-Pfad, der einen echten Request losschickt.

**Felder (Formular-Reihenfolge seit 0.46.0):** **Kind** (`device_id`,
Kind-Gerät oder eines seiner Untergeräte), **Typ** (`type`, Auswahl
Krankheit/Frei, im Body `Illness`/`DayOff`), **Zeitraum Beginn** (`first_absent_day`,
ohne Angabe heute), **Zeitraum Ende** (`last_absent_day`, ohne Angabe gleich
dem Beginn; vor 0.46.4 „Von“/„Bis“),
**Grund** (`cause`, Auswahl der 16 deutschen Gründe, nur bei Krankheit) und
**Kommentar** (`comment`, mehrzeilig).

### Aktions-Formulare (seit 0.46.0)

Die drei Dry-Run-Aktionen (Abwesenheit, Abholung, Check-in Nachricht) zeigen
ihre Felder unter **Entwicklerwerkzeuge → Aktionen** und im Skript-Editor in
der Reihenfolge, in der man sie ausfüllt, mit deutschen Namen und
Beschreibungen (aus `translations/de.json`). Datumsfelder starten ohne Angabe
mit heute, Bring- und Abholzeit nutzen eine Uhrzeit-Auswahl (`HH:MM:SS` wird
auf `HH:MM` gekürzt). Alte Aufrufe mit den bisherigen Feldnamen funktionieren
unverändert. Die Abholperson bleibt ein Textfeld: ein Formular-Selektor kann
die Liste der Abholpersonen nicht dynamisch anbieten (Namen siehe Sensor
**Abholpersonen Namen**).

**Struktur-Probe (seit 0.44.0):** Die Integration ruft lesend `GET /AbsenceList`
(neues Abwesenheitssystem der App, nicht live bestätigt) höchstens alle 6 Stunden
ab und schreibt nur die Struktur (Typ, Länge, Schlüsselnamen) als eine
DEBUG-Zeile `AbsenceList structure: …` ins Log; es gibt keine Entity dazu.
Fehler (403/404/Timeout) werden still ignoriert (`AbsenceList fetch failed`).

**Grund-Zuordnung (seit 0.43.2, App-Code, nicht live bestätigt):** Die
Auswahl bleibt deutsch; im Body steht der englische Standardwert der App
(z. B. Erkältung → `Common cold`). Kein `AbsenceTypeId`, kein `Recipients`.

**Warum nur Dry-Run, und warum das so bleiben muss, bis mehr verifiziert
ist:** Pfad, Methode, DTO-Felder (`Type`, `UserId`, `FirstAbsentDay`,
`LastAbsentDay`, `Comment`, `Cause`) und das Datumsformat
(`yyyy-MM-dd'T'HH:mm:ss`) sind zweifach unabhängig aus der dekompilierten
APK verifiziert (siehe `lkos-kita-illness-write-recon.md`). **Nicht**
verifiziert — weil dafür ein echter Netzwerk-Mitschnitt nötig wäre, der
bisher nicht gemacht wurde:

1. **Auth-Transport**: ob der Server den Session-Token wirklich per Cookie
   oder per Header erwartet (siehe `api.py`-Moduldocstring, Punkt 1) — ein
   genereller, nicht Krankmeldungs-spezifischer offener Punkt, der aber
   bei einem echten Schreib-Call mit echten Konsequenzen (eine echte
   Krankmeldung bei der Kita) besonders schwer wiegt.
2. **Response-Shape**: ob/wie der Server die neu vergebene Absence-`Id`
   zurückgibt (`AbsenceData` hat laut Dekompilierung selbst kein `Id`-Feld).
3. **Serverseitiges Pflichtfeld-Verhalten** bei fehlendem `Comment`/`Cause`
   (400 vs. still akzeptiert) — im UI der Original-App nur clientseitig
   erzwungen, serverseitig nicht geklärt.

Ein echter Sende-Pfad (der tatsächlich `POST`/`PUT`/`DELETE` an
`/users/{UserId}/absence` bzw. `/absence/{Id}` schickt) sollte **erst nach
einem echten HAR-/mitmproxy-Mitschnitt** der offiziellen App beim
Anlegen/Ändern/Löschen einer echten Krankmeldung gebaut werden — und dann
weiterhin nie vollautomatisch (immer mit explizitem Bestätigungsschritt
durch die Nutzerin/den Nutzer), siehe die Einschätzung in Abschnitt
„Einschätzung für eine spätere Implementierung" des Recon-Dokuments.

### Zwei Bedienwege

Seit Version 0.18.0 gibt es für den Dry-Run **zwei gleichwertige
Bedienwege**, beide landen in derselben `persistent_notification` und
beide senden garantiert nichts an die echte API:

1. **Service/Skript mit Formular** (bestehend seit 0.16.0): der Service
   `lkos_kita.krankmeldung_dry_run` oben, z.B. über ein eigenes Skript mit
   Formular oder direkt über **Entwicklerwerkzeuge → Aktionen**.
2. **Direkt in der Integrations-Geräteansicht** (neu seit 0.18.0, ganz
   ohne eigenes Skript/Dashboard): jedes Kind bekommt auf seiner
   Geräteseite (**Einstellungen → Geräte & Dienste → LK Osnabrück Kita →
   Gerät des Kindes**) fünf zusätzliche Helfer-Entities plus einen Button:
   - `date` **Zeitraum Beginn** (Standard: heute) / **Zeitraum Ende**
     (Gerät „Abwesenheit“; Standard: heute+1 Tag; seit 0.46.3 übernimmt das
     Ende automatisch den Beginn, wenn der Beginn auf einen späteren Tag
     gesetzt wird). Vor 0.46.4 hießen sie „Von“/„Bis“; Entity-IDs
     (`date.<kind>_..._von`/`_bis`) und unique_ids bleiben unverändert.
   - `select` **Typ** (vormals "Krankmeldung Typ";
     Illness/DayOff, Standard seit 0.23.0 **DayOff**; `entity_id`/
     `unique_id` unverändert: `select.<kind>_krankmeldung_typ`; die beiden
     Optionswerte werden in der HA-UI übersetzt angezeigt -
     "Krankheit"/"Frei" (seit 0.46.3, vorher "Urlaub/Frei") - ohne dass sich
     der zugrunde liegende Wert ändert: der Zustand der Entity (z. B. in
     Automationen, Templates oder der API) bleibt `Illness`/`DayOff`)
   - `text` **Kommentar** (vormals "Krankmeldung Kommentar";
     optional, Standard leer; `entity_id`/`unique_id` unverändert:
     `text.<kind>_krankmeldung_kommentar`)
   - `select` **Grund** (vormals "Krankmeldung Grund"; die
     Krankheitsart-Liste der Original-App, exakte Reihenfolge, feste
     Optionen ohne Freitext; Standard seit 0.23.0 **keine Auswahl**
     (leer); `entity_id`/`unique_id` unverändert:
     `select.<kind>_krankmeldung_grund`; seit 0.46.3 bei Typ „Frei“ nicht
     verfügbar, weil der Grund dann ignoriert wird)
   - `button` **Melden** (vormals "Krankmeldung Dry-Run
     senden") — liest beim Drücken die aktuellen Werte der fünf
     Helfer-Entities aus und ruft intern exakt dieselbe Dry-Run-Logik wie
     der Service oben auf. **Hinweis:** Bei "DayOff" wird der Grund-Wert
     ignoriert; bei "Illness" ist seit 0.23.0 ein gesetzter Grund
     **Pflicht** - ohne Grund bricht der Button-Press (und der Service-
     Aufruf) mit einer klaren Fehlermeldung ab, statt stillschweigend mit
     leerem Grund weiterzumachen. Ebenso geprüft: "Zeitraum Ende" darf
     nicht vor "Zeitraum Beginn" liegen, und "Zeitraum Beginn" darf nicht mehr
     als 7 Tage in der Vergangenheit liegen (beides wieder mit klarer
     Fehlermeldung statt stillschweigend falschem Request).

   Alle fünf Helfer-Entities überleben einen HA-Neustart (RestoreEntity) -
   einmal ausgefüllt, muss nach einem Neustart nichts neu eingetippt
   werden.

## Experimentelle abweichende Abholung (Dry-Run)

> ⚠️ **NUR DRY-RUN, NICHT LIVE BESTÄTIGT — es wird NICHTS an die echte API gesendet.**

Seit Version 0.32.0 lässt sich eine abweichende Abholung für **einen einzelnen
Tag** vorbereiten: Der Service `lkos_kita.abholung_dry_run` und der Button
**Abholung melden** bauen den Request und zeigen ihn nur in einer
`persistent_notification` mit „DRY RUN“ im Titel an. Es gibt keinen Code-Pfad,
der etwas sendet.

**Bedienung (Geräteseite des Kindes):** `date` **Datum** (Gerät „Abholung“) (Standard
heute), `select` **Person** („keine Auswahl“, die Namen aus dem Sensor
Abholpersonen und als letzte Option **„Andere Person“**), `text` **Freitext**
(seit 0.47.1 nur verfügbar, wenn „Andere Person“ gewählt ist; sonst wird er
ignoriert), **Kommentar**, `time` **Bringzeit** (Uhrzeit, zu der das Kind
an dem Tag gebracht wird) und `time` **Abholzeit** (beide optional, Uhrzeit-Auswahl;
seit 0.46.1 `time.<kind>_abholung_bringzeit`/`time.<kind>_abholung_abholzeit`
statt der früheren `text`-Entities) und der Button **Melden**.
Geprüft wird (Button und Service gleich): Datum heute bis 60 Tage voraus,
eine Abholperson oder „Andere Person“ mit ausgefülltem Freitext, Zeiten leer
oder `HH:MM`, Abholzeit nicht vor Bringzeit. Nach Erfolg setzen sich alle Helfer
zurück, bei einem Fehler bleiben die Eingaben erhalten. Ist die
Abholpersonen-Liste nicht abrufbar, bleibt „Andere Person“ mit Freitext. Im
Aktions-Formular gilt dasselbe (`person: other` oder „Andere Person“ verlangt
`alternate`); alte Aufrufe nur mit Freitext bleiben gültig. Der Service fragt die Felder in der
Reihenfolge Kind, Datum (ohne Angabe heute), Abholperson, Freitext, Bringzeit,
Abholzeit, Kommentar ab.

**Bringzeit-Vorbelegung:** **Bringzeit** wird mit der heutigen
Eincheckzeit des Kindes vorbelegt, solange du nichts eingetragen hast. Der Wert
wird aus den Kalenderdaten abgeleitet (`StartDate` des `CheckinStatus`-Items,
früheste Eincheckzeit des Tages); ein eigener Wert wird nie überschrieben. Nach
dem Absenden und um Mitternacht beginnt das Feld wieder leer und füllt sich
automatisch. Die Annahme, dass `StartDate` die Eincheckzeit ist, ist nicht für
alle Einrichtungen bestätigt. 

**Abholzeit-Vorbelegung:** Nach dem Auschecken wird **Abholzeit**
analog aus dem `EndDate` des `CheckinStatus`-Items (nur Status `CheckedOut`,
bei mehreren Check-ins die späteste Zeit) vorbelegt; ein eigener Wert wird nie
überschrieben, Reset wie bei der Bringzeit. Solange das Kind eingecheckt ist,
bleibt das Feld leer. Die Annahme, dass `EndDate` die Auscheckzeit ist, ist
nicht für alle Einrichtungen bestätigt.

**Warum nicht live bestätigt:** Der gebaute Request (`POST
/users/{UserId}/schedule/overrides`, JSON `Type`, `DayOfTheWeek`, `Arrive`,
`Leave`, `ProxyId`, `BusName`, `Alternate`, `Comment`) ist aus der statischen
App-Analyse der **alten** API abgeleitet. Die **aktuelle App** nutzt ein
**Server-Formular** (`GET .../schedule/attendanceForm?actionType=Override`,
dann Multipart-`POST users/schedule/saveAttendanceForm`), dessen Feldnamen
unbekannt sind. Der Dry-Run nutzt den **Altpfad der App** (Server-Akzeptanz
unbestätigt); der Body folgt dem App-Code (`Id=0`, `DayOfTheWeek` konstant 0
wie in der App, `ProxyId` 0 ohne Auswahl, Datum nur in `Arrive`/`Leave`).
Ein Namensfeld gibt es nicht. Für einen echten
Versand ist ein HAR-Mitschnitt der App beim Anlegen einer abweichenden
Abholung nötig. Details: `docs/recon/lkos-kita-pickup-sick-details-recon.md`.

## Experimentelle Check-in Nachricht (Dry-Run)

> ⚠️ **NUR DRY-RUN, NICHT LIVE BESTÄTIGT — es wird NICHTS an die echte API gesendet.**

Die „Check-in Nachricht“ der App ist die Tagesmitteilung an die Kita
(`/users/{childId}/dailymessages`). Seit Version 0.43.0 lässt sie sich
vorbereiten: Der Service `lkos_kita.send_checkin_message` (Felder **Kind** `device_id`,
**Datum** `date` (optional, ohne Angabe heute), **Text** `message`) und der Button **Melden** bauen
den Request `POST /users/{childId}/dailymessages` mit `{Message, UserId, Date}`
und zeigen ihn nur in einer `persistent_notification` („DRY RUN, nichts
gesendet“) an. Es gibt keinen Code-Pfad, der etwas sendet.

**Bedienung (Geräteseite des Kindes):** `text` **Text** (Untergerät „Tagesmitteilung“, bis 0.46.x „Check-in Nachricht“),
`date` **Datum** (Standard heute, um 00:00:05 und nach dem
Absenden zurück auf heute) und der Button **Melden**.
Geprüft wird: Text nicht leer, höchstens 500 Zeichen (Schutzgrenze der
Integration, kein App-Limit), Datum nicht in der Vergangenheit. Nach Erfolg setzen sich beide Helfer zurück, bei einem Fehler
bleiben die Eingaben erhalten. Der Sensor **Heute** zeigt
die heutige Tagesmitteilung, der Sensor **Verlauf** die letzten fünf.

**Aus dem App-Code abgeleitet, nicht live bestätigt:** Body-Schlüssel `Date`
(nicht `date`), Format `yyyy-MM-ddT00:00:00` ohne Zeitzone, `UserId` = Kind-Id.
Offen: Serverantwort, serverseitiges Längenlimit (die App hat keines; die 500
Zeichen sind nur eine Schutzgrenze der Integration). Löschen wäre ein POST mit
leerem `Message` (nicht umgesetzt). Für einen echten Versand ist ein
HAR-Mitschnitt nötig.

## Breaking Changes / Migration-Hinweise

Kurzer Überblick für bestehende Automationen/Dashboard-Cards, die auf
State-Werte dieser Integration prüfen (Details jeweils im `CHANGELOG.md`):

- **`mealplan_today`/`diary_today`**: In **0.13.0** wurde der State kurz auf
  den tatsächlichen Menü-/Berichtstext umgestellt (Breaking Change). Das
  wurde in **0.14.0** wieder zurückgenommen – der State ist seitdem wieder
  der ursprüngliche `verfügbar`/`unknown`-Platzhalter. Wer den Inhalt als
  State braucht, nutzt stattdessen die seit 0.14.0 neuen Sensoren
  `essensplan_text`/`tagesbericht_text` (siehe oben) – diese ändern sich
  nicht mehr rückwirkend.
- **`last_message`** („Tagesmitteilung zuletzt“): entfällt seit **0.47.0**;
  der Registry-Eintrag wird beim Setup entfernt. Ersatz: **Heute**
  (`checkin_message_today`) bzw. **Verlauf** (`daily_messages`, Attribut
  `items[0]`).
- **`daily_messages`**: Seit **0.47.0** „Verlauf“ im Untergerät
  „Tagesmitteilung“; der State ist Text statt Anzahl. Automationen, die die
  Zahl nutzen, lesen jetzt das Attribut `count`. Die Attribute `messages`
  (mit `sender`/`source`) entfallen, Ersatz `items`. Die Entity-ID bleibt.
- **Verlauf-Entity-ID (0.49.3)**: Trägt der Verlauf-Sensor noch eine Alt-ID
  ohne Kindnamen vorne (z. B. `sensor.lkos_kita_<konto>_tagesmitteilungen`),
  wird er beim Start einmalig auf `sensor.<kind>_tagesmitteilung_verlauf`
  umbenannt, sofern die ID frei ist (sonst Warnung im Log). Automationen und
  Dashboards mit der alten ID bitte anpassen. Andere Entity-IDs
  (auch `calendar.*`) bleiben unverändert.

## Entwicklung / Tests

```bash
pip install -r requirements_test.txt
pytest tests/test_api.py -v
```

Die Tests mocken alle HTTP-Aufrufe (`aioresponses`) gegen die in den
Recon-Dokumenten beobachteten bzw. abgeleiteten Response-Formate und prüfen
reine Client-Logik (Statuscode-Behandlung, Header-Aufbau, Token-Extraktion).
Sie beweisen **nicht**, dass die echten Response-Felder exakt so aussehen.

## Architektur

```text
custom_components/lkos_kita/
├── __init__.py        # Setup/Unload des Config Entry + Device-Removal-Hook
├── api.py             # HTTP-Client für apilkos.nemborn.com
├── brand/
│   ├── icon.png         # Lokales Brand-Icon (HA ≥ 2026.3, Brands Proxy API)
│   └── logo.png         # Landkreis-Osnabrück-Logo (seit 0.8.2)
├── calendar.py          # calendar.*-Entität (Termine, seit 0.4.0)
├── config_flow.py      # mehrstufiger Login-Flow (Passwort -> OTP)
├── const.py            # Domain, URLs, Konfig-Keys
├── coordinator.py      # DataUpdateCoordinator (Poll-Intervall konfigurierbar, Standard 15 Min)
├── manifest.json
├── sensor.py            # Essensplan/Diary/Tagesjournal/Nachrichten-Sensoren
├── services.py          # krankmeldung_dry_run (EXPERIMENTELL, seit 0.16.0)
├── services.yaml        # Service-Felder/-Beschreibungen für die HA-UI
├── strings.json
└── translations/
    ├── de.json
    └── en.json
```

## Verwaiste Entities nach dem Archiv-Filter-Fix (0.5.x → aktuell) manuell entfernen

Vor dem Archiv-Filter-Fix (`96e2d5f`) konnte ein Bug dazu führen, dass eine
**zweite, fälschlich durchgerutschte Kind-Id** (z.B. die ID des
Archiv-Eintrags, die zufällig mit der eigenen Parent-User-Id
übereinstimmte) kurzzeitig eine eigene Kind-Instanz mit eigenem Device/
eigenen Entities erzeugt hat - erkennbar an doppelten Kind-Devices mit
scheinbar passendem Namen, z.B. `calendar.lkos_kita_<username>_<kindname>`
oder `sensor.lkos_kita_<username>_<kindname>_*` (die genaue
Entity-ID-Form hängt vom HA-Slug zum Zeitpunkt der Erstellung ab).

Seit dem Fix wird diese zweite, fehlerhafte Kind-Id nicht mehr erzeugt -
**Home Assistant entfernt solche verwaisten Entities aber nicht automatisch**,
sie bleiben als `unavailable` in der Entity-Registry stehen.

**Bewusste Design-Entscheidung:** Diese Integration entfernt solche
verwaisten Entities/Devices **nicht automatisch** beim Setup. Eine
automatische Bereinigung würde voraussetzen, zuverlässig zwischen "vom
Coordinator aktuell nicht mehr erzeugt, weil wirklich verwaist" und
"vom Coordinator aktuell nicht erzeugt, weil ein API-Call gerade
transient fehlgeschlagen ist" zu unterscheiden (`coordinator._ensure_children()`
schlägt bei einem `/users/me`-Fehler bewusst non-fatal fehl und liefert
dann eine leere Kinderliste, ohne die Config-Entry-Einrichtung
abzubrechen - siehe `coordinator.py`). Eine automatische Löschung auf
dieser Basis könnte im ungünstigen Fall ein echtes, aktuell nur kurzzeitig
nicht erreichbares Zusatz-Kind-Device mitreißen. Das Risiko einer
versehentlichen Löschung echter Daten wiegt schwerer als der Komfort
einer automatischen Bereinigung - deshalb hier die manuelle Anleitung:

### So entfernst du die verwaisten Entities in der HA-UI

1. **Einstellungen → Geräte & Dienste → Entitäten**
2. Oben rechts nach **"Nicht verfügbar"** filtern (oder den Integrations-
   Filter auf "LK Osnabrück Kita" setzen und manuell nach Einträgen mit
   grauem "nicht verfügbar"-Status suchen).
3. Prüfe bei jedem gefundenen Eintrag, ob er zu einem **doppelten/alten**
   Kind-Device gehört (meist erkennbar an einer zweiten, inzwischen nicht
   mehr existierenden Geräte-Karte mit demselben oder ähnlichem Kind-Namen
   wie dein echtes, weiterhin aktualisiertes Kind-Device).
4. Die betroffenen Entities markieren (Mehrfachauswahl per Checkbox) →
   **Löschen**. Falls alle Entities eines Geräts entfernt wurden, kannst
   du danach auch das verbliebene leere Gerät unter **Einstellungen →
   Geräte & Dienste → Geräte** suchen und einzeln löschen.
5. Nach einem Neustart/Reload der Integration werden nur noch die
   aktuell aktiven, nicht-archivierten Kinder neu erzeugt - die
   gelöschten verwaisten Einträge kommen nicht zurück, solange sich an
   deinem Account nichts ändert.

**Vorsicht:** Lösche nur Entities, die eindeutig als "nicht verfügbar"
markiert sind UND zu `lkos_kita` gehören. Ein kurzfristig "nicht
verfügbar" wirkendes, aber eigentlich aktives Kind-Device (z.B. durch
einen vorübergehenden API-Fehler) sollte stattdessen einfach einmal neu
geladen werden (**Einstellungen → Geräte & Dienste → LK Osnabrück Kita →
Neu laden**), bevor du irgendetwas löschst.

## Verwaistes Gerät über die HA-UI löschen

Seit 0.7.0 implementiert die Integration den Standard-Hook
`async_remove_config_entry_device` (siehe
[Device Registry Doku](https://developers.home-assistant.io/docs/device_registry_index/)).
Dadurch lässt sich ein Gerät jetzt direkt über **Einstellungen → Geräte &
Dienste → Geräte → (Gerät) → Löschen** entfernen, wenn HA es als entfernbar
anbietet - vorher scheiterte das immer mit "Config entry does not support
device removal", weil der Hook komplett fehlte.

### Wie die Integration entscheidet, ob ein Gerät entfernt werden darf

HA ruft den Hook erst auf, wenn der Nutzer den Löschvorgang in der UI bereits
bestätigt hat. Die Integration selbst prüft dann zusätzlich, sicherheitshalber,
ob das Gerät nach dem aktuellen, live abgefragten `coordinator.children`-Stand
noch zu einem wirklich aktiven Kind (oder dem Account-Aggregat-Gerät) gehört:

- **Gehört das Gerät zu einem aktuell aktiven Kind/Aggregat** → `False`
  (Löschung abgelehnt). Das verhindert, dass jemand versehentlich das Gerät
  eines echten, weiterhin verwendeten Kindes löscht.
- **Gehört das Gerät zu keinem aktuell aktiven Kind** (z.B. genau die in
  "Verwaiste Entities ... manuell entfernen" oben beschriebenen alten
  Duplikat-Kind-Devices) → `True` (Löschung erlaubt).
- **Konnte gerade gar keine aktive Kinderliste ermittelt werden** (z.B.
  transienter `/users/me`-Fehler, siehe `coordinator.py` `_ensure_children`)
  → `False` (sicherheitshalber abgelehnt, statt zu raten).

Das Löschen der **Entities** eines Geräts (z.B. über den Entitäten-Filter)
war schon vorher möglich und bleibt wie oben beschrieben manuell - der neue
Hook betrifft nur das **Geräte**-Löschen selbst.

## Entwicklerdokumentation

Referenz für Entwickler (Architektur, HTTP-API, Variablen, Funktionen,
Entities und Services):

- [Überblick und Architektur](docs/reference/README.md)
- [API-Referenz (HTTP)](docs/reference/api.md), Kurzfassung: [docs/API.md](docs/API.md)
- [Variablen-Referenz](docs/reference/variables.md)
- [Funktions-Referenz](docs/reference/functions.md)
- [Entities und Services](docs/reference/entities-and-services.md)
- Recon-Berichte: [docs/recon/](docs/recon/)

## Lizenz

MIT, siehe `LICENSE`.
