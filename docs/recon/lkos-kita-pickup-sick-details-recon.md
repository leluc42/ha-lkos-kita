# LK Osnabrueck Kita: Abholung melden und Krankmeldung - Details (statische APK-Analyse)

Quelle: APK 3.3.2002 (`dk.assemble.lkos.parent`), androguard auf dem Dex-Bytecode, rein lesend, keine Requests, keine Anmeldung.
Kennzeichnung: **[CODE]** = direkt im Bytecode belegt, **[ABGELEITET]** = zwingende Schlussfolgerung aus Code, **[OFFEN]** = aus der APK nicht ermittelbar (Live-Mitschnitt/HAR noetig).
Vorgaenger: `lkos-kita-pickup-recon.md`, `lkos-kita-apk-gaps-recon.md`, `lkos-kita-api-recon-decompiled.md`.
Klassen ohne Praefix `Ldk/assemble/bnet/` gekuerzt; `VFH` = `api/VolleyFeedHandles`. Keine echten Daten in dieser Datei; alle Beispielwerte sind erfunden.

## 0. Gemeinsame Serialisierung [CODE]

`VFH.postAbsence`, `putAbsence`, `postPickupOverride` serialisieren mit `GsonRequest.getGson()`:
- `GsonBuilder.setDateFormat("yyyy-MM-dd'T'HH:mm:ss")`: Datumswerte ohne Millisekunden und ohne Zeitzone, in der **Geraete-Zeitzone** (lokale Wandzeit).
- Standard-Gson: Felder heissen exakt wie die Java-Felder (PascalCase, kein `@SerializedName` in den DTOs gefunden), `null`-Felder werden **weggelassen**, primitive `int`-Felder werden **immer** gesendet (auch 0), Enums als Namensstring.
- Nach `toJson` wird ein `org.json.JSONObject` gebaut und per `postJsonRequest`/`putJsonRequest` gesendet (JSON-Objekt, kein Array).

## 1. Abholung melden

### 1.1 Zwei Wege in der App

| Weg | Pfad | Body | Status |
|---|---|---|---|
| Aktuell (Menue Anwesenheit, `PickupFragment`) | `GET /users/{child}/schedule/attendanceForm?institutionId=..&date=yyyy-MM-dd'T'HH:mm:ss&actionType={Book\|DeleteBooking\|DeleteOverride\|Override}`, dann `POST /users/schedule/saveAttendanceForm` (Neu) bzw. `/users/schedule/updateAttendanceForm` (Aendern) | Multipart, Felder serverdefiniert (`GenericFormField.multiPartKey`) | [CODE] Pfade; **[OFFEN]** Feldnamen und Antwort (kein fester Body in der APK) |
| Legacy (`PickupSingleDayCreateActivity`) | `POST /users/{child}/schedule/overrides` | JSON `PickupOverride` (1.2) | [CODE]; Aufrufer `PickupSingleDayCreateActivity$1.onMenuRightClick`, die Activity hat keinen externen Aufrufer: **[ABGELEITET] vermutlich nicht mehr erreichbar**, ob der Server den Pfad noch annimmt ist **[OFFEN]** |
| Abbrechen | `POST /users/schedule/cancelAttendance` | JSON `{date, childId, action}` | [CODE] |
| Loeschen Legacy | `DELETE /users/{child}/schedule/overrides/{overrideId}` | - | [CODE] |

Es gibt keinen `/pickups`-Endpunkt und keine eigene Abholungs-Funktion ausserhalb von `schedule/*` [CODE: keine const-string-Treffer].

### 1.2 Legacy-Body `PickupOverride` (`area/attendance/old/dataobjects/PickupOverride`) [CODE]

| JSON-Feld | Java-Typ | Wert beim Aufbau durch die App (`PickupSingleDayCreateActivity.getPickupOverride`) |
|---|---|---|
| `Id` | int | nie gesetzt: **immer `0` gesendet** (primitiv) |
| `Type` | `ScheduleDays$PickupType` | aus `ScheduleDays.Type` des Tagesdialogs; Enum-Namen: `None, Pickup, Bus, CanLeaveBy, MustLeaveBy, AfternoonActivity` |
| `DayOfTheWeek` | int | **nie gesetzt: immer `0` gesendet.** Keine Zaehlung (Sonntag/Montag) im Client feststellbar; Tagesbezug traegt `Arrive`/`Leave` |
| `Arrive` | Date | `PickupDay.getDate()` + Zeit aus `timeArrive` (`DateUtil.addTimestamp`), Format `yyyy-MM-ddTHH:mm:ss` |
| `Leave` | Date | `PickupDay.getDate()` + Zeit aus `timeLeave`, gleiches Format |
| `ProxyId` | int | `ScheduleDays.ProxyId` (Abholperson aus `PickupPerson.Id`); primitiv, also immer gesendet (0 = keine) |
| `BusName` | String | im Einzeltag-Dialog **nie gesetzt**, wird weggelassen |
| `Alternate` | String | Freitext-Abholperson (`ScheduleDays.Alternate`) |
| `Comment` | String | Kommentar (`ScheduleDays.Comment`) |

Antwortmodell: `PickupOverride` (Klasse als Antwort-Typ von `postJsonRequest`), liefert vermutlich `Id` [ABGELEITET]; Inhalt [OFFEN].
Abholperson: nur `ProxyId` (int, aus `GET /users/{child}/schedule/pickuppersons/{institutionId}` -> `Proxies[]` bzw. `GetPickupPersons`) oder Freitext `Alternate`; kein Namensfeld im Body [CODE].
Wochenplan-Tage (`ScheduleDays`) benutzen dagegen `DayOfWeek` als **String** (`PickupCreateRollingDay` formatiert mit `"EEEE"`, Locale abhaengig) [CODE]; Serverwerte [OFFEN].

### 1.3 Aktueller Weg (Formular) [CODE]
- Datum im GET: `yyyy-MM-dd'T'HH:mm:ss` (`PickupFragment.navigateToForm`).
- Absenden: `GenericFormViewModel.postGenericForm` -> Multipart, `key = multiPartKey`, Datumsfelder `yyyy-MM-dd'T'HH:mm:ss`. Feldnamen, Pflichtfelder, Antwort: **[OFFEN]** (nur per GET `attendanceForm` mit Login oder HAR).

## 2. Krankmeldung / Abwesenheit

### 2.1 Zwei Abwesenheits-Systeme in der App [CODE]
| System | Menue / Flag | Pfade |
|---|---|---|
| Legacy "Krank" und "Urlaub" | `ABSENCE_ILLNESS` (`role_has_illness`), `ABSENCE_VACATION` (`role_has_vacation`) | `POST /users/{child}/absence`, `PUT/DELETE /absence/{Id}`, `GET /users/{child}/absence?type=Illness\|DayOff`, `GET .../absence/GetFutureAbsenceExists/?type=..` |
| Neu, serverdefiniert | `ABSENCE` (`role_has_absence`, `BNetActivity.menuNavigation`) | `GET ${BaseUrl}/AbsenceList` -> `DynamicListFragment` (`DynamicListAPIStructure{title, desc, sectionItems.items[], createForm, createOptions[], sort}`), Anlegen/Aendern ueber `FormAPIModel{formPath, formRefreshPath, formSubmitPath}` aus der Serverantwort |

### 2.2 Body `AbsenceData` (`sharedmenu/dataobjects/AbsenceData`) [CODE]
Felder und Typen: `Cause` String, `Comment` String, `FirstAbsentDay` Date, `LastAbsentDay` Date, `Type` String, `UserId` int. **Es gibt kein `AbsenceTypeId` und kein `Recipients` im Body** (`AbsenceTypeId`/`Recipients` kommen nur aus Kalender-Lese-Items).

Aufbau durch die App:
| Feld | Krank (`MenuIllness.getIllnessData`) | Urlaub (`MenuVacation.getVacationData`) |
|---|---|---|
| `Type` | `"Illness"` | `"DayOff"` |
| `UserId` | `Child.id` je ausgewaehltem Kind (ein `AbsenceData` und damit **ein POST je Kind**, Pfad aus `UserId`) | wie links |
| `FirstAbsentDay` | `new Date()` = **jetzt mit Uhrzeit** | `startDate`-Picker |
| `LastAbsentDay` | `endDate`-Picker (via Calendar, Uhrzeit des Pickers [OFFEN]) | `endDate`-Picker |
| `Comment` | Freitext (auch leer `""`, nicht weggelassen) | Freitext |
| `Cause` | siehe 2.3 | nicht gesetzt (weggelassen) |

Format: `yyyy-MM-ddTHH:mm:ss`, keine Zeitzone, Geraete-Zeitzone (Wandzeit). Pflichtfelder: im Client nur Kind-Auswahl (sonst Toast); Server-Validierung [OFFEN].

### 2.3 Erlaubte `Cause`-Werte [CODE, wichtig]
`MenuIllness.getDefaultSymptomsString` sucht die im Spinner gewaehlte (lokalisierte) Auswahl in `R.array.illnesses` (0x7f030009, 16 Eintraege) und sendet den **Wert derselben Position aus den Root-/Default-Resources** (`getDefaultStrings`, `Locale.ROOT`), also den **englischen Default-Text, nicht den deutschen**. Ohne Auswahl wird `""` gesendet. Reihenfolge = Array-Reihenfolge:

| # | Gesendeter `Cause` (default/en) | Deutsche Anzeige |
|---|---|---|
| 1 | Diarrhea | Durchfall |
| 2 | Vomiting | Erbrechen |
| 3 | Diarrhea + vomit | Durchfall + Erbrechen |
| 4 | Impetigo | Eiterflechte |
| 5 | Common cold | Erkaeltung |
| 6 | Otitis | Mittelohrentzuendung |
| 7 | Asthmatic bronchitis | Asthmatische Bronchitis |
| 8 | Pneumonia | Lungenentzuendung |
| 9 | Asthma | Asthma |
| 10 | Laryngitis | Halsentzuendung |
| 11 | Fever with unknown cause | Fieber, unbekannte Ursache |
| 12 | Influenza | Grippe |
| 13 | Chickenpox | Windpocken |
| 14 | Other | Sonstiges |
| 15 | Covid-19 Quarantine | Covid-19 Quarantaene |
| 16 | Conjunctivitis | Augenentzuendung |

Ob der Server auch deutsche Werte akzeptiert [OFFEN]; die App sendet sie nie. Die Resource-Texte stammen aus `resources.arsc` (default und `de`).

### 2.4 PUT / DELETE / Antwort [CODE]
- Aendern: `PUT /absence/{Id}` (Id = `Illness.Id` aus der Historie), Body JSON `AbsenceData` (`Type`, `UserId`, `FirstAbsentDay`, `LastAbsentDay`, `Comment`, `Cause` aus `IllnessActivity.getIllnessData`, **keine `Id` im Body**). Antwort `JSONObject`, vom Aufrufer (`IllnessFragment$9`) nicht ausgewertet.
- Loeschen: `DELETE /absence/{Id}` ohne Body (`deleteJsonRequest(url, null, ..)`).
- `GET /absence/{Id}` existiert nicht (live 405).
- `POST`-Antwort: Antwort-Typ `AbsenceData` (`VFH$15`); ob eine `Id` zurueckkommt [OFFEN].

### 2.5 Warum `GET /users/{child}/absence?type=Illness` live `[]` liefert
- App-Aufruf (`VFH.getIllnessHistory`/`getVacationHistory`): exakt `GET {base}/users/{child}/absence?type=Illness` bzw. `?type=DayOff`, Antwort `Illness[]`; **keine weiteren Query-Parameter** (kein from/to, State, childId, Paging) [CODE]. Die Integration ruft dieselbe URL auf: Parameter sind nicht die Ursache.
- Die App filtert clientseitig zusaetzlich (`IllnessFragment.onRequestResponse`): nur Eintraege mit `LastAbsentDay` nach **gestern** werden angezeigt [CODE]. Die Historie ist also eine Liste aktueller/kuenftiger Legacy-Meldungen; vergangene Eintraege zeigt die App nicht. Ob der Server vergangene liefert [OFFEN].
- Wahrscheinlichste Ursache [ABGELEITET, nicht live bewiesen]: Die Kalender-`Absence`-Items (mit `AbsenceTypeId`, das die Legacy-Modelle nicht kennen) stammen aus dem **neuen System** (`/AbsenceList`, `role_has_absence`) oder wurden von der Kita erfasst; die Legacy-Liste enthaelt nur ueber `POST users/{child}/absence` angelegte Meldungen. Andere Listen-Quelle: `GET {base}/AbsenceList` (server-driven, Titel/Untertitel als `GenericText`, kein festes Cause/Comment-Modell, `items[].metadata` JSON-String mit `type`, `formPath`...) [CODE fuer Struktur, Inhalt/Zugriff [OFFEN]]. Ob LKOS `role_has_absence` aktiv hat, steht nicht im Client (serverseitig pro Kind) [OFFEN].
- Weiterer Kandidat zum Pruefen: `GET .../absence/GetFutureAbsenceExists/?type=Illness` (Boolean) als Gegenprobe, ob Legacy-Eintraege existieren.

## 3. Check-in / Check-out [CODE]
| Aktion | Methode | Pfad | Body | Antwort / Status |
|---|---|---|---|---|
| Check-in | POST | `{base}/users/{childId}/nemtjekind/checkin?institutionid={InstitutionId}` | keiner (`postNewJsonRequest(url, String.class, null, ..)`) | Antwort `String`, nicht ausgewertet; 2xx = Erfolg |
| Check-out | POST | `{base}/users/{childId}/nemtjekind/checkout?institutionid={InstitutionId}` | keiner | wie oben |
| Status | GET | `{base}/users/{childId}/status` | - | `{"Status": "<StatusType>"}` |
- Es gibt **keinen** Pfad `users/{id}/checkin` (nur `nemtjekind/checkin|checkout`). `childId` = Kind-Id, `institutionid` aus dem Kind (nicht Eltern-Id), Query-Name klein geschrieben.
- Auswahl der Aktion: Status `CheckedIn` -> checkout, sonst checkin (`CheckInFeedView`). Einziger Aufrufer.
- HTTP **551** (custom): Body `ChildReportModel{ReportId, ReportType (IncidentReport|InjuryReport), LokaliseKeyReportName, LokaliseKeyReportDescription}`; Check-in/out ist dann blockiert, bis ein Bericht per `POST {base}/nemtjekind/savesignature?userid=..&reportid=..` unterschrieben ist. Alle anderen Fehler: generischer Fehler-Toast. Nur dokumentiert, nicht umzusetzen.

## 4. Annahme der Integration vs. Befund

| Annahme (Dry-Run) | Befund | Status | Korrekturvorschlag |
|---|---|---|---|
| Abholung: `POST /users/{child}/schedule/overrides` | Pfad existiert (Legacy), aber Aufrufer-Activity ohne Einstieg; aktuelle App nutzt `attendanceForm` + `saveAttendanceForm` (Multipart) | **Offen** (Pfad belegt, Aktualitaet nein) | In Notification/README als Legacy kennzeichnen; echten Versand erst nach HAR von `attendanceForm` |
| `Type = "Pickup"` | `PickupType`-Enumname `Pickup` existiert; Gson sendet Enumnamen | **Bestaetigt** (Wert gueltig, Serverakzeptanz offen) | beibehalten |
| `DayOfTheWeek = (weekday+1)%7`, Sonntag=0 | App sendet nie einen Wert, immer `0` (primitiv, nie gesetzt); keine Zaehlung im Client | **Widerlegt** (als Begruendung), Sonntag=0 nicht belegt | `DayOfTheWeek: 0` konstant senden wie die App, Datum nur ueber `Arrive`/`Leave`; Annahme aus Notification streichen |
| `Arrive`/`Leave = yyyy-MM-ddTHH:MM:00` | App: Tagesdatum + gewaehlte Zeit, Gson `yyyy-MM-dd'T'HH:mm:ss`, Geraete-Zeitzone | **Bestaetigt** | beibehalten (HA-Zeitzone entspricht Geraete-Wandzeit) |
| Nur `Arrive`/`Leave` mit Zeit setzen, sonst `null` | `null` wird von Gson weggelassen, nicht als `null` gesendet | **Widerlegt** (Detail) | Null-Felder aus dem JSON entfernen statt `null` zu senden |
| `Id` fehlt im Body | App sendet `Id: 0` | **Widerlegt** (Detail) | `Id: 0` ergaenzen |
| `ProxyId` nur wenn Person gewaehlt (`null` sonst) | primitives int, immer gesendet, 0 ohne Auswahl | **Widerlegt** (Detail) | `ProxyId: 0` statt weglassen; Person -> `ProxyId` (Id aus GetPickupPersons) |
| `BusName: null`, `Alternate`, `Comment` | `BusName` nie gesetzt (weggelassen), `Alternate`/`Comment` PascalCase wie angenommen | **Bestaetigt** | `BusName` weglassen |
| Antwort/Pflichtfelder | nicht im Client | **Offen** | HAR |
| Krankmeldung: `POST /users/{child}/absence` | belegt (`VFH.postAbsence`), ein POST je Kind | **Bestaetigt** | beibehalten |
| Feldnamen `Type, UserId, FirstAbsentDay, LastAbsentDay, Comment, Cause` | exakt `AbsenceData`; **kein** `AbsenceTypeId`, **kein** `Recipients` | **Bestaetigt** | keine Zusatzfelder senden |
| `Cause` = deutsche Dropdown-Texte (`const.KRANKMELDUNG_CAUSE_OPTIONS`) | App sendet den **englischen Default-Text** (Tabelle 2.3) | **Widerlegt** | Wertliste auf die englischen Strings umstellen, deutsche Anzeige ueber Uebersetzung der Select-Optionen; Kommentar "jadx-verified German" in `const.py` korrigieren |
| `FirstAbsentDay`/`LastAbsentDay = ...T00:00:00` | Krank: `FirstAbsentDay` = jetzt mit Uhrzeit; Urlaub: Picker-Datum; Format stimmt | **Teilweise bestaetigt** | Format beibehalten; Uhrzeit-Pflicht [OFFEN], Mitternacht vermutlich akzeptiert |
| `Comment: null` wenn leer | App sendet bei Krank `""` (nicht weggelassen) | **Widerlegt** (Detail) | leeren String senden |
| `Cause` nur bei `Illness`, sonst null | bei DayOff nie gesetzt (weggelassen) | **Bestaetigt** | beibehalten, `null` weglassen |
| `GET /users/{child}/absence?type=Illness` liefert Cause/Comment fuer Kalendertage | Aufruf identisch zur App, keine Zusatzparameter; Liste = nur Legacy-Meldungen, App filtert `LastAbsentDay > gestern` | **Widerlegt** als Quelle fuer alle Kalender-Abwesenheiten | Probe `GET {base}/AbsenceList` (nur Strukturlog); Merge weiter fail-open |
| `PUT`/`DELETE /absence/{Id}` | belegt; PUT-Body `AbsenceData` ohne `Id` | **Bestaetigt** | - |
| Check-in/out: `POST nemtjekind/checkin|checkout?institutionid=` ohne Body | belegt, 551 = Berichtspflicht | **Bestaetigt** | nicht umsetzen |

## 5. Offen (nur per HAR/Live-Mitschnitt klaerbar)
1. Multipart-Felder, Pflichtfelder und Antwort von `saveAttendanceForm`/`updateAttendanceForm` (und Formular-GET `attendanceForm?actionType=Override`).
2. Ob `POST schedule/overrides` serverseitig noch akzeptiert wird.
3. Serverantwort von `POST/PUT /absence`; ob deutsche `Cause`-Werte akzeptiert werden; Uhrzeit-Anforderung an `LastAbsentDay`.
4. Inhalt von `GET /AbsenceList` und ob `role_has_absence` fuer LKOS aktiv ist (neues Abwesenheitssystem, vermutete Quelle der Kalender-Abwesenheiten mit `AbsenceTypeId`).
5. Ob die Legacy-Historie vergangene Eintraege liefert.
6. Beobachtung: Die vorhandenen Aussagen, die Cause-Liste sei "jadx-verified German", sind fuer die Anzeige korrekt, fuer den gesendeten Wert nicht.

Werkzeug: androguard-venv `/opt/data/cache/scratch/ag` (`ag_index.json`, `b.py` Bytecode je Methode, `s2.py` Instruktions-Regex ueber alle Dex, `res.py`/`res2.py` Array- und Stringaufloesung).
