# API-Referenz (HTTP)

Nachschlagewerk für alle HTTP-Aufrufe der Integration `lkos_kita` gegen die
private App-API `https://apilkos.nemborn.com` (Assemble/Nembørn). Die kurze
Übersichtstabelle steht in [`../API.md`](../API.md); diese Datei ergänzt je
Endpunkt Query, Body, Antwortfelder, Fehlerbehandlung sowie Client-Methode und
Aufrufer. Quelle der Wahrheit ist `custom_components/lkos_kita/api.py`.

Weitere Referenzen: [Überblick](README.md) · [Variablen](variables.md) ·
[Funktionen](functions.md) · [Entities und Services](entities-and-services.md).
Herleitung der Endpunkte: [`../recon/`](../recon/).

Die API ist inoffiziell und per Reverse-Engineering ermittelt. Sie kann sich
ohne Vorwarnung ändern.

## Inhaltsverzeichnis

1. [Statuslegende](#1-statuslegende)
2. [Transport, Header, Fehlerbehandlung](#2-transport-header-fehlerbehandlung)
3. [Auth-Abfolge](#3-auth-abfolge)
4. [Endpunkte](#4-endpunkte)
5. [Antwortformen und Datumswerte](#5-antwortformen-und-datumswerte)
6. [Aufrufe pro Poll-Zyklus](#6-aufrufe-pro-poll-zyklus)
7. [In der App vorhanden, hier nicht genutzt](#7-in-der-app-vorhanden-hier-nicht-genutzt)

## 1. Statuslegende

| Status | Bedeutung |
|---|---|
| live | Pfad oder Verhalten wurde gegen die echte API beobachtet (laut Code-Kommentaren, Changelog-Hinweisen in Docstrings oder Recon-Berichten) |
| App-Analyse | Pfad und Felder stammen aus der APK-Dekompilierung, nicht live bestätigt |
| Dry-Run | wird nur vorbereitet und angezeigt, nie gesendet |

Wo ein Teil eines Endpunkts live, ein anderer nur aus der App-Analyse bekannt
ist, steht das in der Spalte „Besonderheiten“. Hinweis: Die Live-Aussagen
stützen sich auf Docstrings und Kommentare in `api.py`, `calendar.py`,
`sensor.py` und auf `docs/recon/`; diese Dokumentation hat keine eigene
Live-Beobachtung durchgeführt.

## 2. Transport, Header, Fehlerbehandlung

**Basis-URL:** `BASE_URL` = `https://apilkos.nemborn.com`. Alle Pfade werden als
`f"{BASE_URL}{path}"` gebaut (`LkosKitaApiClient._request`,
`build_request_preview`).

**Session:** Der Client nutzt die gemeinsame `aiohttp.ClientSession` von Home
Assistant (`async_get_clientsession`, siehe `__init__.async_setup_entry`).
Deren Cookie-Jar bleibt über Aufrufe hinweg erhalten. Timeout je Request:
`aiohttp.ClientTimeout(total=30)` Sekunden.

**Header** (`LkosKitaApiClient._build_headers`, bei jedem Request):

| Header | Wert | Status |
|---|---|---|
| `Assemble-Metadata` | kompaktes JSON (`separators=(",", ":")`): `{"platform":"home_assistant","app":"ha-lkos-kita","v":"3.3.2002-0d312fd","language":"de","token":"<SessionToken oder leer>"}` | Pflicht live bestätigt (ohne Header HTTP 500, mit Header HTTP 409/251, siehe `recon/lkos-kita-api-auth-verified.md`); die Schlüsselnamen sind aus `AppMetaManager.java` abgeleitet (App-Analyse). Der Wert `platform` weicht bewusst von der App (`android`) ab. |
| `User-Agent` | `NemDialogApp/0.4 (Foobar)` (`USER_AGENT`, aus der App übernommen) | App-Analyse |
| `Content-Type` | `application/json` (auch bei GET) | – |
| `X-SessionToken` | SessionToken, nur gesendet wenn vorhanden | spekulativ, ob der Server ihn auswertet, ist nicht geklärt |

Wie der Server die Sitzung wirklich erkennt (Cookie, `Assemble-Metadata.token`
oder `X-SessionToken`), ist laut Modul-Docstring von `api.py` nicht
abschließend geklärt; der Client sendet alle drei Wege.

**Antwort-Body:** Der Server stellt JSON-Antworten ein UTF-8-BOM voran (live
bestätigt an `PUT /auth/challenge`). `_parse_json_body` entfernt führende BOMs
(`lstrip("\ufeff")`), liefert bei leerem Body `None` und bei nicht
parsebarem JSON den bereinigten Text.

**Statuscode → Ausnahme** (`LkosKitaApiClient._request`):

| HTTP-Status | Ausnahme | Bedeutung |
|---|---|---|
| 409 | `LkosKitaInstanceNotTrustedError` | „Instance is not trusted.“ Erwartete Erstantwort für eine neue `InstanceGuid`; löst den OTP-Schritt aus (live bestätigt) |
| 251 | `LkosKitaAuthError` | Nicht-Standard-Code für falsche Zugangsdaten an `/auth/logon` (live bestätigt, Body mit `TranslationKey: logon_wrong_username_or_password`) |
| 401, 406, 410 | `LkosKitaAuthError` | Sitzung ungültig/abgelaufen bzw. OTP-spezifische Fälle (siehe `submit_otp`) |
| 403 | `LkosKitaForbiddenError` | Endpunkt für diese Konto/Id-Kombination nicht erlaubt (live an `dailymessages` mit der Eltern-Id beobachtet). Kein Session-Fehler, löst kein Re-Logon aus. |
| übrige ≥ 400 | `LkosKitaApiError` mit `status_code` | generischer HTTP-Fehler |
| Netzwerkfehler (`aiohttp.ClientError`) | `LkosKitaApiError` ohne `status_code` | |
| < 400 | – | geparster Body wird zurückgegeben |

Auswirkung der Ausnahmen im Coordinator: `LkosKitaAuthError` führt zu einem
Re-Logon und, falls das scheitert, zu `ConfigEntryAuthFailed`; alle anderen
`LkosKitaApiError` (inklusive `LkosKitaForbiddenError`) gelten je Endpunkt als
nicht fatal (`LkosKitaCoordinator._safe_call`). Details in
[functions.md](functions.md#coordinatorpy).

**Logging:** `AppConfigurationSettings` in der `/users/me`-Antwort erscheinen nur als `<settings n=N>`. Debug-Logs geben nur Header-Namen und mit `_redact` geschwärzte
Bodies aus. Geschwärzt werden rekursiv (Dicts/Listen) die Schlüssel aus
`_SENSITIVE_FIELDS` (u. a. `password`, `token`, `username`, `name`,
`displayname`, `plaintext`, `title`, `subtitle`, `initials`, `locations`, `latitude`, `longitude`, `mobilephone`, `phone`, `email`, `profileimageurl`) sowie
Schlüssel, die auf `name` enden oder `phone`, `mail`, `address`, `street`,
`zip`, `postal`, `city`, `mobile`, `contact`, `subject`, `body`, `sender`, `recipient` enthalten (`_is_sensitive_key`,
ohne Beachtung der Groß-/Kleinschreibung).

## 3. Auth-Abfolge

Sechs Schritte, hergeleitet in `recon/lkos-kita-instance-trust-analysis.md`.
Der Config Flow (`config_flow.py`) führt sie bei einer Neuanlage aus; der
Coordinator wiederholt nur Schritt 1 bei fehlender oder abgelaufener Sitzung.

| Schritt | Aufruf | Client-Methode | Aufrufer | Ergebnis |
|---|---|---|---|---|
| 1 | `POST /auth/logon`, Body `{"Username", "Password", "InstanceGuid"}` (`InstanceGuid` leer bei neuem Gerät) | `try_logon()` | `LkosKitaConfigFlow.async_step_user`; `LkosKitaCoordinator._async_setup`, `_async_update_data`, `async_fetch_calendar_range` | `SessionToken` (Antwortfeld `SessionToken`, ersatzweise `sessionToken`) oder 409 bei unbekannter Instanz |
| 2 | `POST /auth/challengev2`, Body `{"Username", "Password", "UseEmail"}` | `send_challenge(use_email=False)` | `async_step_user` nach 409 | löst SMS aus; schlägt das fehl, wiederholt der Flow mit `use_email=True` (E-Mail) |
| 3 | `PUT /auth/challenge`, Body `{"Username", "Password", "OneTimeCode"}` | `submit_otp(one_time_code)` | `LkosKitaConfigFlow.async_step_otp` | `SessionToken` |
| 4 | `POST /apps/instances` (ohne Body, mit Sitzung) | `register_instance()` | `async_step_otp` | `InstanceGuid` (Feld `InstanceGuid` oder `instanceGuid`) |
| 5 | `GET /users/me` | `fetch_user_id()` | `async_step_otp`, Coordinator | eigene Benutzer-Id (`id`, `Id` oder `userId`) |
| 6 | `POST /users/{userId}/apps/approvals`, Body `{"ApprovalName": "Home Assistant", "InstanceGuid"}` | `approve_instance(approval_name="Home Assistant")` | `async_step_otp` | Instanz gilt als vertrauenswürdig |

Danach legt der Config Flow den Eintrag mit `username`, `password`,
`instance_guid`, `session_token` an. Folge-Logons nutzen die gespeicherte
`InstanceGuid`.

Status der Schritte: 1 (409 und 251), 3 (Antwort mit BOM und `SessionToken`)
live; 2, 4, 5 (als Teil des Flows), 6 aus der App-Analyse; der genaue
Unterschied zwischen `/auth/challenge` und `/auth/challengev2` und ob
`UseEmail=false` zuverlässig SMS bedeutet, ist laut Modul-Docstring offen.

**Fehlerabbildung bei `submit_otp`:** Nur die Statuscodes 251, 401, 403, 406,
410 werden zu `LkosKitaInvalidOtpError` (App: 401 falsche Zugangsdaten, 403
SMS-Code falsch, 406 keine Telefonnummer hinterlegt, 410 Code abgelaufen; 251
ergänzt der Client). Jeder andere Fehler (z. B. 409, 5xx, Netzwerk) wird
unverändert weitergereicht, damit die Oberfläche keinen falschen Grund
meldet. Fehlt im Ergebnis das `SessionToken`, löst `submit_otp` ebenfalls
`LkosKitaInvalidOtpError` aus.

## 4. Endpunkte

Platzhalter: `{parentId}` = Id des angemeldeten Elternkontos (aus
`/users/me`, im Coordinator `_user_id`), `{childId}` = Id eines Kindes
(`Children[].Id`), `{institutionId}` = Einrichtungs-Id des Kindes.

### 4.1 Anmeldung und Konto

| Methode | Pfad | Query | Body | Relevante Antwortfelder | Fehler/Besonderheiten | Client-Methode | Aufrufer | Status |
|---|---|---|---|---|---|---|---|---|
| POST | `/auth/logon` | – | `Username`, `Password`, `InstanceGuid` | `SessionToken` | 409 neue Instanz, 251 falsche Zugangsdaten; ohne `Assemble-Metadata` HTTP 500 | `try_logon` | Config Flow, Coordinator | live |
| POST | `/auth/challengev2` | – | `Username`, `Password`, `UseEmail` (bool) | – (Rückgabe wird nicht ausgewertet) | | `send_challenge` | Config Flow | live (Aufruf), Kanalwahl offen |
| PUT | `/auth/challenge` | – | `Username`, `Password`, `OneTimeCode` (getrimmt) | `SessionToken` | BOM im Body; 251/401/403/406/410 → `LkosKitaInvalidOtpError` | `submit_otp` | Config Flow | live |
| POST | `/apps/instances` | – | keiner | `InstanceGuid` | ohne Sitzung HTTP 401, `GET` HTTP 405 (Recon) | `register_instance` | Config Flow | App-Analyse |
| POST | `/users/{userId}/apps/approvals` | – | `ApprovalName`, `InstanceGuid` | – | | `approve_instance` | Config Flow | App-Analyse |
| GET | `/users/me` | – | – | `id`/`Id`/`userId` (Eltern-Id); `Children[]` mit `Id`, `Name`, `State`, `InstitutionId`/`InstitutionObjectId`, `IsArchived`, `Institution.InstitutionName` | Feldnamen werden mit abweichender Schreibweise (`children`, `ChildList`, `id`, `name`, …) toleriert. Ein veralteter Eintrag desselben Kindes hat `IsArchived=False`, aber `Institution.InstitutionName == "Archive"`; solche Einträge werden verworfen (`is_child_archived`). | `get_me`, `fetch_user_id` | Coordinator (`_async_setup`, `_async_update_data`, `_ensure_children`, `_fetch_all_children_data`), Config Flow | live |

`Child.State` entspricht dem Enum `StatusType` (laut Recon: `Unknown`,
`CheckedIn`, `CheckedOut`, `CheckedOutTrip`, `Sleeping`, `Vacationing`,
`Sick`; `strings.json` kennt zusätzlich `BusCheckIn`, `BusCheckOut`,
`ReturningFromTrip`). Live beobachtet wurde bisher nur `CheckedIn`. Der Client
reicht den Wert unverändert als String durch (`extract_child_state`).

### 4.2 Lesende Abrufe

| Methode | Pfad | Query | Relevante Antwortfelder | Besonderheiten | Client-Methode | Aufrufer | Status |
|---|---|---|---|---|---|---|---|
| GET | `/calendar/calendaritems/{start}/{end}` | – (Daten im Pfad, `yyyy-mm-dd`) | Liste verschachtelter Wrapper, Items mit `Id`, `ItemType`, `StartDate`, `EndDate`, `Recipients`, `Title`, typabhängige Felder | Wrapper-Tiefe variiert (Tage, Wochen), siehe [5](#5-antwortformen-und-datumswerte). Nicht kindbezogen. | `get_calendar_items` | `LkosKitaCoordinator._fetch_mealplan_and_diary` (heute bis heute), `async_fetch_calendar_range` ← `LkosKitaCalendar.async_get_events` | live |
| GET | `/calendar/details/{itemId}/mealplan` | – | Dict für die ganze Woche: `MondayLunch`, `MondayBreakfast`, `MondayDinner`, `MondayAfternoon`, … `Sunday…` (Text oder `null`) | `{itemId}` ist die `Id` eines Kalender-Items mit `ItemType == "MealPlan"`, kein Datum (Datum liefert 404). Nur abgerufen, wenn ein solches Item existiert. Kontoweit, nicht je Kind. | `get_mealplan` | `_fetch_mealplan_and_diary` | live (404 mit Datum live; Form laut `sensor._pick_todays_meal`, Kommentare in `sensor.py` widersprechen sich, ob schon ein nicht leerer Wert gesehen wurde) |
| GET | `/calendar/details/{itemId}/diary` | – | Einzel-Item mit `Title`, Textfeldern (`Content`, `Text`, `Teaser`, …), `Media`/`Attachments`, `Recipients` | `{itemId}` aus einem Item mit `ItemType == "Diary"`. Kontoweit. | `get_diary` | `_fetch_mealplan_and_diary` | live (Pfad); Antwortfelder App-Analyse |
| GET | `/users/{childId}/dailymessages` | – | Liste von `DailyMessage`: `Date`, `Message`, `UserId` (Absender), `InstitutionId`; ein Lesestatus-Feld ist nicht belegt | Mit der Eltern-Id statt der Kind-Id liefert die API 403 (live) | `get_daily_messages` | `_fetch_daily_messages` | live (Pfad und 403); Einträge nie vollständig inspiziert |
| GET | `/users/{childId}/schedule/attendanceWeeks/{institutionId}` | – | Struktur unbekannt; gesucht wird ein beliebig tief verschachteltes Objekt mit `Date`/`date` = heutiges Datum (`find_attendance_day`) | 403/404 gelten als nicht fatal | `get_attendance_weeks` | `_fetch_attendance_detail` | App-Analyse |
| GET | `/mails` | – | Liste (Struktur nicht bestätigt; Kandidaten `Subject`/`Title`, `Created`/`Date`, `IsRead`/`Opened`) | kontoweit | `get_mails` | `_fetch_mailbox` (Cache = Poll-Intervall, fail-open) | nicht live bestätigt |
| GET | `/mailsunread` | – | `Count`/`count` oder reine Zahl (Form nicht bestätigt) | kontoweit | `get_unread_mail_count` | `_async_update_data` | App-Analyse |
| GET | `/users/{parentId}/bulletin?skip=&take=[&limitToUser={childId}]` | `skip` (Standard 0), `take` (Standard 10), `limitToUser` (nur mit Kind) – im Pfadstring, nicht als `params` | Liste von Feed-Items: `Type`, `Title`, `Teaser`, `PublishDate`, `IsRead` | Der Coordinator ruft mit `child_id` und den Standardwerten auf | `get_bulletin` | `_fetch_bulletin` | App-Analyse |
| GET | `/ContactBook/GetLatestMessagesForProxyChildrenAndGroups` | – (kein Query) | Liste: `threadId`, `siteId`, `objectId`, `lastMessage`, `lastMessageDate`, `hasUnreadMessage` (camel-/PascalCase, `lastMessage` ggf. Objekt mit `message`, `publishDateTime`, `publisherName`, `publisherIsEmployee`) | kontoweit; der Thread-Verlauf (`GetContactBookByChatId`) nur mit Option `messenger_fetch_sender` (seit 0.49.0, Standard aus) | `get_messenger_threads` | `_fetch_messenger` (Cache = Poll-Intervall − 5 s, fail-open) | nicht live bestätigt |
| GET | `/ContactBook/GetContactBookByChatId?institutionId={siteId}&chatid={threadId}` | `institutionId`, `chatid` (aus der Thread-Liste) | `ContactBookModel`: `ChildName`, `ChildObjectId`, `Posts[]` (`Message`, `PublisherName`, `PublisherIsEmployee`, `PublishDate`, ggf. `IsLastMessage`) | **nur mit Option** `messenger_fetch_sender` (Standard aus), höchstens einmal je neuer Nachricht (Cache je Chat-Id + Zeitstempel); kann serverseitig als gelesen markieren; Pfad und Chat-Id erscheinen im Log nur als `?<redacted>` | `get_messenger_thread` | `_fetch_messenger_senders` (fail-open, kein erneuter Versuch für dieselbe Nachricht) | nicht live bestätigt |
| GET | `/users/bagdecount/{parentId}?childIds={id}&childIds={id}` | `childIds` wiederholt, im Pfadstring; ohne Kinder entfällt der Query | Objekt: `MessengerThreads[]` (`ChatId`, `UnreadMessagesCount`), `UnreadNemPostCount` | `{parentId}` = Eltern-Id aus `/users/me` | `get_messenger_badges` | `_fetch_messenger` | nicht live bestätigt |
| GET | `/AbsenceList` | – | unbekannt (App: `DynamicListAPIStructure{title, desc, sectionItems.items[], createForm, createOptions[], sort}`) | Struktur-Probe, gleiche `BASE_URL` wie alle Aufrufe (ob die App `${BaseUrl}` oder den `${RestAPI}`-Host nutzt, ist offen); nur lesend, keine Entity | `get_absence_list` | `_fetch_absence_list` (Cache 6 h, Negativ-Cache 10 min bis 6 h, fail-open) | nicht live bestätigt |
| GET | `/users/{childId}/holidayperiods` | – | `HolidayPeriod[]`: `Id`, `Name`, `HolidayStart`, `HolidayEnd`, `Deadline`, `ShowFrom`, `IsComplete` | | `get_holiday_periods` | `_fetch_holidays` | App-Analyse |
| GET | `/users/{childId}/vacationperiods` | – | `VacationPeriodWrapper[]`: `ChildId`, `VacationPeriods[]` (`VacationPeriodId`, `VacationPeriodName`, `Days[]` mit `DayId`, `InstitutionId`, `date`) | kein Start/Ende, `holidays.py` nimmt ersten und letzten Tag aus `Days` | `get_vacation_periods` | `_fetch_holidays` | App-Analyse |
| GET | `/users/{childId}/schedule` | – | `Schedule`: u. a. `RecurringAttendance{FromDate, Weeks[]{SortOrder, Days[]{DayOfWeek, Arrives, Departs, ProxyId, Alternate, Comment}}}`, `PickupPersonList` | nur `DayOfWeek`/`Arrives`/`Departs` werden gelesen; `Alternate` wird seit 0.48.0 im Debug-Log geschwärzt | `get_care_schedule` (fail-open, `None` + DEBUG `CareSchedule fetch failed (…)`) | `_maybe_fetch_care_schedule` → `_fetch_care_schedule` (je Kind, nur bei aktiviertem Sensor seit 0.49.4, Cache 6 h, Negativ-Cache 10 min bis 6 h) | nicht live bestätigt |
| GET | `/institutions/{institutionId}/openinghours` | – | ein Objekt mit `MondayOpen`/`MondayClose` … `SundayOpen`/`SundayClose` (Zeit-Strings) | | `get_opening_hours` | `_fetch_opening_hours` | App-Analyse |
| GET | `/users/{parentId}/GetPickupPersons` | – | `PickupPerson[]`: `id`, `name`, `ProfileImageId` | kontoweit; nur `name` und `id` werden benutzt, nie angezeigt (`id`) bzw. nur der Name | `get_pickup_persons` | `_fetch_pickup_persons` | App-Analyse |
| GET | `/users/{childId}/absence?type=Illness\|DayOff` | `type` im Pfadstring | `Id`, `Type`, `Cause`, `Comment`, `Duration`, `FirstAbsentDay`, `LastAbsentDay`, `ReturningDate`, `UserId` | einzige Quelle für `Cause` und `Comment` einer Abwesenheit (das Kalender-Item hat beides nicht) | `get_absence_history` | `async_fetch_absence_history` ← `LkosKitaCalendar._with_absence_details` | App-Analyse |
| GET | `/absence/{id}` | – | **live: HTTP 405** („does not support http method GET“), der Pfad kennt nur PUT/DELETE | wird seit 0.41.1 nicht mehr aufgerufen (der Fallback aus 0.41.0 wurde entfernt) | – | – | live widerlegt |

Kalender-Items, die die Integration auswertet:

| `ItemType` | Verwendung | Felder (Auswahl) | Status |
|---|---|---|---|
| `MealPlan`, `Diary` | Id-Suche für Detail-Abruf (`find_calendar_item_id`) | `Id` | live |
| `SleepRegistration`, `HealthStatus` | Tagesjournal (`extract_journal_events`), kein Detail-Abruf nötig | `SleepStatus`, `UnknownWakeupTime`; `StatusType`, `Quality`, `TypeSpecificInformation`, `Comment`, `TimeOfStatus` (Uhrzeit ohne Datum), `ChildId`, `StartDate`, `EndDate` | `HealthStatus` live, `SleepRegistration` nie live gesehen |
| `Absence` | Kalender-Event | `AbsenceType` (`DayOff`, `Illness`), `AbsenceTypeId`, `StartDate`, `EndDate`, `Recipients`, `Id`, `ItemSubType`; `Cause`/`Comment` nur nach Merge aus der Historie | live |
| `InstitutionHoliday` | Kalender-Event | `AdditionalInformation` | live (Titel „Winterferien“ etc. laut Docstring `flatten_calendar_items`) |
| `Activity`, `Invitation`, `Playdate`, `ParentDialog` | Kalender-Event | `Title`, `ContentHtml`, `HostChildName`, `InviteeChildrenNames` | App-Analyse |

Alle weiteren `ItemType`-Werte (`DailyMessage`, `CheckinStatus`,
`SectionHeader`, `WorkHours`, `Generic`, `Unknown`) werden ignoriert.

### 4.3 Schreibende Aufrufe (nur Dry-Run)

Die Integration sendet **keinen** schreibenden Aufruf. `build_request_preview`
baut Methode, URL, Header, Query und Body zusammen, ohne die Session zu
benutzen. Die Vorschau erscheint als persistente Benachrichtigung; der
Session-Token wird dort geschwärzt (`services._redact_headers`).

| Methode | Pfad | Body | Client-Methode | Aufrufer | Status |
|---|---|---|---|---|---|
| POST | `/users/{childId}/absence` | `Type` (`Illness`\|`DayOff`), `UserId` (= Kind-Id), `FirstAbsentDay`, `LastAbsentDay` (`yyyy-MM-ddT00:00:00`), `Comment` (leer als `""`), `Cause` (nur bei `Illness`, sonst weggelassen; englischer App-Wert über `KRANKMELDUNG_CAUSE_API`, z. B. `Common cold`); kein `AbsenceTypeId`/`Recipients` | `build_request_preview` | `services._async_perform_krankmeldung_dry_run` ← Service `krankmeldung_dry_run`, `LkosKitaKrankmeldungDryRunButton.async_press` | Dry-Run (DTO `AbsenceData` aus App-Code, nicht live bestätigt; Recon `lkos-kita-pickup-sick-details-recon.md`) |
| POST | `/users/{childId}/schedule/overrides` | `Id` (0), `Type` (`Pickup`), `DayOfTheWeek` (konstant 0 wie in der App), `Arrive`, `Leave` (`yyyy-MM-ddTHH:MM:00`, nur wenn gesetzt), `ProxyId` (immer Zahl, 0 ohne Auswahl), `Alternate` (nur bei Freitext), `Comment` (leer als `""`); Nullfelder werden weggelassen, kein `BusName`, kein Namensfeld | `build_request_preview` | `services._async_perform_abholung_dry_run` ← Service `abholung_dry_run`, `LkosKitaAbholungDryRunButton.async_press` | Dry-Run auf dem Altpfad der App, Server-Akzeptanz unbestätigt, nicht live bestätigt |
| POST | `/users/{childId}/dailymessages` | `Message` (Text, nicht leer, höchstens 500 Zeichen als Schutzgrenze der Integration, kein App-Limit), `UserId` (= Kind-Id), `Date` (`yyyy-MM-ddT00:00:00`, lokaler Tag ohne Zone; App-Code) | `build_request_preview` | `services._async_perform_checkin_message_dry_run` ← Service `send_checkin_message`, `LkosKitaCheckinMessageButton.async_press` | Dry-Run, nicht live bestätigt (Recon `docs/recon/lkos-kita-checkin-messenger-details-recon.md`); Antwort und Serverlimit offen; Löschen wäre ein POST mit leerem `Message` (nicht umgesetzt); vermutlich ersetzt ein erneuter POST den Eintrag je Kind und Tag |

Offen für einen echten Versand:

- Die aktuelle App nutzt für Abholung laut Recon ein serverdefiniertes
  Formular (`GET users/{child}/schedule/attendanceForm?actionType=Override`,
  danach Multipart-`POST users/schedule/saveAttendanceForm`), dessen
  Feldnamen unbekannt sind. Der Body oben entspricht der älteren API-Form
  (Altpfad der App, Server-Akzeptanz unbestätigt). Ein HAR-Mitschnitt der App
  ist Voraussetzung (`recon/lkos-kita-pickup-sick-details-recon.md`).
- Abholungs-Body (Kennzeichnung auch in der Benachrichtigung): `DayOfTheWeek`
  ist wie in der App konstant 0 (die frühere Annahme „Sonntag = 0“ war
  unbelegt und entfällt), Datum nur in `Arrive`/`Leave`.
- Für die Krankmeldung sind Auth-Transport (Cookie oder Header) und die
  Antwortform (neue Abwesenheits-Id) nicht durch einen Mitschnitt belegt.

## 5. Antwortformen und Datumswerte

**Kalender-Wrapper.** `GET /calendar/calendaritems/{start}/{end}` liefert keine
flache Item-Liste. Live bestätigt sind zwei Formen: je Tag ein Wrapper
`{"Day": "2026-12-09T00:00:00", "CalendarItems": [...], "DayIcon": ...}`
(Einzelwoche) und, bei Bereichen über mehr als eine Woche, Wochen-Wrapper
`{"WeekStart": ..., "Days": [ {Day-Wrapper}, ... ]}`.
`flatten_calendar_items` läuft rekursiv und sammelt jedes Dict mit
`ItemType`/`itemType`. Eine flache Liste und jede künftige Verschachtelung
funktionieren damit ebenfalls; Nicht-Listen ergeben `[]`.

**Zeitzonenlose Datumswerte.** Die API liefert Datums-/Zeitwerte ohne
Zeitzone (`"2026-12-23T00:00:00"`). Die Integration deutet sie als lokale
Home-Assistant-Zeit und hängt `dt_util.DEFAULT_TIME_ZONE` an (ersetzen, nicht
verschieben): `calendar._parse_dt`, `common.parse_dt`. Werte mit `Z` werden als
UTC gelesen. `TimeOfStatus` im Tagesjournal ist nur eine Uhrzeit ohne Datum.
Das Datum der Abfrage (`today`) bildet der Coordinator mit `dt_util.now().date()` (HA-Zeitzone, `_ha_today_iso()`)
(Zeitzone des Prozesses), das Kalender-Fenster aus HA-Datetimes
(`start_date.date().isoformat()`). Siehe [variables.md](variables.md#datums--und-zeitzonenkonventionen).

**Schreibweisen.** Viele Felder werden zusätzlich in anderer Schreibweise
geprüft (`ItemType`/`itemType`, `Id`/`id`, …); die Doku nennt die
Hauptschreibweise aus der App-Analyse.

## 6. Aufrufe pro Poll-Zyklus

Ein Poll (`LkosKitaCoordinator._async_update_data`, Standard alle 15 Minuten,
einstellbar 5 bis 240 Minuten) setzt der Reihe nach ab:

1. `POST /auth/logon`, falls noch kein Token vorhanden ist; `GET /users/me`
   (nur beim ersten Mal, für die Eltern-Id) und bei Bedarf Kinder-Auflösung
   (`_ensure_children`, einmalig solange Kinder bekannt sind).
2. `GET /calendar/calendaritems/{heute}/{heute}`; falls Items vorhanden:
   `mealplan` und `diary`.
3. `GET /mailsunread`, danach `GET /mails` (`_fetch_mailbox`, höchstens einmal pro Poll-Intervall, fail-open).
   Danach `GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups` und `GET /users/bagdecount/{parentId}` (`_fetch_messenger`, ebenso Cache = Poll-Intervall − 5 s, fail-open, nach Fehler 10 Minuten Pause).
4. `GET /users/me` (aktueller `Child.State`).
5. Je Kind: `dailymessages`; `attendanceWeeks` (nur mit Einrichtungs-Id);
   `bulletin`; `holidayperiods` und `vacationperiods` (Cache 1 Stunde);
   `openinghours` (Cache 1 Stunde, nur mit Einrichtungs-Id); einmal je Poll
   `GetPickupPersons` (Cache 1 Stunde, kontoweit).
6. Nicht im Poll: Kalender-Bereichsabrufe (nur bei Anfragen an die
   `calendar`-Entität) und `absence?type=…` (nur wenn das Fenster eine
   Abwesenheit enthält; Cache 15 Minuten) sowie `absence/{id}` (nur für
   Abwesenheiten ohne Grund/Kommentar, höchstens 10 Abrufe je Kalenderanfrage,
   Cache 6 Stunden, Fehler 10 Minuten).

Cache-Details: [variables.md](variables.md#cache-und-fail-open-regeln).

## 7. In der App vorhanden, hier nicht genutzt

Aus der Recon bekannt, nicht angebunden (kein Code in `api.py`):

| Methode | Pfad | Zweck |
|---|---|---|
| POST | `/users/{childId}/nemtjekind/checkin` und `/checkout` (Query `institutionid`) | Ein- und Auschecken, ohne Body |
| GET | `/users/{childId}/status` | Anwesenheitsstatus |
| GET | `/users/{id}/schedule`, `/schedule/overrides`, `/schedule/weeks` | Betreuungsplan |
| POST | `/users/schedule/updateAttendanceForm`, `/cancelAttendance` | Anwesenheit ändern oder stornieren |
| GET/POST | `/mails`, `/users/{id}/notification` | Mails und Benachrichtigungen |
| GET | `/users/{id}/gallery` und Media-Endpunkte | Galerie (bewusst ausgeklammert) |

Vollständige Endpunktliste: `../recon/lkos-kita-api-recon-decompiled.md`;
Lücken: `../recon/lkos-kita-apk-gaps-recon.md`.
