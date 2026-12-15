# Recon: Schliessen der vier APK-Luecken (Check-in/out, Bulletin, AbsenceType, CalendarItemType)

Stand: 2026-12-15 - rein statische Analyse, keine Netzwerk-Requests, kein Login, kein Commit.
APK: `LK-Osnabruck-Kita-3.3.2002-0d312fd.apk` (`dk.assemble.lkos.parent`, versionCode 2002).
Vorgaenger: `lkos-kita-api-recon-decompiled.md`, `lkos-kita-illness-write-recon.md`, `lkos-kita-tagesjournal-recon.md`.
Foto-Galerie: auftragsgemaess nicht analysiert.

## 0. Methodik / Wichtiger Hinweis zum Dekompilat

- Der vorhandene Baum `/opt/data/cache/scratch/lkos-apk/jadx-out/sources` war **unvollstaendig**
  (6.348 `.java`-Dateien; u. a. fehlten `VolleyFeedHandles`, `CalendarTypeAdapter`, `IllnessActivity`,
  `activities/quickmenu/`). Ergebnisse daraus waeren falsch-negativ gewesen.
- Daher frisch dekompiliert (jadx 1.5.1, portables OpenJDK 17, 8 nicht-fatale Fehler) nach
  **`/opt/data/cache/scratch/lkos-apk/jadx-out2/sources`** (33.666 `.java`-Dateien).
  Alle Fundorte unten sind **relativ zu diesem Verzeichnis**; `B/` = `dk/assemble/bnet/`,
  `NS/` = `com/assemble/nemborn_shared/`. Zeilennummern beziehen sich auf die Dateien in `jadx-out2`.
- Kennzeichnung: **[CODE]** = direkt im Code belegt, **[VERMUTET]** = Schluss/Interpretation.
- HTTP-Methode: Volley-Konstanten `0`=GET, `1`=POST, `2`=PUT, `3`=DELETE (Standard `com.android.volley.Request.Method`;
  `JsonObjectRequestWithNull(1, ...)` in `postJsonRequest`/`postNewJsonRequest`, `B/api/VolleyFeedHandles.java:494,533`).
- Basis-URL `${baseUrl}` = `https://apilkos.nemborn.com` (siehe Hauptrecon).

---

## 1. Check-in / Check-out

**Status: gefunden.**

### 1.1 Endpunkte [CODE]

| Aktion | Methode | Pfad | Body | Fundort |
|---|---|---|---|---|
| Check-in | POST | `{baseUrl}/users/{childId}/nemtjekind/checkin?institutionid={institutionId}` | **kein Body** (`null`) | Konstante `CHECK_IN_URL` `B/api/VolleyFeedHandles.java:159`; `postCheckIn()` `:1490-1492` |
| Check-out | POST | `{baseUrl}/users/{childId}/nemtjekind/checkout?institutionid={institutionId}` | **kein Body** (`null`) | `CHECK_OUT_URL` `:160`; `postCheckOut()` `:1494-1496` |
| Aktuellen Status lesen | GET | `{baseUrl}/users/{childId}/status` | - | `STATUS_URL` `:248`; `getStatus()` `:1309-1311` -> `Status` |
| Check-in-Zeiten (Abrechnung) | GET | `{baseUrl}/users/{childId}/nemtjekind/GetCheckInTimes?institutionId=..&startDate=..&endDate=..&includeWeekend=..` | - | `INVOICE_USER_TIMES_URL` `:208`; `getInvoice()` `:1145` -> `CheckInContractOverviewTimeItem` |

- `{childId}` = `child.id`, `{institutionId}` = `child.institution.InstitutionId` (Aufrufer: `B/feed/views/CheckInFeedView.java:80-110`,
  `postCheckOut(childById.id, childById.institution.InstitutionId, ...)` bzw. `postCheckIn(...)`). Beide Parameter stammen aus dem Child-Objekt, **nicht** aus der Eltern-User-ID.
- `CheckInFeedView.changeStatus()` waehlt: ist `child.getStatus().getStatusType() == CheckedIn` -> `checkout`, sonst -> `checkin` (`CheckInFeedView.java:81-110`).
- Einziger Aufrufer von `postCheckIn`/`postCheckOut` im gesamten `dk/`-Baum ist `CheckInFeedView` (Grep ueber `dk/`), also **nur manuelles Tippen** in der App (Feed-Karte "Kind ein-/auschecken").

### 1.2 Response [CODE]

- Typ `String` (`postNewJsonRequest(..., String.class, null, listener)`), Antwort wird in `acceptResponse(String)` nicht ausgewertet
  (`CheckInFeedView.java:102-107, 130-135`): bei Erfolg setzt die App den lokalen Status selbst auf `CheckedOut` bzw. `CheckedIn`.
  -> **Keine bekannten Response-Felder**; Erfolg = HTTP 2xx. Shape des Bodys: **nicht gefunden** (nur per Live-Mitschnitt klaerbar).
- Fehlerfall HTTP **551** (custom Status): Body wird als `ChildReportModel` geparst und oeffnet den "Report"-Flow
  (`CheckInFeedView.java:85-97, 113-125`; Modell `B/area/feed/models/ChildReportModel.java:16-33`):
  `ReportId` (string), `ReportType` (Enum `IncidentReport` | `InjuryReport`, `:41-42`), `LokaliseKeyReportName`, `LokaliseKeyReportDescription`.
  Danach folgt der Unterschriften-Flow `saveCheckinReportSignature()` (`VolleyFeedHandles.java:2126`, nicht weiter analysiert).
  Jeder andere Fehler -> Toast "general_error".
- Relevanz fuer HA: ein Check-in/out kann serverseitig mit 551 blockiert werden (offener Vorfall-/Verletzungsbericht muss erst bestaetigt werden). [CODE fuer die App-Reaktion; Ursache serverseitig VERMUTET]

### 1.3 Zustandsmodell [CODE]

`Status` (`NS/models/Status.java:7-105`): JSON `{"Status": "<string>"}` (`:9-10`); `Child.State` (String, `NS/models/Child.java` ~Zeile 46-48)
ist die Quelle im Kind-Objekt, `Child.getStatus()` mappt `State` -> `Status.Status` (`Child.java:118-124`).

Enum `Status.StatusType` (`Status.java:50-58`), String-Mapping in `getStatusType()` (`:81-100`; unbekannt -> `Unknown`):

| StatusType | JSON-String | Hinweis |
|---|---|---|
| `Unknown` | (alles andere) | Fallback |
| `CheckedIn` | `CheckedIn` | UI-Text "auschecken" erscheint |
| `CheckedOut` | `CheckedOut` | |
| `CheckedOutTrip` | `CheckedOutTrip` | Icon `status_returning_border` (Rueckkehr vom Ausflug) |
| `Sleeping` | `Sleeping` | UI behandelt wie CheckedIn (`CheckInFeedView.setStatus` `:63-70`) |
| `Vacationing` | `Vacationing` | |
| `Sick` | `Sick` | |

Zusaetzlich (Kalender-Eintrag `CheckinStatus`): Enum `CheckInStatusType` (`B/calendar/models/CheckInStatusType.java:4-10`):
`CheckedOut`, `CheckedIn`, `BusCheckIn`, `BusCheckOut`, `ReturningFromTrip`; Item `CheckInCalendarItem` (`...typeitems/CheckInCalendarItem.java:6-10`):
`Status` (CheckInStatusType), `BusName` (string), `TripId` (int) plus Basisfelder (Abschnitt 4).
Feed-Typ `FeedItemType.CheckIn` (`B/feed/model/FeedItemType.java:13`) wird nur lokal erzeugt (`CheckInFeedItem(childId)`), kein Server-Typ in `FeedItemFactory`.
FCM-Typen `BusCheckin`/Co. in `B/models/cloudmessaging/CloudMessageType.java` / `fcm/handlers/CheckInStatusHanlder.java:17-30` (nur Push-Text).

### 1.4 Geofence / Region [CODE]

- `Institution` liefert `Locations` -> `List<CheckinGPSRegion>` und `Beacons` (`NS/models/Institution.java:14-18`).
- `CheckinGPSRegion` (`NS/models/CheckinGPSRegion.java:17-35`): `Id` (string), `InstitutionId`, `Name`, `Latitude`, `Longitude`, `RangeInMeters`.
- `B/geofence/LocationIntentService.java:34-66, 94-117`: bei ENTER/EXIT wird **nur** lokal `ApplicationContext.addCurrentInstitution/removeCurrentInstitution` aufgerufen
  und ein lokaler Broadcast `LOCATIONUPDATE` gesendet. **Kein Netzwerkaufruf, kein automatisches Ein-/Auschecken** (Grep: nur `CheckInFeedView` ruft `postCheckIn/Out`).
  Geofence steuert vermutlich nur die Sichtbarkeit des Check-in-Buttons/Benachrichtigung. [Sichtbarkeitslogik VERMUTET, nicht im Detail verfolgt]
- Feature-Flags LKOS: `Config.hasGeofence=true` (`B/api/Config.java:61`), `role_has_checkin_out=true` (`:37`), `hasBeacons=false`, `hasCheckinPinCode=false` (laut Hauptrecon).
  Server-seitig pro Kind ueber `Child.appConfigurationSettings` (siehe Abschnitt 2.3), Schluessel `role_has_checkin_out` (`ConfigUtils.java` `CHECKIN_OUT`).

### 1.5 Nicht gefunden
- Request-Body-Variante mit Zeitstempel/Koordinaten fuer Check-in: nicht gefunden (Body ist `null`; gesucht: `postCheckIn`, `postCheckOut`, `nemtjekind`, `GeofencingEvent`, `Latitude` im Post-Pfad).
- Response-Shape: nicht gefunden (siehe 1.2). Alter PIN-Pfad (`/pincode/generate`) fuer LKOS deaktiviert.

---

## 2. Bulletin ("Posts", Feature `client_has_bulletin`)

**Status: gefunden (Endpunkt + Modell); Response-Shape nur ueber Modellklassen, nicht live verifiziert.**

### 2.1 Endpunkt [CODE]

| Methode | Pfad | Fundort |
|---|---|---|
| GET | `{baseUrl}/users/{userId}/bulletin?skip={skip}&take={take}` | `BULLETIN_URL` `B/api/VolleyFeedHandles.java:155` |
| GET | `{baseUrl}/users/{userId}/bulletin?skip={skip}&take={take}&limitToUser={childId}` | `BULLETIN_LIMIT_TO_USER_URL` `:154`; Auswahl in `getBulletinItems()` `:946-948` (limitToUser nur wenn `selectedUserId != 0`) |

- `{userId}` = `Profile.getInstance().id` (Eltern-Account-ID), `skip = pageIndex*10`, `take = 10` (`B/fragments/BulletinFragment.java:42`).
  `limitToUser` = vom Nutzer gewaehltes Kind (Child-Picker, `BNetActivity.java:795`, `MoreMenuManager.java:499` Menupunkt `POSTS`).
- Response: JSON-**Array** (`JsonArray`, `VolleyFeedHandles.getBulletingsSubRoutine` `:366-388`), jedes Element ueber `FeedItemFactory.getFeedItem()` (`B/feed/model/FeedItemFactory.java:50-78`) anhand des Feldes **`Type`** deserialisiert (Datumsformat `yyyy-MM-dd'T'HH:mm:ss`).

### 2.2 Datenmodell [CODE]

`Type`-Werte, die `FeedItemFactory.getFeedItemType()` (`:80-100`) kennt: `Activity`, `Conference`, `MealPlan`, `MediaAlbum`, `News`, `Diary`, `Overview`
(sonst `null` -> Element wird verworfen). Der Enum `FeedItemType` hat zusaetzlich (nur lokal genutzt) `Meta`, `CheckIn`, `Sticky`, `Notification`, `PlaydateInvitation`, `Survey` (`B/feed/model/FeedItemType.java:4-18`).

Gemeinsame Basisfelder `FeedItem` (`B/feed/model/FeedItem.java:11-47`): `Content`, `FeedItemId`, `Type`, `HasMore` (bool), `IsRead` (bool), `Media` (Liste `MediaItem`), `PublishDate` (Date), `RecipientUserIds` (int[]),
`Recipients` (Liste: `PublishedObjectId`, `RecipientId`, `RecipientType`, `B/feed/model/Recipients.java:9-16`), `Teaser`, `Title`.

Subtypen:
- `NewsFeedItem` (`News`): `FeedItem` + `Attachments` (`FeedAttachment[]`) (`NewsFeedItem.java:9-10`). Das ist der typische "Post".
- `ActivityFeedItem` (`Activity`, `ActivityFeedItem.java:9-45`): `ActivityId`, `EnableParticipantCount`, `Replies`, `ActionButtons`, `AnswerRequired`, `Attachments`, `EnableComments`, `EndTime`, `MaxParticipantCount`, `MaxParticipantPickerValue`, `ParticipantSpotsLeft`, `ResponseDeadline`, `StartTime`.
- Weitere (`Diary`, `MealPlan`, `MediaAlbum`, `Conference`, `Overview`) existieren als `*FeedItem`-Klassen; Felder nicht einzeln aufgenommen (MediaAlbum = Foto-Galerie-Bereich, ausgeschlossen).

### 2.3 Feature-Flag `client_has_bulletin` [CODE]

- `ConfigUtils.CustomerFeatureType.BULLITIN("client_has_bulletin")` (`B/utils/ConfigUtils.java:41`); Pruefung per `Profile.doesAnyChildHasAccess()` -> `Child.hasFeature(key)`
  (`B/models/profile/Profile.java:104-112`, `NS/models/Child.java:127-133`): Wert kommt **serverseitig** aus `Child.appConfigurationSettings` (Map<String,String>, `"true"`/`"false"`).
  Die statische Konstante `Config.hasBulletin = true` (`Config.java:55`) wird nirgends im Code gelesen (Grep `hasBulletin`: nur die Deklaration) - **effektiv massgeblich ist die serverseitige Map**.
- Lokalisierung: `R.string.client_has_bulletin` / `Bulletin` = "Posts" (`resources/res/values/strings.xml:879`, `:128`).
- Push: `CloudMessageType.Bulletin` (`B/models/cloudmessaging/CloudMessageType.java:11`), Setting `EmailNotificationSetting.ReceiveBulletinNotifications` (`B/models/EmailNotificationSetting.java:6`).

### 2.4 Nicht gefunden
- Schreib-/Antwort-Endpunkte fuer Bulletin-Posts: nicht gefunden (Eltern-App liest nur; gesucht: `bulletin`, `Bulletin` in `VolleyFeedHandles`). Antworten auf Aktivitaeten laufen ueber `/activities/%d/answers` (Hauptrecon).
- Live-Payload: nicht vorhanden; Felder sind nur Klassenfelder (Gson ignoriert unbekannte, fehlende bleiben null).

---

## 3. Absence: Enum, Lese-Item, Schreib-Endpunkt

**Status: weitgehend gefunden; `AbsenceTypeId` existiert im App-Code NICHT.**

### 3.1 Enums [CODE]

| Enum | Werte | Fundort | Verwendung |
|---|---|---|---|
| `CalendarAbsenceType` | `DayOff`, `Illness`, `Unknown` | `B/calendar/models/CalendarAbsenceType.java:4-8` | Feld `AbsenceType` des Kalender-Items `Absence` |
| `AbsenceType` (Schedule) | `Illness`, `DayOff`, `Unknown` | `B/models/schedule/AbsenceType.java:12-17` | `ScheduleAbsence.AbsenceType` (`B/models/schedule/ScheduleAbsence.java:18-20`, Default `Unknown`) |

- Gson serialisiert Enums als **Namens-String** (z. B. `"Illness"`), nicht als Zahl.
- **`AbsenceTypeId`: nicht gefunden.** Durchsucht: `AbsenceTypeId`, `absenceTypeId` in `dk/` und `resources/res/values`; kein Treffer. Das Feld `AbsenceTypeId` kommt nur aus
  den Live-Payloads/Tests der Integration (`tests/test_api.py:705`, `tests/test_calendar.py:162,185`, `CHANGELOG.md:705`). Eine Zuordnung `AbsenceTypeId` <-> `AbsenceType`
  ist aus der APK **nicht belegbar** (die App deserialisiert das Feld gar nicht). Zuordnung nur aus Live-Daten ableitbar. [VERMUTET: Server liefert beides, die App nutzt nur `AbsenceType`]
- Fachlich: `Illness` = Krankheit, `DayOff` = "Urlaub/freier Tag" (UI-Text `calendar_filter_vaction`, `B/calendar/itemviews/AbsenceItemView.java:22-32`). Kein weiterer Wert (z. B. kein `Holiday`, `Other`).

### 3.2 Lese-Item im Kalender (`ItemType = "Absence"`) [CODE]

`AbsenceCalendarItem` (`B/calendar/models/typeitems/AbsenceCalendarItem.java:6-8`) hat **nur** `AbsenceType` (CalendarAbsenceType) plus Basisfelder
(`Id`, `StartDate`, `EndDate`, `ItemType`, `Recipients`, siehe 4.1).
-> **Kein `Cause` und kein `Comment` im Kalender-Lese-Item** (App-Modell). Ob der Server zusaetzliche Felder mitsendet, ist aus dem Code nicht erkennbar [Live-Check noetig].

Lese-Modell der Historie (`GET /users/{id}/absence?type=Illness|DayOff`, `VolleyFeedHandles.java:1094, 1342`): `Illness` / `Vacation extends Illness`
(`B/models/Illness.java:10-19`): `Cause`, `Comment`, `Duration`, `FirstAbsentDay`, `Id`, `LastAbsentDay`, `ReturningDate`, `Type`, `UserId`.
Hier sind Cause/Comment vorhanden (anderer Endpunkt, anderes Schema als Kalender-Item).
Weitere Lese-Endpunkte: `GET /users/{id}/absence/GetFutureAbsenceExists/?type=Illness|DayOff` -> `Boolean` (`:180-181`, `:1082,1086`).
Schedule-Variante: `Schedule.Absences[]` = `ScheduleAbsence{Id, AbsenceType, StartDate, EndDate}` (`B/models/schedule/Schedule.java:10`).

### 3.3 Schreib-Endpunkt (DayOff/Urlaub) [CODE]

**Gleicher Endpunkt und gleiches DTO wie die Krankmeldung**, nur `Type = "DayOff"` und kein `Cause`:

| Aktion | Methode | Pfad | Fundort |
|---|---|---|---|
| Anlegen | POST | `{baseUrl}/users/{childId}/absence` (ein POST je Kind) | `ABSENCE_URL` `VolleyFeedHandles.java:146`; `postAbsence()` `:1436-1447` |
| Aendern | PUT | `{baseUrl}/absence/{Id}` | `ABSENCEDELETE_URL` `:145`; `putAbsence()` `:1815-1817` |
| Loeschen | DELETE | `{baseUrl}/absence/{Id}` | `deleteAbsense()` `:747-748` |

Body `AbsenceData` (`B/sharedmenu/dataobjects/AbsenceData.java:7-12`): `Cause`, `Comment`, `FirstAbsentDay`, `LastAbsentDay`, `Type`, `UserId`.
Urlaub, aufgebaut in `B/sharedmenu/MenuVacation.java:64-69`:

```json
{"Type": "DayOff", "UserId": <childId>, "FirstAbsentDay": "yyyy-MM-ddTHH:mm:ss", "LastAbsentDay": "yyyy-MM-ddTHH:mm:ss", "Comment": "<Freitext, evtl. leer>"}
```
`Cause` wird bei DayOff **nicht gesetzt** (nur `Type, UserId, FirstAbsentDay, LastAbsentDay, Comment`; Gson laesst null-Felder weg).
Krankmeldung zum Vergleich (`MenuIllness.java:132-138`): `Type="Illness"`, `FirstAbsentDay = new Date()` (heute), `LastAbsentDay`, `Comment`, `Cause`.
Aufrufer: `VacationActivity.save()` (`B/activities/quickmenu/VacationActivity.java:52, 72`), `IllnessActivity` (`:84, 104, 123`). Loeschen aus Historie: `sharedmenu/HistoryAdapter.java:196`.
Feature-Flags (pro Kind, serverseitig): `role_has_illness` (ILLNESS), `role_has_vacation` (VACATION) (`ConfigUtils.java`).
Datumsformat `yyyy-MM-dd'T'HH:mm:ss` (siehe Illness-Recon).

### 3.4 Nicht gefunden
- Zahlen-IDs fuer Absence-Typen (`AbsenceTypeId`), weitere Absence-Typen (Enum hat nur zwei echte Werte).
- Response-Body-Shape von POST/PUT (`AbsenceData` ohne `Id`): offen (wie in Illness-Recon).

---

## 4. Kalender-`ItemType`-Werte

**Status: gefunden, vollstaendig.** Endpunkt: `GET {baseUrl}/calendar/calendaritems/{start}/{end}` (`VolleyFeedHandles.java:156, 950-953`) -> `CalendarDay[]`.

### 4.1 Huelle und Basisfelder [CODE]

- `CalendarDay` (`B/calendar/models/CalendarDay.java:10-16`): `Day` (Date), `CalendarItems` (List<BaseCalendarItem>) - **Wrapper pro Tag**, nicht flach.
- `BaseCalendarItem` (`B/calendar/models/typeitems/BaseCalendarItem.java:16-29`): `Id` (String), `StartDate`, `EndDate` (Date), `ItemType` (CalendarItemType), `Recipients` (List<CalendarRecipient>).
- `CalendarRecipient` (`B/calendar/models/CalendarRecipient.java:9-19`): `HideFromOverview` (Boolean), `Id` (int), `Name`, `ProfileImageUrl`.
- Polymorphie: `GsonRequest.java:52` registriert `CalendarTypeAdapter` (`B/api/CalendarTypeAdapter.java:93-131`, Switch `:101-130`) fuer `BaseCalendarItem`;
  liest zuerst `ItemType`, dann Zielklasse. `ItemType == null` -> Item `null`; nicht gemappte Werte -> `BaseCalendarItem`.

### 4.2 Enum `CalendarItemType` (`B/calendar/models/CalendarItemType.java:4-21`) und Zielklassen

| ItemType | Zielklasse (Adapter-Zeile) | Zusatzfelder (Fundort) |
|---|---|---|
| `Activity` | `ActivityCalendarItem` (`:103`) | `Title` (`typeitems/ActivityCalendarItem.java:5`) |
| `Invitation` | `InvitationCalendarItem` (`:105`) | `ContentHtml`, `Title` (`InvitationCalendarItem.java:5-6`) |
| `Diary` | `DiaryCalendarItem` (`:107`) | `Title` (`DiaryCalendarItem.java:5`) |
| `MealPlan` | `MealPlanDayCalendarItem` (`:109`) | `Afternoon`, `Breakfast`, `Dinner`, `Lunch`, `Title` (`MealPlanDayCalendarItem.java:5-9`) |
| `Playdate` | `PlayDateCalendarItem` (`:111`) | `HostChildName`, `InviteeChildrenNames` (List<String>) (`PlayDateCalendarItem.java:7-8`) |
| `SleepRegistration` | `SleepRegistrationCalendarItem` (`:113`) | `SleepStatus` (Enum `RegType`: `Sleep`, `Awake`; `B/feed/model/overview/SleepRegistration.java:14-17`), `UnknownWakeupTime` (Boolean) (`SleepRegistrationCalendarItem.java:7-8`) |
| `CheckinStatus` | `CheckInCalendarItem` (`:115`) | `BusName`, `Status` (CheckInStatusType, s. 1.3), `TripId` (int) (`CheckInCalendarItem.java:7-9`) |
| `ParentDialog` | `ParentDialogCalendarItem` (`:117`) | `Title` (`ParentDialogCalendarItem.java:5`) |
| `Absence` | `AbsenceCalendarItem` (`:119`) | `AbsenceType` (CalendarAbsenceType: `DayOff`/`Illness`/`Unknown`) (`AbsenceCalendarItem.java:7`) |
| `DailyMessage` | `DailyMessageCalendarItem` (`:121`) | `Message` (`DailyMessageCalendarItem.java:5`) |
| `HealthStatus` | `HealthStatusCalendarItem` (`:123`) | `ChildId` (int), `Comment`, `StatusType` (Enum `HealthStatusType`: `MealTime`, `DiaperChange`, `NapTime`, `Temperature`, `GeneralComment`, `NONE`; `feed/model/overview/HealthStatusType.java:5-10`), `Quality` (Enum `HealthStatusQualityType`: `Bad`, `Ok`, `Good`; `HealthStatusQualityType.java:5-7`), `TypeSpecificInformation`, `TimeOfStatus` (`HealthStatusCalendarItem.java:9-20`; App kuerzt `TimeOfStatus` auf `HH:mm`, `:27-29`) |
| `SectionHeader` | **keine Zuordnung im Adapter** -> `BaseCalendarItem`; lokal genutzt als `SectionCalendarItem` (`dateForHeader`, `SectionCalendarItem.java:7`) | nur Client-seitig [VERMUTET: Server sendet den Wert nicht] |
| `InstitutionHoliday` | `InstitutionHolidayCalendarItem` (`:125`) | `AdditionalInformation` (`InstitutionHolidayCalendarItem.java:5`) |
| `WorkHours` | **keine Zuordnung im Adapter** -> `BaseCalendarItem` | nur Basisfelder; Verwendung sonst im Code: nicht gefunden (Grep `WorkHours` nur im Enum `CalendarItemType.java:18`) |
| `Generic` | `GenericCalendarItem` (`:127`) | `Title` (GenericText: `PlainText`, `TextStyle`, `TranslationKey`, `TranslationPlaceholders[]`; `NS/models/dynamic/GenericText.java:28-42`), `MainIcon`, `TitleIcon` (GenericMedia: `MediaId`, `MediaSource`; `NS/models/dynamic/GenericMedia.java:19-25`) (`GenericCalendarItem.java:15-25`) |
| `Unknown` | `BaseCalendarItem` / lokal `CalendarDayItem` (Tages-Platzhalter, `CalendarDayItem.java:13`) | nur Basisfelder |

Insgesamt 16 Enum-Werte; **13** haben eine eigene Zielklasse im `CalendarTypeAdapter`, `SectionHeader`, `WorkHours`, `Unknown` fallen auf `BaseCalendarItem`.
Ein dem Enum unbekannter String im JSON fuehrt bei Gson zu `null` fuer `itemType` (-> Adapter liefert `null`). [Gson-Verhalten, VERMUTET fuer Enum-Fallback]

---

## 5. Zusammenfassung der Vermutungen (nicht aus Code belegt)

1. Server-seitige Ursache des HTTP 551 beim Check-in/out (offener Vorfall-/Verletzungsbericht) - nur App-Reaktion belegt.
2. Geofence steuert nur Sichtbarkeit/Benachrichtigung, kein Auto-Check-in - belegt ist nur: kein Netzaufruf im Geofence-Service.
3. Zuordnung `AbsenceTypeId` <-> `AbsenceType` - in der APK nicht vorhanden.
4. Ob der Server im Kalender-`Absence`-Item zusaetzlich `Cause`/`Comment` sendet - App-Modell hat sie nicht, Live-Payload noetig.
5. `SectionHeader` wird vom Server nicht gesendet; `WorkHours` ohne App-Verwendung.
6. Response-Bodys von Check-in/out, POST/PUT `/absence` - aus Code nicht ableitbar.
7. Bulletin-Response-Shape: nur Modellklassen, kein Live-Payload.

## 6. Durchsuchte Begriffe (fuer "nicht gefunden")
`AbsenceTypeId`, `absenceTypeId`, `hasBulletin`, `client_has_bulletin`, `bulletin`, `WorkHours`, `postCheckIn`, `postCheckOut`,
`nemtjekind`, `GeofencingEvent`, `checkinGPSRegions`, `postAbsence`, `putAbsence`, `deleteAbsense`, `CalendarTypeAdapter`.
