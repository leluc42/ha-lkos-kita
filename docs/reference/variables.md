# Variablen-Referenz

Konstanten, Konfigurationsschlüssel, Datenstrukturen, Registry-Schlüssel,
Entity-Keys und Zustände der Integration `lkos_kita`. Funktionsdetails:
[functions.md](functions.md); HTTP-Aufrufe: [api.md](api.md); Entities und
Services als Tabelle: [entities-and-services.md](entities-and-services.md);
Überblick: [README.md](README.md).

## Inhaltsverzeichnis

1. [Konstanten in `const.py`](#1-konstanten-in-constpy)
2. [Konfigurationsschlüssel und Optionen](#2-konfigurationsschlüssel-und-optionen)
3. [Coordinator-Daten](#3-coordinator-daten)
4. [Cache und fail-open-Regeln](#cache-und-fail-open-regeln)
5. [Helper-Registry](#5-helper-registry)
6. [Entity-Keys, `translation_key`, `unique_id`](#6-entity-keys-translation_key-unique_id)
7. [Zustände und Attribute der Sensoren](#7-zustände-und-attribute-der-sensoren)
8. [Weitere Modulkonstanten](#8-weitere-modulkonstanten)
9. [Datums- und Zeitzonenkonventionen](#datums--und-zeitzonenkonventionen)

## 1. Konstanten in `const.py`

| Name | Wert | Bedeutung | Benutzt in |
|---|---|---|---|
| `DOMAIN` | `"lkos_kita"` | Integrations-Domain, Device-Identifier-Namespace, Service-Domain, Schlüssel in `hass.data` | `__init__`, `config_flow`, `coordinator`, `entity`, `services`, `sensor`, `calendar` |
| `BASE_URL` | `"https://apilkos.nemborn.com"` | Basis-URL der App-API (aus `dk.assemble.bnet.api.Config.baseUrl`, App-Analyse) | `api` |
| `HEADER_METADATA` | `"Assemble-Metadata"` | Name des Pflicht-Headers | `api`, `services` (Schwärzung) |
| `USER_AGENT` | `"NemDialogApp/0.4 (Foobar)"` | Wert des User-Agent, aus der App übernommen (der Server könnte darauf prüfen, nicht bestätigt) | `api` |
| `APP_VERSION` | `"3.3.2002-0d312fd"` | Versionsstring im `Assemble-Metadata`-Feld `v` | `api` |
| `APP_TYPE` | `"ha-lkos-kita"` | Wert für das Metadata-Feld `app` | `api` |
| `DEFAULT_LANGUAGE` | `"de"` | Wert für das Metadata-Feld `language` | `api` |
| `CONF_USERNAME` | `"username"` | Schlüssel in `entry.data` | `config_flow`, `__init__`, Plattformen |
| `CONF_PASSWORD` | `"password"` | Schlüssel in `entry.data` (wird im Config Entry abgelegt; der Docstring von `config_flow.py` nimmt eine verschlüsselte Ablage durch HA an, das wurde hier nicht geprüft) | `config_flow`, `__init__` |
| `CONF_INSTANCE_GUID` | `"instance_guid"` | Schlüssel in `entry.data`, server-vergebene Geräte-Id | `config_flow`, `__init__` |
| `CONF_SESSION_TOKEN` | `"session_token"` | Schlüssel in `entry.data`, letzter bekannter SessionToken | `config_flow`, `__init__`, `coordinator` |
| `DEFAULT_UPDATE_INTERVAL` | `timedelta(minutes=15)` | Poll-Intervall, wenn die Option fehlt (bestehende Installationen) | `coordinator` (`_update_interval_from_options`) |
| `DEFAULT_UPDATE_INTERVAL_MINUTES` | `15` | Vorbelegung des Options-Formulars | `config_flow` |
| `CONF_UPDATE_INTERVAL_MINUTES` | `"update_interval_minutes"` | Schlüssel in `entry.options` | `config_flow`, `coordinator` |
| `CONF_MESSENGER_FETCH_SENDER` / `DEFAULT_MESSENGER_FETCH_SENDER` | `"messenger_fetch_sender"` / `False` | Options-Schalter „Messenger-Absender abrufen“ (seit 0.49.0) | `config_flow`, `coordinator` |
| `MIN_UPDATE_INTERVAL_MINUTES` | `5` | untere Grenze des Poll-Intervalls | `config_flow` |
| `MAX_UPDATE_INTERVAL_MINUTES` | `240` | obere Grenze des Poll-Intervalls | `config_flow` |
| `ERR_INVALID_AUTH` | `"invalid_auth"` | Fehlerschlüssel „Zugangsdaten falsch“ (`strings.json` `config.error`) | `config_flow` |
| `ERR_CANNOT_CONNECT` | `"cannot_connect"` | Fehlerschlüssel „Verbindung fehlgeschlagen“ | `config_flow` |
| `ERR_INVALID_OTP` | `"invalid_otp"` | Fehlerschlüssel „Code ungültig oder abgelaufen“ | `config_flow` |
| `ERR_UNKNOWN` | `"unknown"` | Fehlerschlüssel „Unerwarteter Fehler“ | `config_flow` |
| `PLATFORMS` | `["sensor", "binary_sensor", "calendar", "select", "date", "text", "button"]` | Plattformen, die `async_setup_entry` weiterleitet und `async_unload_entry` entlädt | `__init__` |
| `KRANKMELDUNG_TYPE_OPTIONS` | `("Illness", "DayOff")` | Optionen des Typ-Selects; beide Werte teilen laut Recon Endpunkt und DTO | `select` |
| `KRANKMELDUNG_DEFAULT_TYPE` | `"DayOff"` | Standard des Typ-Selects (braucht keinen Grund). Bewusst unabhängig vom Service-Standard `Illness`. | `select` |
| `KRANKMELDUNG_CAUSE_OPTIONS` | 16 Strings, Reihenfolge fest: `Durchfall`, `Erbrechen`, `Durchfall + Erbrechen`, `Eiterflechte`, `Erkältung`, `Mittelohrentzündung`, `Asthmatische Bronchitis`, `Lungenentzündung`, `Asthma`, `Halsentzündung`, `Fieber, unbekannte Ursache`, `Grippe`, `Windpocken`, `Sonstiges`, `Covid-19 Quarantäne`, `Augenentzündung` | Deutsche Dropdown-Werte (= Schlüssel von `KRANKMELDUNG_CAUSE_API`), aus `R.array.illnesses` der App. Nicht umsortieren. | `select` |
| `KRANKMELDUNG_CAUSE_API` | Dict: deutsche Option → englischer App-Wert (`Durchfall` → `Diarrhea`, `Erkältung` → `Common cold`, `Sonstiges` → `Other`, …, 16 Einträge) | Wert im Body von `AbsenceData.Cause` (App-Code, nicht live bestätigt) | `services` |
| `KRANKMELDUNG_DEFAULT_CAUSE` | `KRANKMELDUNG_CAUSE_OPTIONS[0]` (`"Durchfall"`) | nur von Tests verwendet; das Grund-Select startet ohne Auswahl | – |
| `KRANKMELDUNG_MAX_PAST_DAYS` | `7` | Ein Krankmeldungs-Beginn darf höchstens 7 Tage vor heute liegen | `services` |
| `ABHOLUNG_NO_PERSON` | `"keine Auswahl"` | Platzhalter-Option des Abholperson-Selects (leere Option ist in HA nicht darstellbar); nie eine echte Person | `services`, `select`, `button` |
| `ABHOLUNG_OTHER_PERSON` | `"other"` | Letzte Option des Abholperson-Selects („Andere Person“ per Zustands-Übersetzung, seit 0.47.1); schaltet den Freitext frei | `select`, `text`, `button` |
| `ABHOLUNG_OTHER_PERSON_ALIASES` | `("other", "andere person")` | Im Aktions-Formular akzeptierte Schreibweisen (Vergleich per `casefold`) | `services` |
| `ABHOLUNG_MAX_FUTURE_DAYS` | `60` | maximale Vorlaufzeit einer abweichenden Abholung in Tagen | `services` |
| `ABHOLUNG_OVERRIDE_TYPE` | `"Pickup"` | Annahme für `PickupOverride.Type` (Enum `ScheduleDays$PickupType`: `None`, `Pickup`, `Bus`, `CanLeaveBy`, `MustLeaveBy`, `AfternoonActivity`), nicht live bestätigt | `services` |

## 2. Konfigurationsschlüssel und Optionen

### Config Entry (`entry.data`)

Angelegt von `LkosKitaConfigFlow._async_create_entry`; `title` und
`unique_id` sind der Benutzername (`unique_id` kleingeschrieben,
`_abort_if_unique_id_configured` verhindert Doppelanlage, Abbruchgrund
`already_configured`).

| Schlüssel | Typ | Bedeutung | Aktualisiert durch |
|---|---|---|---|
| `username` | `str` | Anmeldename der Kita-App | – |
| `password` | `str` | Passwort (wird für Re-Logon benötigt, die API kennt keinen Refresh-Token) | – |
| `instance_guid` | `str` | `InstanceGuid` aus `register_instance` | – |
| `session_token` | `str \| None` | zuletzt gültiger `SessionToken` | `LkosKitaCoordinator._update_entry_token` bei jedem Logon, der einen neuen Wert liefert |

`LkosKitaConfigFlow.VERSION` = `1`. Einen Reauth-Schritt (`async_step_reauth`)
enthält `config_flow.py` nicht; `ConfigEntryAuthFailed` aus dem Coordinator
markiert den Eintrag, eine neue Anmeldung erfolgt über das Neuanlegen.

### Options Flow (`entry.options`)

| Schlüssel | Typ | Wertebereich | Standard | Wirkung |
|---|---|---|---|---|
| `update_interval_minutes` | `int` | 5 bis 240 (`vol.Range`, `vol.Coerce(int)`) | Formular: 15; ohne gespeicherte Option nutzt der Coordinator `DEFAULT_UPDATE_INTERVAL` (15 Minuten) | Poll-Intervall des Coordinators. Speichern löst über `entry.add_update_listener(async_reload_entry)` einen Reload des Eintrags aus. |
| `messenger_fetch_sender` | `bool` | an/aus | aus | Seit 0.49.0: nur wenn an, ruft der Coordinator je neuer Messenger-Nachricht einmal `GetContactBookByChatId` ab (Absender, `sender_is_staff`); kann serverseitig als gelesen markieren. Speichern lädt den Eintrag neu. |

### Config-Flow-Felder

| Schritt | Feld | Schema |
|---|---|---|
| `user` | `username`, `password` | `STEP_USER_SCHEMA`: beide `vol.Required(str)` |
| `otp` | `one_time_code` | `STEP_OTP_SCHEMA`: `vol.Required(str)` |
| Options `init` | `update_interval_minutes`, `messenger_fetch_sender` | siehe oben, gebaut von `_options_schema(current_interval, fetch_sender)` |

Fehlerschlüssel und Texte stehen in `strings.json` und
`translations/de.json`, `en.json` (`config.error`, `config.abort`,
`options.step.init`).

## 3. Coordinator-Daten

`LkosKitaCoordinator.data` (Typ `dict[str, Any]`) entsteht in
`_async_update_data`. Die flachen Schlüssel spiegeln das **erste aktive Kind**
(`children[0]`, „Legacy-Kind“) und halten das Verhalten aus der Einzelkind-Zeit
stabil; alle Kinder stehen zusätzlich unter `children`.

### Kontoweite Schlüssel

| Schlüssel | Typ | Herkunft | Cache |
|---|---|---|---|
| `mealplan` | `dict \| None` | `get_mealplan(Id des MealPlan-Items von heute)`; `None` ohne Item oder bei nicht fatalem Fehler | kein Cache, je Poll |
| `diary` | `dict \| None` | `get_diary(Id des Diary-Items von heute)` | kein Cache |
| `unread_mail` | `dict \| int \| None` | `get_unread_mail_count` | kein Cache |
| `mailbox` | `list \| dict \| None` | `_fetch_mailbox()` (`GET /mails`, kontoweit, Struktur nicht live bestätigt) | Cache = Poll-Intervall (Schlüssel `mails`), fail-open |
| `fetched_date` | `str` (`yyyy-mm-dd`) | `dt_util.now().date().isoformat()` (HA-Zeitzone) beim Poll | – |
| `children` | `dict[str, dict]` | siehe nächste Tabelle; Schlüssel = Kind-Id als String | – |

### Schlüssel je Kind

Gelten für `data["children"][str(child_id)]` und, für das Legacy-Kind,
zusätzlich flach in `data` (`daily_messages`, `attendance_state`,
`attendance_detail`, `journal`, `bulletin`, `holidays`, `opening_hours`,
`pickup_persons`; `name` nur unter `children`).

| Schlüssel | Typ | Herkunft | Cache |
|---|---|---|---|
| `name` | `str \| None` | `Children[].Name` aus `/users/me` | einmalig (`_ensure_children`) |
| `daily_messages` | `list \| None` | `get_daily_messages(child_id)` (nicht fatal) | kein Cache |
| `attendance_state` | `str \| None` | `Child.State` aus dem `/users/me` des aktuellen Polls | kein Cache |
| `attendance_detail` | `dict \| None` | `find_attendance_day(get_attendance_weeks(...), heute)`; `None` ohne Einrichtungs-Id | kein Cache |
| `journal` | `list[dict]` | `extract_journal_events(calendar_items, child_id)` aus dem bereits geholten Kalender (kein Zusatzaufruf); leer bei fehlendem Kalender | kein Cache |
| `bulletin` | `list \| None` | `_fetch_bulletin`, fail-open | kein Cache |
| `messenger` (nur kontoweit flach in `data`) | `{"threads", "badges", "child_ids"}` | `_fetch_messenger`, fail-open (`threads`/`badges` `None` bei Fehler) | Poll-Intervall − 5 s |
| `holiday_fallback` | `list[dict]` | `fallback_periods(calendar_items von heute, vacation_days_from_attendance(attendanceWeeks))`, kein zusätzlicher Abruf; `[]` bei Fehler | je Poll |
| `holidays` | `{"holiday": ..., "vacation": ...} \| None` | `_fetch_holidays`; jeder Teil einzeln fail-open (`None` bei Fehler) | 3600 s |
| `opening_hours` | `dict \| None` | `_fetch_opening_hours(institution_id)`; `None` ohne Einrichtungs-Id | 3600 s |
| `care_schedule` | `dict \| None` | `_fetch_care_schedule(child_id)` (seit 0.48.0), roher `Schedule`; `None` bis zum ersten Erfolg und (seit 0.49.4) solange der Sensor deaktiviert ist | 21600 s, Negativ-Cache 600 s bis 21600 s |
| `pickup_persons` | `list \| None` | `_fetch_pickup_persons()`, kontoweit, identisch bei allen Kindern; `None` ohne bekannte Eltern-Id | 3600 s |

Weitere Zustände des Coordinators (keine Teile von `data`):
`client` (`LkosKitaApiClient`), `children` (Property, Liste der aktiven Kinder
als `{"id": int, "institution_id": int \| None, "name": str \| None}`),
`_user_id` (Eltern-Id), `_child_id`/`_institution_id` (Spiegel von
`children[0]`, nur für externen Code), `_slow_cache`.

## Cache und fail-open-Regeln

| Regel | Konstante/Wert | Wirkung |
|---|---|---|
| Messenger (`messenger_threads`, `messenger_badges`) | Poll-Intervall − 5 s (Fallback `MAIL_TTL_SECONDS`) | Cache über `_cached_slow`; nach Fehler 600 s Pause (Negativ-Cache) |
| `MAIL_TTL_SECONDS` | `900` | Fallback-Gültigkeit der Postfach-Liste, wenn kein Poll-Intervall bekannt ist (sonst Intervall − 5 s) |
| `ABSENCE_LIST_TTL_SECONDS` / `ABSENCE_LIST_RETRY_MIN_SECONDS` / `ABSENCE_LIST_RETRY_MAX_SECONDS` | `21600` / `600` / `21600` | Cache nach Erfolg (6 h) bzw. Negativ-Cache der `AbsenceList`-Probe (10 min, verdoppelnd, höchstens 6 h) |
| `CONF_CARE_SCHEDULE_DISABLED_MARKER` / `CARE_SCHEDULE_KEY` | `"care_schedule_default_disabled_v1"` / `"care_schedule"` | seit 0.49.4 (const.py): Merker in `entry.data` für die einmalige Deaktivierung des Betreuungsplans; Key der unique_id |
| `CARE_SCHEDULE_TTL_SECONDS` / `CARE_SCHEDULE_RETRY_MIN_SECONDS` / `CARE_SCHEDULE_RETRY_MAX_SECONDS` | `21600` / `600` / `21600` | Betreuungsplan (seit 0.48.0): Cache nach Erfolg bzw. Negativ-Cache je Kind (`_care_schedule_state`) |
| `SLOW_TTL_SECONDS` | `3600` | Gültigkeit von Ferien/Urlaub, Öffnungszeiten, Abholpersonen (Cache-Schlüssel `holidays:{child_id}`, `opening_hours:{institution_id}`, `pickup_persons`) |
| `SLOW_RETRY_SECONDS` | `600` | nach einem Fehlschlag erneuter Versuch frühestens nach 10 Minuten; bis dahin wird der letzte gute Wert (oder `None`) geliefert |
| `ABSENCE_HISTORY_TTL_SECONDS` | `900` | Gültigkeit der Abwesenheits-Historie (Schlüssel `absence:{child_id}:{type}`) |

Cache-Zeitbasis ist `time.monotonic()`. Der Cache liegt im Dict `_slow_cache`
(`key -> (gültig bis, Wert)`) und überlebt keinen Neustart/Reload.

Fail-open-Stellen (Ausnahmen führen zu `None`/letztem Wert, nie zu Abbruch):

- `_cached_slow` (jede `Exception`), damit `_fetch_holidays`,
  `_fetch_opening_hours`, `_fetch_pickup_persons`, `async_fetch_absence_history`;
- `_fetch_bulletin` (jede `Exception`);
- `_safe_call` (nur `LkosKitaApiError` ohne `LkosKitaAuthError`): mealplan,
  diary, Kalender, unread_mail, `/users/me` im Poll, dailymessages,
  attendanceWeeks;
- `LkosKitaCalendar._with_absence_details` (jede `Exception`);
- `async_fetch_calendar_range` (alle `LkosKitaApiError` außer Auth → `None`);
- `item_to_calendar_event`, `_extract_structured`, Journal-/Message-Helfer
  (nie Ausnahmen);
- Logik-Module (`summarize_*`, `merge_absence_details`): unerwartete Formen
  ergeben `None` bzw. Eingabe unverändert.

Fatal sind nur `LkosKitaAuthError` im Poll (Re-Logon, danach
`ConfigEntryAuthFailed`) und `LkosKitaApiError` außerhalb von `_safe_call`
(`UpdateFailed`).

## 5. Helper-Registry

Ablage: `hass.data["lkos_kita"]["krankmeldung_helpers"]` (`_REGISTRY_KEY`),
ein Dict mit Schlüssel `(entry_id, device_identifier)` und innerem Dict
`kind -> Entity`. Jede Helper-Entity registriert sich im Konstruktor
(`register_krankmeldung_helper`); der Button liest sie beim Drücken
(`get_krankmeldung_helpers`). Beide Funktionen sind in
[functions.md](functions.md#entitypy) beschrieben.

| Konstante in `entity.py` | Wert (kind) | Entity | Gruppe |
|---|---|---|---|
| `HELPER_TYP` | `"typ"` | Select Abwesenheit Typ | Krankmeldung |
| `HELPER_GRUND` | `"grund"` | Select Abwesenheit Grund | Krankmeldung |
| `HELPER_VON` | `"von"` | Date Abwesenheit Zeitraum Beginn | Krankmeldung |
| `HELPER_BIS` | `"bis"` | Date Abwesenheit Zeitraum Ende | Krankmeldung |
| `HELPER_KOMMENTAR` | `"kommentar"` | Text Abwesenheit Kommentar | Krankmeldung |
| `HELPER_ABHOLUNG_DATUM` | `"abholung_datum"` | Date Abholung Datum | Abholung |
| `HELPER_CHECKIN_MESSAGE_TEXT` / `HELPER_CHECKIN_MESSAGE_DATUM` | `"checkin_message_text"` / `"checkin_message_datum"` | Text Check-in Nachricht Text / Date Check-in Nachricht Datum | Check-in Nachricht (`CHECKIN_MESSAGE_HELPER_KINDS`) |
| `HELPER_ABHOLUNG_PERSON` | `"abholung_person"` | Select Abholung Person | Abholung |
| `HELPER_ABHOLUNG_FREITEXT` | `"abholung_freitext"` | Text Abholung Freitext | Abholung |
| `HELPER_ABHOLUNG_KOMMENTAR` | `"abholung_kommentar"` | Text Abholung Kommentar | Abholung |
| `HELPER_ABHOLUNG_ANKUNFT` | `"abholung_ankunft"` | Time Abholung Bringzeit (seit 0.46.1) | Abholung |
| `HELPER_ABHOLUNG_ABHOLZEIT` | `"abholung_abholzeit"` | Time Abholung Abholzeit (seit 0.46.1) | Abholung |
| `ABHOLUNG_HELPER_KINDS` | Tupel der sechs Abholung-Kinds | Prüfmenge des Abholung-Buttons | Abholung |

Der Krankmeldung-Button prüft die fünf Krankmeldung-Kinds, der
Abholung-Button die sechs aus `ABHOLUNG_HELPER_KINDS`; fehlt eines, löst er
`ServiceValidationError` aus („…Helfer-Entities fehlen (noch nicht geladen?)“).

Device-Identifier (gleich für Sensoren, Kalender, Helfer, Buttons):

| Gerät | `device_identifier` | Name |
|---|---|---|
| Legacy-/erstes Kind | `{entry_id}` | Kindname, sonst Benutzername |
| weiteres Kind | `{entry_id}_{child_id}` | Kindname, sonst Kind-Id |
| Aggregat | `{entry_id}_aggregate` | `Alle Kinder (Übersicht)` |

`DeviceInfo`: `manufacturer` = `Assemble/Nemborn (inoffiziell)`, `model` =
`LK Osnabrück Kita`.

## 6. Entity-Keys, `translation_key`, `unique_id`

`unique_id`-Schemata: Sensoren des Legacy-Kindes `{entry_id}_{key}`, weitere
Kinder `{entry_id}_{child_id}_{key}`, Aggregat
`{entry_id}_aggregate_{key}`; Kalender `{entry_id}_calendar` bzw.
`{entry_id}_{child_id}_calendar`; Helfer und Buttons
`{device_identifier}_{key}`. Alle Entities setzen `has_entity_name = True`;
den Anzeigenamen liefert `description.name`, bei gesetztem `translation_key`
zusätzlich `strings.json`/`translations/`. Die `entity_id` bildet HA selbst aus
Gerätename und Entity-Name, sie ist im Code nicht festgelegt.

| Plattform | Key (`description.key`) | Anzeigename | `translation_key` | Klasse |
|---|---|---|---|---|
| sensor | `mealplan_today` | Essensplan heute | – | `LkosKitaSensor` |
| sensor | `diary_today` | Tagesbericht heute | – | `LkosKitaSensor` |
| sensor | `daily_journal` | Tagesjournal | – | `LkosKitaSensor` |
| sensor | `daily_messages` | Verlauf (Untergerät Tagesmitteilung) | `daily_messages` | `LkosKitaSensor` |
| sensor | `unread_mail` | Ungelesene Nachrichten | – | `LkosKitaSensor` |
| sensor | `attendance_status` | Anwesenheitsstatus | `attendance_status` | `LkosKitaSensor` |
| sensor | `last_journal_event` | Letztes Tagesjournal-Ereignis | – | `LkosKitaLastJournalEventSensor` |
| sensor | `essensplan_text` | Essensplan Text | – | `LkosKitaMealplanTextSensor` |
| sensor | `tagesbericht_text` | Text | – | `LkosKitaDiaryTextSensor` |
| sensor | `bulletin` | Bulletin | `bulletin` | `LkosKitaBulletinSensor` |
| sensor | `holidays` | Ferien und Urlaubszeiten | `holidays` | `LkosKitaHolidaysSensor` |
| sensor | `opening_hours` | Öffnungszeiten | `opening_hours` | `LkosKitaOpeningHoursSensor` |
| sensor | `care_schedule` | Betreuungsplan | `care_schedule` | `LkosKitaCareScheduleSensor` |
| binary_sensor | `open_now` | Geöffnet | `open_now` | `LkosKitaOpenNowBinarySensor` |
| sensor | `pickup_persons` | Abholpersonen | `pickup_persons` | `LkosKitaPickupPersonsSensor` |
| sensor | `pickup_preview` (seit 0.46.2) | Vorschau | `pickup_preview` | `LkosKitaPickupPreviewSensor` |
| sensor (Aggregat) | `active_children_count` | Anzahl aktiver Kinder | – | `LkosKitaAggregateSensor` |
| sensor (Aggregat) | `total_daily_messages` | Gesamt Tagesmitteilungen (alle Kinder) | – | `LkosKitaAggregateSensor` |
| sensor (Aggregat) | `checked_in_children_count` | Anzahl eingecheckter Kinder | – | `LkosKitaAggregateSensor` |
| sensor (Konto) | `mailbox` | Postfach | `mailbox` | `LkosKitaMailboxSensor` |
| calendar | – (`_attr_name = None`) | Gerätename | – | `LkosKitaCalendar` |
| select | `krankmeldung_typ` | Typ | `krankmeldung_typ` | `LkosKitaKrankmeldungTypSelect` |
| select | `krankmeldung_grund` | Grund | – (siehe Hinweis) | `LkosKitaKrankmeldungGrundSelect` |
| select | `abholung_person` | Person | `abholung_person` | `LkosKitaAbholungPersonSelect` |
| date | `krankmeldung_von` | Zeitraum Beginn | – | `LkosKitaKrankmeldungVonDate` |
| date | `krankmeldung_bis` | Zeitraum Ende | – | `LkosKitaKrankmeldungBisDate` |
| date | `abholung_datum` | Datum | `abholung_datum` | `LkosKitaAbholungDatumDate` |
| date | `checkin_message_datum` | Datum | `checkin_message_datum` | `LkosKitaCheckinMessageDatumDate` |
| text | `checkin_message_text` | Text | `checkin_message_text` | `LkosKitaCheckinMessageText` |
| text | `krankmeldung_kommentar` | Kommentar | – | `LkosKitaKrankmeldungKommentarText` |
| text | `abholung_freitext` | Freitext | `abholung_freitext` | `LkosKitaAbholungFreitextText` |
| text | `abholung_kommentar` | Kommentar | `abholung_kommentar` | `LkosKitaAbholungKommentarText` |
| time | `abholung_ankunft` (unique_id-Suffix `_time`, seit 0.46.1) | Bringzeit | `abholung_ankunft` | `LkosKitaAbholungBringzeitTime` |
| time | `abholung_abholzeit` (unique_id-Suffix `_time`, seit 0.46.1) | Abholzeit | `abholung_abholzeit` | `LkosKitaAbholungAbholzeitTime` |
| button | `krankmeldung_dry_run_senden` | Melden | – | `LkosKitaKrankmeldungDryRunButton` |
| button | `abholung_dry_run_senden` | Melden | `abholung_dry_run_senden` | `LkosKitaAbholungDryRunButton` |
| button | `checkin_message_dry_run_senden` | Melden | `checkin_message_dry_run_senden` | `LkosKitaCheckinMessageButton` |
| sensor (Kind) | `checkin_message_today` | Heute | `checkin_message_today` | `LkosKitaCheckinMessageSensor` |

Hinweis: `strings.json` enthält zusätzlich Übersetzungseinträge für
`select.krankmeldung_grund`, `date.krankmeldung_von`, `date.krankmeldung_bis`,
`text.krankmeldung_kommentar` und `button.krankmeldung_dry_run_senden`. Diese
Entity-Klassen setzen im Code keinen `translation_key`; ob HA die Einträge
dennoch anwendet, ist nicht geprüft. Die Anzeigenamen kommen dann aus
`description.name` (deutsch). `strings.json` übersetzt außerdem die States des
Typ-Selects (`Illness`, `DayOff`), des Grund-Selects (16 Werte, englisch),
von `abholung_person` (`keine Auswahl`) und des Anwesenheitsstatus
(`Unknown`, `CheckedIn`, `CheckedOut`, `CheckedOutTrip`, `Sleeping`,
`Vacationing`, `Sick`, `BusCheckIn`, `BusCheckOut`, `ReturningFromTrip`).
Einen `ENUM`-Device-Class setzt der Anwesenheitssensor bewusst nicht, damit
unbekannte Werte unverändert erscheinen.

## 7. Zustände und Attribute der Sensoren

Alle Zustände sind `None` (HA: `unknown`), wenn die Datenquelle fehlt. HA
begrenzt Zustände auf 255 Zeichen (`MAX_STATE_LENGTH`); Attribute nicht.
Als „Kind“ gilt das Kind des jeweiligen Geräts; „kontoweit“ heißt: bei allen
Kindern gleich.

| Sensor (Key) | Zustand | Attribute | Hinweise |
|---|---|---|---|
| `mealplan_today` | `_summarize(mealplan)`: `None` bei `None`; String → erste 255 Zeichen; Dict → erstes gefülltes Feld aus `Text`, `Description`, `Message`, `text`, `description` (255 Zeichen), sonst `"verfügbar"` bei nicht leerem Dict; Liste → `"N Einträge"` | Ergebnis von `_extract_structured` (`title`, `text`, `date`, `category`, `meals`, `image_url`, `attachments`, `recipients`, soweit gefunden) plus `raw` (das Dict) | kontoweit. Der Platzhalter-Zustand ist beabsichtigt (Rückgängig-Machen einer Änderung in 0.13.0, siehe CHANGELOG); den Text liefert `essensplan_text`. |
| `diary_today` | wie `mealplan_today`, aus `diary` | wie oben | kontoweit |
| `daily_journal` | Anzahl der Journal-Events (`len(journal)`) oder `None` | `events`: Liste der normalisierten Events (immer vorhanden, ggf. leer) | Einheit `Ereignisse` |
| `daily_messages` | Verlauf (0.47.0): letzte 5 als `TT.MM. Text · …`, ≤ 255 Zeichen, sonst `keine` (`checkin_message.format_message_history`) | `items` (letzte 5, `date`/`text`), `count` (Länge der Rohliste, `0` ohne Liste); keine `sender`/`source` | bis 0.46.x: Anzahl und `messages` |
| `unread_mail` | Dict → `Count` bzw. `count` (Hinweis: bei `Count == 0` ohne Schlüssel `count` ergibt der Ausdruck `None`); Zahl → die Zahl; sonst `None` | `raw` bei Dict-Antwort | Nur auf dem Legacy-Gerät, wird für weitere Kinder nicht angelegt. Einheit `""`. |
| `attendance_status` | roher `Child.State`-String (z. B. `CheckedIn`) | `raw`: Dict `attendance_detail` (nur wenn Dict, sonst `{}`) | Icon dynamisch: `mdi:account-check` für `CheckedIn`, `checkedin`, `Sleeping`, sonst `mdi:account-off` |
| `last_journal_event` | Kurztext des neuesten Events, z. B. `Frühstück - gut`, `Wickeln (Stuhlgang)`; 255 Zeichen | alle nicht-`None`-Felder des Events (`item_type`, `id`, `start`, `end`, `status_type`, `quality`, `info`, `comment`, `time`, `sleep_status`, `unknown_wakeup_time`), `summary`, `truncated` | ohne Event `None` und `{}` |
| `essensplan_text` | Essenstext von heute, 255 Zeichen | `full_text`, `truncated` | Wochentagsfeld `{Montag…}{Lunch\|Breakfast\|Dinner\|Afternoon}`, Reihenfolge Lunch, Breakfast, Dinner, Afternoon; Wochentag aus `local_today()` (HA-Zeitzone). Ohne Text `None` und `{}`. |
| `tagesbericht_text` | `Title` des Diary-Items, sonst erstes Textfeld (`Content`, `Text`, `Teaser`, `Description`, `Message` bzw. klein geschrieben) | `full_text`, `truncated` | ohne Text `None` und `{}` |
| `bulletin` | Anzahl ungelesener Einträge (`IsRead` ist JSON-`false`); leere Liste → `0`; Abruf-/Formfehler → `None` | `latest_title`, `latest_type`, `latest_published`, `items` (alle abgerufenen, bis zu 10: `type`, `title`, `teaser` max. 200 Zeichen, `published` ISO mit Zeitzone, `read`) | App-Analyse |
| `holidays` | Anzahl noch nicht beendeter Perioden | `next_title`, `next_from`, `next_to`, `items` (nächste 5: `title` max. 100 Zeichen, `from`, `to`, `kind` = `holiday`\|`vacation`) | beide Abrufe gescheitert → `None` |
| `care_schedule` | Betreuungszeit von heute, z. B. `08:00-15:30`, `ab 08:00`, Wochentag oder `keine` | `week`: Liste `wochentag`/`beginn`/`ende`; `rotation_weeks` | nur `DayOfWeek`/`Arrives`/`Departs` gelesen, nie `ProxyId`/`Alternate`/`Comment` |
| `opening_hours` | Öffnungszeit von heute, z. B. `07:00-16:00` oder `geschlossen` | `week`: Dict `Montag`…`Sonntag` → Text | Tag mit fehlendem oder gleichem Öffnen/Schließen zählt als geschlossen |
| `pickup_preview` | Klartext der geplanten Abholung (≤ 255 Zeichen) oder `unvollständig` | `payload` (Dry-Run-Body) bzw. `fehlend` (Liste fehlender Felder) | `ProxyId` im Body verdeckt |
| `pickup_persons` | Anzahl der Abholpersonen | `persons`: Liste `{"name"}` (max. 100 Zeichen) | nur Namen, nie Ids, Bilder, Kontaktdaten |
| `active_children_count` | `len(children)` des Coordinators-Daten | – | Einheit `Kinder` |
| `total_daily_messages` | Summe der Nachrichtenzahlen aller Kinder | – | |
| `checked_in_children_count` | Anzahl Kinder mit `attendance_state` in `CheckedIn`, `checkedin`, `Sleeping` | – | Einheit `Kinder` |

Das Kalender-Event-Mapping (`calendar`-Entity) steht in
[functions.md](functions.md#calendarpy) und [entities-and-services.md](entities-and-services.md#kalender).

## 8. Weitere Modulkonstanten

| Modul | Name | Wert | Bedeutung |
|---|---|---|---|
| `api` | `_SENSITIVE_FIELDS` | `{"password", "onetimecode", "sessiontoken", "token", "username", "name", "displayname", "mobilephone", "phone", "email", "profileimageurl"}` | Schlüssel, deren Werte in Debug-Logs geschwärzt werden; ergänzt um `_SENSITIVE_SUBSTRINGS`/`_SENSITIVE_SUFFIXES` |
| `api` | `LkosKitaApiClient._JOURNAL_ITEM_TYPES` | `("SleepRegistration", "HealthStatus")` | `ItemType`-Werte des Tagesjournals |
| `absences` | `ABSENCE_TYPES` | `("Illness", "DayOff")` | bekannte Abwesenheitstypen |
| `messenger` | `MAX_THREADS` / `MAX_THREAD_TEXT` / `MAX_STATE_LENGTH` / `MAX_FULL_TEXT_LENGTH` | `10` / `200` / `255` / `2000` | Threads im Attribut, Kürzung je Thread, Zustandslänge, `full_text` |
| `bulletin` | `MAX_ITEMS` | `10` | Anzahl der Einträge im Attribut `items` (seit 0.42.1 alle abgerufenen; vorher 5) |
| `bulletin` | `MAX_TEASER_LENGTH` | `200` | Teaser-Länge inklusive Auslassungszeichen |
| `holidays` | `MAX_ITEMS` | `5` | Anzahl der Einträge in `items` |
| `holidays` | `MAX_TITLE_LENGTH` | `100` | Titel-Länge |
| `careschedule` | `NONE` | `"keine"` | Zustand ohne Eintrag für heute |
| `careschedule` | `_DAYS` | (`monday`, `montag`, `Montag`) … | englischer/deutscher `DayOfWeek` → deutscher Wochentag |
| `openinghours` | `CLOSED` | `"geschlossen"` | Text für Tage ohne gültiges Öffnen/Schließen |
| `openinghours` | `_DAYS` | Paare (`Monday`, `Montag`) … (`Sunday`, `Sonntag`) | Zuordnung Feldname-Präfix → deutscher Wochentag |
| `pickups` | `MAX_NAME_LENGTH` | `100` | Länge eines Abholpersonen-Namens |
| `mails` | `MAX_RECENT`, `MAX_SUBJECT_LENGTH`, `MAX_INITIALS_LENGTH` | `5`, `100`, `10` | Anzahl der Mails im Attribut, Länge von Betreff und Kürzel |
| `calendar` | `EVENT_ITEM_TYPES` | `{"Activity", "Invitation", "Playdate", "ParentDialog", "InstitutionHoliday", "Absence"}` | Item-Typen, die zu Kalender-Events werden |
| `calendar` | `_ABSENCE_TYPE_LABELS` | `{"DayOff": "Frei", "Illness": "Krankheit"}` | Anzeigenamen für `AbsenceType` |
| `sensor` | `MAX_STATE_LENGTH` | `255` | HA-Grenze für Zustandslängen |
| `sensor` | `MAX_FULL_TEXT_LENGTH` | `8000` | Kürzung des Attributs `full_text` des Sensors Tagesbericht Text (seit 0.41.2) |
| `sensor` | `_PRESENT_STATES` | `{"CheckedIn", "checkedin", "Sleeping"}` | Zustände, die als „anwesend“ zählen |
| `sensor` | `SENSOR_DESCRIPTIONS` | Tupel der sechs Per-Kind-Beschreibungen (`mealplan_today`, `diary_today`, `daily_journal`, `daily_messages`, `unread_mail`, `attendance_status`) | schlüsselgesteuerte `LkosKitaSensor`-Entities |
| `sensor` | `AGGREGATE_SENSOR_DESCRIPTIONS` | Tupel der drei Aggregat-Beschreibungen | |
| `sensor` | `LAST_MESSAGE_DESCRIPTION`, `LAST_JOURNAL_EVENT_DESCRIPTION`, `MEALPLAN_TEXT_DESCRIPTION`, `DIARY_TEXT_DESCRIPTION`, `BULLETIN_DESCRIPTION`, `HOLIDAYS_DESCRIPTION`, `OPENING_HOURS_DESCRIPTION`, `PICKUP_PERSONS_DESCRIPTION` | `SensorEntityDescription` je Eigen-Klasse | siehe Abschnitt 6 |
| `sensor` | `_EXTRA_PER_CHILD_ENTITIES` | acht Paare (Klasse, Beschreibung) | pro Kind zusätzlich angelegte Sensoren |
| `sensor` | `_WEEKDAY_FIELD_NAMES`, `_MEALPLAN_MEAL_ORDER` | `Monday`…`Sunday`; `("Lunch", "Breakfast", "Dinner", "Afternoon")` | Feldnamen des Essensplans |
| `sensor` | `_TEXT_FIELDS`, `_TITLE_FIELDS`, `_DATE_FIELDS`, `_CATEGORY_FIELDS`, `_MEAL_FIELDS`, `_MEDIA_LIST_FIELDS`, `_IMAGE_FIELDS`, `_RECIPIENT_FIELDS` | Kandidatenlisten für Feldnamen | Defensive Feldsuche in Mealplan/Diary |
| `sensor` | `_MESSAGE_TEXT_FIELDS`, `_MESSAGE_DATE_FIELDS`, `_MESSAGE_SENDER_FIELDS`, `_MESSAGE_SOURCE_FIELDS`, `_MESSAGE_READ_FIELDS` | Kandidatenlisten | Felder einer Tagesmitteilung |
| `sensor` | `_JOURNAL_STATUS_LABELS`, `_JOURNAL_INFO_LABELS`, `_JOURNAL_QUALITY_LABELS`, `_JOURNAL_SLEEP_LABELS` | Wörterbücher Englisch → deutsche Anzeige (z. B. `MealTime` → `Essen`, `Breakfast` → `Frühstück`, `Good` → `gut`, `Awake` → `wach`) | Kurztext des Journal-Events |
| `services` | `SERVICE_KRANKMELDUNG_DRY_RUN` | `"krankmeldung_dry_run"` | Service-Name |
| `services` | `SERVICE_ABHOLUNG_DRY_RUN` | `"abholung_dry_run"` | Service-Name |
| `services` | `SERVICE_SEND_CHECKIN_MESSAGE` | `"send_checkin_message"` | Service-Name |
| `const` | `CHECKIN_MESSAGE_MAX_LENGTH` | `500` | Schutzgrenze der Integration für die Check-in Nachricht (kein App-Limit, Serverlimit offen) |
| `services` | `ATTR_DEVICE_ID`, `ATTR_TYPE`, `ATTR_FIRST_ABSENT_DAY`, `ATTR_LAST_ABSENT_DAY`, `ATTR_COMMENT`, `ATTR_CAUSE` | `"device_id"`, `"type"`, `"first_absent_day"`, `"last_absent_day"`, `"comment"`, `"cause"` | Feldnamen des Krankmeldungs-Service |
| `services` | `ATTR_DATE`, `ATTR_PERSON`, `ATTR_ALTERNATE`, `ATTR_ARRIVE`, `ATTR_LEAVE` | `"date"`, `"person"`, `"alternate"`, `"arrive"`, `"leave"` | zusätzliche Felder des Abholungs-Service (`device_id`, `comment` gemeinsam) |
| `services` | `ABSENCE_TYPES` | `("Illness", "DayOff")` | erlaubte Werte für `type` |
| `services` | `SERVICE_SCHEMA`, `ABHOLUNG_SERVICE_SCHEMA` | `vol.Schema` der Services | Validierung, siehe [entities-and-services.md](entities-and-services.md#services) |
| `services` | `_TIME_RE` | `^([01]\d\|2[0-3]):([0-5]\d)$` | Uhrzeitformat `HH:MM` |
| `text` | `TIME_PATTERN` | `^(([01]\d\|2[0-3]):[0-5]\d)?$` | `pattern` der Zeit-Textfelder, leer oder `HH:MM` |
| `config_flow` | `STEP_USER_SCHEMA`, `STEP_OTP_SCHEMA` | siehe Abschnitt 2 | Formularschemata |
| `button`, `date`, `select`, `text` | `SEND_DESCRIPTION`, `ABHOLUNG_BUTTON_DESCRIPTION`; `VON_DESCRIPTION`, `BIS_DESCRIPTION`, `ABHOLUNG_DATUM_DESCRIPTION`; `TYP_DESCRIPTION`, `GRUND_DESCRIPTION`, `ABHOLUNG_PERSON_DESCRIPTION`; `KOMMENTAR_DESCRIPTION`, `ABHOLUNG_FREITEXT_DESCRIPTION`, `ABHOLUNG_KOMMENTAR_DESCRIPTION`, `ABHOLUNG_ANKUNFT_DESCRIPTION`, `ABHOLUNG_ABHOLZEIT_DESCRIPTION` | Entity-Beschreibungen mit `key`, `name`, `icon` | Keys siehe Abschnitt 6 |
| `coordinator` | `SLOW_TTL_SECONDS`, `SLOW_RETRY_SECONDS`, `ABSENCE_HISTORY_TTL_SECONDS` | `3600`, `600`, `900` | siehe „Cache und fail-open-Regeln“ |
| `entity` | `ChildDeviceContext` | `NamedTuple(device_identifier, device_info, child_id)` | Rückgabe von `resolve_child_device_context` |
| `config_flow` | `LkosKitaConfigFlow.VERSION` | `1` | Schema-Version des Config Entry |

## Datums- und Zeitzonenkonventionen

| Thema | Regel | Stelle |
|---|---|---|
| API-Zeitwerte | liefern keine Zeitzone; gelten als lokale HA-Zeit | `calendar._parse_dt`, `common.parse_dt` |
| Lokalisierung | `tzinfo` wird mit `replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)` angehängt, nicht umgerechnet; `Z` wird zu `+00:00` | dieselben |
| `CalendarEvent` | verlangt Zeitzonen (echtes HA); naive Werte ließen alle Events scheitern (Fehler 0.23.0, behoben) | `calendar.item_to_calendar_event` |
| fehlendes `EndDate` oder `EndDate <= StartDate` | Ende = Start + 1 Stunde | `item_to_calendar_event` |
| „heute“ in Logikmodulen | `common.local_today()` = `dt_util.now().date()` (HA-Zeitzone) | `holidays`, `openinghours` |
| „heute“ in Helfer-Defaults und Abholungs-Service | `dt_util.now().date()` | `date._default_value`, `services._today` |
| „heute“ in Coordinator, Essensplan, Nachrichten-Filter, Krankmeldungs-Validierung | `dt_util.now().date()` bzw. `common.local_today()` (HA-Zeitzone, unabhängig von der Container-Zeitzone) | `coordinator._async_update_data`, `sensor._pick_todays_meal`, `checkin_message.todays_checkin_message`, `services._async_perform_krankmeldung_dry_run` |
| Nachrichten-/Journal-Zeitstempel | `sensor._parse_timestamp` normalisiert tz-behaftete Werte auf naives UTC und liest naive Werte unverändert; nur für Vergleich und Tagesfilter | `sensor` |
| `TimeOfStatus` | nur Uhrzeit, nur innerhalb eines Tages vergleichbar | `sensor._parse_time_of_day` |
| Öffnungszeiten | nur der `HH:MM`-Teil zählt, keine Zeitzone | `openinghours._hhmm` |
| Dry-Run-Body Krankmeldung | `yyyy-MM-ddT00:00:00` (Mitternacht, ohne Zeitzone) | `services._build_absence_payload` |
| Dry-Run-Body Abholung | `yyyy-MM-ddTHH:MM:00`; `DayOfTheWeek` konstant 0 (wie die App) | `services._build_abholung_payload` |
| Mitternacht-Reset der Helfer | 00:00:05 HA-Zeit (`async_track_time_change`) | `date._LkosKitaKrankmeldungDateBase.async_added_to_hass` |
