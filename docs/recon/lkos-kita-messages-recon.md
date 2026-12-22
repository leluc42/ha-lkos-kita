# Recon: "Nachrichten" / Messenger (LK Osnabrück Kita 3.3.2002)

Typ: Referenz (statische App-Analyse, kein Live-Zugriff, keine echten Daten).
Quelle: androguard-Index der APK `dk.assemble.lkos.parent` 3.3.2002
(Bytecode: const-string, const-class, Methodenaufrufe; Ressourcen aus `resources.arsc`, Sprache `de`).
Der alte jadx-Baum existiert nicht mehr (`cache/scratch/lkos-apk` fehlt); Belege daher als
`Klasse.Methode` (Bytecode), nicht als Datei:Zeile. Index: `cache/scratch/ag/ag_index.json` (19441 Klassen).

Legende: **[CODE]** im Bytecode belegt, **[ABGELEITET]** aus Code geschlossen, **[OFFEN]** nur live/HAR klärbar.

## 0. Kernergebnis

Die App kennt **drei** Dinge, die in der deutschen Oberfläche "Nachrichten" heißen oder so wirken.
Nur eines davon liest die Integration heute richtig:

| # | Bildschirm | de-Titel | Endpunkt-Familie | Integration heute |
|---|---|---|---|---|
| A | Postfach `PostBoxFragment` (More-Menü `MAIL_INBOX`) | "Nachrichten" (`drawer_nav_mail`), Unterordner "Posteingang" | `GET /mails`, `/mailsunread` (BaseUrl) | liest, live leer |
| B | `BulletinFragment` | **"Nachrichten"** (`R.string.bulletins`), Feature-Label `client_has_bulletin` = "Beiträge" | `GET /users/{parentId}/bulletin?skip&take[&limitToUser]` (BaseUrl) | Bulletin-Sensor vorhanden |
| C | Messenger/Kontaktbuch `ContactBookChildListFragment` | "Messenger" (`contact_book_title`) | `GET /ContactBook/...` (BaseUrl, **nicht** `${RestAPI}`) | **nicht gelesen** |

Wichtig: `${RestAPI}...GetNotInitiatedThreads` ist **nicht** die Liste bestehender Threads, sondern die Liste
der Chats, die man **neu anlegen** kann ("Neues Thema", `messenger_button_add_new_thread`;
leer: "Derzeit sind keine Chats verfügbar"). [CODE] `ContactBookChildListFragment.requestThreads` ->
`VolleyFeedHandles.messengerUninitializedThreads` -> Modell `CreateThreadModel{unInitializedThreads[]}`,
Element `UnInitializedThread{title, icon, path}`; `path` geht an `messengerCreateThread` (Schreibaufruf).
Der Messenger liest also **keine** Nachrichten über `${RestAPI}`, deshalb ist die Brand-Config für das
Lesen **nicht nötig**. [CODE]

Zu prüfen vor dem Bau: Der Nutzer meint wahrscheinlich B (Bulletin, im Deutschen "Nachrichten") oder C
(Messenger). B ist schon angebunden; wenn der Bulletin-Sensor die Kita-Nachrichten nicht zeigt, ist C der
Kandidat. [OFFEN, per Debug-Log klärbar]

## 1. Endpunkte (Liste / Thread / einzelne Nachricht)

Alle Aufrufe laufen über `VolleyFeedHandles.getGsonRequest` -> `GsonRequest(method=0)`, also **GET**
(`const/4 v1, 0` vor dem Konstruktor, [CODE]). Basis `VolleyFeedHandles.baseUrl` =
`https://apilkos.nemborn.com` (Konstruktor, [CODE]) = dieselbe Basis wie die Integration.

### C. Messenger (Kontaktbuch)

| Zweck | Methode, Pfad, Query | Client-Methode | Antworttyp |
|---|---|---|---|
| Thread-Liste (je Kind/Gruppe, mit letzter Nachricht) | `GET {Base}/ContactBook/GetLatestMessagesForProxyChildrenAndGroups` (kein Query) | `getContactBookChildrenWithLatestMessages` | `ContactBookChildItem[]` |
| Nachrichten eines Threads | `GET {Base}/ContactBook/GetContactBookByChatId?institutionId={siteId}&chatid={threadId}` | `getContactBookMessages(siteId, threadId, l)`; Aufruf in `ContactBookMessagesFragment.fetchData` mit `messengerChild.siteId`, `messengerChild.threadId` | `ContactBookModel` |
| Ungelesen-Zähler | `GET {Base}/users/bagdecount/{parentId}?childIds={id}&childIds={id}...` (Tippfehler "bagde" im Pfad) | `getBadgesCount`, Aufruf `BNetActivity.fetchBadgeData` (parentId = `Profile.id`, childIds = alle Kind-`id`) | `ParentBadgeCountModel` |
| Anhang-Bild | `GET {Base}/contactbook/image/{id}?maxWidth={n}` | `getContactBookAttachmentUrl` | Bild |
| Neue Threads anlegbar | `GET ${RestAPI}api/v1/mobile/dialog/GetNotInitiatedThreads?childId={childObjectId}` | `messengerUninitializedThreads` | `CreateThreadModel` |

Es gibt **keinen** eigenen Einzelnachricht-Endpunkt: `GetContactBookByChatId` liefert den ganzen Thread
(`contactBookMessagePosts[]`). [CODE]/[ABGELEITET]

Schreibend (nicht anbinden): `POST {Base}/ContactBook/MultiPartFormContactBookMessage` (Body: Gson von
`ContactBookMessagePostDtm{ChildId, InstitutionId, Message, ThreadCommentId}`),
`{Base}/ContactBook/AttachFileToContactBookMessage` (Multipart, `FileUploadAttachment`),
`messengerCreateThread(path)` (Methode nicht aus Bytecode eindeutig; als schreibend behandeln). [CODE]

### B. Bulletin ("Nachrichten" im Bulletin-Tab)

`GET {Base}/users/{parentId}/bulletin?skip={n}&take={n}[&limitToUser={childId}]`
(`getBulletinItems`); Feed-Variante `GET {Base}/users/{id}/feed?skip&take[&limittouser][&search][&filter]`
(`getFeedItems`). Als gelesen markieren: `registerFeedItemRead` -> `${BaseUrl}/users/{UserId}/readitem/{ObjectId}`
(Typ POST, schreibend). [CODE]

### A. Mail-Postfach

`GET {Base}/mails?mailfolder={n}&pagenumber={n}&pagesize=20` (`getPostForMailbox`),
Suche `...&searchwords={s}&pagenumber&pagesize=20`, `GET {Base}/mailsunread` (Antworttyp `Integer`,
`const-class java.lang.Integer`). Schreibend: `PUT /mails?id={id}&mailOpened=true` (`putMailRead`),
`PUT /mails?destMailFolder={n}&id={id}`, `PUT /mails?id={id}&undo=1`, `DELETE /mails?id={id}`.
Ordner-Id des Posteingangs bleibt unklar (Menü kennt Posteingang/Archiv/Verschickt/Papierkorb). [CODE]/[OFFEN]
Unterschied zum Messenger: Mail = klassische Nem-Post-Mails (`PostMessage`, Ordner, Seitennummer), Messenger =
Chat-Threads je Kind/Gruppe (`threadId`, `siteId`). Push-Texte getrennt (`notification_handler_nempost_mail`
vs. `notification_handler_contactbook_message_for_child`). [CODE]

## 2. `${RestAPI}`: Ermittlung und Auth

- Platzhalter `${RestAPI}` wird in `UrlHandler.getPlaceholderMap()` aus `NBVariables$ParentApp.getRestApi()`
  gefüllt. [CODE]
- `ParentApp.setRestApi` wird **nur** in `AuthActivity$requestStyleGuide$listener$1.onRequestResponse` gesetzt,
  Wert = `NBStyle.brand().getPath_rest_api()` aus der Antwort. [CODE]
- Die Antwort kommt von `AuthActivity.requestStyleGuide` -> `VolleyFeedHandles.styleGuide` ->
  `GET {BaseUrl}/status/styleConfig` (`RequestPath.STYLE_CONFIG`, Platzhalter `${BaseUrl}` =
  `https://apilkos.nemborn.com` laut `UrlHandler.getStringPath`), Antworttyp `Branding`, Feld
  `path_rest_api` (String; daneben nur Farben/Fonts `customer_*`, `default_*`). [CODE]
- Fallback beim Start: `NBStyle.loadBrand` liest die gebündelte Raw-Resource `branding_style`
  (Gson -> `Branding`); ob dort `path_rest_api` steht, ist nicht geprüft. [OFFEN]
- Header/Auth der neuen API: `GsonRequest.addStandartHeaders` -> `RequestUtils.addStandartHeaders` setzt nur
  `User-Agent: NemDialogApp/0.4 (Foobar)` und `Assemble-Metadata` (JSON). Kein Bearer, kein eigener
  Token-Header, **unabhängig vom Host**. Die Session läuft also wie bei der Basis-API (Cookie; Integration
  sendet zusätzlich `X-SessionToken`). Ob der `${RestAPI}`-Host dieselbe Session akzeptiert (Cookie-Domain!),
  ist [OFFEN]: ein Cookie gilt nur für seinen Host; die App nutzt dieselbe Volley-Queue/Cookie-Verwaltung.
- Aufruf, den die Integration mit vorhandenem Login machen könnte: `GET /status/styleConfig` auf der
  Basis-URL, Feld `path_rest_api` lesen (nur zur Diagnose/Debug-Log). Ob der Endpunkt vor dem Login
  oder mit Session geht, ist [OFFEN] (die App ruft ihn in `AuthActivity`, also vor dem Login). Für das
  Lesen der Nachrichten wird er **nicht** gebraucht (siehe 0).
- Fehlerbehandlung: `VolleyFeedHandles$32.onErrorResponse`: Status **401** -> `ViewUtils.logUserOut`
  (App meldet ab), jeder Status geht danach an `onError(body, status, bytes)`. [CODE]

## 3. Antwortmodelle (nur Feldnamen)

Gson-Format: `yyyy-MM-dd'T'HH:mm:ss` (ohne Zeitzone, `GsonRequest.getGson`) [CODE]. Feldnamen sind
Java-Feldnamen; Gson ohne Naming-Policy, der Server liefert Pascal- oder camelCase wie in den Klassen
(Messenger-Listenmodell camelCase, Badge-Modell PascalCase). Case-insensitiv lesen (`common.get_ci`).

- `ContactBookChildItem` (Thread-Liste): `objectId` (Integer), `name`, `title`/`subtitle`/`sectionTitle`
  (GenericText), `media`, `portraitUrl`, `siteId` (String, = institutionId), `threadId` (String, = chatid),
  `lastMessage`, `lastMessageDate` (Date), `hasUnreadMessage` (Boolean), `excludedFromGroup` (Boolean).
- `ContactBookModel` (Thread-Detail): `childObjectId` (int), `childName`, `isReadOnly` (bool),
  `contactBookMessagePosts[]`, `viewsOfLatestComment[]`, `ViewersOfLatestMessageString`.
- `ContactBookMessagePost`: `message`, `publishDateTime` (Date), `publishDateString`, `publisherName`,
  `publishedById` (Integer), `publisherIsEmployee` (Boolean), `isLastMessage`, `portrait`,
  `contactBookMessageAttachment[]`, `translated`.
  Absender: `publisherName`/`publisherIsEmployee` (Namen nie in Attribute übernehmen).
- `ContactBookMessageAttachment`: `id`, `fileName`, `fileExtension`, `fileObjectId`, `filePath`, `sortOrder`.
- `ViewsOfLatestComment` (Lesestatus "Gesehen von"): `postId`, `userObjectId`, `userName`,
  `userIsEmployee`, `timeOfView` (Date), `portrait`.
- Zähler `ParentBadgeCountModel`: `Children[]` = `ChildBadgeCountModel{ChildObjectId (int),
  UnreadMessagesCount (int)}`, `MessengerThreads[]` = `MessengerBadgeCountModel{ChatId (String),
  UnreadMessagesCount (int)}`, `UnreadNemPostCount` (int, = ungelesene Mails/Nem-Post). [CODE]
  Nicht geklärt, ob `Children[].UnreadMessagesCount` Messenger oder Bulletin zählt. [OFFEN]
- `CreateThreadModel`: `unInitializedThreads[]` = `UnInitializedThread{title, icon, path}`. [CODE]
- `PostMessage` (Mail): `MailId`, `MailFolder`, `Subject`, `FromName`, `FromEmail`, `ToName`, `ToEmail`,
  `Body`, `TimeStamp` (Date), `MailOpened` (bool, Lesestatus), `AttachmentCount`, `Attachments`,
  `ItemNo`, `ItemCount`, `NemBoernRecipientCpr`, `Cpr` (personenbezogen, nie ausgeben).
- Messenger-Lesestatus: pro Thread `hasUnreadMessage`; pro Nachricht keine Lese-Flag, nur
  `viewsOfLatestComment`. `ChildMessageDataDtm{ChildId, HasUnreadMessage, LastMessage, LastMessageDate}`
  existiert als Modell, ein Abruf dafür ist nicht gefunden. [CODE]/[OFFEN]
- Hüllenform (flache Liste vs. Wrapper): Listen als Array (`const-class [ContactBookChildItem`), Detail als
  Objekt. Bei Mail kam live `[]`; Hüllen sind sonst nur mit Live-Payload belegbar. [OFFEN]

## 4. Lesend vs. schreibend

| Aufruf | Art | Für Anbindung |
|---|---|---|
| `GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups` | lesend | ja |
| `GET /ContactBook/GetContactBookByChatId` | lesend [ABGELEITET]: App schickt danach keinen Lese-Aufruf (`ContactBookMessagesFragment$5` ruft nur UI-Methoden); ob der Server serverseitig "gesehen" setzt (`ViewersOfLatestMessage`), ist [OFFEN] | erst nach HAR |
| `GET /users/bagdecount/{parentId}?childIds=` | lesend | ja |
| `GET /users/{parentId}/bulletin`, `/feed` | lesend | schon da (Bulletin) |
| `GET /mails`, `/mailsunread` | lesend | schon da |
| `GET /status/styleConfig` | lesend | nur Diagnose |
| `GET ${RestAPI}...GetNotInitiatedThreads` | lesend, aber ohne Nutzen (nur Anlegbares) | nein |
| `POST /ContactBook/MultiPartFormContactBookMessage`, `AttachFileToContactBookMessage`, `messengerCreateThread` | schreibend | nein |
| `PUT /mails?...mailOpened=true`, `...move`, `...undo`, `DELETE /mails`, `POST readitem` | schreibend | nein |

Risiko "Thread abrufen markiert gelesen" [OFFEN]: Für einen reinen Zähler daher zuerst `bagdecount`
und die Thread-Liste (`lastMessage`, `lastMessageDate`, `hasUnreadMessage`) nutzen, **nicht**
`GetContactBookByChatId`.

## 5. Pagination, Filter, Fehler

- Messenger: keine Pagination, kein Datumsfilter; Parameter nur `institutionId`+`chatid` (Detail) bzw.
  `childId` (nur Anlegbares) bzw. `childIds` (Badge, wiederholter Parameter). [CODE]
- Bulletin: `skip`, `take`, `limitToUser` (Kind). Feed: `skip`, `take`, `limittouser`, `search`, `filter`.
- Mail: `mailfolder`, `pagenumber`, feste `pagesize=20`, `searchwords`.
- Fehler: 401 -> App-Abmeldung (`logUserOut`); alle anderen Codes werden als Text/Status an den Listener
  gereicht, die Messenger-UI zeigt nur einen Toast ("Abfragen von Daten"/Fehler). Retry-Policy:
  Timeout 50000 ms, 0 Retries, Backoff 1.0 (`getGsonRequest`). [CODE]
- Sonderfälle: `isReadOnly` (Nutzer nimmt am Chat nicht mehr teil, `messenger_thread_picker_read_only`);
  `excludedFromGroup`; leere Liste -> `contact_book_no_messages`. [CODE]
- Feature-Flag `client_has_contactbook` (`CustomerFeatureType.MESSENGER`) pro Kind, Recht
  `role_has_create_messenger_threads` fürs Anlegen. Für den LKOS-Build ist `hasContactbook` in der Recon
  (`lkos-kita-api-recon-decompiled.md`, Zeile ~219) **nicht** aufgeführt, `hasBulletin=true`. Antwort auf
  den Kontaktbuch-Endpunkt kann daher 403/404/leer sein, wenn LKOS den Messenger nicht nutzt. [OFFEN]

## 6. Empfehlung

Reihenfolge (jeweils nur lesend, fail-open, `_cached_slow`):

1. **Zuerst klären, was der Nutzer sieht**: Hat die App den Reiter/Menüpunkt "Messenger"? Sonst ist
   "Nachrichten" = Bulletin (B), schon angebunden: dann nur prüfen, warum der Bulletin-Sensor leer/veraltet
   ist (Live-Payload, `PublishDate`, `limitToUser`).
2. Kleinster Messenger-Umfang (neuer Sensor, falls C bestätigt):
   - Sensor "Ungelesene Messenger-Nachrichten" = Summe `MessengerThreads[].UnreadMessagesCount` aus
     `GET /users/bagdecount/{parentId}?childIds=...` (ein Aufruf, alle Kinder).
   - Sensor "Letzte Messenger-Nachricht": aus `GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups`
     neueste `lastMessageDate`; State = Datum, Attribute `last_message` (gekürzt), `unread_threads`
     (Anzahl mit `hasUnreadMessage`), keine Namen, keine Ids.
   - Kein Aufruf von `GetContactBookByChatId` im ersten Schritt (Lese-Nebenwirkung unklar).
3. `${RestAPI}`/`styleConfig` nicht anbinden (kein Lesenutzen).

Annahmen, die HAR oder Debug-Log nach dem ersten Abruf bestätigen müssen (Strukturlog wie bei `/mails`:
Typ, Länge, Schlüsselnamen, keine Werte):
- `/ContactBook/GetLatestMessagesForProxyChildrenAndGroups` liefert 200 mit Array (nicht 403/404) für das
  LKOS-Konto; Feldschreibweise (camel/Pascal); Datumsformat naiv, Zeitzone.
- `bagdecount`: Pfad mit `bagde`, wiederholter Query-Parameter `childIds`, `{parentId}` = `/users/me`-Id
  (nicht Kind-Id); Feldnamen `MessengerThreads[].ChatId`/`UnreadMessagesCount`, `UnreadNemPostCount`.
- Cookie/Session reicht auf der Basis-API (gilt schon); `GetContactBookByChatId` setzt serverseitig nicht
  "gesehen" (nur per HAR einer realen App-Sitzung prüfbar, App-Aufruf vs. Server-Effekt).
- Ob "Nachrichten" des Nutzers Bulletin (B), Mail (A) oder Messenger (C) ist.
- Vorbehalt: GET/POST-Methode von `messengerCreateThread` und `registerFeedItemRead` nicht aus dem Bytecode
  eindeutig; wegen Schreibcharakter ohnehin ausgeschlossen.
