# API-Aufrufe der Integration

Übersicht aller HTTP-Aufrufe, die `lkos_kita` gegen die App-API der
LK-Osnabrück-Kita-App (Assemble/Nembørn) macht oder als Dry-Run vorbereitet.
Quelle ist `custom_components/lkos_kita/api.py`; die Herleitung steht in
`docs/recon/`. Die API ist inoffiziell und per Reverse-Engineering ermittelt,
sie kann sich jederzeit ändern.

- Basis-URL: `https://apilkos.nemborn.com`
- Daten sind JSON, Antworten können mit einem UTF-8-BOM beginnen
  (der Client entfernt ihn).
- Datums- und Zeitwerte kommen **ohne Zeitzone**; die Integration
  interpretiert sie als lokale HA-Zeit.
- Zugangsdaten, Tokens und Kinddaten gehören nie in Logs oder Berichte.
  Der Client schwärzt sensible Felder in seinen Debug-Logs.

Ausführliche Referenz je Endpunkt (Query, Body, Antwortfelder, Fehlercodes,
Client-Methode, Aufrufer, Auth-Abfolge): [reference/api.md](reference/api.md).
Weitere Entwicklerdokumentation: [reference/README.md](reference/README.md).

Statuslegende:

| Status | Bedeutung |
|---|---|
| live | Aufruf wurde gegen die echte API beobachtet |
| App-Analyse | Pfad und Felder aus dem APK-Code abgeleitet, nicht live bestätigt |
| Dry-Run | wird nur vorbereitet und angezeigt, nie gesendet |

## 1. Anmeldung und Instanz

| Methode | Pfad | Zweck | Status |
|---|---|---|---|
| POST | `/auth/logon` | Login mit Benutzername, Passwort und `InstanceGuid`; löst den 2FA-Schritt aus, wenn die Instanz nicht vertraut ist | live |
| POST | `/auth/challengev2` | Einmalcode per SMS oder E-Mail anfordern | live |
| PUT | `/auth/challenge` | Einmalcode einreichen, Antwort enthält `SessionToken` | live |
| POST | `/apps/instances` | neue Geräte-Instanz registrieren | App-Analyse |
| POST | `/users/{userId}/apps/approvals` | Instanz freigeben (Name „Home Assistant“) | App-Analyse |
| GET | `/users/me` | Konto, Kinder, Einrichtungen, aktueller Status (`Child.State`) | live |

Jeder Request trägt den Header `Assemble-Metadata` (Plattform, App-Version,
Token). Der Sitzungstoken wird zusätzlich als Cookie und als
`X-SessionToken` gesendet; welcher Weg der Server wirklich verlangt, ist
nicht abschließend geklärt (siehe Modul-Docstring in `api.py`).

## 2. Lesende Abrufe

| Methode | Pfad | Zweck | Status |
|---|---|---|---|
| GET | `/calendar/calendaritems/{start}/{end}` | Kalender: Abwesenheit, Ferien, Essensplan, Tagesjournal u. a. | live |
| GET | `/calendar/details/{itemId}/mealplan` | Essensplan eines Tages | live |
| GET | `/calendar/details/{itemId}/diary` | Tagesjournal eines Tages | live |
| GET | `/users/{childId}/dailymessages` | Tagesmitteilungen | live |
| GET | `/users/{childId}/schedule/attendanceWeeks/{institutionId}` | Anwesenheit der Woche | App-Analyse |
| GET | `/mailsunread` | Zähler ungelesener Mails | App-Analyse |
| GET | `/mails` | interne Mails (Liste), nur lesend; Struktur **nicht live bestätigt** (Felder defensiv gelesen) | App-Analyse |
| GET | `/users/{parentId}/bulletin?skip=&take=[&limitToUser={childId}]` | Bulletin-Feed | App-Analyse |
| GET | `/ContactBook/GetLatestMessagesForProxyChildrenAndGroups` | Messenger: Thread-Liste mit letzter Nachricht (kontoweit, kein Query); Struktur **nicht live bestätigt** | App-Analyse |
| GET | `/ContactBook/GetContactBookByChatId?institutionId=…&chatid=…` | Messenger-Verlauf (0.49.0): nur mit Option „Messenger-Absender abrufen“ (Standard aus), höchstens einmal je neuer Nachricht; liefert Absender (`PublisherName`) und `PublisherIsEmployee` für „Messenger letzte Nachricht“; **kann als gelesen markieren**, Chat-Id wird im Log geschwärzt; **nicht live bestätigt** | App-Analyse |
| GET | `/users/bagdecount/{parentId}?childIds={id}&childIds={id}` | Messenger: Ungelesen-Zähler (`MessengerThreads[].UnreadMessagesCount`); Pfad heißt wirklich „bagde“, `childIds` wiederholter Parameter; **nicht live bestätigt** | App-Analyse |
| GET | `/AbsenceList` | Struktur-Probe (0.44.0) des neuen, serverdefinierten Abwesenheitssystems (`role_has_absence`), gleiche Basis-URL wie die übrige API; nur lesend, fail-open, Cache 6 h, Log nur Struktur (`AbsenceList structure: …`), keine Entity; **nicht live bestätigt**, Basis (BaseUrl vs. `${RestAPI}`) offen | App-Analyse |
| GET | `/users/{childId}/schedule` | Betreuungsplan (0.48.0): `RecurringAttendance.Weeks[].Days[]` mit `DayOfWeek`, `Arrives`, `Departs`; nur lesend, fail-open, seit 0.49.4 nur bei aktiviertem Sensor des Kindes (standardmäßig deaktiviert), Cache 6 h, Negativ-Cache 10 min bis 6 h, Struktur-Log einmal je Kind (`CareSchedule structure: …`); **nicht live bestätigt** (Quelle `docs/recon/lkos-kita-pickup-recon.md`, `VolleyFeedHandles.getSchedule`) | App-Analyse |
| GET | `/users/{childId}/holidayperiods` | Ferien der Einrichtung | App-Analyse |
| GET | `/users/{childId}/vacationperiods` | Urlaubszeiten | App-Analyse |
| GET | `/institutions/{institutionId}/openinghours` | Öffnungszeiten | App-Analyse |
| GET | `/users/{parentId}/GetPickupPersons` | hinterlegte Abholpersonen (kontoweit; Liste von `{Id, Name, ProfileImageId}`) | live |
| GET | `/users/{childId}/absence?type=Illness\|DayOff` | Abwesenheits-Historie mit Grund und Kommentar | App-Analyse |
| GET | `/absence/{id}` | live: 405, nur PUT/DELETE – wird nicht aufgerufen (Fallback aus 0.41.0 in 0.41.1 entfernt) | live widerlegt |

`{parentId}` ist die Id des angemeldeten Elternkontos aus `/users/me`,
`{childId}` die Id des Kindes.

Hinweise zu den Antworten:

- Der Kalender liefert je Tag einen Wrapper mit `CalendarItems`; die
  Integration entpackt das rekursiv (`flatten_calendar_items`).
- Das Absence-Item im Kalender enthält **keinen** Grund und keinen Kommentar.
  Beides kommt nur aus der Absence-Historie und wird dem Kalender-Eintrag
  über die Id oder, ersatzweise, über Typ, Datum und Kind zugeordnet.
- `Child.State` entspricht dem Enum `StatusType`: `Unknown`, `CheckedIn`,
  `CheckedOut`, `CheckedOutTrip`, `Sleeping`, `Vacationing`, `Sick`.
  Live beobachtet wurde bisher nur `CheckedIn`.

## 3. Schreibende Aufrufe (nur Dry-Run)

Es wird **nichts** an die API gesendet. Der Client baut die Anfrage mit
`build_request_preview` und zeigt sie als persistente Benachrichtigung
(„DRY RUN“ im Titel).

| Methode | Pfad | Körper | Auslöser |
|---|---|---|---|
| POST | `/users/{childId}/absence` | `Type` (`Illness`\|`DayOff`), `UserId`, `FirstAbsentDay`, `LastAbsentDay`, `Comment` (leer als `""`), `Cause` (nur bei `Illness`, englischer App-Wert aus fester Zuordnung der 16 deutschen Optionen, z. B. `Common cold`); kein `AbsenceTypeId`, kein `Recipients` (App-Code, nicht live bestätigt) | Button „Abwesenheit melden“, Service `lkos_kita.krankmeldung_dry_run` |
| POST | `/users/{childId}/schedule/overrides` | `Id` (0), `Type` (`Pickup`), `DayOfTheWeek` (konstant 0 wie in der App), `Arrive`, `Leave` (nur wenn gesetzt; der Service nimmt seit 0.46.0 auch `HH:MM:SS` aus dem time-Selector, Sekunden werden verworfen), `ProxyId` (0 ohne Auswahl), `Alternate` (nur bei Freitext), `Comment` (leer als `""`); Altpfad der App, Server-Akzeptanz unbestätigt | Button „Abholung melden“, Service `lkos_kita.abholung_dry_run` |
| POST | `/users/{childId}/dailymessages` | `Message`, `UserId` (= Kind-Id), `Date` (`yyyy-MM-ddT00:00:00`, lokaler Tag ohne Zone; App-Code). 500 Zeichen sind nur eine Schutzgrenze der Integration, kein App-Limit. Löschen wäre ein POST mit leerem `Message` (nicht umgesetzt) | Button „Check-in Nachricht melden“, Service `lkos_kita.send_checkin_message` (Dry-Run, nicht live bestätigt, aus der App-Analyse abgeleitet) |

Offen für den echten Versand: Die aktuelle App nutzt für Abholung ein
serverdefiniertes Formular (`GET users/{child}/schedule/attendanceForm`,
dann Multipart-`POST users/schedule/saveAttendanceForm`), dessen Feldnamen
unbekannt sind. Für einen echten Versand ist ein HAR-Mitschnitt der App
nötig. Der Abholungs-Dry-Run nutzt den Altpfad `POST users/{child}/schedule/overrides`
(Body laut App-Code, Server-Akzeptanz unbestätigt); es gibt kein Namensfeld,
der Name der Abholperson erscheint nur in der Vorschau.

## 4. In der App vorhanden, hier nicht genutzt

Aus der Recon bekannt, aber nicht angebunden:

| Methode | Pfad | Zweck |
|---|---|---|
| POST | `/users/{childId}/nemtjekind/checkin` und `/checkout` (Query `institutionid`) | Ein- und Auschecken, ohne Körper |
| GET | `/users/{childId}/status` | Anwesenheitsstatus (`StatusType`) |
| GET | `/users/{id}/schedule/overrides`, `/schedule/weeks` | Betreuungsplan-Teile (`/schedule` selbst seit 0.48.0 angebunden) |
| POST | `/users/schedule/updateAttendanceForm`, `/cancelAttendance` | Anwesenheit ändern oder stornieren |
| GET/POST | `/mails`, `/users/{id}/notification` | Mails und Benachrichtigungen |
| GET | `/users/{id}/gallery` und Media-Endpunkte | Galerie (bewusst ausgeklammert) |

Die vollständige Endpunktliste steht in
`docs/recon/lkos-kita-api-recon-decompiled.md`, die Lücken-Analyse in
`docs/recon/lkos-kita-apk-gaps-recon.md` und
`docs/recon/lkos-kita-pickup-recon.md`.

## 5. Pflege

Neue Aufrufe in `api.py` bitte hier in der passenden Tabelle ergänzen,
mit Status (live, App-Analyse oder Dry-Run).
