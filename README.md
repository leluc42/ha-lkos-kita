# HA LKOS Kita (inoffiziell)

Home-Assistant-Custom-Integration für die Kita-App **"LK Osnabrück Kita"**
(Betreiber: LK Osnabrück, technische Basis: Assemble/Nemborn).

> ⚠️ **Rechtlicher Disclaimer**
>
> Dies ist eine **inoffizielle, reverse-engineerte Integration**, die nicht von
> LK Osnabrück, Assemble oder Nemborn autorisiert, unterstützt oder geprüft
> wurde. Sie spricht eine **private, nicht öffentlich dokumentierte REST-API**
> (`https://apilkos.nemborn.com`) an, die ausschließlich für die offizielle
> mobile App gedacht ist. Die Endpunkte und Datenstrukturen wurden durch
> statische Analyse (Dekompilierung) der Android-APK ermittelt, **nicht**
> über eine offizielle API-Dokumentation.
>
> - Diese Integration kann bei jedem App-/Backend-Update **ohne Vorwarnung
>   brechen**.
> - Nutze sie **ausschließlich für den Zugriff auf deine eigenen Daten**
>   (bzw. die deines eigenen Kita-Accounts), nicht für fremde Konten.
> - Es besteht **keine Garantie** für Funktion, Verfügbarkeit oder
>   Datenkorrektheit. Nutzung auf eigenes Risiko.
> - Der Autor steht in keiner Verbindung zu LK Osnabrück, Assemble oder
>   Nemborn.

## Was macht die Integration?

Sie meldet sich mit deinen bestehenden App-Zugangsdaten an der privaten API
an und bildet als Sensoren ab:

- Essensplan für heute
- Tagesbericht (Diary) für heute
- Anzahl Tagesmitteilungen der Erzieher:innen
- Text der letzten (neuesten) Tagesmitteilung (eigener Sensor „Letzte
  Nachricht" pro Kind; voller Text im Attribut `full_text`)
- Anzahl ungelesener Nachrichten
- Kurzfassung des letzten Tagesjournal-Ereignisses (eigener Sensor
  „Letztes Tagesjournal-Ereignis" pro Kind, z.B. `Frühstück - gut`)

Die Daten werden alle 30 Minuten per `DataUpdateCoordinator` abgefragt
(cloud_polling, kein Push/FCM-Empfang, siehe Recon).

## Installation

### Über HACS (empfohlen)

1. HACS → die drei Punkte oben rechts → **Benutzerdefinierte Repositories**
2. Repository-URL hinzufügen: `https://github.com/leluc42/ha-lkos-kita`
   Kategorie: **Integration**
3. "LK Osnabrück Kita" installieren, Home Assistant neu starten.

### Manuell

1. Diesen Ordner `custom_components/lkos_kita/` in dein HA-Config-Verzeichnis
   unter `custom_components/` kopieren.
2. Home Assistant neu starten.

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → "LK Osnabrück Kita"**

1. **Schritt 1**: Benutzername + Passwort deines Kita-App-Accounts eingeben.
2. **Schritt 2 (nur beim allerersten Login auf dieser HA-Instanz)**: Home
   Assistant ist für den Server ein neues "Gerät" und muss per SMS- oder
   E-Mail-Code bestätigt werden ("Instance Trust"). Du erhältst einen Code
   und gibst ihn im zweiten Formular ein.
3. Danach ist die Instanz dauerhaft freigegeben - künftige Neustarts/Reloads
   brauchen keinen erneuten Code.

## ⚠️ Was beim ersten echten Setup noch zu verifizieren ist

Diese Integration basiert auf **statischer Code-Analyse** der Android-APK und
einem einzigen Live-Testlauf, der den Login nicht vollständig durchlaufen
konnte (siehe `docs/recon/` für die vollständigen Recon-Notizen). Konkret
offen:

1. **Header vs. Cookie für den `SessionToken`** (größte Unsicherheit): Die
   App setzt nie einen expliziten `Authorization`-Header; der Client in
   `api.py` behandelt das defensiv - er nutzt automatisch das
   Cookie-Jar der `aiohttp.ClientSession` UND sendet den Token zusätzlich im
   `Assemble-Metadata`-Header sowie einem spekulativen `X-SessionToken`-
   Header. **Wenn nach dem ersten echten Login Folgeaufrufe (`/users/me` etc.)
   mit 401 fehlschlagen**, obwohl Logon/Challenge erfolgreich waren, ist das
   der erste Verdachtspunkt - am besten mit `mitmproxy` während eines echten
   App-Logins mitschneiden und `api.py::_build_headers()` anpassen.
2. **`UseEmail=False` → SMS, `UseEmail=True` → E-Mail**: ungeklärt, ob der
   Account überhaupt eine Telefonnummer hinterlegt hat. Der Config-Flow
   versucht zuerst SMS und fällt bei einem Fehler automatisch auf E-Mail
   zurück - falls das in der Praxis nicht passt, bitte als Issue melden.
3. **Response-Shapes** von `/calendar/details/{itemId}/mealplan`,
   `.../diary`, `/users/{childId}/dailymessages`, `/mailsunread` sind aus
   Modellklassen-Feldnamen rekonstruiert, nicht aus echten JSON-Antworten.
   `sensor.py::_summarize()` ist deshalb bewusst sehr defensiv (mehrere
   mögliche Feldnamen, nie ein Crash bei unbekannter Struktur) - nach dem
   ersten echten Abruf lohnt es sich, die Sensor-Attribute (`raw`) zu prüfen
   und ggf. gezieltere Felder zu mappen.
   **Korrigiert in 0.2.1:** Ein Live-Testlauf zeigte 404 auf
   `/calendar/details/{date}/mealplan`/`.../diary` mit einem rohen
   `yyyy-MM-dd`-Datum. Erneute APK-Analyse ergab: `CalendarDetailsFragment`
   übergibt dort `this.bci.Id` - die **`Id` eines Kalender-Items** aus
   `/calendar/calendaritems/{start}/{end}` (`BaseCalendarItem.Id`, ein
   String, KEIN Datum). `api.py`/`coordinator.py` holen jetzt zuerst die
   Kalender-Items für heute und suchen darin den Eintrag mit
   `ItemType == "MealPlan"`/`"Diary"`, bevor der Detail-Call erfolgt. Fehlt
   ein solcher Eintrag (kein Essensplan/Tagesbericht an dem Tag), bleibt der
   Sensor einfach leer statt einen Fehler zu werfen - **aber auch das ist
   noch nicht live gegen eine echte `/calendar/calendaritems`-Antwort
   verifiziert** (siehe "Noch offen" unten).
   Ebenfalls per APK-Recon gefunden: `DailyMessageFragment.fetchData()`
   ruft `getDailyMessages` mit der **Kind-Id** (`Child.id` aus
   `/users/me` → `Children[]`) auf, nicht mit der eigenen Parent-User-Id.
   Ein Live-Test mit der User-Id lieferte **403**; der Coordinator holt die
   Kind-Id jetzt aus `/users/me` und nutzt sie für diesen Call.
4. **Token-TTL / Refresh**: es gibt keinen dokumentierten Refresh-Endpoint.
   Bei Session-Ablauf meldet die Integration `ConfigEntryAuthFailed`, wodurch
   HA zur Reauth auffordert (erneuter Username/Passwort-Login, ggf. erneut
   mit 2FA, falls die Instanz serverseitig invalidiert wurde).
5. **Korrigiert in 0.2.1:** Ein 403 auf einem einzelnen Endpunkt (live
   beobachtet bei `/users/{id}/dailymessages`, unmittelbar nach einem
   frischen, erfolgreichen Re-Login mit funktionierendem `/users/me`) wurde
   vorher pauschal wie ein 401 als `LkosKitaAuthError` behandelt und riss
   dadurch die **gesamte** Integration mit `ConfigEntryAuthFailed` ab, obwohl
   die Session gültig war. `api.py` unterscheidet jetzt 401/406/410/251
   (`LkosKitaAuthError`, löst Re-Login/Reauth aus) von einem generischen 403
   außerhalb des OTP-Flows (neue `LkosKitaForbiddenError`, Subklasse von
   `LkosKitaApiError`) - letzteres wird vom Coordinator wie die 404-Fälle
   bei mealplan/diary als "Non-fatal endpoint error" geloggt, die übrigen
   Sensoren laufen weiter. Die OTP-spezifische Bedeutung von 403 auf
   `/auth/challenge` ("SMS-Code falsch") bleibt unverändert erhalten.
6. **Noch offen / nächste Schritte:** Ein echter Login-Testlauf sollte
   bestätigen, dass `/calendar/calendaritems/{start}/{end}` tatsächlich
   Items mit `ItemType: "MealPlan"`/`"Diary"` liefert (Feldnamen-Casing,
   ob `Id` wirklich als `item_id` in `/calendar/details/{id}/...`
   funktioniert) und dass `/users/{childId}/dailymessages` mit der
   tatsächlichen Kind-Id kein 403 mehr liefert.

## Icon / Logo

`custom_components/lkos_kita/brand/icon.png` ist ein lokales Integrations-Icon
(192×192, PNG, extrahiert aus dem offiziellen App-Launcher-Icon der APK -
`res/mipmap-xxxhdpi-v4/ic_launcher.webp`, höchste in der APK verfügbare
Auflösung, nach PNG konvertiert).

**Was seit 0.7.0 technisch wirklich funktioniert:**

- Seit **Home Assistant Core 2026.3** gibt es die ["Brands Proxy
  API"](https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/):
  eine Custom-Integration kann ihr Icon/Logo direkt im eigenen Repo mitliefern,
  in einem `brand/`-Unterordner **innerhalb** von
  `custom_components/<domain>/` - **nicht** direkt im Integrations-Ordner
  selbst. HA serviert sie über `/api/brands/integration/{domain}/{image}`
  (authentifiziert, der Frontend-Helper `brandsUrl()` hängt automatisch ein
  Access-Token über den `brands/access_token`-WebSocket-Befehl an).
  Lokale Bilder haben **Vorrang** vor dem zentralen Brands-Repo.
- Deshalb liegt das Icon jetzt unter `custom_components/lkos_kita/brand/icon.png`
  (vorher fälschlich direkt im Integrations-Ordner - das wurde von HA **nie**
  aufgegriffen, siehe unten).
- **Voraussetzung:** Die HA-Instanz muss **Core ≥ 2026.3** laufen. Auf älteren
  Versionen bleibt das Icon unsichtbar, ganz unabhängig davon, wo die Datei
  liegt - es gibt dafür keinen Workaround ohne Core-Update.
- Damit HA das neue Bild tatsächlich auflöst, muss zusätzlich `manifest.json`
  (`version`) hochgezählt werden (bereits in 0.7.0 geschehen) - sonst wird ein
  evtl. gecachter Integrationsstand ohne das Bild weiterverwendet.

**Warum ein `icon.png` direkt im Integrations-Ordner (vor 0.7.0) NIE
aufgegriffen wurde - das war kein Bug, sondern erwartetes Verhalten vor
2026.3:**

- Vor der Brands-Proxy-API bezog HA Integrations-Icons ausschließlich aus dem
  zentralen, separat gepflegten
  [`home-assistant/brands`](https://github.com/home-assistant/brands)-Repository
  (CDN unter `brands.home-assistant.io`), per `domain`-Verzeichnis unter
  `custom_integrations/<domain>/`. Eine beliebige Datei im eigenen
  Integrations-Ordner hatte darauf keinen Einfluss.
- Für HA-Instanzen auf **älterem Core (< 2026.3)** gilt das nach wie vor: dort
  bleibt eine Einreichung als Pull Request gegen `home-assistant/brands`
  (neuer Ordner `custom_integrations/lkos_kita/` mit `icon.png`, optional
  `logo.png`/`icon@2x.png`/`dark_icon.png`, siehe das Repo-README für das
  exakte Dateiformat) **der einzige Weg**, das Icon dort sichtbar zu machen.
  Das ist unabhängig vom Code dieses Repos, braucht kein Release hier und
  wurde für dieses Projekt (Stand 0.7.0) **nicht** eingereicht, weil die
  lokale `brand/`-Lösung für aktuelle Core-Versionen bereits ausreicht.
- HACS' eigenes Marketplace-Listing (das Icon **vor** der Installation) nutzt
  einen separaten Pfad (`https://brands.home-assistant.io/marketplace/[domain]/icon.png`),
  der weiterhin nur über Daten aus dem Brands-Repo bzw. aus einem veröffentlichten
  Release des Projekts befüllt wird - das `brand/`-Ordner-Bild hilft erst
  **nach** der Installation (Geräte-/Integrations-Ansicht).

Rechtlicher Hinweis: Das Icon stammt aus der offiziellen, proprietären App
und wird hier ausschließlich zur **Wiedererkennung innerhalb von Home
Assistant** für Nutzer der inoffiziellen Integration verwendet - siehe den
Disclaimer oben.

## 🧪 Experimentelle Krankmeldung (Dry-Run)

> ⚠️ **EXPERIMENTELL, DRY-RUN-ONLY — es wird NICHTS an die echte API gesendet.**

Seit Version 0.16.0 gibt es den Service `lkos_kita.krankmeldung_dry_run`. Er
baut den vollständigen Request, den eine neue Krankmeldung (`POST
/users/{UserId}/absence`, DTO `AbsenceData`) an die echte LKOS-Kita-API
auslösen würde — Methode, URL (mit der echten `UserId` des gewählten
Kindes), Headers (inkl. der gleichen Auth-/Session-Token-Vorbereitung wie
bei normalen Lesezugriffen) und JSON-Body — und zeigt ihn nur als
`persistent_notification` an. Der eigentliche Versand
(`await client._request(...)`/ein echter `aiohttp`-Call) ist in diesem
Service **absichtlich nicht vorhanden**, nicht nur auskommentiert — es gibt
aktuell schlicht keinen Code-Pfad, der einen echten Request losschickt.

**Felder:** `device_id` (Kind-Auswahl über einen Geräte-Selektor dieser
Integration), `type` (`Illness`/`DayOff`), `first_absent_day`,
`last_absent_day` (beide Datumsfelder), optional `comment`, `cause`.

**Warum nur Dry-Run, und warum das so bleiben muss, bis mehr verifiziert
ist:** Pfad, Methode, DTO-Felder (`Type`, `UserId`, `FirstAbsentDay`,
`LastAbsentDay`, `Comment`, `Cause`) und das Datumsformat
(`yyyy-MM-dd'T'HH:mm:ss`) sind zweifach unabhängig aus der dekompilierten
APK verifiziert (siehe `lkos-kita-illness-write-recon.md`). **Nicht**
verifiziert — weil dafür ein echter Netzwerk-Mitschnitt nötig wäre, der
bisher nicht gemacht wurde:

1. **Auth-Transport**: ob der Server den Session-Token wirklich per Cookie
   oder per Header erwartet (siehe `api.py`-Moduldocstring, Punkt 1) — ein
   genereller, nicht Krankmeldungs-spezifischer offener Punkt, der aber
   bei einem echten Schreib-Call mit echten Konsequenzen (eine echte
   Krankmeldung bei der Kita) besonders schwer wiegt.
2. **Response-Shape**: ob/wie der Server die neu vergebene Absence-`Id`
   zurückgibt (`AbsenceData` hat laut Dekompilierung selbst kein `Id`-Feld).
3. **Serverseitiges Pflichtfeld-Verhalten** bei fehlendem `Comment`/`Cause`
   (400 vs. still akzeptiert) — im UI der Original-App nur clientseitig
   erzwungen, serverseitig nicht geklärt.

Ein echter Sende-Pfad (der tatsächlich `POST`/`PUT`/`DELETE` an
`/users/{UserId}/absence` bzw. `/absence/{Id}` schickt) sollte **erst nach
einem echten HAR-/mitmproxy-Mitschnitt** der offiziellen App beim
Anlegen/Ändern/Löschen einer echten Krankmeldung gebaut werden — und dann
weiterhin nie vollautomatisch (immer mit explizitem Bestätigungsschritt
durch die Nutzerin/den Nutzer), siehe die Einschätzung in Abschnitt
„Einschätzung für eine spätere Implementierung" des Recon-Dokuments.

## Entwicklung / Tests

```bash
pip install -r requirements_test.txt
pytest tests/test_api.py -v
```

Die Tests mocken alle HTTP-Aufrufe (`aioresponses`) gegen die in den
Recon-Dokumenten beobachteten bzw. abgeleiteten Response-Formate und prüfen
reine Client-Logik (Statuscode-Behandlung, Header-Aufbau, Token-Extraktion).
Sie beweisen **nicht**, dass die echten Response-Felder exakt so aussehen.

## Architektur

```
custom_components/lkos_kita/
├── __init__.py        # Setup/Unload des Config Entry + Device-Removal-Hook
├── api.py             # HTTP-Client für apilkos.nemborn.com
├── brand/
│   └── icon.png        # Lokales Brand-Icon (HA ≥ 2026.3, Brands Proxy API)
├── config_flow.py      # mehrstufiger Login-Flow (Passwort -> OTP)
├── const.py            # Domain, URLs, Konfig-Keys
├── coordinator.py      # DataUpdateCoordinator (30 Min Poll-Intervall)
├── manifest.json
├── sensor.py            # Essensplan/Diary/Nachrichten-Sensoren
├── strings.json
└── translations/
    ├── de.json
    └── en.json
```

## Verwaiste Entities nach dem Archiv-Filter-Fix (0.5.x → aktuell) manuell entfernen

Vor dem Archiv-Filter-Fix (`96e2d5f`) konnte ein Bug dazu führen, dass eine
**zweite, fälschlich durchgerutschte Kind-Id** (z.B. die ID des
Archiv-Eintrags, die zufällig mit der eigenen Parent-User-Id
übereinstimmte) kurzzeitig eine eigene Kind-Instanz mit eigenem Device/
eigenen Entities erzeugt hat - erkennbar an doppelten Kind-Devices mit
scheinbar passendem Namen, z.B. `calendar.lkos_kita_<username>_<kindname>`
oder `sensor.lkos_kita_<username>_<kindname>_*` (die genaue
Entity-ID-Form hängt vom HA-Slug zum Zeitpunkt der Erstellung ab).

Seit dem Fix wird diese zweite, fehlerhafte Kind-Id nicht mehr erzeugt -
**Home Assistant entfernt solche verwaisten Entities aber nicht automatisch**,
sie bleiben als `unavailable` in der Entity-Registry stehen.

**Bewusste Design-Entscheidung:** Diese Integration entfernt solche
verwaisten Entities/Devices **nicht automatisch** beim Setup. Eine
automatische Bereinigung würde voraussetzen, zuverlässig zwischen "vom
Coordinator aktuell nicht mehr erzeugt, weil wirklich verwaist" und
"vom Coordinator aktuell nicht erzeugt, weil ein API-Call gerade
transient fehlgeschlagen ist" zu unterscheiden (`coordinator._ensure_children()`
schlägt bei einem `/users/me`-Fehler bewusst non-fatal fehl und liefert
dann eine leere Kinderliste, ohne die Config-Entry-Einrichtung
abzubrechen - siehe `coordinator.py`). Eine automatische Löschung auf
dieser Basis könnte im ungünstigen Fall ein echtes, aktuell nur kurzzeitig
nicht erreichbares Zusatz-Kind-Device mitreißen. Das Risiko einer
versehentlichen Löschung echter Daten wiegt schwerer als der Komfort
einer automatischen Bereinigung - deshalb hier die manuelle Anleitung:

**So entfernst du die verwaisten Entities in der HA-UI:**

1. **Einstellungen → Geräte & Dienste → Entitäten**
2. Oben rechts nach **"Nicht verfügbar"** filtern (oder den Integrations-
   Filter auf "LK Osnabrück Kita" setzen und manuell nach Einträgen mit
   grauem "nicht verfügbar"-Status suchen).
3. Prüfe bei jedem gefundenen Eintrag, ob er zu einem **doppelten/alten**
   Kind-Device gehört (meist erkennbar an einer zweiten, inzwischen nicht
   mehr existierenden Geräte-Karte mit demselben oder ähnlichem Kind-Namen
   wie dein echtes, weiterhin aktualisiertes Kind-Device).
4. Die betroffenen Entities markieren (Mehrfachauswahl per Checkbox) →
   **Löschen**. Falls alle Entities eines Geräts entfernt wurden, kannst
   du danach auch das verbliebene leere Gerät unter **Einstellungen →
   Geräte & Dienste → Geräte** suchen und einzeln löschen.
5. Nach einem Neustart/Reload der Integration werden nur noch die
   aktuell aktiven, nicht-archivierten Kinder neu erzeugt - die
   gelöschten verwaisten Einträge kommen nicht zurück, solange sich an
   deinem Account nichts ändert.

**Vorsicht:** Lösche nur Entities, die eindeutig als "nicht verfügbar"
markiert sind UND zu `lkos_kita` gehören. Ein kurzfristig "nicht
verfügbar" wirkendes, aber eigentlich aktives Kind-Device (z.B. durch
einen vorübergehenden API-Fehler) sollte stattdessen einfach einmal neu
geladen werden (**Einstellungen → Geräte & Dienste → LK Osnabrück Kita →
Neu laden**), bevor du irgendetwas löschst.

## Verwaistes Gerät über die HA-UI löschen

Seit 0.7.0 implementiert die Integration den Standard-Hook
`async_remove_config_entry_device` (siehe
[Device Registry Doku](https://developers.home-assistant.io/docs/device_registry_index/)).
Dadurch lässt sich ein Gerät jetzt direkt über **Einstellungen → Geräte &
Dienste → Geräte → (Gerät) → Löschen** entfernen, wenn HA es als entfernbar
anbietet - vorher scheiterte das immer mit "Config entry does not support
device removal", weil der Hook komplett fehlte.

**Wie die Integration entscheidet, ob ein Gerät entfernt werden darf:**

HA ruft den Hook erst auf, wenn der Nutzer den Löschvorgang in der UI bereits
bestätigt hat. Die Integration selbst prüft dann zusätzlich, sicherheitshalber,
ob das Gerät nach dem aktuellen, live abgefragten `coordinator.children`-Stand
noch zu einem wirklich aktiven Kind (oder dem Account-Aggregat-Gerät) gehört:

- **Gehört das Gerät zu einem aktuell aktiven Kind/Aggregat** → `False`
  (Löschung abgelehnt). Das verhindert, dass jemand versehentlich das Gerät
  eines echten, weiterhin verwendeten Kindes löscht.
- **Gehört das Gerät zu keinem aktuell aktiven Kind** (z.B. genau die in
  "Verwaiste Entities ... manuell entfernen" oben beschriebenen alten
  Duplikat-Kind-Devices) → `True` (Löschung erlaubt).
- **Konnte gerade gar keine aktive Kinderliste ermittelt werden** (z.B.
  transienter `/users/me`-Fehler, siehe `coordinator.py` `_ensure_children`)
  → `False` (sicherheitshalber abgelehnt, statt zu raten).

Das Löschen der **Entities** eines Geräts (z.B. über den Entitäten-Filter)
war schon vorher möglich und bleibt wie oben beschrieben manuell - der neue
Hook betrifft nur das **Geräte**-Löschen selbst.

## Lizenz

MIT, siehe `LICENSE`.
