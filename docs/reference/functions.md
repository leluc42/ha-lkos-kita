# Funktions-Referenz

Je Modul von `custom_components/lkos_kita/` alle Klassen, Funktionen und
Methoden: Signatur, Zweck, Parameter, Rückgabe, Ausnahmen, Seiteneffekte,
Aufrufer. Private Helfer (führender Unterstrich) stehen dort, wo sie das
Verständnis tragen. Querverweise: [Überblick](README.md) ·
[API](api.md) · [Variablen](variables.md) ·
[Entities und Services](entities-and-services.md).

Konventionen: „fail-open“ heißt, dass Fehler zu `None` bzw. unverändertem
Eingang führen und nichts propagieren. „Nie Ausnahmen“ heißt: die Funktion
fängt unerwartete Formen intern ab. Docstrings im Code sind überwiegend
englisch; diese Referenz beschreibt dasselbe auf Deutsch und korrigiert bei
Abweichung zum Code den Code als Wahrheit.

Klassenattribute wie `entity_description`, `_attr_has_entity_name`,
`_attr_translation_key`, `_attr_options`, `_attr_native_max`, `_attr_pattern`
und `_helper_kind` sind HA-Standardattribute bzw. Konfiguration der
Entity-Klassen; ihre Werte stehen je Klasse hier und in
[variables.md](variables.md#6-entity-keys-translation_key-unique_id).
`entity_description` verweist je Klasse auf die Beschreibung mit `key` und
Anzeigename.

## Inhaltsverzeichnis

- [`__init__.py`](#__init__py)
- [`const.py`](#constpy)
- [`api.py`](#apipy)
- [`coordinator.py`](#coordinatorpy)
- [`config_flow.py`](#config_flowpy)
- [`entity.py`](#entitypy)
- [`common.py`](#commonpy)
- [Logikmodule: `absences.py`, `bulletin.py`, `checkin_message.py`, `holidays.py`, `mails.py`, `openinghours.py`, `careschedule.py`, `pickups.py`](#logikmodule)
- [`sensor.py`](#sensorpy)
- [`calendar.py`](#calendarpy)
- [`select.py`](#selectpy)
- [`date.py`](#datepy)
- [`text.py`](#textpy)
- [`time.py`](#timepy)
- [`button.py`](#buttonpy)
- [`services.py`](#servicespy)

## `__init__.py`

Einstiegspunkt der Integration. Verdrahtet Client, Coordinator, Services und
Plattformen.

### `async_setup_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> bool`

Richtet einen Config Entry ein.

- Ablauf: `LkosKitaApiClient` aus `entry.data` bauen (gemeinsame
  `aiohttp`-Session von HA, `instance_guid`, `session_token`) →
  `LkosKitaCoordinator` anlegen → `async_config_entry_first_refresh()` →
  `entry.runtime_data = coordinator` → `entry.async_on_unload(entry.add_update_listener(async_reload_entry))`
  → `async_setup_services(hass)` → `async_forward_entry_setups(entry, PLATFORMS)`.
- Rückgabe: `True`.
- Ausnahmen: aus dem ersten Refresh (`ConfigEntryAuthFailed`,
  `UpdateFailed`; die Umwandlung in `ConfigEntryNotReady` übernimmt HA, nicht dieser Code).
- Seiteneffekte: Netzwerk (Logon, Datenabruf), Service-Registrierung, Anlage
  der Entities.
- Aufrufer: Home Assistant.

### `async_reload_entry(hass, entry) -> None`

Update-Listener; lädt den Eintrag neu (`hass.config_entries.async_reload`),
damit ein geändertes Poll-Intervall sofort gilt. Aufrufer: HA nach dem
Speichern des Options Flows.

### `async_unload_entry(hass, entry) -> bool`

Entlädt die Plattformen aus `PLATFORMS` und gibt das Ergebnis von
`async_unload_platforms` zurück. Die Services bleiben registriert (hass-weit).

### `_current_device_identifiers(entry) -> set[str] | None`

Menge der Device-Identifier, für die die Integration gerade Entities anlegen
würde: `{entry_id, entry_id_aggregate}` plus `entry_id_{child_id}` für jedes
weitere Kind. Gibt `None` zurück, wenn `coordinator.children` leer ist (leere
Liste ist kein verlässlicher Beweis, dass ein Gerät weg ist, z. B. bei
vorübergehendem `/users/me`-Fehler).

### `async_remove_config_entry_device(hass, config_entry, device_entry) -> bool`

Entscheidet, ob HA ein Gerät auf Nutzerwunsch löschen darf. `True` nur, wenn
keiner der `lkos_kita`-Identifier des Geräts zur aktuellen Menge gehört;
`False` bei noch aktivem Gerät oder wenn die Kinderliste nicht aufgelöst ist
(konservativ). Löscht selbst nichts. Aufrufer: HA-Geräteseite.

## `const.py`

Nur Konstanten, keine Funktionen. Alle Werte: [variables.md](variables.md#1-konstanten-in-constpy).

## `api.py`

Asynchroner HTTP-Client und Hilfsfunktionen. HTTP-Seite:
[api.md](api.md).

### Ausnahmen

| Klasse | Basis | Wann |
|---|---|---|
| `LkosKitaApiError(message, status_code=None)` | `Exception` | generischer Fehler; Attribut `status_code` (`int \| None`) |
| `LkosKitaAuthError` | `LkosKitaApiError` | Status 251, 401, 406, 410: Zugangsdaten falsch oder Sitzung ungültig. Löst Re-Logon aus. |
| `LkosKitaForbiddenError` | `LkosKitaApiError` | Status 403 auf einem Datenendpunkt; kein Sitzungsfehler (siehe `_safe_call`). `submit_otp` deutet 403 dort als „Code falsch“. |
| `LkosKitaInstanceNotTrustedError` | `LkosKitaApiError` | Status 409. Erwartet bei neuer `InstanceGuid`, startet den OTP-Schritt. |
| `LkosKitaInvalidOtpError` | `LkosKitaApiError` | der Einmalcode wurde abgelehnt (nur bei 251/401/403/406/410) oder die Antwort enthielt kein `SessionToken` |

### `_redact(obj: Any) -> Any`

Kopie eines Bodys für Debug-Logs, rekursiv über Dicts und Listen: Werte zu
Schlüsseln, für die `_is_sensitive_key` wahr ist, werden zu
`<redacted len=N>`, `<empty>` oder (Container) `<redacted>`; Schlüssel,
Verschachtelung und Listenlängen bleiben. Zusätzlich (seit 0.42.2) sind `plaintext`, `title`, `subtitle`, `initials`,
`locations`, `latitude`, `longitude` sensibel, und Listen/Dicts unter
`AppConfigurationSettings` (Konto- und Kind-Ebene) werden durch
`<settings n=N>` ersetzt. Top-Level-Strings werden auf 300
Zeichen gekürzt (`...<truncated>`); anderes bleibt unverändert.

### `_is_sensitive_key(key: Any) -> bool`

Schlüsselprüfung (case-insensitiv): in `_SENSITIVE_FIELDS`, Suffix `name`
oder Fragment aus `_SENSITIVE_SUBSTRINGS`.

### `class LkosKitaApiClient`

Dünner Client um die REST-API. Zustand: `_session`, `_username`, `_password`,
`_instance_guid`, `_session_token`, `_user_id`.

#### `__init__(self, session, username, password, instance_guid="", session_token=None)`

| Parameter | Typ | Bedeutung |
|---|---|---|
| `session` | `aiohttp.ClientSession` | gemeinsame HA-Session (Cookie-Jar) |
| `username`, `password` | `str` | Zugangsdaten |
| `instance_guid` | `str` | gespeicherte Geräte-Id, leer bei neuer Instanz |
| `session_token` | `str \| None` | gespeicherter Token |

Aufrufer: `__init__.async_setup_entry`, `LkosKitaConfigFlow.async_step_user`.

#### `instance_guid` (Property) → `str`

Aktuelle `InstanceGuid`, nie `None` (leerer String bei fehlender).
Aufrufer: `LkosKitaConfigFlow._async_create_entry`.

#### `session_token` (Property) → `str | None`

Aktueller Token. Aufrufer: Coordinator (Prüfung auf vorhandene Sitzung),
`_async_create_entry`.

#### `_build_headers(self) -> dict[str, str]`

Baut die Header `Assemble-Metadata`, `User-Agent`, `Content-Type` und
optional `X-SessionToken` (siehe [api.md](api.md#2-transport-header-fehlerbehandlung)).

#### `_request(self, method, path, json=None, params=None) -> Any`

Sendet einen Request (Timeout 30 s), parst den Body (`_parse_json_body`) und
bildet Statuscodes auf Ausnahmen ab. Rückgabe: geparster Body.
Ausnahmen: siehe [api.md](api.md#2-transport-header-fehlerbehandlung).
Seiteneffekt: Netzwerk, Debug-Logging mit Schwärzung.

#### `build_request_preview(self, method, path, json_body=None, params=None) -> dict[str, Any]`

Synchron und ohne Netzwerk. Gibt `{"method" (groß), "url", "headers",
"params", "body"}` zurück, mit denselben Header- und URL-Regeln wie
`_request`. Aufrufer: `services._async_perform_krankmeldung_dry_run`,
`services._async_perform_abholung_dry_run`. Darf nie an eine echte
Sendefunktion gekoppelt werden, bevor ein HAR-Mitschnitt vorliegt.

#### Auth-Methoden

| Methode | Rückgabe | Ausnahmen | Seiteneffekte |
|---|---|---|---|
| `try_logon() -> str` | `SessionToken` | `LkosKitaInstanceNotTrustedError` (409), `LkosKitaAuthError`, `LkosKitaApiError` (Antwort ohne Token) | setzt `_session_token` |
| `send_challenge(use_email: bool = False) -> dict` | Antwortkörper (nicht ausgewertet) | `LkosKitaApiError` und Unterklassen | löst SMS bzw. E-Mail aus |
| `submit_otp(one_time_code: str) -> str` | `SessionToken` | `LkosKitaInvalidOtpError` für 251/401/403/406/410 oder Antwort ohne Token; sonstige Fehler unverändert | setzt `_session_token` |
| `register_instance() -> str` | neue `InstanceGuid` | `LkosKitaApiError` bei fehlender Guid | setzt `_instance_guid` |
| `fetch_user_id() -> int` | Eltern-Id aus `/users/me` (`id`/`Id`/`userId`) | `LkosKitaApiError` ohne Id | setzt `_user_id` |
| `approve_instance(approval_name: str = "Home Assistant") -> None` | – | `LkosKitaApiError` | holt `_user_id` nach, falls nötig; Netzwerk |

#### Datenabruf-Methoden

Jede ist ein `async`-Einzeiler um `_request("GET", …)`. Pfade und Felder:
[api.md](api.md#42-lesende-abrufe).

| Methode | Parameter | Rückgabe | Aufrufer |
|---|---|---|---|
| `get_me()` | – | Dict `/users/me` | Coordinator |
| `get_calendar_items(start_date: str, end_date: str)` | `yyyy-mm-dd` je | roher Kalender-Baum | `_fetch_mealplan_and_diary`, `async_fetch_calendar_range` |
| `get_mealplan(item_id: str)` | Id eines `MealPlan`-Items (kein Datum) | Wochen-Dict | `_fetch_mealplan_and_diary` |
| `get_diary(item_id: str)` | Id eines `Diary`-Items | Dict | `_fetch_mealplan_and_diary` |
| `get_daily_messages(child_id: int)` | **Kind**-Id (Eltern-Id → 403) | Liste | `_fetch_daily_messages` |
| `get_messenger_threads()` | – | Thread-Liste (roh) | `_fetch_messenger` |
| `get_messenger_badges(parent_id: int, child_ids: list[int])` | Eltern-Id, Kind-Ids (wiederholter Parameter `childIds`) | Zähler-Objekt (roh) | `_fetch_messenger` |
| `get_messenger_thread(institution_id, chat_id)` | `siteId`/`InstitutionId` und `ChatId` aus der Thread-Liste | `ContactBookModel` (roh), Fehler werden geworfen | seit 0.49.0, `GET /ContactBook/GetContactBookByChatId`; nur `_fetch_messenger_senders` bei Option an; Log-Pfad `?<redacted>` (Parameter `log_path` von `_request`) |
| `get_absence_list()` | – | roh (Objekt/Liste) oder `None` | `GET /AbsenceList`, komplett fail-open: bei 403/404/Timeout/sonstigem Fehler `None` und eine DEBUG-Zeile `AbsenceList fetch failed (status)`; `_fetch_absence_list` |
| `get_bulletin(user_id: int, child_id: int \| None = None, skip: int = 0, take: int = 10)` | Eltern-Id, optional Kind-Id für `limitToUser`, Paging | Liste von Feed-Items | `_fetch_bulletin` |
| `get_attendance_weeks(child_id: int, institution_id: int)` | | unbekannte Struktur | `_fetch_attendance_detail` |
| `get_unread_mail_count()` | – | Dict/Zahl | `_async_update_data` |
| `get_mails()` | – | Liste (Struktur nicht live bestätigt) | `_fetch_mailbox` |
| `get_holiday_periods(child_id: int)` | | `HolidayPeriod[]` | `_fetch_holidays` |
| `get_vacation_periods(child_id: int)` | | `VacationPeriodWrapper[]` | `_fetch_holidays` |
| `get_opening_hours(institution_id: int)` | | Dict | `_fetch_opening_hours` |
| `get_care_schedule(child_id: int)` | | roh oder `None` | `GET /users/{child_id}/schedule`, fail-open (eine DEBUG-Zeile `CareSchedule fetch failed (Status)`); `_fetch_care_schedule` (seit 0.48.0) |
| `get_pickup_persons(user_id: int)` | Eltern-Id | `PickupPerson[]` | `_fetch_pickup_persons` |
| `get_absence_history(child_id: int, absence_type: str)` | `Illness` oder `DayOff` | `Illness[]`-Liste | `async_fetch_absence_history` |

Alle können dieselben Ausnahmen wie `_request` auslösen.

#### Statische Extraktionshelfer (kein Netzwerk, nie Ausnahmen)

| Methode | Zweck |
|---|---|
| `extract_child_ids(me_data) -> list[int]` | Kind-Ids aus `Children`/`children`/`ChildList`; Nicht-Dict → `[]` |
| `get_first_child(me_data) -> dict \| None` | erstes Kind-Dict (nicht auf Archiv gefiltert) |
| `is_child_archived(child) -> bool` | `True`, wenn `IsArchived` wahr ist oder der Einrichtungsname (`InstitutionName`, ersatzweise `Name`/`name`, ohne Beachtung der Schreibweise) `"archive"` lautet |
| `extract_active_children(me_data) -> list[dict]` (`classmethod`) | alle nicht archivierten Kinder in API-Reihenfolge |
| `extract_child_name(child) -> str \| None` | `Name`/`name` als String |
| `extract_child_state(child) -> str \| None` | `State`/`state` unverändert als String |
| `extract_child_institution_id(child) -> int \| None` | `InstitutionId`, `institutionId` oder `InstitutionObjectId` als `int`, sonst `None` |
| `find_calendar_item_id(calendar_items, item_type) -> str \| None` | `Id` des ersten Items mit passendem `ItemType` (flacht zuerst ab) |
| `find_attendance_day(attendance_weeks, target_date) -> dict \| None` | erstes beliebig tief verschachteltes Dict, dessen `Date`/`date` mit `target_date` beginnt |
| `extract_journal_events(calendar_items, child_id=None) -> list[dict]` | Events aus `SleepRegistration`/`HealthStatus`; mit `child_id` nach `ChildId`, ersatzweise `Recipients`, gefiltert; ohne Zuordnungssignal bleibt das Item erhalten (fail-open) |

### Modulfunktionen

| Funktion | Zweck |
|---|---|
| `_parse_json_body(text) -> Any` | BOM entfernen, JSON parsen; leer → `None`; kein JSON → Text |
| `_extract_session_token(data) -> str \| None` | `SessionToken` oder `sessionToken` aus einem Dict |
| `flatten_calendar_items(raw) -> list[dict]` | sammelt rekursiv alle Dicts mit einem Schlüssel `ItemType` (Schreibweise egal) (Tages-/Wochen-Wrapper, flache Liste); Nicht-Liste → `[]`. Aufrufer: `find_calendar_item_id`, `extract_journal_events`, `LkosKitaCalendar.async_get_events` |
| `_journal_item_matches_child(item, child_id) -> bool` | `ChildId` → sonst `Recipients[].Id` → sonst `True` |
| `_extract_journal_event(item, raw_type) -> dict` | normalisiert ein Journal-Item zu `item_type`, `id`, `start`, `end` und je Typ `status_type`, `quality`, `info`, `comment`, `time` (`TimeOfStatus`) bzw. `sleep_status`, `unknown_wakeup_time`; nur vorhandene Felder |
| `_json_dumps(obj) -> str` | kompaktes JSON für den Metadata-Header |

## `coordinator.py`

### `_update_interval_from_options(entry) -> timedelta`

Liest `entry.options["update_interval_minutes"]`; fehlt der Schlüssel →
`DEFAULT_UPDATE_INTERVAL` (15 Minuten). Aufrufer: `LkosKitaCoordinator.__init__`.

### Typalias `LkosKitaConfigEntry`

`type LkosKitaConfigEntry = ConfigEntry["LkosKitaCoordinator"]`;
`entry.runtime_data` enthält den Coordinator.

### `class LkosKitaCoordinator(DataUpdateCoordinator[dict[str, Any]])`

Holt alle Daten in einem Poll und verteilt sie an die Entities. Datenstruktur:
[variables.md](variables.md#3-coordinator-daten).

| Mitglied | Beschreibung |
|---|---|
| `__init__(hass, entry, client)` | Name `lkos_kita`, Intervall aus `_update_interval_from_options`; Zustand `client`, `_user_id`, `_children`, `_child_id`, `_institution_id`, `_slow_cache` |
| `children` (Property) → `list[dict]` | Kopie der aktiven Kinder `{"id", "institution_id", "name"}`; leer, solange `/users/me` nicht aufgelöst ist. Aufrufer: alle Plattformen, `services._resolve_target_by_identifier`, `__init__` |
| `_update_entry_token(token)` | schreibt einen neuen `session_token` in `entry.data` (`async_update_entry`), nur bei Änderung |
| `_ensure_children()` | holt einmalig `/users/me`, filtert Archivierte, füllt `_children`; bei Fehler oder ohne Kinder bleibt die Liste leer (nur Debug-Log) |
| `_fetch_mealplan_and_diary(today) -> (mealplan, diary, calendar_items)` | ruft den Kalender für heute ab, sucht Ids und holt Details; Details nur, wenn ein Item existiert. Der Kalender wird für das Tagesjournal wiederverwendet |
| `_fetch_all_children_data(today, calendar_items=None) -> dict[str, dict]` | frischer `/users/me` je Poll für `State`; je Kind alle Per-Kind-Daten; Schlüssel = `str(child_id)` |
| `_fetch_bulletin(child_id)` | fail-open (jede `Exception` → `None`); ohne Eltern-Id `None` |
| `_cached_slow(key, fetch, ttl=SLOW_TTL_SECONDS)` | generischer Cache mit fail-open und Retry (siehe [variables.md](variables.md#cache-und-fail-open-regeln)); `fetch` ist eine Null-Argument-Coroutinefunktion |
| `_fetch_attendance(child_id, institution_id, today)` | ein `attendanceWeeks`-Abruf -> `(Tag von heute, Rohwochen)`; Rohwochen speisen den Ferien-Fallback |
| `_fetch_holidays(child_id)` | beide Perioden-Abrufe einzeln fail-open, 1 h Cache |
| `_fetch_opening_hours(institution_id)` | `None` ohne Id, sonst 1 h Cache |
| `_care_schedule_enabled(child_idx, child_id)` / `_maybe_fetch_care_schedule(child_idx, child_id)` | seit 0.49.4: `/schedule` nur, wenn Merker `care_schedule_default_disabled_v1` in `entry.data` gesetzt ist und der Registry-Eintrag `<geraet>_care_schedule` existiert und `disabled_by` None hat; sonst `None` ohne Request (Neuinstallation, deaktiviert, Fehler) |
| `_fetch_care_schedule(child_id)` | Betreuungsplan je Kind (seit 0.48.0): Cache 6 h (`CARE_SCHEDULE_TTL_SECONDS`), nach Fehlschlag alter Wert und Negativ-Cache 10 min, verdoppelnd bis 6 h; nur beim ersten Erfolg je Kind eine DEBUG-Zeile `CareSchedule structure: …` (`careschedule.describe_care_schedule_structure`, nur Schlüssel und Anzahlen); Ergebnis unter `children[id]["care_schedule"]` |
| `_fetch_mailbox()` | `GET /mails`, fail-open, Cache = Poll-Intervall − 5 s (Schlüssel `mails`); loggt auf DEBUG nur die Struktur (`describe_structure`) |
| `_fetch_messenger()` | `GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups` und `GET /users/bagdecount/{parentId}?childIds=…`, fail-open, Cache = Poll-Intervall − 5 s (Schlüssel `messenger_threads`, `messenger_badges`), Negativ-Cache 600 s; DEBUG-Log nur Struktur (`messenger.describe_structure`), je echtem Abruf genau eine Zeile `Messenger threads structure: …` bzw. `Messenger badges structure: …` (seit 0.42.2 auch bei Fehlern: `fetch failed (…)`, über `_log_structure`); Ergebnis `{"threads", "badges", "child_ids", "senders"}` |
| `_fetch_messenger_senders(threads, child_ids)` | seit 0.49.0, nur mit Option `messenger_fetch_sender`: je Kind `latest_thread_ref`, höchstens ein `get_messenger_thread` je neuer Nachricht (Cache `_messenger_sender_cache`: Chat-Id → (Schlüssel, Ergebnis); Gruppen-Threads mehrerer Kinder nur einmal), fail-open ohne erneuten Versuch für dieselbe Nachricht; DEBUG nur `Messenger thread structure: …` bzw. `fetch failed (Status/Typ)` |
| `_fetch_absence_list()` | Struktur-Probe `GET /AbsenceList` (nur lesend, keine Entity): Cache 6 h (`ABSENCE_LIST_TTL_SECONDS`), nach Fehlschlag Negativ-Cache 10 min, verdoppelnd bis 6 h; je echtem Erfolg genau eine DEBUG-Zeile `AbsenceList structure: …` (`absences.describe_absence_list_structure`: Typ, Länge, Schlüsselnamen, nie Werte); Aufruf in jedem Update-Lauf, Ergebnis wird nicht in `data` abgelegt |
| `_fetch_pickup_persons()` | `None` ohne Eltern-Id, sonst 1 h Cache (Schlüssel `pickup_persons`) |
| `cached_pickup_persons()` | zuletzt guter Rohwert ohne Netzwerk, sonst `None`. Aufrufer: `LkosKitaAbholungPersonSelect`, `services._async_perform_abholung_dry_run` |
| `async_fetch_absence_history(child_id, absence_type)` | Abwesenheits-Historie, 15 Minuten Cache, fail-open. Aufrufer: `LkosKitaCalendar._with_absence_details` |
| `_fetch_attendance_detail(child_id, institution_id, today)` | `None` ohne Einrichtungs-Id; sonst `find_attendance_day` auf der Antwort (nicht fatal) |
| `_fetch_daily_messages(child_id)` | `_safe_call(get_daily_messages, child_id)` |
| `_async_setup()` | einmalig vor dem ersten Refresh: Logon bei fehlendem Token (`LkosKitaAuthError` → `ConfigEntryAuthFailed`, anderer Fehler → `UpdateFailed`), Eltern-Id holen, Kinder auflösen |
| `_async_update_data()` | der Poll (Ablauf in [api.md](api.md#6-aufrufe-pro-poll-zyklus)); bei `LkosKitaAuthError`: erneut anmelden, Eltern-Id und Kinder neu holen, alles wiederholen; Scheitert das: `ConfigEntryAuthFailed`. Andere `LkosKitaApiError` → `UpdateFailed`. Rückgabe: das Daten-Dict |
| `async_fetch_calendar_range(start_date, end_date)` | Kalenderbereich für die `calendar`-Entity; Logon bei Bedarf, ein Retry nach `LkosKitaAuthError` (dann `ConfigEntryAuthFailed`), sonst nicht fatal `None` |
| `_safe_call(func, *args)` (`staticmethod`) | ruft einen Endpunkt auf; `LkosKitaAuthError` wird weitergereicht, andere `LkosKitaApiError` ergeben `None` |

Hinweis: `_async_update_data` bestimmt `today` mit `dt_util.now().date()` (HA-Zeitzone) und schreibt
es als `fetched_date` in die Daten.

## `config_flow.py`

### `_options_schema(current_interval: int, fetch_sender: bool = False) -> vol.Schema`

Schema mit `update_interval_minutes` (`vol.Required`, Default
`current_interval`, `vol.Coerce(int)`, `vol.Range(min=5, max=240)`) und seit
0.49.0 `messenger_fetch_sender` (`vol.Optional`, `bool`, Default `fetch_sender`
= gespeicherter Wert, sonst `False`).

### `class LkosKitaOptionsFlowHandler(OptionsFlow)`

`async_step_init(user_input=None) -> ConfigFlowResult`: ohne Eingabe zeigt es
das Formular (aktueller Wert aus `config_entry.options`, sonst 15); mit
Eingabe speichert es `async_create_entry(title="", data=user_input)` und löst
dadurch den Reload aus.

### `class LkosKitaConfigFlow(ConfigFlow, domain=DOMAIN)`

| Mitglied | Beschreibung |
|---|---|
| `VERSION = 1` | Schema-Version |
| `__init__()` | Zustand `_username`, `_password`, `_client`, `_session` |
| `async_get_options_flow(config_entry)` (`staticmethod`, `@callback`) | liefert `LkosKitaOptionsFlowHandler()` |
| `async_step_user(user_input=None)` | Schritt `user`: `try_logon()`. Erfolg → Eintrag anlegen. `LkosKitaInstanceNotTrustedError` → `send_challenge(use_email=False)`, bei Fehler `send_challenge(use_email=True)`, bei erneutem Fehler Formular mit `cannot_connect`; sonst weiter zu `otp`. `LkosKitaAuthError` → `invalid_auth`. Anderer `LkosKitaApiError` → `cannot_connect` |
| `async_step_otp(user_input=None)` | Schritt `otp`: `submit_otp` → `register_instance` → `fetch_user_id` → `approve_instance("Home Assistant")`. `LkosKitaInvalidOtpError` → `invalid_otp`; anderer `LkosKitaApiError` → `unknown`; Erfolg → Eintrag anlegen |
| `_async_create_entry()` | setzt `unique_id` = Benutzername in Kleinbuchstaben, bricht ab, wenn schon konfiguriert, legt den Eintrag mit den vier Datenschlüsseln an |

Seiteneffekte: Netzwerk, ein Config Entry mit Klartext-Passwort.

## `entity.py`

Gemeinsame Geräte-Logik und Helper-Registry der Krankmeldungs- und
Abholungs-Entities.

### `class ChildDeviceContext(NamedTuple)`

Felder `device_identifier: str`, `device_info: DeviceInfo`,
`child_id: int | None` (`None` für das Legacy-Kind).

### `resolve_child_device_context(entry_id, username, child=None, legacy_child_name=None, legacy_child_id=None, group=None, hass=None) -> ChildDeviceContext`

Berechnet Device-Identifier und `DeviceInfo` wie `sensor.py`/`calendar.py`.
`child=None` = Legacy-Kind (Identifier `entry_id`, Name `legacy_child_name`
oder Benutzername); sonst Identifier `entry_id_{child["id"]}` und Name
`child["name"]` oder die Id als String. Aufrufer: alle Helfer-Entities und
Buttons; seit 0.49.1 reichen sie `hass` durch (Buttons über den neuen
optionalen Konstruktor-Parameter `hass`), damit `group_device_info` die
Eltern-Id des eigenen Config-Entries findet.

### `parent_device_ids(hass, entry_id) -> dict[str, str]` / `async_clear_entry_data(hass, entry_id)` (seit 0.49.1)

Eltern-Geräte-Ids (Kind-Geräte-Identifier → `DeviceEntry.id`) je Config-Entry
in `hass.data["lkos_kita"][entry_id]["parent_device_ids"]` statt im früheren
Modul-Cache `_PARENT_IDS`. `parent_device_ids` liest nur (ohne `hass` oder
Eintrag: `{}`); `async_clear_entry_data` entfernt den Eintrag und wird von
`async_unload_entry` nach erfolgreichem Entladen aufgerufen. Zwei
Config-Entries beeinflussen sich nicht; ein Reload füllt die Ids über
`async_ensure_devices` neu.

### `group_device_info(entry_id, username, group, child=None, legacy_child_name=None, legacy_child_id=None, hass=None)` (seit 0.45.1 Child Device)

Gerät einer Funktionsgruppe je Kind. Identifier `(lkos_kita, "{kind_id}_{gruppe}")`.
Rückgabe `ChildDeviceInfo(identifiers, name, parent_device_id)` mit der
Registry-Id des Kind-Geräts aus `parent_device_ids(hass, entry_id)` (seit 0.49.1; ohne `hass` keine Eltern-Id → Fallback) und seit 0.46.4 Name nur
`"<Gruppe>"` (HA stellt bei Child Devices den Elternnamen selbst voran);
Fallback `DeviceInfo` mit `via_device` (Hersteller/Modell wie 0.45.0) und
Name `"<Kind> <Gruppe>"`, wenn `ChildDeviceInfo` nicht importierbar oder die
Eltern-Id unbekannt ist. Vorhandene Geräte bekommen den neuen Namen über
`async_get_or_create_child` (HA aktualisiert `name`, `name_by_user` bleibt).

### `async_ensure_devices(hass, entry) -> None`

Legt vor dem Plattform-Setup je Kind das Kind-Gerät an (merkt dessen
`DeviceEntry.id` seit 0.49.1 in `hass.data["lkos_kita"][entry_id]["parent_device_ids"]`) und danach die sechs Gruppen-Geräte per
`async_get_or_create_child`. Vorhandene Geräte aus 0.45.0 (gleiche Identifier)
werden von HA umgewandelt. `_drop_via_link()` entfernt ein `via_device_id`
nur bei klassischen `DeviceEntry` ohne Eltern-Id; Child Devices (Typ
`ChildDeviceEntry` oder gesetztes `parent_device_id`, `_is_child_device()`)
werden seit 0.49.2 übersprungen, ohne `via_device_id` zu lesen (HA warnt
sonst, ab 2027.9 Fehler). Idempotent, Fehler nur als Warnung. Ohne
`ChildDeviceInfo` oder ohne `async_get_or_create_child` im Registry: Fallback
auf `via_device` mit Warnung im Log.

### `async_remove_legacy_time_texts(hass, entry) -> list[str]` (seit 0.46.1)

Entfernt beim Setup je Kind nur die Registry-Einträge
`("text", "lkos_kita", "<geraet>_abholung_ankunft")` und
`"<geraet>_abholung_abholzeit"` (alte text-Entities Bringzeit/Abholzeit),
idempotent, mit INFO-Log je Eintrag; gibt die entfernten entity_ids zurück.
Ohne aufgelöste Kinder passiert nichts.

### `async_remove_last_message_sensors(hass, entry) -> list[str]` (seit 0.47.0)

Entfernt beim Setup je Kind nur den Registry-Eintrag
`("sensor", "lkos_kita", "<geraet>_last_message")` (Sensor „Tagesmitteilung
zuletzt“, entfallen), idempotent, INFO-Log je Eintrag; gibt die entfernten
entity_ids zurück. Ohne aufgelöste Kinder passiert nichts.

### `async_fix_doubled_entity_ids(hass, entry) -> list[tuple[str, str]]` (seit 0.46.4)

Korrigiert beim Setup (nach `async_ensure_devices`, vor den Plattformen)
einmalig Entity-IDs mit doppeltem Kindnamen: nur Registry-Einträge dieses
Config-Entries mit Plattform `lkos_kita` und Muster `DOMAIN.X_X_REST`
(X = `slugify(Kindname)`) werden auf `DOMAIN.X_REST` umbenannt, wenn das Ziel
frei ist; sonst (Ziel registriert oder `ValueError` der Registry) nur eine
Warnung. Idempotent; gibt die Paare (alt, neu) zurück, INFO-Log je Umbenennung.

### `async_migrate_daily_messages_entity_ids(hass, entry) -> list[tuple[str, str]]` (seit 0.49.3)

Benennt beim Setup (nach `async_fix_doubled_entity_ids`) je Kind nur den
Verlauf-Sensor um, gesucht per (`sensor`, `lkos_kita`, unique_id
`<geraet>_daily_messages`). Beginnt seine Entity-ID nicht mit
`sensor.<kindslug>_` (Alt-ID wie `sensor.lkos_kita_<konto>_tagesmitteilungen`),
wird sie auf `sensor.<kindslug>_tagesmitteilung_verlauf` umbenannt, wenn das
Ziel frei ist; sonst Warnung. Kinder ohne Namen werden übersprungen.
Idempotent; andere Entities (Gesamt-Sensor, `calendar.*`) bleiben unberührt.
Neuinstallationen bekommen die Ziel-ID bereits von HA (Kind + Untergerät
„Tagesmitteilung“ + Name „Verlauf“), deshalb kein `suggested_object_id`.

### `async_disable_care_schedule_default(hass, entry) -> list[str]` (seit 0.49.4)

Läuft in `async_setup_entry` direkt nach dem ersten Refresh und vor
`add_update_listener` (`async_update_entry` ruft die Update-Listener, sonst
Reload). Nur ohne Merker `care_schedule_default_disabled_v1` in `entry.data`:
je Kind bekommt der Registry-Eintrag (`sensor`, `lkos_kita`,
`<geraet>_care_schedule`) `disabled_by=INTEGRATION`, aber nur bei
`disabled_by` None; danach wird der Merker gesetzt. Ohne aufgelöste Kinder
passiert nichts (Merker bleibt offen). Ein später vom Nutzer aktivierter
Sensor wird nie erneut deaktiviert. Gibt die deaktivierten entity_ids zurück.

### `add_helper_listener(hass, entry_id, device_identifier, listener)` / `notify_helper_change(...)` / `HelperChangeNotifier` (seit 0.46.2)

Kleine Listener-Liste je Kind-Gerät in `hass.data[DOMAIN]["helper_listeners"]`.
Die Abholung-Helfer (Datum, Person, Freitext, Kommentar, Bringzeit, Abholzeit)
melden über das Mixin `HelperChangeNotifier` jede Wertänderung
(`_state_changed()`; `async_write_ha_state` ist in HA `@final` und wird nicht
überschrieben). Der Sensor „Vorschau“ schreibt daraufhin seinen State neu.
Listener-Fehler werden nur auf DEBUG geloggt.

### `register_krankmeldung_helper(hass, entry_id, device_identifier, kind, entity) -> None`

Trägt eine Helper-Entity unter `kind` in die Registry ein. Aufrufer:
Konstruktoren der Select-, Date- und Text-Helfer (auch Abholung).

### `get_krankmeldung_helpers(hass, entry_id, device_identifier) -> dict[str, Any]`

Gibt `{kind: entity}` des Geräts zurück (leer, wenn nichts registriert).
Aufrufer: beide Buttons.

`_registry(hass)` legt `hass.data["lkos_kita"]["krankmeldung_helpers"]` bei
Bedarf an. Konstanten: [variables.md](variables.md#5-helper-registry).

## `common.py`

Reine Hilfsfunktionen für die Logikmodule (Import von
`homeassistant.util.dt`).

| Funktion | Beschreibung |
|---|---|
| `parse_dt(value) -> datetime \| None` | `datetime` oder ISO-String → zeitzonenbewusstes `datetime`; Suffix `Z` → UTC; naive Werte erhalten `dt_util.DEFAULT_TIME_ZONE` (angehängt, nicht verschoben); alles Unparsebare → `None`; nie Ausnahmen |
| `text(value) -> str \| None` | `str`/`int`/`float` → getrimmter String; `None`, `bool`, Container, leer → `None` |
| `get_ci(mapping, *names, default=None) -> Any` | case-insensitive Feldzugriff mit Aliassen: erster Name mit Wert ungleich `None` (exakter Schlüssel vor Schreibvariante, Reihenfolge der Namen); kein `dict`, fehlend oder `None` → `default`; nie Ausnahmen. Einzige Implementierung, `mails._get` und `pickups._field` delegieren dorthin |
| `local_today() -> date` | `dt_util.now().date()` (HA-Zeitzone) |
| `html_to_text(value) -> str` | HTML → Klartext (nur `html.parser`): Block-Tags und `<br>` als Zeilenumbruch, `<li>` als `- `, Tags weg, Entities dekodiert, `script`/`style` verworfen, Leerzeichen und Leerzeilen zusammengefasst; `""` bei `None`/Nicht-String/Fehler (fail-open) |

Aufrufer: `absences`, `bulletin`, `checkin`, `coordinator`, `holidays`, `mails`, `openinghours`, `pickups`, `sensor`.

## Logikmodule

Reine, nebenwirkungsfreie Funktionen. Aufrufer jeweils die in Klammern
genannten Sensoren/Plattformen. Quellformen sind App-Analyse, nicht live
bestätigt, außer wo vermerkt.

### `checkin.py`

Leitet aus den bereits geladenen Kalender-Items (`CheckinStatus`) die
heutigen Ein-/Auscheckzeiten ab (kein eigener API-Abruf). Zeitzonenlose Werte
gelten als lokale Wandzeit der übergebenen Zone, Werte mit Offset werden in
diese Zone umgerechnet; unerwartete Daten ergeben `None` (fail-open).
Aufrufer: `coordinator._fetch_all_children_data`, Ergebnis je Kind in
`checkin_time`/`checkin_date` und `checkout_time`/`checkout_date`.

- `earliest_checkin_time(calendar_items, child_id, today, tz) -> str | None`:
  früheste `StartDate` des Kindes am Tag `today`, `"HH:MM"`.
- `latest_checkout_time(calendar_items, child_id, today, tz) -> str | None`
  (ab 0.34.0): späteste `EndDate` des Kindes am Tag `today`, `"HH:MM"`; nur
  Items mit `Status == "CheckedOut"` (bei `CheckedIn` ist `EndDate` keine echte
  Auscheckzeit). Annahme, nicht für alle Einrichtungen bestätigt.
- Konstanten: `CHECKIN_ITEM_TYPE = "CheckinStatus"`, `CHECKED_OUT_STATUS = "CheckedOut"`.

### `absences.py`

Ergänzt Kalender-Items vom Typ `Absence` um `Cause` und `Comment` aus der
Abwesenheits-Historie.

- `absence_types_in(items) -> list[str]`: sortierte, eindeutige bekannte
  `AbsenceType`-Werte (`Illness`, `DayOff`) der Absence-Items; Nicht-Liste →
  `[]`. Aufrufer: `LkosKitaCalendar._with_absence_details`.
- `merge_absence_details(items, histories, child_id) -> Any`:
  `histories` ist ein Dict Typ → Roh-Historie. Gibt eine Liste zurück, in der
  Absence-Items um nicht leere `Cause`/`Comment` ergänzt sind; vorhandene
  Werte werden nie überschrieben, Eingaben nie verändert (nur bei Treffer
  wird kopiert). Nicht-Listen oder Nicht-Dict-`histories` → `items`
  unverändert. Zuordnung: erst gleiche `Id` (als String, genau ein Treffer;
  mehrere Treffer → kein Merge), sonst gleicher Typ, `Recipients` enthält das
  Kind und das Startdatum liegt in `FirstAbsentDay`..`LastAbsentDay` genau
  eines Eintrags. Aufrufer: `LkosKitaCalendar._with_absence_details`.
- Private Helfer: `_is_absence`, `_item_type` (`AbsenceType`),
  `_has_recipient`, `_covers`, `_match`.

### `bulletin.py`

- `summarize_bulletin(raw) -> dict | None`: `None`, wenn `raw` keine Liste ist.
  Sonst `{"unread": int, "latest_title", "latest_type", "latest_published",
  "items": [...]}`. `unread` zählt Einträge mit `IsRead` genau `False`;
  `items` sind die neuesten 10 (`MAX_ITEMS`, alle abgerufenen; gelesen und ungelesen mit `read`-Flag), neueste zuerst, undatierte am
  Ende (Reihenfolge erhalten); Teaser auf 200 Zeichen mit `…` gekürzt.
  Aufrufer: `LkosKitaBulletinSensor`.
- Private Helfer: `_parse_published` (wie `common.parse_dt`, eigenes Duplikat),
  `_text`, `_shorten`.

### `messenger.py`

- `latest_thread_ref(raw_threads, child_id=None, known_child_ids=()) -> dict | None` (seit 0.49.0): `chat_id`, `institution_id`, `key` (Chat-Id + Zeitstempel) des Threads hinter „Messenger letzte Nachricht“; nur intern, nie in Attribute oder Log.
- `extract_latest_sender(raw) -> dict | None` (seit 0.49.0): `{"sender", "sender_is_staff"}` des neuesten Posts aus `Posts`/`ContactBookMessagePosts` (`IsLastMessage`, sonst neuestes `PublishDate`/`PublishDateTime`, sonst letzter Eintrag); fehlertolerant.
- `summarize_messenger(raw_threads, raw_badges, child_id=None, known_child_ids=(), senders=None) -> dict` (`senders` seit 0.49.0: Schlüssel → Absender, wirkt nur, wenn der Schlüssel zur neuesten Nachricht passt): nie `None`, nie Ausnahme. `{"unread", "unread_source" (badge/threads/none), "latest" ({"message" ≤ 255, "full_text", "date", "sender", "sender_is_staff", "unread"} oder None), "threads" (neueste 10)}`. Felder case-insensitiv (`common.get_ci`); `lastMessage` als Text oder Objekt; Datum ohne Zeitzone → `dt_util.DEFAULT_TIME_ZONE`; neueste zuerst, undatierte am Ende. Kind-Zuordnung über `objectId`. Aufrufer: `LkosKitaMessengerUnreadSensor`, `LkosKitaMessengerLastSensor`.
- `describe_structure(raw)`: Typ, Länge, Schlüsselnamen (nie Werte) für das DEBUG-Log.
- `absences.describe_absence_list_structure(raw)`: wie oben für `GET /AbsenceList` (Typ, Länge, Schlüsselnamen bis zwei Ebenen, nie Werte).

### `holidays.py`

- `vacation_days_from_attendance(attendance_weeks) -> list[date]`: sortierte,
  eindeutige Tage mit `LokaliseKey` `Attendance_Vacation` (beliebige
  Verschachtelung, HA-Zeitzone).
- `fallback_periods(calendar_items, vacation_days, today=None) -> list[dict]`:
  Ferien ohne zusätzlichen Abruf: Kalender-Items `InstitutionHoliday` (Titel
  `AdditionalInformation`; Start/Ende in HA-Zeitzone, fehlendes Ende = Start,
  beides fehlend = `today`) und Urlaubstage, zu Zeiträumen „Urlaub“ verbunden
  (Wochenenden dazwischen unterbrechen nicht); von Ferien überdeckte
  Urlaubszeiträume und Duplikate entfallen. Einträge: `kind`, `title`,
  `start`, `end` (inklusive).
- `summarize_holidays(holiday_raw, vacation_raw, today=None, fallback=None) -> dict | None`:
  `fallback` ersetzt die Perioden nur, wenn die API keine geliefert hat.
  `None`, wenn keiner der beiden Eingänge eine Liste ist und kein Fallback vorliegt. Sonst `count`
  (noch nicht beendete Perioden: Ende, ersatzweise Start, am oder nach
  `today`), `next_title`, `next_from`, `next_to`, `items` (nächste 5 nach
  Startdatum). `today` Standard: `local_today()`. Aufrufer:
  `LkosKitaHolidaysSensor`.
- `holiday_periods(holiday_raw, vacation_raw) -> list[dict]`: Einträge
  `{kind, title, start, end}` (lokale `date`, Ende inklusive; aware Werte in
  die HA-Zeitzone umgerechnet; fehlendes Ende/Start ersatzweise das andere;
  ohne Datum oder Ende vor Start verworfen; Duplikate entfernt). Nie
  Ausnahmen, unerwartete Formen → `[]`. Aufrufer: `calendar.py`.
- Private Helfer: `_holiday_items` (`HolidayStart`/`HolidayEnd`/`Name`),
  `_vacation_items` (erster und letzter Tag aus `Days[].date`;
  `VacationPeriodName`), `_entry` (Dict `title`, `from`, `to`, `kind`),
  `_shorten`.

### `careschedule.py`

Seit 0.48.0.
- `summarize_care_schedule(raw, today=None) -> dict | None`: `None`, wenn `raw`
  kein Dict ist. Sonst `{"today", "week"}` (+ `rotation_weeks` bei mehreren
  Wochen). Liest `RecurringAttendance.Weeks[]` (sortiert nach `SortOrder`;
  bei mehreren Wochen wöchentliche Rotation ab dem Montag von `FromDate`,
  Annahme) und daraus `Days[]` mit `DayOfWeek` (englischer oder deutscher
  Name), `Arrives`, `Departs` (nur `HH:MM`-Teil), alle Schlüssel per `get_ci`.
  `today`: `HH:MM-HH:MM`, `ab HH:MM`, `bis HH:MM`, Wochentag (Eintrag ohne
  Zeiten) oder `keine`. Aufrufer: `LkosKitaCareScheduleSensor`.
- `describe_care_schedule_structure(raw) -> dict`: Typ, Schlüssel, Anzahl
  Wochen/Tage, Schlüssel der ersten Woche bzw. des ersten Tages; nie Werte.

### `openinghours.py`

- `summarize_opening_hours(raw, today=None) -> dict | None`: `None`, wenn
  `raw` kein nicht leeres Dict ist. Sonst `{"today": text, "week": {Montag:
  text, …}}`. Text `HH:MM-HH:MM` oder `geschlossen` (fehlend, ungültig oder
  Öffnen == Schließen). Aufrufer: `LkosKitaOpeningHoursSensor`.
- `compute_open_now(raw, now) -> dict | None`: `None`, wenn `raw` kein nicht
  leeres Dict ist oder kein Wochentag ein gültiges Öffnen<Schließen hat. Sonst
  `{"is_open", "next_open", "next_close"}` (zeitzonenbewusste datetimes aus
  `now.tzinfo`; Öffnen inklusive, Schließen exklusive; Suche bis 7 Tage voraus).
  Ferien/Schließtage werden nicht berücksichtigt. Aufrufer:
  `LkosKitaOpenNowBinarySensor`.
- Private Helfer: `_hhmm` (extrahiert `H:MM`, prüft 0–23/0–59),
  `_day_text`, `_window`.

### `mails.py`

Struktur der `/mails`-Antwort **nicht live bestätigt**; Schlüssel werden
case-insensitiv und mit mehreren Kandidaten gelesen.

- `summarize_mailbox(raw, unread_fallback=None) -> dict | None`: `None` ohne
  erkennbare Liste (Liste oder Dict mit `Mails`/`Items`/…); sonst `unread`,
  `unread_source` (`list`, wenn ein Gelesen-Feld erkannt wurde, sonst
  `mailsunread`), `total` und `mails` (neueste 5: `subject`, `date`, `read`,
  `sender` nur als Kürzel). Nie Body, Ids oder Namen.
- `unread_count_from(raw) -> int | None`: Zähler aus `/mailsunread`.
- `describe_structure(raw) -> dict`: Typ, Länge, Schlüsselnamen des ersten
  Eintrags (DEBUG-Log, keine Inhalte).

### `checkin_message.py`

- `todays_checkin_message(raw, today=None) -> {"text", "date"} | None`: neueste
  Tagesmitteilung mit Datum = heute (HA-Zeit); Schlüssel case-insensitiv
  (`common.get_ci`); `None` bei Nicht-Liste, ohne Text/Datum. Aufrufer:
  `LkosKitaCheckinMessageSensor`.
- `daily_message_history(raw, limit=5) -> list[{"date", "text"}]` (0.47.0):
  die neuesten `limit` Tagesmitteilungen, nach lokalem Tag (HA-Zeit) absteigend,
  ohne parsebares Datum dahinter (`date` = `None`), ohne Text übersprungen; nur
  Datum und Text (keine Ids). Aufrufer: `LkosKitaSensor` (`daily_messages`).
- `format_message_history(items, max_length=255) -> str` (0.47.0):
  `TT.MM. Text · TT.MM. Text`, Leerraum/Zeilenumbrüche → ein Leerzeichen, länger
  als `max_length` → `max_length - 1` Zeichen plus `…`; leer → `keine`.
- `build_checkin_message_payload(message, child_id, day) -> dict`: Body
  `{Message, UserId, Date}` mit `Date` = `yyyy-MM-ddT00:00:00` (lokaler Tag, ohne Zone; aus dem App-Code, nicht live bestätigt). Aufrufer:
  `services._async_perform_checkin_message_dry_run`.

### `pickups.py`

- `_field(entry, key)`: Schlüsselzugriff ohne Beachtung der Groß-/Kleinschreibung
  (live `Id`/`Name`, App-Modell `id`/`name`).
- `summarize_pickup_persons(raw) -> dict | None`: `None`, wenn `raw` keine
  Liste ist; sonst `{"count": n, "persons": [{"name"}]}` (Einträge ohne
  Namen übersprungen, Namen auf 100 Zeichen gekürzt). Aufrufer:
  `LkosKitaPickupPersonsSensor`.
- `pickup_person_ids(raw) -> dict[str, int]`: Name → `ProxyId` (`id`). Nur für
  die interne Auflösung der Auswahl; Einträge ohne Namen oder ohne
  Ganzzahl-`id` werden übersprungen, bei doppelten Namen gilt der erste.
  Aufrufer: `LkosKitaAbholungPersonSelect.options`, `services._async_perform_abholung_dry_run`.

## `sensor.py`

Plattform `sensor`. Zustände und Attribute im Detail:
[variables.md](variables.md#7-zustände-und-attribute-der-sensoren).

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Legt Sensoren an. Für `children[0]` (Legacy-Kind): je ein `LkosKitaSensor` aus
`SENSOR_DESCRIPTIONS` und je eine Entity aus `_EXTRA_PER_CHILD_ENTITIES`. Für
jedes weitere Kind dasselbe, aber ohne `unread_mail`. Bei mindestens einem
aktiven Kind zusätzlich drei `LkosKitaAggregateSensor`. Ohne aktive Kinder:
keine Entities. Aufrufer: HA beim Weiterleiten der Plattform.

### `class LkosKitaChildEntityBase(CoordinatorEntity[LkosKitaCoordinator], SensorEntity)`

Basis aller Per-Kind-Sensoren; `has_entity_name = True`.

- `__init__(coordinator, description, username, entry_id, child=None, legacy_child_name=None)`:
  setzt `unique_id` (Legacy `{entry_id}_{key}`, sonst
  `{entry_id}_{child_id}_{key}`) und `DeviceInfo` (siehe
  [variables.md](variables.md#5-helper-registry)).
- `_child_payload(data, flat_key)`: Legacy-Kind liest `data[flat_key]`, jedes
  andere Kind `data["children"][str(id)][flat_key]`.
- `available` (Property): `super().available` und `coordinator.data is not None`.

### `class LkosKitaSensor(LkosKitaChildEntityBase)`

Schlüsselgesteuert über `entity_description.key`.

- `icon` (Property): für `attendance_status` dynamisch (`mdi:account-check` bei
  `_PRESENT_STATES`, sonst `mdi:account-off`), sonst das Icon der Beschreibung.
- `native_value` (Property): Zustand je Key (Tabelle in variables.md).
- `extra_state_attributes` (Property): Attribute je Key (`raw`, `events`,
  `items`/`count` für `daily_messages`, strukturierte Felder).

### Weitere Per-Kind-Klassen

Alle erben von `LkosKitaChildEntityBase` und überschreiben `native_value` und
`extra_state_attributes` (Properties).

| Klasse | Private Methoden | Datenquelle |
|---|---|---|
| `LkosKitaLastJournalEventSensor` | `_newest_event()` | `journal`, `_pick_newest_journal_event`, Text via `_summarize_journal_event` |
| `LkosKitaMealplanTextSensor` | – | `_pick_todays_meal(data["mealplan"])` |
| `LkosKitaDiaryTextSensor` | – | Zustand `_pick_diary_text(data["diary"])` (Titel), `full_text` aus `_pick_diary_full_text` |
| `LkosKitaBulletinSensor` | `_summary()` | `summarize_bulletin` |
| `LkosKitaMessengerUnreadSensor` / `LkosKitaMessengerLastSensor` (Basis `_MessengerSensorBase`) | `_summary()` | `summarize_messenger(data["messenger"])`; Legacy-Kind = erste bekannte Kind-Id |
| `LkosKitaHolidaysSensor` | `_summary()` | `summarize_holidays(payload["holiday"], payload["vacation"], fallback=holiday_fallback)`; ein fehlendes Payload gilt als leer |
| `LkosKitaOpeningHoursSensor` | `_summary()` | `summarize_opening_hours` |
| `LkosKitaCareScheduleSensor` | `_summary()` | `summarize_care_schedule`; Attribute ohne `today` |
| `LkosKitaOpenNowBinarySensor` (`binary_sensor.py`) | `_state()` | `compute_open_now(opening_hours, dt_util.now())`; Fehler -> `None`; `is_on`, Attribute `next_open`/`next_close` |
| `LkosKitaPickupPersonsSensor` | `_summary()` | `summarize_pickup_persons`; Attribut `names_text` via `_names_text(summary)` |
| `LkosKitaPickupPersonNamesSensor` (Unterklasse des vorigen) | `_summary()` | `_names_text(summary)`: Namen mit `, ` verbunden, ab 255 Zeichen gekürzt mit `…`, leer -> `keine` |

### `class LkosKitaMailboxSensor(LkosKitaAggregateSensor)`

Sensor `mailbox` („Postfach“, `translation_key` `mailbox`) auf dem
Konto-Gerät; `unique_id` `{entry_id}_aggregate_mailbox`. Zustand = Zahl
ungelesener Mails (`summarize_mailbox`, sonst `/mailsunread`), Attribute
`total`, `unread_source`, `mails`. Nicht live bestätigt.

### `class LkosKitaAggregateSensor(CoordinatorEntity[LkosKitaCoordinator], SensorEntity)`

Kontoweite Sensoren auf dem Gerät `{entry_id}_aggregate`
(`unique_id` `{entry_id}_aggregate_{key}`).

- `__init__(coordinator, description, entry_id)`.
- `available` (Property): wie die Basisklasse.
- `_children_data()`: `data["children"]` oder `{}`.
- `native_value` (Property): `active_children_count` = Anzahl der Einträge in
  `children`, `total_daily_messages` = Summe der Listenlängen,
  `checked_in_children_count` = Anzahl mit `attendance_state` in
  `_PRESENT_STATES`; unbekannter Key → `None`.

### Modulfunktionen (rein)

| Funktion | Beschreibung |
|---|---|
| `_pick_todays_meal(payload, today=None) -> str \| None` | Feld `{Wochentag}{Meal}` (Englisch, Montag = Index 0 über `date.weekday()`) in der Reihenfolge Lunch, Breakfast, Dinner, Afternoon; erstes nicht leeres Feld. Nicht-Dict → `None`. `today` Standard `common.local_today()` (HA-Zeitzone) |
| `_pick_diary_text(payload) -> str \| None` | `Title`, sonst erstes gefülltes Feld aus `_TEXT_FIELDS` |
| `_pick_diary_full_text(payload, include_title=True) -> str \| None` | erstes Feld aus `_TEXT_FIELDS` (`Content`, `Text`, `Teaser` …), dessen `html_to_text` nicht leer ist, sonst (wenn `include_title`) der Titel; `None` bei Nicht-Dict |
| `_truncate_for_state(text) -> (str \| None, bool)` | auf 255 Zeichen kürzen, Flag „gekürzt“ |
| `_summarize(payload) -> str \| None` | Platzhalter-Zusammenfassung (siehe `mealplan_today`); bleibt für Tests und den Zustand von `mealplan_today`/`diary_today` |
| `_first_str(payload, fields) -> str \| None` | erster wahrer Wert unter den Kandidatenschlüsseln als `str` |
| `_extract_media_entry(entry) -> dict` | normalisiert einen Media-/Attachment-Eintrag zu `title`, `image_url`, `file_name` |
| `_extract_structured(payload) -> dict` | `title`, `text`, `date`, `category`, `meals`, `image_url`, `attachments`, `recipients`; nie Ausnahmen, `{}` bei Unerwartetem |
| `_parse_timestamp(value) -> datetime \| None` | ISO-Parsing mit Fallbacks (`%Y-%m-%dT%H:%M:%S`, `%Y-%m-%d %H:%M:%S`, `%Y-%m-%d`, `%d.%m.%Y %H:%M`, `%d.%m.%Y`); tz-behaftete Werte werden zu naivem UTC |
| `_parse_time_of_day(value) -> (h, m, s) \| None` | `HH:MM[:SS]` |
| `_pick_newest_journal_event(events)` | nach `start`, sonst `time`, sonst letzter Eintrag |
| `_summarize_journal_event(event) -> str \| None` | Kurztext, z. B. `Frühstück - gut`, `Wickeln (Stuhlgang)`; unbekannte Werte werden unverändert angezeigt |

## `calendar.py`

Plattform `calendar`: echte Termine als `CalendarEvent`.

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Eine `LkosKitaCalendar` für das Legacy-Kind, eine weitere je zusätzlichem Kind
(best effort nach `Recipients` gefiltert). Ohne Kinder keine Entity.

### `class LkosKitaCalendar(CalendarEntity)`

- `__init__(coordinator, username, entry_id, child=None, legacy_child_name=None)`:
  `unique_id` `{entry_id}_calendar` bzw. `{entry_id}_{child_id}_calendar`,
  eigenes `DeviceInfo` (gleiche Logik wie `resolve_child_device_context`,
  im Modul nachgebaut).
- `event` (Property) → `CalendarEvent | None`: nächstes oder laufendes Event.
- `async_update()`: sucht im Fenster von gestern bis +30 Tage das erste Event,
  dessen Ende noch aussteht, und speichert es für `event`. Nutzt
  `dt_util.now()` (HA-Zeit, zeitzonenbewusst) für das Fenster.
- `_with_absence_details(flat_items)`: ergänzt Absence-Items fail-open um
  `Cause`/`Comment` (nur wenn das Fenster eine Abwesenheit enthält).
- `async_get_events(hass, start_date, end_date) -> list[CalendarEvent]`: ruft
  `coordinator.async_fetch_calendar_range` mit `yyyy-mm-dd`-Strings auf,
  flacht ab, ergänzt Absence-Details, filtert je Kind
  (`_event_matches_child`), konvertiert (`item_to_calendar_event`) und
  sortiert nach Beginn. Liefert `[]`, wenn die Antwort keine Liste ist.
  Netzwerk: ein Kalenderabruf plus höchstens ein Historienabruf je
  Abwesenheitstyp (Cache 15 Minuten) sowie höchstens 10 Einzelabrufe
  `absence/{id}` (Cache 6 Stunden).

### Modulfunktionen

| Funktion | Beschreibung |
|---|---|
| `item_to_calendar_event(item) -> CalendarEvent \| None` | Item → Event für `EVENT_ITEM_TYPES`; `None` bei Nicht-Dict, anderem Typ oder fehlendem `StartDate`; fehlendes oder nicht späteres `EndDate` → Start + 1 Stunde (nicht bei `Absence`); `Absence` → ganztägig (`date`, Ende exklusiv, siehe `_all_day_range`); `uid` = `Id`. Nie Ausnahmen |
| `_item_title(item, item_type) -> str` | `Title`, sonst Typ-Fallback: `Spieltermin: {Host} + {Gäste}`, `Kita geschlossen`, `Abwesend: {Label}` (bei `Illness` mit Grund `Abwesend: Krankheit ({Cause})`), sonst der Typname |
| `_item_description(item, item_type) -> str \| None` | `ContentHtml` (`Invitation`), `AdditionalInformation` (`InstitutionHoliday`), bei `Absence` `AbsenceType: …` (nur bekannte Typen) und `Kommentar: …` |
| `_all_day_range(start, end) -> tuple[date, date]` | `Absence`: erster Tag und exklusiver Endtag in HA-Zeitzone; Ende genau 00:00 ist exklusiv, sonst gehört der Endtag dazu; ohne/vor Start → ein Tag |
| `_parse_dt(value) -> datetime \| None` | wie `common.parse_dt` (eigene Kopie) |
| `_event_matches_child(item, child_name) -> bool` | `True` für das Legacy-Kind (`child_name` leer), für Items ohne `Recipients` und bei Namensgleichheit eines Empfängers |
| `holiday_events(periods, start, end, existing) -> list[CalendarEvent]` | ganztägige Events `Ferien: {Titel}`/`Urlaub: {Titel}` (ohne Titel nur Präfix) für Perioden im Fenster `[start, end)`; `end` exklusiv (letzter Tag + 1); Perioden mit gleichen Tagen und im `summary` enthaltenem Titel eines vorhandenen Events entfallen; `uid` = `lkos-{kind}-{von}-{bis}` |
| `_as_datetime(value)` / `_event_days(event)` | `date` → lokales Mitternacht-datetime (für Sortierung/Vergleich); erster/letzter Tag eines Events |
| `LkosKitaCalendar._holiday_events(start, end, existing)` | liest `holidays` des Kindes aus `coordinator.data` (Legacy flach, sonst `children[id]`), fail-open |

## `select.py`

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Je Kind ein `LkosKitaKrankmeldungTypSelect`,
`LkosKitaKrankmeldungGrundSelect` und `LkosKitaAbholungPersonSelect`.

### `class _LkosKitaKrankmeldungSelectBase(RestoreEntity, SelectEntity)`

- `__init__(hass, entry_id, username, child=None, legacy_child_name=None)`:
  Geräte-Kontext, `unique_id` `{device_identifier}_{key}`, Registrierung in
  der Helper-Registry unter `_helper_kind`.
- `async_added_to_hass()`: stellt die letzte Auswahl wieder her, wenn sie in
  `options` vorkommt.
- `async_select_option(option)`: speichert die Option und schreibt den State.
- `async_reset_to_default()`: setzt auf `_default_option` zurück.

### `LkosKitaKrankmeldungTypSelect`

Optionen `Illness`, `DayOff`; Startwert und Reset `DayOff`;
`translation_key` `krankmeldung_typ` (Anzeige „Krankheit“/„Frei“); Kind `typ`.
Seit 0.46.3 mit `HelperChangeNotifier`: jede Änderung und ein
wiederhergestellter Wert informieren den Grund-Select.

### `LkosKitaKrankmeldungGrundSelect`

Optionen `KRANKMELDUNG_CAUSE_OPTIONS`; Startwert und Reset: keine Auswahl
(`current_option is None`); Kind `grund`. Seit 0.46.3 `translation_key`
`krankmeldung_grund`; `available` (Property) ist `False`, solange der Typ
desselben Kindes `DayOff` ist; ein Helfer-Listener schreibt den State bei
jeder Typ-Änderung neu.

### `class LkosKitaAbholungPersonSelect(SelectEntity)`

- `__init__(hass, entry_id, username, coordinator, child=None, legacy_child_name=None)`:
  Startwert `keine Auswahl`; registriert sich unter `abholung_person`.
- `options` (Property): `keine Auswahl`, die Namen aus
  `coordinator.cached_pickup_persons()` (über `pickup_person_ids`) und als
  letzte Option `ABHOLUNG_OTHER_PERSON` (`other`, „Andere Person“, seit 0.47.1).
- `async_added_to_hass()`: registriert `_handle_coordinator_update` als
  Coordinator-Listener (Abmeldung über `async_on_remove`).
- `_handle_coordinator_update()`: verwirft eine Auswahl, die nicht mehr in
  `options` steht (Rückfall auf `keine Auswahl`), und schreibt den State.
- `async_select_option(option)`: `ServiceValidationError`, wenn die Option
  nicht in `options` steht.
- `async_reset_to_default()`: zurück auf `keine Auswahl`.
- Wird nie wiederhergestellt.

## `date.py`

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Je Kind `LkosKitaKrankmeldungVonDate`, `LkosKitaKrankmeldungBisDate`,
`LkosKitaAbholungDatumDate`.

### `class _LkosKitaKrankmeldungDateBase(RestoreEntity, DateEntity)`

- Klassenattribute: `_default_offset_days` (Tage zu heute), `_restore_last_value`.
- `__init__(hass, entry_id, username, child=None, legacy_child_name=None)`:
  Startwert `_default_value()`, Registrierung unter `_helper_kind`.
- `async_added_to_hass()`: stellt, falls `_restore_last_value`, den letzten
  Wert nur wieder her, wenn er nicht vor dem Default liegt (praktisch
  unwirksam: alle drei Unterklassen setzen `_restore_last_value = False`);
  registriert `async_track_time_change(hass, _midnight, hour=0, minute=0, second=5)`,
  das bedingungslos auf den Default zurücksetzt.
- `_default_value()` → `dt_util.now().date() + timedelta(days=offset)`.
- `async_reset_to_default()`: Default setzen, State schreiben.
- `async_set_value(value: date)`: setzen, State schreiben.

Unterklassen: `LkosKitaKrankmeldungVonDate` (Offset 0, Kind `von`; seit 0.46.3 setzt `async_set_value` Bis desselben Kindes auf Von, wenn Bis früher läge),
`LkosKitaKrankmeldungBisDate` (Offset 1, Kind `bis`),
`LkosKitaAbholungDatumDate` (Offset 0, Kind `abholung_datum`,
`translation_key` `abholung_datum`, Icon `mdi:calendar-account`).

## `text.py`

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Je Kind `LkosKitaKrankmeldungKommentarText` und die vier Klassen aus
`_ABHOLUNG_CLASSES`.

### `class LkosKitaKrankmeldungKommentarText(RestoreEntity, TextEntity)`

- `__init__(hass, entry_id, username, child=None, legacy_child_name=None)`:
  Startwert `""`, Kind `kommentar`.
- `async_added_to_hass()`: stellt den letzten Text wieder her.
- `async_set_value(value: str)`, `async_reset_to_default()` (leert).

### `class _LkosKitaAbholungText(TextEntity)`

Basis der Abholungs-Textfelder: `native_max = 255`, Startwert `""`,
nie wiederhergestellt; `async_set_value`, `async_reset_to_default`. Unterklassen:
`LkosKitaAbholungFreitextText` (Kind `abholung_freitext`; seit 0.47.1
`available` nur bei Person `other`, hört per `add_helper_listener` auf Änderungen
der Person),
`LkosKitaAbholungKommentarText` (`abholung_kommentar`). Bringzeit und
Abholzeit sind seit 0.46.1 time-Entities (siehe `time.py`).

## `time.py`

Seit 0.46.1. `async_setup_entry` legt je Kind `LkosKitaAbholungBringzeitTime`
(Key `abholung_ankunft`, Vorbelegung aus `checkin_time`/`checkin_date`) und
`LkosKitaAbholungAbholzeitTime` (Key `abholung_abholzeit`, aus
`checkout_time`/`checkout_date`) an; unique_id `<geraet>_<key>_time`. Gemeinsame
Basis `_LkosKitaAbholungAutoTime`: `native_value` ist `datetime.time` oder
`None`, Vorbelegung nur solange der Nutzer nichts gesetzt hat, Listener am
Coordinator, Reset nach dem Dry-Run und um 00:00:05, kein Restore.
`format_hhmm(value)` wandelt `datetime.time` in `"HH:MM"` (Button).

## `button.py`

### `async_setup_entry(hass, entry, async_add_entities) -> None`

Je Kind ein `LkosKitaKrankmeldungDryRunButton` und ein
`LkosKitaAbholungDryRunButton`.

### `class LkosKitaKrankmeldungDryRunButton(ButtonEntity, RestoreEntity)`

- `__init__(entry_id, username, child=None, legacy_child_name=None)`.
- `async_added_to_hass()`: liest den letzten State und legt ihn als
  `_attr_native_value` ab (Wirkung auf die Anzeige im Code nicht belegt).
- `async_press()`: liest die fünf Helfer aus der Registry. Fehlt einer:
  `ServiceValidationError`. Sonst `async_krankmeldung_dry_run_for_identifier(...)`
  mit `absence_type` = Typ-Auswahl, `first_day` = von, `last_day` = bis,
  `comment` = Kommentar oder `None`, `cause` = Grund-Auswahl. Bei Erfolg
  `async_reset_to_default()` auf allen fünf Helfern; bei
  `ServiceValidationError` bleiben die Eingaben erhalten.

### `class LkosKitaAbholungDryRunButton(ButtonEntity)`

- `__init__(entry_id, username, child=None, legacy_child_name=None)`.
- `async_press()`: prüft die sechs Kinds aus `ABHOLUNG_HELPER_KINDS`,
  übergibt Datum, Person (`keine Auswahl` → `None`), Freitext (nur bei Person
  `other`, seit 0.47.1), Kommentar,
  Ankunft, Abholzeit (leer → `None`) an
  `async_abholung_dry_run_for_identifier` und setzt bei Erfolg alle sechs
  zurück.

## `services.py`

Services und gemeinsame Dry-Run-Logik. Felder und Regeln als Tabelle:
[entities-and-services.md](entities-and-services.md#services).

| Funktion | Signatur und Zweck |
|---|---|
| `resolve_child_id(entry_id, identifier, children) -> int \| None` | Identifier → Kind-Id: `entry_id` → `children[0]`, `{entry_id}_aggregate` → `None`, `{entry_id}_{id}` → die Id, wenn sie ein aktives Kind ist; sonst `None`. Rein, ohne `hass` |
| `_find_domain_identifier(device, entry_id) -> str \| None` | sucht in den Geräte-Identifiern den eigenen (`lkos_kita`) |
| `_resolve_target_by_identifier(hass, entry_id, identifier) -> (entry, coordinator, child_id, child_name)` | `ServiceValidationError` bei fehlendem Eintrag, nicht geladenem Coordinator oder ungültigem Kind (z. B. Aggregat-Gerät). Aufrufer: beide `…_for_identifier` und `_resolve_target` |
| `_resolve_target(hass, device_id)` | HA-`device_id` → Identifier über die Geräteregistry, danach `_resolve_target_by_identifier`. `ServiceValidationError` bei unbekanntem Gerät oder Gerät ohne `lkos_kita`-Eintrag |
| `_build_absence_payload(child_id, absence_type, first_day, last_day, comment, cause) -> dict` | `AbsenceData`-Body: `Type`, `UserId` (= Kind-Id), `FirstAbsentDay`, `LastAbsentDay` (`…T00:00:00`), `Comment` (`""` bei leer), `Cause` (nur bei `Illness`: englischer App-Wert aus `KRANKMELDUNG_CAUSE_API`, bei `DayOff` weggelassen); kein `AbsenceTypeId`/`Recipients` |
| `_redact_headers(headers) -> dict` | schwärzt `token` im Metadata-JSON und `X-SessionToken` |
| `_format_notification(preview, child_name, child_id) -> str` | Markdown-Text der Krankmeldungs-Benachrichtigung |
| `_async_perform_krankmeldung_dry_run(hass, entry, coordinator, child_id, child_name, absence_type, first_day, last_day, comment, cause) -> None` | gemeinsames Ende für Service und Button: validiert (bis ≥ von; bei `Illness` ein Grund aus den 16 Optionen, sonst `ServiceValidationError`; von ≥ heute − `KRANKMELDUNG_MAX_PAST_DAYS` mit `dt_util.now().date()`; bei `Illness` ein Grund), baut Body und `build_request_preview("POST", "/users/{child_id}/absence")`, loggt auf `INFO` und erzeugt eine persistente Benachrichtigung (`notification_id` `lkos_kita_krankmeldung_dry_run_{entry_id}_{child_id}`, Titel `LKOS Kita – Krankmeldung (DRY RUN, nichts gesendet)`). `ServiceValidationError` bei Verstoß. Kein Netzwerk |
| `async_krankmeldung_dry_run_for_identifier(hass, entry_id, device_identifier, *, absence_type, first_day, last_day, comment, cause) -> None` | Einstieg für den Button ohne Geräteregistry-Zugriff |
| `_async_handle_krankmeldung_dry_run(call) -> None` | Service-Handler: parst `first_absent_day` und `last_absent_day` per `date.fromisoformat` (sonst `ServiceValidationError`), löst `device_id` auf, ruft die gemeinsame Funktion mit `type` (Standard `Illness`), `comment`, `cause` |
| `_today() -> date` | `dt_util.now().date()` |
| `_clean(value) -> str \| None` | trimmt, leer → `None` |
| `_parse_hhmm(value, label) -> str \| None` | leer → `None`; sonst muss `HH:MM` oder seit 0.46.0 `HH:MM:SS` passen (`_TIME_RE`, Rückgabe `HH:MM`), sonst `ServiceValidationError` |
| `_build_abholung_payload(day, proxy_id, alternate, comment, arrive, leave) -> dict` | `PickupOverride`-Body: `Id` = 0, `Type` = `Pickup`, `DayOfTheWeek` = 0, `Arrive`/`Leave` = `{day}T{HH:MM}:00` (nur wenn gesetzt), `ProxyId` (0 ohne Auswahl), `Alternate` (nur wenn gesetzt), `Comment` (`""` bei leer); keine Nullfelder |
| `_format_abholung_notification(preview, child_name, child_id, day, person) -> str` | Markdown; `ProxyId` wird als „aus Abholperson aufgelöst, nicht angezeigt“ ersetzt (`PROXY_ID_HIDDEN`) |
| `build_abholung_preview(day, person, alternate, comment, arrive, leave, persons_raw) -> tuple[str, dict]` | seit 0.46.2, rein: Klartext (≤ 255 Zeichen, `…`) und `{"payload": Body}` (`ProxyId` verdeckt) bzw. `("unvollständig", {"fehlend": [...]})`; Grundlage des Sensors „Vorschau“ |
| `_async_perform_abholung_dry_run(hass, entry, coordinator, child_id, child_name, day, person, alternate, comment, arrive, leave) -> None` | validiert (Datum nicht in der Vergangenheit und höchstens 60 Tage voraus, Person oder Freitext genau eins von beiden, Person `other`/„Andere Person“ verlangt den Freitext (seit 0.47.1), Uhrzeiten `HH:MM` und Abholzeit nicht vor Ankunft, Person muss in `cached_pickup_persons()` stehen), baut `build_request_preview("POST", "/users/{child_id}/schedule/overrides")`, loggt und erzeugt die Benachrichtigung (`lkos_kita_abholung_dry_run_{entry_id}_{child_id}`, Titel `LKOS Kita – Abholung (DRY RUN, nichts gesendet)`) |
| `async_abholung_dry_run_for_identifier(hass, entry_id, device_identifier, *, day, person, alternate, comment, arrive, leave) -> None` | Einstieg für den Abholung-Button |
| `_async_perform_checkin_message_dry_run(hass, entry, coordinator, child_id, child_name, message, day) -> None` | validiert (Text nicht leer, ≤ 500 Zeichen (Schutzgrenze, kein App-Limit), Datum nicht vor heute; übersetzte `ServiceValidationError`), baut den Body und zeigt ihn als DRY-RUN-Benachrichtigung; kein HTTP |
| `async_checkin_message_dry_run_for_identifier(hass, entry_id, device_identifier, *, message, day) -> None` | Einstieg für `LkosKitaCheckinMessageButton` |
| `_async_handle_send_checkin_message(call) -> None` | Service-Handler `send_checkin_message` (`date` optional, sonst heute) |
| `_async_handle_abholung_dry_run(call) -> None` | Service-Handler: parst `date`, löst `device_id` auf, übergibt `person`, `alternate`, `comment`, `arrive`, `leave` |
| `async_setup_services(hass) -> None` | registriert beide Services hass-weit mit den Schemas `SERVICE_SCHEMA` und `ABHOLUNG_SERVICE_SCHEMA`; idempotent (prüft nur, ob `krankmeldung_dry_run` schon existiert). Aufrufer: `__init__.async_setup_entry` |
