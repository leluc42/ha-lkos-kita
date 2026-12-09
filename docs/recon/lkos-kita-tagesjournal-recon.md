# Recon: "Tagesjournal" vs. "Tagesbericht" (Diary)

Frage: Gibt es in der LKOS-Kita-App ein "Tagesjournal"-Feature, das sich vom
bereits implementierten `diary_today`-Sensor (`CalendarItemType.Diary`,
freitextlicher Tagesbericht) unterscheidet?

## Ergebnis: JA, es existiert und ist ein eigenständiges Feature

Quelle: jadx-Dekompilierung der APK (wiederverwendete Artefakte aus
`/opt/data/cache/scratch/lkos-apk/jadx-out`, `all_strings_hits_uniq.txt` etc.,
keine erneute Dekompilierung nötig).

### Beteiligte Klassen (volle Pfade)

- `dk.assemble.bnet.calendar.models.CalendarItemType` - Enum mit u.a.
  `Diary`, `MealPlan`, `SleepRegistration`, `HealthStatus`, ... . Beide
  `SleepRegistration` und `HealthStatus` waren aus früherer Recon schon
  bekannt, wurden aber bewusst ignoriert (siehe Task-Kontext).
- `dk.assemble.bnet.calendar.models.typeitems.HealthStatusCalendarItem`
  (extends `BaseCalendarItem`): Felder `ChildId` (int), `Comment`,
  `StatusType` (JSON-Key `"StatusType"`, Enum `HealthStatusType`),
  `QualityType` (JSON-Key `"Quality"`, Enum `HealthStatusQualityType`),
  `SpecificInformation` (JSON-Key `"TypeSpecificInformation"`),
  `TimeOfStatus`.
- `dk.assemble.bnet.feed.model.overview.HealthStatusType` (Enum):
  `MealTime`, `DiaperChange`, `NapTime`, `Temperature`, `GeneralComment`,
  `NONE` - exakt die vom Nutzer vermuteten Einzelereignisse (Essen,
  Wickeln, Schlafen, Temperatur, Kommentar).
- `dk.assemble.bnet.feed.model.overview.HealthStatusQualityType` (Enum):
  `Bad`, `Ok`, `Good`.
- `dk.assemble.bnet.calendar.models.typeitems.SleepRegistrationCalendarItem`
  (extends `BaseCalendarItem`): Felder `SleepStatus` (Enum
  `SleepRegistration.RegType`: `Sleep`/`Awake`), `UnknownWakeupTime`
  (bool).
- `dk.assemble.bnet.calendar.CalendarDetailsFragment` (UI-Fragment):
  `getData()`-Switch über `CalendarItemType` zeigt, dass `HealthStatus`
  direkt über `setupHealthStatusView(view, this.bci)` gerendert wird -
  **ohne** einen weiteren Netzwerk-Request, direkt aus dem schon
  geladenen Listen-Item (`this.bci`, vom `/calendar/calendaritems`-Call).
  `SleepRegistration` taucht in diesem Switch gar nicht als klickbares
  Detail auf - auch ein Hinweis, dass dafür kein Detail-Endpoint existiert.
- `dk.assemble.bnet.feed.model.OverviewFeedItem` /
  `dk.assemble.bnet.feed.OverviewSubTypeAdapter`: ein zusätzlicher,
  separater Mechanismus (Feed-Item-Typ `"Overview"`, NICHT Teil der
  Kalender-Item-Liste), der dieselben Sub-Typen (`SleepRegistration`,
  `HealthStatusModel`, `NemTjekIndEntry`) in einem generischen
  Activity-Feed (`/users/{id}/initfeed` o.ä.) bündelt. Für die
  HA-Integration irrelevant, weil die Kalender-Item-Variante (siehe
  unten) einfacher und bereits über den vorhandenen
  `/calendar/calendaritems`-Call erreichbar ist.

### Abgrenzung zu "Diary"/Tagesbericht

`DiaryCalendarItem` (bereits implementiert) hat NUR `Title` als
Zusatzfeld - der eigentliche Text kommt über einen separaten
`GET /calendar/details/{id}/diary`-Call. `HealthStatusCalendarItem`/
`SleepRegistrationCalendarItem` haben dagegen ihre vollen Daten direkt im
Listen-Item. Es sind zwei komplett unabhängige `CalendarItemType`-Werte,
die am selben Tag parallel existieren können (z.B. ein Tagesbericht-Text
UND mehrere Wickel-/Schlaf-Einträge). Keine Überschneidung, keine
Dopplung.

## Implementierung

- `api.py`: `LkosKitaApiClient.extract_journal_events(calendar_items,
  child_id=None)` filtert die bereits abgerufene
  `/calendar/calendaritems/{start}/{end}`-Liste nach `ItemType` in
  (`"SleepRegistration"`, `"HealthStatus"`) und normalisiert jedes
  Ereignis defensiv (nie ein Crash bei unbekannten/fehlenden Feldern).
  Kein zusätzlicher API-Call.
- `coordinator.py`: die für Mealplan/Diary schon abgerufene
  Kalenderliste wird zusätzlich an `extract_journal_events()` je Kind
  weitergereicht (`children_data[child_id]["journal"]`,
  legacy-flach `data["journal"]`).
- `sensor.py`: neuer `SensorEntityDescription(key="daily_journal", name=
  "Tagesjournal")`, pro Kind (wie `diary_today`). State = Anzahl der
  heutigen Ereignisse, `extra_state_attributes["events"]` = volle Liste.

## Unverifiziert (kein echter Login je durchgeführt)

Wie der gesamte Client ist auch dieses Feature NUR aus statischer
Analyse rekonstruiert - kein Live-Payload wurde je abgerufen. Die
Feldnamen/-werte folgen 1:1 den dekompilierten Modellklassen, sind aber
nicht gegen eine echte Backend-Antwort verifiziert. In HA zu prüfen:
`sensor.tagesjournal` (+ pro-Kind-Varianten) erscheint, State = 0 solange
keine Ereignisse vorliegen (normal, kein Fehler), `events`-Attribut
leer/`[]`.
