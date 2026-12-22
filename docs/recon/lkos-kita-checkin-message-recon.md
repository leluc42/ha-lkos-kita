# Recon: "Check-in Nachricht" (Setting `role_has_checkin_message`)

Statische APK-Analyse (androguard, App `dk.assemble.lkos.parent` v3.3.2002). Keine Live-API, kein Login.
Legende: [CODE] im Bytecode belegt, [ABGELEITET] aus Code/Fixtures geschlossen, [OFFEN] nicht belegt.
Klassen mit Kurzpfad `dk.assemble.bnet` = `B`.

## Kernbefund

Die "Check-in Nachricht" ist die **Tagesmitteilung** (Klassen `DailyMessage*`, Endpunkt `/users/{childId}/dailymessages`),
die in der App-UI so heisst. Das Setting `role_has_checkin_message` schaltet nur ihre Sichtbarkeit.
Es gibt **keinen** Nachrichten-Parameter an `nemtjekind/checkin` (Body `null`, siehe apk-gaps-recon). Die Integration liest den
Endpunkt schon (Sensoren `daily_messages`, `last_message`), die Schreibseite fehlt.

## 1) Was ist sie, wer schreibt wem

- [CODE] Feature-Enum `B.utils.ConfigUtils$CustomerFeatureType.CHECKIN_MESSAGE` hat Config-Key `role_has_checkin_message`
  (`<clinit>`). Verwendet in: `B.activities.BNetActivity.initFab` (FAB-Eintrag wird per
  `Profile.doesAnyChildHasAccess(CHECKIN_MESSAGE)` entfernt, wenn kein Kind das Feature hat), `B.area.moremenu.MoreMenuManager.prepareNavigationLists` und
  `$MenuItemType.<clinit>` (Menuepunkt), `B.fragments.DailyMessageFragment.<init>` und `B.activities.quickmenu.DailyMessageActivity.<init>`
  (beide holen `Profile.getAllChildrenWithAccess(CHECKIN_MESSAGE)`). `Profile.getAllChildrenWithAccess/doesAnyChildHasAccess` rufen je Kind `Child.hasFeature(configKey)`.
  Erklaert "nur beim ersten Kind": das Flag haengt pro Kind in `AppConfigurationSettings`, die App listet nur Kinder mit Flag.
- [CODE] Richtung **Eltern -> Kita**: Der Elternteil schreibt, `DailyMessageData` {`Message` String, `UserId` int = Kind-Id, `date` Date}
  wird gepostet (`B.api.VolleyFeedHandles.postDailyMessage`). Freitext, kein Pflichttext, kein Uebergabeformular.
- [CODE] Screen `B.activities.quickmenu.DailyMessageActivity` (Eingabe: Text, Datum, Kind-Schalter je Kind) und Liste
  `B.fragments.DailyMessageFragment` (Zeilen `B.sharedmenu.DailyMessageItem`, Format `dd. MMMM`, Wisch zum Loeschen).
- [CODE] Texte (de, aufgeloeste Ressourcen):
  - Titel/Menue: "Check-in Nachricht"
  - Hinweis: "Eine Check-in Nachricht ist eine Nachricht, die jeder Mitarbeiter in der Einrichtung sehen kann. Check-in Nachrichten koennen nicht fuer persoenliche Informationen genutzt werden."
  - Feldlabel "Datum"; Fehler: "Keine Mitteilung geschrieben", "Mindestens ein Kind auswaehlen", "Das Datum muss heute sein oder in der Zukunft liegen."
  - Resource-Ids (R.string, 0x7f130076/94/95, 0x7f1303bb/be/bf/c0); Translation-Key-Namen nicht belegt (Ids per Index aufgeloest, Namenszuordnung unsicher) [OFFEN].
- [CODE] Validierung in `DailyMessageActivity.save`: Text nicht leer, mind. ein Kind, `DateUtils.isDateBeforeDateOrSameDate(heute, gewaehltes Datum)`.
- [ABGELEITET] Name "Check-in" = Nachricht, die beim Bringen/Einchecken fuer das Personal gedacht ist (App-Text). Ob die Kita sie auch als Push/Anzeige beim physischen Check-in sieht: [OFFEN] (Serverseite).

## 2) Endpunkte

Basis-URL: `%s` = REST-Basis wie bei den uebrigen `VolleyFeedHandles`-Aufrufen (die Integration nutzt dieselbe Basis wie `/users/me`).

| Methode | Pfad | Body / Query | Beleg |
|---|---|---|---|
| GET | `/users/{childId}/dailymessages` | keine | [CODE] `VolleyFeedHandles.getDailyMessages(int, listener)`, Antwort `DailyMessage[]` (`Date`, `InstitutionId`, `Message`, `UserId`); Aufrufer `DailyMessageFragment.fetchData` je Kind mit Flag; live bestaetigt (docs/API.md) |
| POST | `/users/{childId}/dailymessages` | JSON-Objekt `{Message, UserId, date}` (Gson von `DailyMessageData`) | [CODE] `VolleyFeedHandles.postDailyMessage(DailyMessageData[], listener)`: je Array-Element ein POST (Volley-Methode `1` = POST in `postJsonRequest`), Pfad mit `UserId` des Elements; Antwort als `String` gelesen |
| POST (Loeschen) | `/users/{childId}/dailymessages` | `Message = ""`, `UserId` = Kind, Datum des Eintrags | [CODE] `VolleyFeedHandles.deleteDailyMessage(DailyMessage)` baut `DailyMessageData` mit leerem String und ruft `postDailyMessage`; es gibt kein DELETE |

- Mehrere Kinder = mehrere POSTs (ein Element je Kind) [CODE].
- Datumsformat im Body: Gson-Default fuer `java.util.Date`; konkrete Zeichenkette und ob eine Zeitzone fehlt [OFFEN] (HAR noetig).
- `DailyMessageFragment.removeEmptyDailyMessages` filtert Eintraege mit `Message == ""` heraus (geloeschte Tage) [CODE]; `onRequestResponse` zeigt Tage ab gestern, der Rest geht in `setFutureDailyMessages` [CODE].
- Bekannt, nicht dasselbe: `POST /users/{childId}/nemtjekind/checkin|checkout?institutionid=` (Body `null`, HTTP 551 = `ChildReportModel`), `GET /users/{id}/status`. Kein Message-Feld [CODE].

## 3) Lesende Fundstellen

- [CODE] Kalender-Item `ItemType` `DailyMessage` -> `B.calendar.models.typeitems.DailyMessageCalendarItem` mit Feld `Message` (aus gaps-recon, im Index bestaetigt).
  Die Fixture `tests/fixtures/real_calendar_sample_2026-12-09.json` enthaelt keinen `DailyMessage`-Eintrag (Typen dort: HealthStatus, Diary, CheckinStatus, Absence).
- [ABGELEITET] Das `CheckinStatus`-Item der Fixture hat nur `Status`, `BusName`, `StartDate`, `EndDate`, `Recipients[]` (Id, Name, ProfileImageUrl, ProfilePortraitObjectId, HideFromOverview), `Id`, `ItemType`, `ItemSubType`. **Kein Nachrichtenfeld**: die Check-in-Nachricht steckt nicht im CheckinStatus-Item.
- [CODE] Kind-Objekt: nur die Flags (`AppConfigurationSettings`), keine Nachricht.
- [ABGELEITET] Messenger-Thread: kein Hinweis, dass Check-in-Nachrichten dort liegen (eigener Endpunkt, eigene Activity).
- Bereits in der Integration: Sensor `daily_messages` (Zaehler, Attribut `messages`), `last_message` und `total_daily_messages` speisen sich aus `GET /users/{childId}/dailymessages`.
  Ungenutzt: kein Feld, das geliefert, aber ignoriert wird, ausser `InstitutionId` (nicht noetig). Live liefert der Endpunkt oft nur aeltere Tage (Skill-Notiz) [ABGELEITET].

## 4) Anbindbarkeit

- Lesend, ohne neuen Abruf: Sensor "Check-in Nachricht" je Kind = Text der Mitteilung mit dem juengsten `Date >= heute` (sonst `unknown`), Attribute `message_date`, `is_today`, nur belegte Felder (`Date`, `Message`). Quelle ist der vorhandene Coordinator-Wert `daily_messages` pro Kind. Beachten: `last_message` zeigt schon die neueste Mitteilung, ein eigener Sensor trennt "fuer heute/Zukunft" von "zuletzt" [ABGELEITET].
- Zusatz fuer Sichtbarkeit: Sensor/Entity nur fuer Kinder mit `role_has_checkin_message=true` anlegen (Flag je Kind aus `/users/me`), sonst entfaellt die Entity [ABGELEITET].
- Schreibend, nur Dry-Run nach Krankmeldungs-Muster: Helfer `text` (Nachricht), `date` (Vorbelegung heute, nie per Restore), Button/Service `send_checkin_message` -> `build_request_preview` fuer `POST /users/{childId}/dailymessages` mit `{Message, UserId, date}`; Validierung wie die App (Text nicht leer, Datum >= heute, Kind mit Flag). Benachrichtigung "DRY RUN" mit Hinweis auf ungeprueftes Datumsformat. Kein echter Versand. Loeschen ebenfalls nur als Vorschau (leerer `Message`).

## 5) Empfehlung und zu bestaetigende Annahmen

Kleinster sinnvoller Umfang: **nur lesender Sensor** "Check-in Nachricht" (je Kind mit Flag), ohne neuen API-Aufruf, plus Doku-Hinweis, dass die App-"Check-in Nachricht" = Tagesmitteilung ist. Schreib-Dry-Run als zweiter Schritt, nur falls der Nutzer ihn will.

Annahmen, die Debug-Log/HAR klaeren muss:
1. Der Live-Body von `GET dailymessages` hat PascalCase `Date`/`Message`/`UserId`/`InstitutionId` (Struktur-Log je Eintrag, keine Inhalte).
2. Eine in der App angelegte Nachricht fuer heute/morgen erscheint in dieser Liste (HAR beim Anlegen).
3. POST-Body: Datumsformat, Zeitzone, Antwortcode/-body, Verhalten bei mehreren Kindern (HAR).
4. Loeschen = POST mit leerem `Message` (aus Code abgeleitet, nicht live).
5. Ob `role_has_checkin_message` auch fuer weitere Kinder pro Kita variiert (live nur erstes Kind true).
6. Ob die Nachricht dem Personal beim Check-in angezeigt wird (nur Serverseite).
