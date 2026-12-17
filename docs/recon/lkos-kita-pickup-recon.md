# LK Osnabrueck Kita: Abholpersonen / Abholung / Anwesenheit (statische APK-Analyse)

Quelle: APK 3.3.2002 (`dk.assemble.lkos.parent`), androguard direkt auf dem Dex-Bytecode, rein lesend, keine Requests.
Kennzeichnung: **[CODE]** = direkt im Bytecode belegt, **[VERMUTET]** = Schlussfolgerung, **[OFFEN]** = nicht ermittelbar.
Basis-URL im Code: `https://apilkos.nemborn.com` (Platzhalter `${BaseUrl}` bzw. `%s`). Klassen unten ohne Praefix `Ldk/assemble/bnet/` gekuerzt, `NB` = `Lcom/assemble/nemborn_shared/`.

## 1. Endpunkte zu Abholung / Abholpersonen / Bus / Anwesenheit

| Methode | Pfad | Body-Klasse / Inhalt | Antwort | Fundort |
|---|---|---|---|---|
| GET | `/users/{ObjectId}/GetPickupPersons` | -  | `[{id, name, ProfileImageId}]` (`PicturePreferenceFragment$PickupPerson`) | `api/UrlHandler$RequestPath.PICKUP_PERSONS`, Aufruf `PicturePreferenceFragment.requestPickupPerson` (Einstellungen/Profilbild-Bereich) [CODE] |
| GET | `/users/{childId}/schedule/pickuppersons/{institutionId}` | - | `PickupOptionsContainer{Busses: PickupBus[], Proxies: PickupPerson[]}` | `VolleyFeedHandles.getPickupPersons` (Parameterreihenfolge Kind/Institution aus Format-String, Zuordnung der Ints [VERMUTET]) |
| GET | `/users/{childId}/schedule` | - | `Schedule` (siehe 2.) | `VolleyFeedHandles.getSchedule` [CODE] |
| GET | `/users/{childId}/schedule/expandedschedule/{institutionId}` | - | `Schedule` | `VolleyFeedHandles.getExpandedSchedule` [CODE] |
| GET | `/users/{childId}/schedule/attendanceWeeks/{institutionId}` | - | `AttendanceOverviewWeek[]` | bekannt, `getAttendanceOverviewWeeks` [CODE] |
| GET | `/users/{childId}/schedule/attendanceForm?institutionId=..&date=yyyy-MM-dd'T'HH:mm:ss&actionType={ActionType}` | - | serverdefiniertes `GenericForm` | `NB.NBUrlHandler$RequestPath.ATTENDANCE_CREATE_OVERRIDE`, `PickupFragment.navigateToForm` [CODE] |
| **POST** | `/users/schedule/saveAttendanceForm` | multipart, serverdefinierte Felder (siehe 3.) | [OFFEN] | `RequestPath.ATTENDANCE_CREATE_OVERRIDE_SUBMIT`, `GenericFormRepository.postGenericForm` -> `NBAPI.postGenericFormMultiPart` [CODE] |
| **POST** | `/users/schedule/updateAttendanceForm` | wie oben (multipart) | [OFFEN] | `RequestPath.ATTENDANCE_CREATE_OVERRIDE_UPDATE`, `postGenericFormUpdate` -> `postGenericFormMultiPartUpdate` [CODE] |
| **POST** | `/users/schedule/cancelAttendance` | JSON `{"date": "yyyy-MM-dd'T'HH:mm:ss", "childId": "<id als String>", "action": "<ActionType-Name>"}` | `JSONObject` | `VolleyFeedHandles.cancelAttendance` (von `PickupFragment.requestCancel`) [CODE] |
| **POST** | `/users/{childId}/schedule/overrides` | JSON von `PickupOverride` (Gson), siehe 2. | `PickupOverride` (liefert Id) | `VolleyFeedHandles.postPickupOverride`; einziger Aufrufer `PickupSingleDayCreateActivity$1.onMenuRightClick` [CODE] |
| **DELETE** | `/users/{childId}/schedule/overrides/{overrideId}` | - | - | `VolleyFeedHandles.deleteScheduleOverride`, Aufrufer `PickupAdapter.executeDeleteQueue` [CODE] |
| **POST** | `/users/{childId}/schedule/weeks` | JSON `PostPickupWeek{Title, Days: ScheduleDays[]}` | - | `postWeekPickupPlan`, Aufrufer `PickupCreateRollingActivity.postPickupWeek` [CODE] |
| **PUT** | `/users/{childId}/schedule/weeks/{weekId}` | `PostPickupWeek` [VERMUTET, Body nicht geprueft] | - | `VolleyFeedHandles.putRollingWeek`, kein Aufrufer per Pattern gefunden |
| **DELETE** | `/users/{childId}/schedule/weeks/{weekId}` | - | - | `deleteRollingWeek`, Aufrufer `PickupRollingAdapter.executeDeleteQueue` [CODE] |
| **PUT** | `/users/{childId}/schedule/weeks/order` | Liste der Wochen-IDs [VERMUTET] | - | `putWeekOrder`, Aufrufer `PickupRollingFragment.updateWeekOrder` [CODE] |

HTTP-Methode je Aufruf aus dem Methodennamen/Helper (`postJsonRequest`, `deleteJsonRequest`, `put*`) abgeleitet.

**Nicht gefunden:** Jeder Endpunkt zum Anlegen, Aendern oder Loeschen einer Abholperson selbst (kein POST/PUT/DELETE auf `GetPickupPersons` oder `schedule/pickuppersons`). Durchsuchte Begriffe: pickup, abhol, collect, deliver, authorized, bus, proxy in allen String-Konstanten (48.630 const-strings) und Klassennamen (19.441 Klassen).
`UserPinCodeType` enthaelt den Wert `PickUpPerson` (Pincode-Typ fuer Abholpersonen beim Check-in); ein Schreibpfad dazu wurde nicht untersucht [OFFEN].

## 2. Modellklassen (Felder)

| Klasse | Felder (Typ) | Anmerkung |
|---|---|---|
| `models/GenericPickup` | `Id` (int), `Name` (String) | Basisklasse [CODE] |
| `models/PickupPerson` | erbt `GenericPickup`, keine eigenen Felder | [CODE] |
| `models/PickupBus` | erbt `GenericPickup`, keine eigenen Felder | [CODE] |
| `models/PickupOptionsContainer` | `Busses` (PickupBus[]), `Proxies` (PickupPerson[]) | Auswahlmenge pro Kind/Institution [CODE] |
| `fragments/settings/PicturePreferenceFragment$PickupPerson` | `id` (int), `name` (String), `ProfileImageId` (int) | Antwort von GetPickupPersons (laut Skill-Doku mit Bild-ID) [CODE] |
| `models/PickupAfternoonActivities` | `profileImageId` (String) + weitere Felder von Basisklasse | Nachmittagsaktivitaet als Abholart |
| `area/attendance/old/dataobjects/PickupOverride` | `Id` int, `Type` PickupType, `DayOfTheWeek` int, `Arrive` Date, `Leave` Date, `ProxyId` int, `BusName` String, `Alternate` String, `Comment` String | **kein Datumsfeld**; Tagesbezug unklar [CODE]; Datum kommt evtl. ueber `Arrive`/`Leave` [VERMUTET] |
| `models/schedule/ScheduleDays` | `DayOfWeek` String, `Arrives` String, `Departs` String, `Type` PickupType, `NormalPickupType` PickupType, `ProxyId` int, `Alternate` String, `Comment` String, `ContractValues` ScheduleDays | Wochenplan-Tag |
| `ScheduleDays$PickupType` | `None, Pickup, Bus, CanLeaveBy, MustLeaveBy, AfternoonActivity` | Enum [CODE] |
| `models/schedule/Schedule` | `Id`, `UserId`, `Absences[]`, `AfternoonActivities[]`, `AllowChangingAfternoonActivities` (Boolean), `AttendanceOverrides[]` (`Id`, `Date`), `BusList` (PickupBus[]), `DaysClosed[]`, `OpeningDays[]`, `PickupPersonList` (PickupPerson[]), `RecurringAttendance` | Gueltigkeit pro Tag: `AttendanceOverrides[].Date`, `DaysClosed[].date` [CODE] |
| `models/schedule/ScheduleRecurringAttendance` | `Id`, `UserId`, `FromDate`, `Weeks` (ScheduleWeeks[]) | Dauerhafte Rotation ab `FromDate` [CODE] |
| `models/schedule/ScheduleWeeks` | `Id`, `Title`, `SortOrder`, `OldSortOrder`, `Days` (ScheduleDays[]) | [CODE] |
| `models/schedule/SchedulePeriod` | `Id`, `UserId`, `FromDate`, `ToDate`, `IsLocked`, `Weeks` | Zeitraum mit Sperre [CODE] |
| `area/attendance_v2/models/AttendanceOverviewDay` | `date`, `actions` (Action[]), `media`, `translationKey`, `translationReplacements` | [CODE] |
| `area/attendance_v2/models/Action` / `ActionType` | `type`, `lokaliseKey`, `color`, `mediaId`, `mediaSource`; `ActionType` = `Book, DeleteBooking, DeleteOverride, Override` | [CODE] |

## 3. saveAttendanceForm / updateAttendanceForm

- **Es gibt keine feste Request-Body-Klasse.** Das Formular ist serverdefiniert: `PickupFragment.navigateToForm(AttendanceOverviewDay, Action)` laedt per GET `attendanceForm?institutionId&date&actionType` ein `NB.components.form.models.GenericForm` (`fields: GenericFormField[]`, `submitAction`, `isSubmittable`) und zeigt es im `GenericFormFragment` (Model: `formPath`, `formPathSubmit`=saveAttendanceForm, `formPathUpdate`=updateAttendanceForm) [CODE].
- Absenden: `GenericFormViewModel.postGenericForm` baut eine `List<MultipartSection>` (`key`=`GenericFormField.multiPartKey`, `value`=Eingabewert, `mimeType`) und sendet sie als **Multipart-POST** (`NBAPI.postGenericFormMultiPart`) [CODE].
- `GenericFormField`: `fieldType`, `displayName`, `translationKey`, `defaultValue`, `dropDownValues` (`GenericFormPickerValue{key, value, translationKey, metadata}`), `isRequired`, `isReadOnly`, `multiPartKey`, `mimeType`, `metadata`, `shouldResubmit`, `validationPattern` [CODE].
- Feldtypen u.a. `InputDate`, `InputDropDown`, `InputDropDownMultiple`, `InputText`, `InputMultipleLineText`, `InputTrueFalse`, `ShowAvatar` [CODE]. Datumswerte werden als `yyyy-MM-dd'T'HH:mm:ss` formatiert (`GenericFormViewModel.getTextHintDateModel`, `GenericFormFragment.onDateSet`) [CODE].
- **Ob und welche Felder dort eine Abholperson, einen Bus, eine Abholzeit oder Freitext enthalten, steht NICHT im Client.** Die konkreten `multiPartKey`-Namen liefert der Server in der Antwort des `attendanceForm`-GET. Das Alt-Modell (`PickupOverride`) kennt `ProxyId`, `BusName`, `Arrive`/`Leave`, `Alternate` (Freitext), `Comment`; es ist **[VERMUTET]**, dass der Server das neue Formular daran anlehnt. Zum Klaeren waere ein HAR-Mitschnitt oder ein GET-Aufruf von `attendanceForm` mit echtem Login noetig (hier ausgeschlossen).
- UI-Zusammenbau Alt-Dialog (`area/attendance/old/other/PickupSingleDayCreateActivity.getPickupOverride`, nur Bytecode-Setter): `Type`<-`typeSpinner`, `ProxyId`<-`pickerupper`-Spinner (PickupPerson-Liste `mPickuppers`), `BusName`<-`busAdapter`-Spinner (`mPickupBusses`), `Alternate`<-EditText `alternate`, `Comment`<-EditText `comment`, `Arrive`/`Leave`<-`timeArrive`/`timeLeave` (`CustomTimePickerButton`). Diese Activity hat im Bytecode **keinen externen Aufrufer** (Legacy, vermutlich nicht mehr erreichbar) [CODE fuer fehlenden Aufrufer, Schlussfolgerung VERMUTET].
- Wochenplan-Dialog (Rotation): `PickupCreateRollingDay` mit denselben Feldern (`pickerupper`, `busAdapter`, `alternate`, `comment`, `timeArrive`, `timeLeave`, `typeSpinner`) [CODE].
- Tagesliste: `PickupDayItemViewNew` zeigt `mPickupPerson` und `mPickupTime` pro Tag [CODE].

## 4. Feature-Flags / Rollen

| Flag (`ConfigUtils$CustomerFeatureType`) | Wirkung | Status LKOS |
|---|---|---|
| `role_has_checkin_out` (`CHECKIN_OUT`) | Menuepunkt `ATTENDANCE` (Ziel `PickupFragment`) in `MoreMenuManager$MenuItemType` | aktiv (laut Hauptrecon) |
| `role_has_attendance_rolling_week` (`ROLLING_WEEK`) | `PickupFragment.setupView` zeigt Button `ROLLING_WEEK` (Wochenrotation) nur bei `Profile.doesChildHasAccess(child, ROLLING_WEEK)` | aktiv (laut Hauptrecon) |
| `Schedule.AllowChangingAfternoonActivities` | Server-Boolean pro Kind, betrifft nur Nachmittagsaktivitaeten | Wert offen |
| `role_has_absence`, `role_has_illness`, `role_has_vacation` | Abwesenheiten, nicht Abholung | - |

Kein Flag mit Bezug zu "pickup person" oder "Abholperson aendern" gefunden (durchsucht: alle `role_has_*`/`client_has_*` in `ConfigUtils`). Berechtigung fuer das Anlegen von Abholpersonen ist damit nicht ueber einen Client-Flag steuerbar [CODE]; serverseitige Ablehnung moeglich [OFFEN].

## 5. Fazit

- **(a) Dauerhaft Abholpersonen anlegen/aendern?** Nicht in der App nachweisbar: es gibt nur GET-Endpunkte (`GetPickupPersons`, `schedule/pickuppersons`), keinen POST/PUT/DELETE auf Personen (Einstellungsfragment liest nur). Die Auswahlmenge (`Proxies`, `PickupPersonList`) wird serverseitig (vermutlich durch die Einrichtung) gepflegt [VERMUTET]. Die Wochenrotation (`schedule/weeks`) legt dagegen dauerhaft fest, WER (ProxyId/Alternate) abholt, aber nur aus der vorhandenen Liste bzw. per Freitext `Alternate`.
- **(b) Fuer einzelne Tage abweichende Abholperson?** Ja, nach Code sehr wahrscheinlich: ActionType `Override` (und `DeleteOverride`) im Anwesenheitsformular, Alt-Modell `PickupOverride` hat `ProxyId` (Auswahl aus Liste), `Alternate` (Freitext), `BusName`, `Arrive`/`Leave`. Ob das neue Formular diese Felder tatsaechlich enthaelt, bestimmt der Server [VERMUTET].
- **(c) Endpunkt/Body:** Aktuelle App: `GET /users/{child}/schedule/attendanceForm?institutionId=..&date=..&actionType=Override` (Formular holen), dann `POST /users/schedule/saveAttendanceForm` bzw. `updateAttendanceForm` als Multipart mit den vom Server gelieferten `multiPartKey`s [Feldnamen OFFEN]. Alt-API: `POST /users/{child}/schedule/overrides` mit JSON `{Type, DayOfTheWeek, Arrive, Leave, ProxyId, BusName, Alternate, Comment}` (Datumsbezug ungeklaert; Legacy-Activity ohne Aufrufer). Loeschen: `DELETE /users/{child}/schedule/overrides/{id}` bzw. `POST /users/schedule/cancelAttendance {date, childId, action}`.

## Vermutet / offen (Zusammenfassung)
1. Multipart-Feldnamen von `saveAttendanceForm`/`updateAttendanceForm` und deren Antwort (nur per Live-GET/HAR klaerbar).
2. Ob das Formular Person/Bus/Zeit/Freitext enthaelt (Alt-Modell spricht dafuer).
3. Ob `schedule/overrides` serverseitig noch akzeptiert wird und wie das Datum uebergeben wird (`PickupOverride` ohne Datumsfeld).
4. Parameterreihenfolge Kind/Institution bei `schedule/pickuppersons/{a}/{b}`; Body von `putRollingWeek`/`putWeekOrder`.
5. Wer serverseitig Abholpersonen pflegt (Einrichtung vs. Eltern).

Werkzeug: `/opt/data/cache/scratch/ag_index.json` (Klassen/Felder/Strings-Index), `dm.py`, `cs.py`, `q2.py` (androguard-venv `/opt/data/cache/scratch/ag`).
