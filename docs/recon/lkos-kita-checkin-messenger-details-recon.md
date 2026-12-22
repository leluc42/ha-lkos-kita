# Recon: Check-in Nachricht (Schreibformat) und Messenger-Details

Typ: Referenz (statische APK-Analyse, `dk.assemble.lkos.parent` 3.3.2002; kein Login, keine Live-API, keine echten Daten).
Quelle: androguard-Bytecode, Annotationen der DEX-Felder und Ressourcen (`resources.arsc`, `res/layout`).
Ergänzt `lkos-kita-checkin-message-recon.md` und `lkos-kita-messages-recon.md`; wo dieses Dokument widerspricht, gilt dieses.
Kurzpfad `B` = `dk.assemble.bnet`. Legende: **[CODE]** im Bytecode/DEX belegt, **[ABGELEITET]** geschlossen, **[OFFEN]** nur live/HAR klärbar.

## 0. Wichtigste Korrekturen gegenüber den Vorgänger-Recons

1. **POST-Body-Feld heißt `Date`, nicht `date`.** `B.sharedmenu.dataobjects.DailyMessageData.date` trägt `@SerializedName("Date")` [CODE]. Body = `{"Message":..., "UserId":..., "Date":...}`. Die frühere Recon schrieb `date` (Java-Feldname) und lag falsch.
2. **Messenger-Modelle sind PascalCase auf dem Draht** (`@SerializedName`), nicht camelCase: `ContactBookChildItem.threadId` = `ChatId`, `siteId` = `InstitutionId`, `media` = `Portrait`, `sectionTitle` = `Section`. Nur Namen wie `LastMessage`, `ObjectId` unterscheiden sich vom Java-Namen nur durch Groß-/Kleinschreibung.
3. **Kein Client-Limit für die Check-in-Nachricht** (kein `maxLength`, kein InputFilter, kein Zähler). Die in 0.43.0 angenommenen 500 Zeichen sind unbelegt.

## 1. Check-in Nachricht: `POST /users/{child}/dailymessages`

### 1.1 Body [CODE]
`DailyMessageActivity.save` baut je ausgewähltem Kind ein `DailyMessageData`, `VolleyFeedHandles.postDailyMessage` serialisiert es mit `GsonRequest.getGson()` und sendet es als `JSONObject`:

| JSON-Feld | Java-Feld | Typ | Wert |
|---|---|---|---|
| `Message` | `Message` | String | Freitext, Roh-Text aus dem `EditText` (kein Trim im Bytecode) |
| `UserId` | `UserId` | int | `Child.id` des Kindes (siehe 1.3) |
| `Date` | `date` | `java.util.Date` | Tag, auf 00:00:00 gesetzt (`ViewUtils.getDateAtZeroTime`) |

Nur das Feld `date` hat eine Annotation (`@SerializedName("Date")`); `Message` und `UserId` heißen wie die Java-Felder [CODE, DEX-Annotationen von `DailyMessageData`].

### 1.2 Datumsformat
- Gson-Builder `GsonRequest.getGson()`: `setDateFormat("yyyy-MM-dd'T'HH:mm:ss")` [CODE]. Es gibt keinen eigenen Date-Adapter, nur Adapter für Feed/Kalender/Sticky/Validation.
- `getDateAtZeroTime` setzt Millisekunde, Sekunde, Minute und Stunde (Calendar-Felder 14/13/12/11) auf 0, `Calendar.getInstance(Config.locale)` [CODE]. Ergebnis auf dem Draht: `yyyy-MM-ddT00:00:00`.
- Zeitzone: weder Offset noch `Z`; das Muster wird in der Zeitzone des Geräts formatiert (Calendar und SimpleDateFormat nutzen die Default-Zone). Für Mitteleuropa also lokaler Kalendertag [ABGELEITET, Gson-Interna nicht im Bytecode der App geprüft].
- Ganzzahl-/Locale-Details (ASCII-Ziffern) [ABGELEITET].

### 1.3 UserId
`UserId` = **Kind-Id** (`com.assemble.nemborn_shared.models.Child.id`), nicht Eltern-Id [CODE]: `save` setzt `DailyMessageData.UserId = child.id`, `postDailyMessage` setzt den Pfad `"%s/users/%d/dailymessages"` mit demselben `UserId`. Kinder kommen aus `Profile.getAllChildrenWithAccess(CHECKIN_MESSAGE)` plus Schalter je Kind (`ChildSelectView.getSwitchState`).

### 1.4 Antwort und Statuscodes
- Der Aufruf nutzt `postJsonRequest(url, String.class, JSONObject, listener)` mit `JsonObjectRequestWithNull(method=1 = POST, ...)`; Timeout 50000 ms, 0 Retries [CODE].
- Antwort: leerer Body wird zu `null` (Erfolg); sonst wird der Body als `JSONObject` geparst; ein Nicht-JSON-Body wird zum `ParseError` (Fehlerpfad) [CODE, `SharedJsonObjectRequestWithNull.parseNetworkResponse`]. Status **251** wird immer als Fehler behandelt [CODE].
- Der Erfolgs-Listener (`VolleyFeedHandles$16`) ignoriert den Inhalt und zählt nur mit; der Aufrufer bekommt `""` [CODE].
- **Die App wertet Fehler nicht aus:** `$16.onError` ruft nach dem letzten Kind ebenfalls `onRequestResponse("")`, `DailyMessageActivity$5.onRequestResponse` zeigt dann "Mitteilung ist abgesendet" (`dailymessage_alert_message_sent`) und beendet die Activity; `$5.onError` ist leer [CODE]. Einziger Statuscode mit eigener Reaktion: **401** = Abmeldung (`ViewUtils.logUserOut`, in `$40`/`$30`) [CODE].
- Konkrete Erfolgs-/Fehlercodes des Servers (200/204/4xx/5xx), Antwortbody: [OFFEN] (HAR). Antwortmodell: keines, `String.class`.

### 1.5 Löschen
- Kein DELETE und kein eigener Endpunkt. `VolleyFeedHandles.deleteDailyMessage(DailyMessage)` baut `DailyMessageData{Message = "", UserId = msg.UserId, date = msg.Date}` und ruft `postDailyMessage` [CODE].
- Der Lösch-Button der Activity (`DailyMessageActivity.deleteDailyMessage`) ist nur sichtbar, wenn ein bestehender Eintrag (`Intent`-Extra `item`) geöffnet wurde; er sendet je ausgewähltem Kind `DailyMessage{UserId = child.id, Date = getDateAtZeroTime(Datum des Pickers)}` [CODE].
- Leere Einträge (`Message == ""`) blendet die Liste aus (`DailyMessageFragment.removeEmptyDailyMessages`) [CODE]. Der Server speichert den Leerstring also offenbar weiter und liefert ihn bei GET zurück [ABGELEITET].

### 1.6 Zweite Nachricht am selben Tag
- Die App kennt keinen Anhängen-Pfad: Tippen auf einen vorhandenen Eintrag öffnet `DailyMessageActivity` mit dem Text und Datum vorbelegt; Speichern sendet erneut denselben POST (`itemClicked` -> `item`, `userid`; `onCreate` -> `message.setText(item.Message)`, `datePicker.setDate(item.Date)`) [CODE].
- Zusammen mit "Löschen = POST mit leerem Text" ist die einzig konsistente Server-Semantik **ein Eintrag je (Kind, Tag), POST ersetzt** [ABGELEITET]. Serverseitig bestätigt: [OFFEN].

## 2. Textlänge und Datumsbereich

### 2.1 Textlänge
- Layout `res/layout/activity_daily_message.xml`: `EditText` (`menu_daily_message_message`) mit `inputType=0x24001` (text | textMultiLine | textCapSentences), Hint "Mitteilung" (`daily_message_activity_hint`), **kein** `android:maxLength`, kein `maxLines` [CODE].
- Im Bytecode von `DailyMessageActivity` (alle Methoden und inneren Klassen) kommen weder `InputFilter`/`setFilters`/`LengthFilter` noch ein Zeichenzähler vor; einzige Längenprüfung ist `message.length() == 0` -> Fehler "Keine Mitteilung geschrieben" [CODE].
- Resource-String zu einem Limit: keiner. `DailyMessageExplained` nennt nur "kann jeder Mitarbeiter sehen, keine persönlichen Informationen" [CODE].
- Die einzigen `maxLength`-Treffer der APK liegen im generischen Formularsystem (`InputFieldValidationFormat.getMaxLength`), nicht in dieser Activity [CODE].
- **Serverseitiges Limit: [OFFEN].** Die 500 in `CHECKIN_MESSAGE_MAX_LENGTH` stammen nicht aus der App.

### 2.2 Datumsbereich
- `CustomDatePickerButton.setMinDate(System.currentTimeMillis() - 1000)`; es wird kein `setMaxDate` gesetzt (Feld bleibt 0, Picker setzt es nur bei `!= 0`) [CODE]. Heute und beliebig weit in der Zukunft sind wählbar.
- Prüfung in `save`: `ViewUtils.isDateBeforeDateOrSameDate(pickerDate, new Date())` liefert true, wenn der gewählte Tag **vor** heute liegt (Methode vergleicht `Calendar.before` auf Tagesbasis, trotz des Namens) -> Fehler `dailymessage_error_date_today_or_future` "Das Datum muss heute sein oder in der Zukunft liegen." [CODE]. Gültig: Datum >= heute (Tagesvergleich).
- Vorbelegung: heute (`new Date()`); beim Bearbeiten das Datum des Eintrags [CODE].
- Obergrenze des Servers: [OFFEN].

## 3. Messenger-Thread-Liste `GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups`

Aufruf `VolleyFeedHandles.getContactBookChildrenWithLatestMessages` -> `getGsonRequest(ContactBookChildItem[].class)`, GET, kein Query [CODE]. Antwort ist ein JSON-**Array** [CODE].

### 3.1 Modell `B.contactbook.models.ContactBookChildItem` (JSON-Name -> Java-Feld, Typ) [CODE]
| JSON | Java | Typ |
|---|---|---|
| `ObjectId` | `objectId` | Integer |
| `Name` | `name` | String |
| `Title` / `Subtitle` / `Section` | `title` / `subtitle` / `sectionTitle` | GenericText |
| `Portrait` | `media` | GenericMedia |
| `PortraitUrl` | `portraitUrl` | String |
| `InstitutionId` | `siteId` | String |
| `ChatId` | `threadId` | String |
| `LastMessage` | `lastMessage` | **String** |
| `LastMessageDate` | `lastMessageDate` | Date (`yyyy-MM-dd'T'HH:mm:ss`, ohne Zone) |
| `HasUnreadMessage` | `hasUnreadMessage` | Boolean |
| `ExcludedFromGroup` | `excludedFromGroup` | Boolean |

### 3.2 Antworten auf die Einzelfragen
- **`lastMessage` ist ein String**, kein Objekt [CODE]. Ob der Text ein Absenderpräfix enthält: [OFFEN] (Struktur-Log).
- **Absendername steht nicht in der Thread-Liste.** Das Listenmodell hat weder `PublisherName` noch ein Mitarbeiter-Kennzeichen [CODE]. `Name` ist der Name von Kind/Gruppe (Listenzeile), nicht der Absender. `Title`/`Subtitle` (GenericText) könnten Zusatztext tragen: [OFFEN].
- **Absender und Mitarbeiter-Kennzeichen nur im Thread-Detail** `GET /ContactBook/GetContactBookByChatId` (`ContactBookModel.Posts[]`): `ContactBookMessagePost` mit `PublisherName`, `PublisherIsEmployee` (Boolean), `PublishedById` (Integer), `PublishDate` (Date), `Message`, `Attachments` [CODE, DEX-Annotationen]. Detail-Hülle: `ChildName`, `ChildObjectId`, `Posts[]`, `IsExcluded` (= `isReadOnly`), `ViewsOfLatestComment[]` (`PostId`, `UserObjectId`, `UserName`, `UserIsEmployee`, `TimeOfView`, `Portrait`) [CODE].
- **Zuordnung Thread -> Kind:** Schlüssel ist das Paar `InstitutionId` + `ChatId` (genau die beiden Parameter von `GetContactBookByChatId`) [CODE]. `ObjectId` ist die Objekt-Id von Kind **oder Gruppe** (Endpunktname "ProxyChildrenAndGroups"); die Detail-Antwort liefert `ChildObjectId` [CODE]. Dass `ObjectId` dieselbe Id wie `Child.id` aus `/users/me` ist, ist [ABGELEITET] (gleicher Typ-Raum wie `ChildBadgeCountModel.ChildObjectId`), nicht belegt. Gruppen-Threads haben vermutlich keine Kind-Id [OFFEN].
- **Zähler:** Je Thread `MessengerBadgeCountModel{ChatId (String), UnreadMessagesCount (int)}` [CODE]; passt zu `ChatId` der Liste (`ParentBadgeCountModel.getCountForThread(threadId)` vergleicht per `equals`) [CODE].

### 3.3 `bagdecount`: Query-Kodierung
`getBadgesCount(parentId, List<Integer> childIds, listener)`: Pfad `"%s/users/bagdecount/%d"` (parentId), danach `Uri.Builder.encodedPath(...)` und **je Kind-Id ein eigenes `appendQueryParameter("childIds", id)`** [CODE]. Ergebnis: wiederholter Parameter `?childIds=1&childIds=2` (kein Komma, keine `[]`). Es ist kein Retrofit im Einsatz, sondern Volley. Antwort `ParentBadgeCountModel{Children[]{ChildObjectId, UnreadMessagesCount}, MessengerThreads[]{ChatId, UnreadMessagesCount}, UnreadNemPostCount}`; diese drei Klassen haben keine `@SerializedName`, JSON-Namen = Java-Namen (PascalCase) [CODE]. `{parentId}` ist `Profile.id` (Eltern-Id) [CODE, `BNetActivity.fetchBadgeData`].

## 4. Lesebestätigung

- Die App ruft nach `GetContactBookByChatId` **keinen** Endpunkt zum Gelesen-Markieren auf. Handler `ContactBookMessagesFragment$5.onRequestResponse` ruft nur interne UI-Methoden (Adapter füllen, scrollen); `ContactBookMessagesFragment` kennt als Netzwerkaufrufe nur `getContactBookMessages`, `postContactBookMessage`, `putContactBookAttachment` [CODE].
- `BadgeHelper.removeBadgeCountFromChildMessage(chatId, ...)` ändert nur die lokale `Profile.getBadgeCounts()`-Liste (kein Netzwerk-Aufruf im Bytecode) [CODE].
- `ContactBookChildListFragment.onResume` ruft `fetchChildrenData()` und `updateBadge()` (erneut `bagdecount`) [CODE]. Die App verlässt sich also darauf, dass der Server den Zähler nach dem Öffnen eines Threads selbst senkt.
- Es gibt im Messenger keinen read/seen/markAsRead-Pfad. Nur das Feed/Bulletin hat `POST ${BaseUrl}/users/{UserId}/readitem/{ObjectId}` (`registerFeedItemRead`); das betrifft den Messenger nicht [CODE].
- Folgerung: **Das Lesen erfolgt serverseitig beim GET von `GetContactBookByChatId`** (einziger Weg, der den Zähler nach dem Öffnen sinken lassen kann) [ABGELEITET]; ebenso `ViewsOfLatestComment` ("Gesehen von") [ABGELEITET]. **Ein reiner GET auf den Thread ist daher NICHT harmlos**: er markiert vermutlich als gelesen und zeigt den Erzieherinnen "gesehen". Live-Beweis [OFFEN].
- Harmlos (kein Nebeneffekt im Code): `GetLatestMessagesForProxyChildrenAndGroups` und `bagdecount` werden von der App auch zum bloßen Auffrischen aufgerufen (`onResume`, `fetchBadgeData`), ohne Lese-Aufruf [ABGELEITET].

## 5. Annahmen der Integration (0.43.0) vs. Befund

| Annahme (0.43.0) | Befund | Korrekturvorschlag |
|---|---|---|
| Datumsformat `yyyy-MM-ddT00:00:00` | **bestätigt** [CODE]: Gson-Muster `yyyy-MM-dd'T'HH:mm:ss`, Uhrzeit per `getDateAtZeroTime` auf 0; keine Zone | beibehalten; in Doku "lokaler Gerätetag, ohne Offset" ergänzen; Tag per HA-Zeitzone bestimmen |
| Body `{Message, UserId, date}` | **teilweise widerlegt** [CODE]: `date` heißt auf dem Draht `Date` (`@SerializedName`) | `build_request_preview`/`checkin_message.py` auf `{"Message", "UserId", "Date"}` ändern; Test und README anpassen |
| `UserId` = Kind-Id | **bestätigt** [CODE] | keine |
| Limit 500 Zeichen (`CHECKIN_MESSAGE_MAX_LENGTH`) | **nicht belegt** [CODE]: App hat kein Limit; Server-Limit [OFFEN] | Konstante als "Schutzgrenze, nicht aus der App" kennzeichnen oder entfernen; Validierung nur: Text nicht leer |
| Validierung Datum >= heute | **bestätigt** [CODE] (Tagesvergleich) | keine |
| Validierung Text nicht leer | **bestätigt** [CODE]; leerer Text = Löschen, daher im Senden-Pfad weiter verbieten | keine; Löschen nur als eigene Aktion |
| Löschen = POST mit leerem `Message` | **bestätigt** [CODE] (`deleteDailyMessage`), mit demselben Pfad, `UserId`, Datum 00:00:00 | Vorschau mit `Message: ""` und dem Datum des Eintrags |
| Mehrere Kinder = mehrere POSTs | **bestätigt** [CODE] | keine |
| zweite Nachricht am selben Tag | **offen** [ABGELEITET]: Bearbeiten = erneuter POST, vermutlich ersetzt | in der Doku "ersetzt vermutlich" schreiben; nicht als Anhängen bauen |
| Erfolg erkennbar am Statuscode | **widerlegt für die App** [CODE]: App zeigt auch bei Fehler "abgesendet" | Integration prüft selbst Status; Antwort leer oder JSON-Objekt; 251 = Fehler |
| Messenger-Felder camelCase (`threadId`, `siteId`) | **widerlegt** [CODE]: Draht-Namen `ChatId`, `InstitutionId`, `Portrait`, `Section`, `LastMessage` | Parser auf PascalCase-Namen umstellen (case-insensitiv beibehalten), `threadId`/`siteId` nicht erwarten |
| Absender aus der Thread-Liste (`sender`, `sender_is_staff`) | **widerlegt** [CODE]: Liste hat nur `LastMessage` (String) | Attribute leer lassen; Absender nur aus Thread-Detail (Lesenebenwirkung, siehe 4) |
| `childIds` als wiederholter Parameter | **bestätigt** [CODE] (`appendQueryParameter` je Id) | `params=[("childIds", id), ...]` bzw. aiohttp-Liste |
| Thread-Abruf "markiert vermutlich gelesen" | **bestärkt** [ABGELEITET] (kein Client-Lese-Aufruf, App lädt Zähler neu) | `GetContactBookByChatId` nicht abrufen, nur Liste und `bagdecount` |

## 6. Offen (nur HAR/Live klärbar)
1. Server-Statuscode und -Body des POST `dailymessages` (200 vs. 204, Fehlertexte).
2. Serverseitiges Längenlimit und Datums-Obergrenze der Check-in-Nachricht.
3. Ersetzt der Server bei gleichem Kind und Tag, oder legt er mehrere Einträge an (GET zeigt es).
4. Setzt `GetContactBookByChatId` serverseitig gelesen (Zähler `bagdecount` vor und nach dem Abruf; nur mit Nutzerzustimmung).
5. Inhalt von `Title`/`Subtitle`/`LastMessage` (Absenderpräfix?) und ob `ObjectId` der `Child.id` entspricht (Struktur-Log, keine Werte).
6. Ob der LKOS-Build den Messenger überhaupt freischaltet (`client_has_contactbook`).
