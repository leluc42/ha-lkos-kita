# Entities und Services

Tabellen aller Entities und Services der Integration `lkos_kita`.
Zustandsdetails der Sensoren: [variables.md](variables.md#7-zustände-und-attribute-der-sensoren);
Klassen: [functions.md](functions.md); HTTP-Aufrufe: [api.md](api.md);
Überblick: [README.md](README.md).

## Inhaltsverzeichnis

1. [Geräte und Anlage](#geräte-und-anlage)
2. [Sensoren](#sensoren)
3. [Kalender](#kalender)
4. [Helfer und Buttons (Krankmeldung)](#helfer-und-buttons-krankmeldung)
5. [Helfer und Buttons (Abholung)](#helfer-und-buttons-abholung)
6. [Reset-Verhalten im Überblick](#reset-verhalten-im-überblick)
7. [Services](#services)

## Geräte und Anlage

| Gerät | `device_identifier` | Enthält |
|---|---|---|
| Legacy-/erstes Kind | `{entry_id}` | alle Per-Kind-Entities inklusive `unread_mail` |
| weiteres aktives Kind | `{entry_id}_{child_id}` | alle Per-Kind-Entities außer `unread_mail` |
| Aggregat „Alle Kinder (Übersicht)“ | `{entry_id}_aggregate` | drei Aggregat-Sensoren (nur, wenn mindestens ein aktives Kind existiert) |

Archivierte Kinder (`IsArchived` oder Einrichtungsname „Archive“) erhalten
keine Entities. Ohne aktive Kinder legt keine Plattform Entities an. `unique_id`-Schemata:
[variables.md](variables.md#6-entity-keys-translation_key-unique_id).

## Sensoren

Alle Sensoren sind `CoordinatorEntity` und aktualisieren sich mit dem Poll
(Standard 15 Minuten). Kein Sensor wird wiederhergestellt oder hat eine
Device Class.

| Anzeigename | Key | Zustand | Wichtige Attribute | Standard/leer |
|---|---|---|---|---|
| Essensplan heute | `mealplan_today` | Platzhalter (`verfügbar`) bzw. Kurztext | `title`, `text`, `meals`, …, `raw` | `unknown` ohne Mealplan |
| Tagesbericht heute | `diary_today` | wie oben | wie oben; seit 0.41.2 ist `text` bereinigter Klartext aus `Content` (HTML), `raw` enthält `Content` nicht mehr | `unknown` |
| Tagesjournal | `daily_journal` | Anzahl Ereignisse (Einheit `Ereignisse`) | `events` | `0` ohne Ereignisse (die Liste ist immer vorhanden); `unknown` nur, wenn `journal` keine Liste ist |
| Ungelesene Nachrichten | `unread_mail` | Anzahl (nur Legacy-Gerät) | `raw` | `unknown` |
| Anwesenheitsstatus | `attendance_status` | `Child.State` roh, übersetzt über `translation_key` | `raw` (Anwesenheitstag) | `unknown` |
| Heute (Untergerät Tagesmitteilung) | `checkin_message_today` | Text der heutigen Tagesmitteilung (HA-Zeit, ≤ 255 Zeichen), sonst `keine` | `message_date`, `full_text` (nur mit Nachricht) |
| Verlauf (Untergerät Tagesmitteilung, seit 0.47.0; bis 0.46.x Zähler „Tagesmitteilungen“) | `daily_messages` | letzte 5 als `TT.MM. Text · TT.MM. Text …`, neueste zuerst, Zeilenumbrüche → Leerzeichen, ≤ 255 Zeichen (254 + `…`) | `items` (letzte 5: `date` YYYY-MM-DD, `text` voll), `count` (Gesamtzahl); keine `sender`/`source` | `keine`, `{"items": [], "count": 0}` |
| Letztes Tagesjournal-Ereignis | `last_journal_event` | Kurztext | Eventfelder, `summary`, `truncated` | `unknown`, `{}` |
| Essensplan Text | `essensplan_text` | Essen von heute | `full_text`, `truncated` | `unknown`, `{}` |
| Text | `tagesbericht_text` | Titel des Berichts | `full_text` (seit 0.41.2: bereinigter Text aus `Content`, sonst `Teaser`, sonst Titel; auf 8000 Zeichen gekürzt), `truncated` (Text länger als 255 Zeichen) | `unknown`, `{}` |
| Bulletin ungelesen | `bulletin` | ungelesene Einträge | `latest_title`, `latest_type`, `latest_published`, `items` | `unknown`, `{}` |
| Messenger ungelesen | `messenger_unread` | Summe `UnreadMessagesCount` der Threads des Kindes, sonst Anzahl Threads mit `hasUnreadMessage`; ohne Daten `0` | `unread_source` (`badge`/`threads`/`none`) | `0` |
| Messenger letzte Nachricht | `messenger_last_message` | Text der neuesten Nachricht (≤ 255 Zeichen) | `message_date`, `sender` (Anzeigename), `sender_is_staff`, `unread`, `full_text` (≤ 2000), `threads` (neueste 10: `message` ≤ 200, `date`, `unread`, `sender`, `sender_is_staff`; keine Ids) | `unknown`, `{}` |
| Ferien und Urlaubszeiten | `holidays` | Anzahl kommender Perioden (Fallback seit 0.39.0 aus `InstitutionHoliday` und `Attendance_Vacation`, wenn die Perioden-Endpunkte leer sind) | `next_title`, `next_from`, `next_to`, `items` | `unknown`, `{}` |
| Öffnungszeiten | `opening_hours` | Zeit von heute | `week` | `unknown`, `{}` |
| Betreuungsplan (Gruppe Kita, seit 0.48.0; seit 0.49.4 standardmäßig deaktiviert, Abruf nur wenn aktiviert) | `care_schedule` | heutige Betreuungszeit `HH:MM-HH:MM` (`ab …`/`bis …`, nur Wochentag ohne Zeiten), sonst `keine` | `week` (Liste `wochentag`/`beginn`/`ende`), `rotation_weeks` (nur bei mehreren Wochen) | `unknown`, `{}` |
| Geöffnet (binary_sensor) | `open_now` | an/aus, `unknown` ohne Daten | `next_open`, `next_close` (ISO) | `unknown`, `{}` |
| Abholpersonen | `pickup_persons` | Anzahl | `persons` (nur Namen), `names_text` (kommagetrennt, ≤ 255 Zeichen) | `unknown`, `{}` |
| Abholpersonen Namen | `pickup_person_names` | Namen kommagetrennt (≤ 255 Zeichen, `…`), ohne Personen `keine` | `names` (Liste, keine Ids) | `keine`, `names: []` |
| Vorschau (Gruppe Abholung, seit 0.46.2) | `pickup_preview` | Klartext der Abholung, die **Melden** senden würde (≤ 255 Zeichen, `…`), z. B. `Abholung am 22.12.2026 durch Erika Beispiel, Bringzeit 08:00` | `payload` (Dry-Run-Body, `ProxyId` verdeckt) | `unvollständig` mit `fehlend` (`Datum`, `Abholperson`, bei „Andere Person“ `Freitext`; seit 0.47.1) |
| Anzahl aktiver Kinder | `active_children_count` | Zahl (Einheit `Kinder`) | – | `0` ohne Daten |
| Gesamt Tagesmitteilungen (alle Kinder) | `total_daily_messages` | Summe | – | `0` |
| Anzahl eingecheckter Kinder | `checked_in_children_count` | Zahl (Einheit `Kinder`) | – | `0` |
| Postfach | `mailbox` | Zahl ungelesener Mails (nicht live bestätigt) | `total`, `unread_source`, `mails` (Betreff, Datum, `read`, Kürzel) | `unknown`, `{}` |

Verfügbarkeit: `available` ist wahr, wenn der Coordinator seinen letzten Poll
erfolgreich abgeschlossen hat und `coordinator.data` nicht `None` ist.

Weitere Hinweise:

- `mealplan_today`, `diary_today`, `essensplan_text`, `tagesbericht_text` sind
  kontoweit identisch auf jedem Kind.
- `pickup_persons` und `pickup_person_names` sind kontoweit identisch auf jedem Kind.
- `bulletin`, `holidays`, `opening_hours`, `pickup_persons`, `unread_mail`
- `messenger_unread`, `messenger_last_message` (0.42.0): Threads mit `objectId` eines bekannten Kindes gehören nur diesem Kind, Threads ohne passende `objectId` (Gruppen, Feld fehlt) erscheinen bei jedem Kind. Struktur nicht live bestätigt.
  stammen aus der App-Analyse; die Antwortformen sind nicht live bestätigt.

## Kalender

| Anzeigename | Key | `unique_id` | Zustand | Attribute |
|---|---|---|---|---|
| Gerätename (Entity ohne eigenen Namen) | – | `{entry_id}_calendar` bzw. `{entry_id}_{child_id}_calendar` | `event`: nächstes laufendes oder kommendes Ereignis der nächsten 30 Tage, sonst `None` | – (`CalendarEvent`: `summary`, `description`, `start`, `end`, `uid`) |

Event-Mapping (`item_to_calendar_event`): berücksichtigt werden `Activity`,
`Invitation`, `Playdate`, `ParentDialog`, `InstitutionHoliday`, `Absence`.

Zusätzlich (seit 0.37.0) ganztägige Ereignisse aus den gecachten Ferien-Daten
des Kindes: `Ferien: {Name}` (`holidayperiods`) und `Urlaub: {Name}`
(`vacationperiods`, erster bis letzter Tag); ohne Namen nur `Ferien`/`Urlaub`.
`end` ist exklusiv (letzter Tag + 1), `uid` = `lkos-{kind}-{von}-{bis}`. Entfällt,
wenn ein vorhandenes Ereignis gleiche Tage und den Titel im `summary` hat.

| `ItemType` | `summary` | `description` |
|---|---|---|
| `Activity`, `Invitation`, `ParentDialog` | `Title`, sonst Typname | `Invitation`: `ContentHtml` |
| `Playdate` | `Title`, sonst `Spieltermin: {Host} + {Gäste}` bzw. `Spieltermin` | – |
| `InstitutionHoliday` | `Title`, sonst `Kita geschlossen` | `AdditionalInformation` |
| `Absence` | `Title`, sonst `Abwesend: Frei` (`DayOff`), `Abwesend: Krankheit` (`Illness`), bei `Illness` mit Grund `Abwesend: Krankheit ({Cause})`, unbekannter Typ roh, ohne Typ `Abwesend` | `AbsenceType: {Typ}` (bekannte Typen) und `Kommentar: {Comment}` |

`Absence`-Ereignisse sind seit 0.40.1 ganztägig (`date`, `end` exklusiv; ein Ende genau um 00:00 Uhr zählt als exklusiv, jedes andere Ende gehört zu seinem Tag; `uid` und Titel unverändert).

`Cause`/`Comment` kommen aus der Abwesenheits-Historie (nur wenn das Fenster
eine Abwesenheit enthält, fail-open). Start-/Endzeiten ohne Zeitzone werden
mit der HA-Zeitzone versehen. Der `GET /calendar/calendaritems` ist nicht
kindbezogen, die Kinderzuordnung beruht auf `Recipients[].Name` des
Kind-Namens (Items ohne Empfänger erscheinen bei jedem Kind); das Legacy-Kind
sieht alle Items.

## Helfer und Buttons (Krankmeldung)

Pro aktivem Kind, auf dessen Gerät. Die Helfer laufen nur lokal in Home
Assistant; erst der Button wertet sie aus. `unique_id` = `{device_identifier}_{key}`.

| Plattform | Anzeigename | Key | Zustand/Typ | Standardwert | Neustart | Reset nach erfolgreichem Button | Weitere Regeln |
|---|---|---|---|---|---|---|---|
| select | Typ | `krankmeldung_typ` | `Illness` oder `DayOff` (angezeigt per Zustands-Übersetzung „Krankheit“/„Frei“, seit 0.46.3) | `DayOff` | letzte gültige Option wird wiederhergestellt | `DayOff` | |
| select | Grund | `krankmeldung_grund` | eine von 16 Ursachen (`KRANKMELDUNG_CAUSE_OPTIONS`); seit 0.46.3 mit `translation_key` | keine Auswahl (`None`) | letzte gültige Option wird wiederhergestellt | keine Auswahl | bei Typ `Illness` Pflicht; seit 0.46.3 `available = False` bei Typ `DayOff` |
| date | Zeitraum Beginn (vor 0.46.4 „Von“) | `krankmeldung_von` | `date` | heute (HA-Zeit) | **nicht** wiederhergestellt | heute | 00:00:05 täglich auf heute; seit 0.46.3: liegt Bis davor, übernimmt Bis den neuen Von-Wert |
| date | Zeitraum Ende (vor 0.46.4 „Bis“) | `krankmeldung_bis` | `date` | heute + 1 Tag | **nicht** wiederhergestellt | heute + 1 | 00:00:05 täglich auf heute + 1 |
| text | Kommentar | `krankmeldung_kommentar` | `str` | `""` | letzter Text wird wiederhergestellt | `""` | HA-Standardlänge (im Code nicht gesetzt) |
| button | Melden | `krankmeldung_dry_run_senden` | – | – | – | setzt alle fünf Helfer zurück | Dry-Run, siehe Service |

Beim Drücken des Buttons gelten dieselben Prüfungen wie beim Service
`krankmeldung_dry_run`. Bei `ServiceValidationError` bleiben alle Eingaben
erhalten. Das Ergebnis erscheint als persistente Benachrichtigung („DRY RUN“),
es wird nichts gesendet.

## Helfer und Buttons (Abholung)

Alle Abholung-Helfer werden nie wiederhergestellt (alte Werte sollen nicht in
spätere Meldungen rutschen).

| Plattform | Anzeigename | Key | Zustand/Typ | Standardwert | Reset nach Erfolg | Weitere Regeln |
|---|---|---|---|---|---|---|
| select | Person | `abholung_person` | `keine Auswahl`, ein Name aus dem Coordinator-Cache oder `other` („Andere Person“, Zustands-Übersetzung, seit 0.47.1, immer letzte Option) | `keine Auswahl` | `keine Auswahl` | Optionen folgen der Abholpersonen-Liste; verschwindet die gewählte Person, fällt die Auswahl zurück |
| date | Datum | `abholung_datum` | `date` | heute (HA-Zeit) | heute | 00:00:05 täglich auf heute |
| text | Freitext | `abholung_freitext` | `str`, max. 255 | `""` | `""` | Abweichende Person (`Alternate`); seit 0.47.1 nur `available`, wenn Person = `other`, sonst ignoriert |
| text | Kommentar | `abholung_kommentar` | `str`, max. 255 | `""` | `""` | |
| time | Bringzeit | `abholung_ankunft` (unique_id `<geraet>_abholung_ankunft_time`, seit 0.46.1) | `datetime.time` oder `None` | `None`, mit heutiger Eincheckzeit (`StartDate`, `CheckinStatus`) vorbelegt, solange nicht vom Nutzer geändert | `None` (füllt sich danach wieder automatisch) | Reset auch 00:00:05; nie wiederhergestellt; ersetzt `text.<kind>_abholung_bringzeit` |
| time | Abholzeit | `abholung_abholzeit` (unique_id `<geraet>_abholung_abholzeit_time`, seit 0.46.1) | `datetime.time` oder `None` | `None`, nach dem Auschecken mit heutiger Auscheckzeit (`EndDate`, `CheckedOut`) vorbelegt, solange nicht vom Nutzer geändert | `None` (füllt sich danach wieder automatisch) | Reset auch 00:00:05; nie wiederhergestellt; ersetzt `text.<kind>_abholung_abholzeit` |
| button | Melden | `abholung_dry_run_senden` | – | – | setzt alle sechs Helfer zurück | Dry-Run; liest die time-Entities und übergibt `HH:MM` |

Seit 0.46.1 entfernt `entity.async_remove_legacy_time_texts` beim Setup die
Registry-Einträge der alten text-Entities Bringzeit/Abholzeit (gezielt per
`("text", "lkos_kita", "<geraet>_abholung_ankunft"/"_abholung_abholzeit")`,
nur diese zwei je Kind, idempotent, INFO-Log).

Seit 0.47.0 entfällt der Sensor „Tagesmitteilung zuletzt“ (`last_message`);
`entity.async_remove_last_message_sensors` entfernt beim Setup je Kind nur den
Registry-Eintrag `("sensor", "lkos_kita", "<geraet>_last_message")`
(idempotent, INFO-Log). `messenger_last_message` bleibt.

## Helfer und Buttons (Tagesmitteilung, bis 0.46.x „Check-in Nachricht“)

Dry-Run der Tagesmitteilung an die Kita (nicht live bestätigt, es wird nichts gesendet). Helfer werden nie wiederhergestellt.

| Plattform | Anzeigename | Key | Zustand/Typ | Standardwert | Reset nach Erfolg | Weitere Regeln |
|---|---|---|---|---|---|---|
| text | Text | `checkin_message_text` | `str`, max. 500 (Schutzgrenze der Integration) | `""` | `""` | nicht leer |
| date | Datum | `checkin_message_datum` | `date` | heute (HA-Zeit) | heute | 00:00:05 täglich auf heute; nicht in der Vergangenheit |
| button | Melden | `checkin_message_dry_run_senden` | – | – | setzt beide Helfer zurück | Dry-Run |

## Reset-Verhalten im Überblick

| Auslöser | Wirkung |
|---|---|
| erfolgreicher Button-Druck | alle Helfer der jeweiligen Gruppe rufen `async_reset_to_default()` auf |
| `ServiceValidationError` beim Button | keine Änderung, Eingaben bleiben zur Korrektur |
| 00:00:05 HA-Zeit | nur Date-Helfer (`von`, `bis`, `abholung_datum`), bedingungslos, auch bei manueller Auswahl |
| HA-Neustart | wiederhergestellt werden nur Typ-Select, Grund-Select und Kommentar-Text (Krankmeldung); alles andere startet mit den Standardwerten |
| Aktualisierung der Abholpersonen-Liste | Abholperson-Select verwirft eine nicht mehr vorhandene Auswahl |

## Services

Beide Services sind hass-weit registriert (`async_setup_services`, einmalig)
und **ausschließlich Dry-Run**: Sie bauen den Request mit
`build_request_preview` und zeigen ihn als persistente Benachrichtigung;
nichts wird gesendet. Felder und Selektoren stehen in `services.yaml`,
Schemas in `services.py`. Ziel ist je ein Kind-Gerät (`device_id` mit
Selektor `device: integration: lkos_kita`); das Aggregat-Gerät und
archivierte Kinder werden mit `ServiceValidationError` abgelehnt.

### `lkos_kita.krankmeldung_dry_run`

Bereitet `POST /users/{childId}/absence` vor.

| Feld | Pflicht | Typ | Standard | Bedeutung/Regeln |
|---|---|---|---|---|
| `device_id` | ja | `str` | – | Gerät des Kindes (Kind-Gerät oder Untergerät) |
| `type` | nein | `Illness` \| `DayOff` (`vol.In`); Formular-Auswahl „Krankheit“/„Frei“ (`translation_key: absence_type`) | `Illness` | Abwesenheitstyp (der Button-Helfer startet dagegen mit `DayOff`) |
| `first_absent_day` | nein (seit 0.46.0) | `str` `YYYY-MM-DD` | heute | muss ISO-Datum sein; nicht mehr als 7 Tage vor heute (`dt_util.now().date()`) |
| `last_absent_day` | nein (seit 0.46.0) | `str` `YYYY-MM-DD` | = `first_absent_day` | nicht vor `first_absent_day` |
| `cause` | nein | `str`; Formular-Auswahl der 16 deutschen Gründe | – | bei `type = Illness` Pflicht (nicht leer); der Wert muss einer der 16 deutschen Dropdown-Werte sein (sonst `ServiceValidationError`); im Body steht der englische App-Wert (`KRANKMELDUNG_CAUSE_API`); bei `DayOff` wird er verworfen (`Cause` fehlt im Body) |
| `comment` | nein | `str` (mehrzeilig) | – | Freitext, leer wird zu `""` |

Feldreihenfolge in `services.yaml` = Tabellenreihenfolge (Eingabe-Reihenfolge,
seit 0.46.0). Namen und Beschreibungen aller Felder stehen im Abschnitt
`services` von `strings.json`/`translations/*.json`, die Typ-Labels unter
`selector.absence_type`.

Fehlertexte sind deutsch (`ServiceValidationError`), z. B. „Abwesend bis darf
nicht vor Abwesend von liegen.“ und „Bei Krankheit muss ein Grund
ausgewaehlt werden.“

Dry-Run-Ergebnis: Notification-Id `lkos_kita_krankmeldung_dry_run_{entry_id}_{child_id}`
(eine neuere ersetzt die ältere), Titel `LKOS Kita – Krankmeldung (DRY RUN,
nichts gesendet)`, Inhalt: Kind, `POST`-Zeile, geschwärzte Header,
Body (`AbsenceData`), Hinweis auf fehlende HAR-Verifizierung. Zusätzlich ein
`INFO`-Logeintrag.

Beispiel (erfundene Werte):

```yaml
service: lkos_kita.krankmeldung_dry_run
data:
  device_id: 0123456789abcdef0123456789abcdef
  type: Illness
  first_absent_day: "2026-12-18"
  last_absent_day: "2026-12-19"
  cause: Erkältung
  comment: Beispielkommentar
```

Erzeugter Body (aus `_build_absence_payload`, Kind-Id erfunden):

```json
{"Type": "Illness", "UserId": 1234, "FirstAbsentDay": "2026-12-18T00:00:00",
 "LastAbsentDay": "2026-12-19T00:00:00", "Comment": "Beispielkommentar",
 "Cause": "Common cold"}
```

### `lkos_kita.abholung_dry_run`

Bereitet `POST /users/{childId}/schedule/overrides` vor (Alt-API-Form, nicht
live bestätigt, siehe [api.md](api.md#43-schreibende-aufrufe-nur-dry-run)).

| Feld | Pflicht | Typ | Bedeutung/Regeln |
|---|---|---|---|
| `device_id` | ja | `str` | Gerät des Kindes (Kind-Gerät oder Untergerät) |
| `date` | nein (seit 0.46.0) | `str` `YYYY-MM-DD` | ohne Angabe heute; nicht vor heute und höchstens 60 Tage voraus (`dt_util.now().date()`, HA-Zeit) |
| `person` | nein | `str` oder `null` | Name aus der Abholpersonen-Liste (Textfeld, ein Formular-Selektor kann die Liste nicht dynamisch anbieten); muss im Coordinator-Cache stehen, sonst Fehler; `keine Auswahl` zählt als leer; `other` oder „Andere Person“ verlangt `alternate` (seit 0.47.1) |
| `alternate` | nein | `str` oder `null` | abweichende Person als Freitext; nur bei anderer Person (Person leer oder `other`); Name plus Freitext ist ein Fehler |
| `arrive` | nein | `str` oder `null`; Formular: time-Selector | `HH:MM` oder `HH:MM:SS` (Sekunden werden verworfen) oder leer |
| `leave` | nein | `str` oder `null`; Formular: time-Selector | wie `arrive`, nicht vor `arrive` |
| `comment` | nein | `str` oder `null` (mehrzeilig) | Kommentar |

Regeln: Es muss genau eines von `person` und `alternate` gesetzt sein (weder
beides noch keines). Leere oder nur aus Leerzeichen bestehende Werte zählen
als nicht gesetzt. Der Name wird intern in eine `ProxyId` aufgelöst, die weder
in Attributen noch in der Benachrichtigung erscheint.

Body (laut App-Code, Altpfad, Server-Akzeptanz unbestätigt): `Id` = 0, `Type` = `Pickup`,
`DayOfTheWeek` = 0 (konstant wie in der App), `Arrive`/`Leave` mit Datum des
gewählten Tages (nur wenn gesetzt), `ProxyId` (0 ohne Auswahl), `Alternate`
(nur bei Freitext), `Comment` (leer als `""`). Kein Namensfeld: der Name der
Abholperson erscheint nur in der Vorschau. Die Benachrichtigung (`lkos_kita_abholung_dry_run_{entry_id}_{child_id}`,
Titel `LKOS Kita – Abholung (DRY RUN, nichts gesendet)`) kennzeichnet diese
Annahmen und die fehlende Live-Bestätigung.

Hinweis zu Datumsbezug: Die Krankmeldungs-Prüfung nutzt `dt_util.now().date()`

### `lkos_kita.send_checkin_message`

Bereitet `POST /users/{childId}/dailymessages` vor (Body `{Message, UserId, Date}`),
**nur Dry-Run**, nicht live bestätigt.

| Feld | Pflicht | Typ | Bedeutung/Regeln |
|---|---|---|---|
| `device_id` | ja | `str` | Gerät des Kindes (Kind-Gerät oder Untergerät) |
| `date` | nein | `str` `YYYY-MM-DD` | nicht vor heute (`dt_util.now().date()`); ohne Angabe heute |
| `message` | ja | `str` (mehrzeilig, Formular-Name „Text“) | nicht leer, höchstens 500 Zeichen (Schutzgrenze der Integration, kein App-Limit) |

Fehler sind übersetzte `ServiceValidationError` (`checkin_message_empty`,
`checkin_message_too_long`, `checkin_message_date_past`, `checkin_message_date_invalid`,
`checkin_message_helpers_missing`). Benachrichtigung `lkos_kita_checkin_message_dry_run_{entry_id}_{child_id}`,
Titel `LKOS Kita – Check-in Nachricht (DRY RUN, nichts gesendet)`.
(HA-Zeitzone), die Abholungs-Prüfung `dt_util.now().date()` (HA).

## Untergeräte je Funktionsgruppe (seit 0.45.0)

Konstanten: `const.py` (`DEVICE_GROUP_NAMES`, `ENTITY_GROUPS`); Funktionen: `entity.group_device_info()`, `entity.async_ensure_devices()`. Seit 0.46.4 heißen die Untergeräte (Child Devices) nur wie die Gruppe; HA setzt den Namen des Kind-Geräts selbst davor (voller Name „<Kind> Abwesenheit Typ“, Entity-ID-Vorschlag `<kind>_abwesenheit_typ`; das Zustandsattribut `friendly_name` ist Gerät + Entity, also „Abwesenheit Typ“). Im Fallback `via_device` bleibt der Gerätename „<Kind> <Gruppe>“. Die Namensspalten oben sind die Entity-Namen. Mehrere Kinder (geprüft 0.49.1): laut HA-Entwicklerdoku „Introducing child devices“ setzt das Frontend den Elternnamen bei Bedarf in den Anzeigenamen; daher keine Namensänderung. Nur `friendly_name` bleibt ohne Kindnamen (Entity-ID nutzen).

`entity.async_fix_doubled_entity_ids` benennt beim Setup einmalig nur Entities dieses Config-Entries um, deren Entity-ID das Muster `DOMAIN.X_X_REST` hat (X = slug des Kindnamens, entstanden unter 0.46.1–0.46.3), auf `DOMAIN.X_REST`, wenn das Ziel frei ist; sonst Warnung im Log. unique_ids bleiben.

`entity.async_migrate_daily_messages_entity_ids` (seit 0.49.3) benennt je Kind nur den Verlauf-Sensor (`daily_messages`) um, wenn seine Entity-ID nicht mit `sensor.<kindslug>_` beginnt: Ziel `sensor.<kindslug>_tagesmitteilung_verlauf`, nur wenn frei (sonst Warnung). Neuinstallationen erhalten diese ID direkt.

| Untergerät (Name) | Identifier | Entities (Schlüssel) |
|---|---|---|
| `Abholung` | `<kind_id>_abholung` | `abholung_datum`, `abholung_person`, `abholung_freitext`, `abholung_kommentar`, `abholung_ankunft`, `abholung_abholzeit`, `abholung_dry_run_senden`, `pickup_persons`, `pickup_person_names`, `pickup_preview` |
| `Abwesenheit` | `<kind_id>_abwesenheit` | `krankmeldung_typ`, `krankmeldung_grund`, `krankmeldung_von`, `krankmeldung_bis`, `krankmeldung_kommentar`, `krankmeldung_dry_run_senden` |
| `Tagesmitteilung` (bis 0.46.x „Check-in Nachricht“, Identifier unverändert) | `<kind_id>_checkin_nachricht` | `checkin_message_today` (Heute), `daily_messages` (Verlauf), `checkin_message_text` (Text), `checkin_message_datum` (Datum), `checkin_message_dry_run_senden` (Melden) |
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
