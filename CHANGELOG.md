# Changelog

Format orientiert an [Keep a Changelog](https://keepachangelog.com/).

## [0.49.4] - 2026-12-24
### Geändert
- Sensor **Betreuungsplan** (`care_schedule`) ist standardmäßig
  deaktiviert (live liefert die Einrichtung keinen Wochenplan). Bestehende
  Installationen: einmalig beim Setup `disabled_by=integration`, aber nur
  wenn der Sensor nicht schon deaktiviert ist; der Merker
  `care_schedule_default_disabled_v1` in den Eintragsdaten verhindert, dass
  ein später wieder aktivierter Sensor erneut deaktiviert wird. Je Kind.
- `GET /users/ID/schedule` wird nur noch abgerufen, wenn der
  Betreuungsplan-Sensor des Kindes aktiviert ist; sonst kein Request.
  Nach dem Aktivieren lädt Home Assistant die Integration neu, danach
  kommen die Daten.

## [0.49.3] - 2026-12-24
### Geändert
- Verlauf-Sensor (unique_id `…_daily_messages`) einheitlich benannt: Trägt
  er noch eine Alt-ID, die nicht mit dem Kindnamen beginnt (Muster
  `sensor.lkos_kita_<konto>_tagesmitteilungen`), benennt die Integration ihn
  beim Setup einmalig auf **`sensor.<kind>_tagesmitteilung_verlauf`** um,
  sofern diese ID frei ist; sonst bleibt die alte ID und eine Warnung steht
  im Log. Idempotent, je Kind; Suche über die unique_id. Neuinstallationen
  erhalten diese ID bereits direkt. Andere Entity-IDs (Gesamt-Sensor,
  `calendar.*`) bleiben unverändert. Automationen/Dashboards mit der alten
  ID müssen angepasst werden.

## [0.49.2] - 2026-12-24
### Behoben
- Warnung von Home Assistant „accesses ChildDeviceEntry.via_device_id“
  (ab HA 2027.9 ein Fehler): Die Migration aus 0.45.0 liest
  `via_device_id` bei Untergeräten (Child Devices) nicht mehr. Erkannt
  werden sie am Typ `ChildDeviceEntry` bzw. an gesetzter `parent_device_id`;
  nur klassische Geräte ohne Eltern-Id mit verbliebenem via-Link werden
  weiterhin bereinigt. Keine Änderung an Geräten, Entity-IDs oder
  unique_ids.

## [0.49.1] - 2026-12-24
### Geändert
- Technische Schulden: Die Registry-Ids der Kind-Geräte (Eltern der
  Untergeräte) liegen nicht mehr in einem modulweiten Cache, sondern je
  Config-Entry in `hass.data["lkos_kita"][entry_id]` und werden beim
  Entladen entfernt. Zwei Konten (Config-Entries) beeinflussen sich nicht,
  ein Reload legt die Ids neu an. Buttons, Selects, Texte, Datum, Zeit und
  Sensoren reichen dafür `hass` an die Geräte-Zuordnung durch. Keine
  Änderung an Entity-IDs, unique_ids oder Geräten.

### Dokumentation
- Mehrere Kinder: Laut HA-Entwicklerdoku zu Child Devices setzt das
  Frontend den Namen des Kind-Geräts bei Bedarf selbst vor den Anzeigenamen;
  die Namen bleiben deshalb unverändert. Das Attribut `friendly_name`
  enthält den Kindnamen weiterhin nicht (README).

## [0.49.0] - 2026-12-24
### Hinzugefügt
- **Option „Messenger-Absender abrufen (kann Nachrichten in der App als
  gelesen markieren)“** im Options-Flow (Konfigurieren), Standard **aus**.
  Ist sie an, ruft die Integration für den Thread der letzten Nachricht je
  Kind lesend den Verlauf ab (`GET /ContactBook/GetContactBookByChatId`),
  höchstens einmal je neuer Nachricht (Cache je Thread und Zeitstempel der
  letzten Nachricht; ein Gruppen-Thread mehrerer Kinder nur einmal), und
  füllt bei „Messenger letzte Nachricht“ `sender` und `sender_is_staff`.
  Ist sie aus, wird der Verlauf nie abgerufen.
- **Nicht live bestätigt:** Endpunkt und Felder (`Posts[]`, `PublisherName`,
  `PublisherIsEmployee`, `PublishDate`) stammen aus der App-Analyse. Der
  Abruf kann die Nachricht in der App als gelesen markieren
  (Lesebestätigung für die Kita).
- Fehler beim Verlauf sind fail-open (Sensor bleibt wie bisher) und werden
  für dieselbe Nachricht nicht erneut versucht. Nach einem Neustart wird die
  jeweils letzte Nachricht einmal neu abgerufen.

### Sicherheit
- Chat-Ids (`ChatId`, `threadId`) werden im Debug-Log jetzt geschwärzt; der
  Verlaufs-Abruf erscheint im Log nur als
  `GetContactBookByChatId?<redacted>`, Absendernamen und Texte nie
  (nur `Messenger thread structure: …` mit Schlüsselnamen).

## [0.48.0] - 2026-12-24
### Hinzugefügt
- **Sensor „Betreuungsplan“** (`care_schedule`) je Kind im Untergerät „Kita“:
  Zustand = heutige Betreuungszeit laut Wochenplan (`HH:MM-HH:MM`, mit nur
  einer Zeit `ab HH:MM`/`bis HH:MM`, Tag ohne Zeiten: der Wochentag),
  ohne Eintrag `keine`, bei Abruffehler `unknown`. Attribut `week` = Liste
  mit `wochentag`, `beginn`, `ende` (deutsche Wochentage, Montag zuerst),
  bei mehreren Wochen zusätzlich `rotation_weeks`.
- Neuer lesender Abruf `GET /users/{id}/schedule` (`api.get_care_schedule`,
  fail-open). Der Coordinator holt ihn je Kind höchstens alle 6 h, nach
  einem Fehler bleibt der letzte Wert und der nächste Versuch kommt nach
  10 min (verdoppelnd bis 6 h). Beim ersten erfolgreichen Abruf je Kind
  steht eine DEBUG-Zeile `CareSchedule structure: …` (nur Schlüssel und
  Anzahlen) im Log.
- **Nicht live bestätigt:** Endpunkt und Felder stammen aus der App-Analyse
  (`VolleyFeedHandles.getSchedule`, Modell `Schedule.RecurringAttendance`).
  Annahmen: `DayOfWeek` ist ein englischer oder deutscher Wochentagsname;
  mehrere Wochen wechseln wöchentlich ab `FromDate`.

### Sicherheit
- Das Debug-Log schwärzt jetzt auch `Alternate` (Freitext-Abholperson).
  Abholpersonen, Freitext und Kommentare des Plans erscheinen nie in
  Attributen.

## [0.47.1] - 2026-12-24
### Geändert
- **Abholung vereinfacht:** Der Select „Person“ (`abholung_person`) hat als
  letzte Option **„Andere Person“** (technischer Wert `other`, Anzeige per
  Zustands-Übersetzung, en „Other person“). „Freitext“
  (`abholung_freitext`) ist nur verfügbar, wenn „Andere Person“ gewählt ist;
  sonst ist er nicht verfügbar und wird von „Melden“ und „Vorschau“
  ignoriert.
- „Andere Person“ ohne Freitext: Vorschau `unvollständig` mit
  `fehlend: ["Freitext"]`, „Melden“ bricht mit einer deutschen Meldung ab
  (Eingaben bleiben erhalten). Ohne Person heißt der fehlende Eintrag jetzt
  `Abholperson` statt `Abholperson oder Freitext`.
- Aktion `abholung_dry_run`: Beschreibung von „Freitext“ („nur bei anderer
  Person“) angepasst; `person: other` (oder „Andere Person“) verlangt
  `alternate`. Alte Aufrufe nur mit Freitext bleiben gültig.
- Entity-IDs und unique_ids bleiben unverändert; weiterhin nur Dry-Run.

## [0.47.0] - 2026-12-24
### Geändert
- **Untergerät „Check-in Nachricht“ heißt jetzt „Tagesmitteilung“.** Beides
  war dasselbe (Nachricht der Eltern an die Kita für einen Tag,
  `dailymessages`). Der Geräte-Identifier (`<kind_id>_checkin_nachricht`)
  bleibt, Home Assistant benennt das vorhandene Untergerät deshalb nur um
  (ein selbst vergebener Gerätename bleibt). Im Fallback ohne Child Devices
  heißt es „<Kind> Tagesmitteilung“. Entities der Gruppe: „Heute“,
  „Verlauf“, „Text“, „Datum“, „Melden“. Entity-IDs ändern sich nicht.
- **„Verlauf“ ersetzt den Zähler „Tagesmitteilungen“ (`daily_messages`)**
  und liegt jetzt im Untergerät „Tagesmitteilung“ statt am Kind-Gerät
  (unique_id und Entity-ID bleiben). Der Zustand ist **keine Zahl mehr**,
  sondern die letzten 5 Mitteilungen als Text „TT.MM. Text · TT.MM. Text …“,
  neueste zuerst, Zeilenumbrüche als Leerzeichen, auf 255 Zeichen gekürzt
  (mit „…“), ohne Mitteilung `keine`. Attribute: `items` (die letzten 5 mit
  `date` und vollem `text`) und `count` (Gesamtzahl). **Breaking:**
  Automationen, Bedingungen oder Karten, die die Zahl im Zustand nutzen,
  brechen; die Anzahl steht jetzt im Attribut `count`. Das Attribut
  `messages` entfällt, mit ihm `sender` und `source` (Ids, Datenschutz).
  Icon `mdi:message-text-clock`.
- „Heute“ (`checkin_message_today`) bleibt unverändert: nur die Mitteilung
  für den heutigen Tag (HA-Zeitzone), sonst `keine`.
- Der Konto-Sensor „Gesamt Tagesmitteilungen (alle Kinder)“ bleibt ein
  Zähler.

### Entfernt
- **Sensor „Tagesmitteilung zuletzt“ (`last_message`, Gruppe Nachrichten)**
  entfällt; „Heute“ und „Verlauf“ decken ihn ab. Beim Setup entfernt die
  Integration je Kind gezielt nur diesen Registry-Eintrag (per unique_id,
  idempotent, INFO-Log); andere Entities, auch „Messenger letzte
  Nachricht“, bleiben. Automationen und Karten mit
  `sensor.<kind>_..._tagesmitteilung_zuletzt` (bzw. der älteren
  `..._letzte_nachricht`) müssen auf „Verlauf“ oder „Heute“ umgestellt
  werden.

## [0.46.5] - 2026-12-24
### Geändert
- Echte Namen aus Dokumentation und Fixtures entfernt.

## [0.46.4] - 2026-12-24
### Fixed
- **Kindname nicht mehr doppelt:** Die sechs Untergeräte (Child Devices)
  heißen nur noch wie ihre Gruppe („Abholung“, „Abwesenheit“, „Check-in
  Nachricht“, „Nachrichten“, „Tagesbericht“, „Kita“). Home Assistant stellt
  bei Child Devices den Namen des Kind-Geräts selbst voran (Entwickler-Doku
  „Introducing child devices“: „Drop any parent-name prefix from the child's
  name“); bisher ergab das volle Namen wie „<Kind> <Kind> Abholung …“ und
  neue Entity-IDs wie `time.<kind>_<kind>_abholung_bringzeit`. Vorhandene
  Geräte bekommen den neuen Namen beim nächsten Setup automatisch, ein vom
  Nutzer vergebener Gerätename bleibt. Im Fallback ohne Child Devices
  (`via_device`, ältere HA-Version) bleibt „<Kind> <Gruppe>“.
- **Entity-IDs mit doppeltem Kindnamen werden korrigiert:** Beim Setup
  benennt die Integration einmalig nur ihre eigenen Entities mit dem Muster
  `<domain>.<kind>_<kind>_<rest>` in `<domain>.<kind>_<rest>` um, wenn die
  Ziel-ID frei ist; sonst bleibt die alte ID und es gibt eine Warnung im
  Log. Andere Entity-IDs und alle unique_ids bleiben unverändert.
  Automationen und Dashboards, die die doppelte ID schon nutzen, müssen
  angepasst werden.

### Changed
- **Abwesenheit: „Zeitraum Beginn“/„Zeitraum Ende“** statt „Von“/„Bis“
  (englisch „Period start“/„Period end“), damit beide auf der Geräteseite
  alphabetisch nebeneinander stehen. Gleiche Beschriftung im Aktions-Formular
  „Abwesenheit melden“ (Feldschlüssel `first_absent_day`/`last_absent_day`
  unverändert). Entity-IDs und unique_ids der beiden Datums-Entities bleiben.
- Hinweis: Das Zustandsattribut `friendly_name` der Untergeräte-Entities ist
  bei Child Devices Gerät + Entity (z. B. „Abholung Bringzeit“); den
  Kindnamen ergänzt HA im vollen Namen der Oberfläche.

### Hinweise
- Weiterhin nur Dry-Run, nichts wird gesendet.

## [0.46.3] - 2026-12-23
### Changed
- **Typ zeigt „Krankheit“/„Frei“:** Die deutsche Zustands-Übersetzung des
  Typ-Selects lautet jetzt „Frei“ statt „Urlaub/Frei“; die Optionswerte
  bleiben `Illness`/`DayOff`. `strings.json` enthielt für Typ, Grund und
  Person noch englische Zustandstexte und spiegelt jetzt `de.json`.
- **Grund nur bei Krankheit:** Der Grund-Select ist bei Typ „Frei“ (`DayOff`)
  nicht verfügbar (`available = False`), bei „Krankheit“ verfügbar. Er
  aktualisiert sich sofort, wenn der Typ geändert oder nach einem Neustart
  wiederhergestellt wird. Zusätzlich hat er jetzt einen `translation_key`
  (englische Anzeige in `en.json`; deutsche Werte unverändert).
- **Bis folgt Von:** Wird Von auf einen Tag nach Bis gesetzt, übernimmt Bis
  automatisch den Von-Wert. Liegt Bis beim Melden trotzdem vor Von (z. B. per
  Automation gesetzt), gibt es weiter die deutsche Fehlermeldung „Abwesend bis
  darf nicht vor Abwesend von liegen.“

### Hinweise
- Ursache „Typ zeigt DayOff“ geprüft: Die Übersetzung war vorhanden und aktiv
  (Registry-Eintrag mit `translation_key`, Home Assistant übersetzt den
  Zustand). `DayOff` ist der technische Zustand, den Automationen, Templates,
  die API und die Zustandsliste der Entwicklerwerkzeuge zeigen; die
  Oberfläche zeigt die Übersetzung. Die Optionen sind korrekt zugeordnet.
- Entity-IDs und unique_ids bleiben unverändert. Weiterhin nur Dry-Run.

## [0.46.2] - 2026-12-23
### Added
- **Sensor „Vorschau“ (Gruppe Abholung, `pickup_preview`):** zeigt als
  deutschen Klartext, was **Melden** senden würde, z. B. „Abholung am
  22.12.2026 durch Erika Beispiel, Bringzeit 08:00, Abholzeit 15:30,
  Kommentar: …“ (höchstens 255 Zeichen, sonst mit „…“ gekürzt). Attribut
  `payload` = Dry-Run-Body (die interne `ProxyId` bleibt verdeckt wie in der
  Benachrichtigung).
- Fehlen Datum oder Abholperson/Freitext, steht der Sensor auf
  `unvollständig`; das Attribut `fehlend` nennt die fehlenden Felder.
- Der Sensor aktualisiert sich sofort bei jeder Änderung der
  Abholung-Eingaben (Datum, Person, Freitext, Bringzeit, Abholzeit,
  Kommentar), auch nach dem Zurücksetzen durch **Melden**.

### Hinweise
- Neue Entity `sensor.<kind>_abholung_vorschau`; alle übrigen Entity-IDs und
  unique_ids bleiben unverändert.
- Die Vorschau prüft nur die Vollständigkeit; die übrigen Prüfungen
  (Zeitraum, nicht Person und Freitext zugleich, Zeitfolge) erfolgen wie
  bisher beim Melden.
- Nur Dry-Run, nichts wird gesendet.

## [0.46.1] - 2026-12-23
### Changed
- **Bringzeit und Abholzeit sind jetzt Uhrzeit-Entities (`time`):** Statt der
  Textfelder (HH:MM) gibt es je Kind zwei `time`-Entities in der Gruppe
  Abholung mit Uhrzeit-Auswahl. Vorbelegung aus Ein-/Auscheckzeit, Reset nach
  dem Melden und um 00:00:05 bleiben wie bisher. Der Button **Melden** liest
  die neuen Entities.

### Removed
- **Achtung, neue Entity-IDs:** Die bisherigen Entities
  `text.<kind>_abholung_bringzeit` und `text.<kind>_abholung_abholzeit` fallen
  weg. Neu sind `time.<kind>_abholung_bringzeit` und
  `time.<kind>_abholung_abholzeit` (neue unique_ids mit Suffix `_time`).
  **Automationen, Skripte und Dashboards, die die alten `text.*`-Entities
  nutzen, bitte anpassen** (`time.set_value` statt `text.set_value`, Wert als
  Uhrzeit).
- Beim Setup werden die Registry-Einträge der alten text-Entities gezielt per
  unique_id entfernt: nur diese zwei je Kind, idempotent, mit INFO-Logeintrag.
  Alle übrigen Entities behalten unique_id und Entity-ID.

### Hinweise
- Nur gegen Mocks getestet, nicht gegen ein echtes Home Assistant.
- Weiterhin nur Dry-Run, nichts wird gesendet.

## [0.46.0] - 2026-12-23
### Changed
- **Aktions-Formulare in Eingabe-Reihenfolge:** Die Dry-Run-Aktionen fragen
  ihre Felder in der Reihenfolge ab, in der man sie ausfüllt:
  - Abholung: Kind, Datum, Abholperson, Freitext, Bringzeit, Abholzeit, Kommentar.
  - Abwesenheit: Kind, Typ, Von, Bis, Grund, Kommentar.
  - Check-in Nachricht: Kind, Datum, Text.
- Alle Felder haben deutsche Namen und Beschreibungen (Abschnitt `services` in
  `strings.json`/`de.json`, englisch in `en.json`).
- Passende Auswahlen: Bring- und Abholzeit als Uhrzeit-Auswahl, Typ als
  Auswahl „Krankheit“/„Frei“ (im Body weiter `Illness`/`DayOff`), Grund als
  Auswahl der 16 deutschen Gründe, Kommentar und Text mehrzeilig.
- Standardwerte: Abholung-Datum und Von sind optional (ohne Angabe heute),
  Bis ist optional (ohne Angabe gleich Von).

### Hinweise
- Kompatibel: Service-Namen und Feldnamen bleiben, alte Aufrufe funktionieren
  weiter. Bring-/Abholzeit nehmen zusätzlich `HH:MM:SS` (Format des
  Uhrzeit-Selektors), die Sekunden werden verworfen.
- Die Abholperson bleibt ein Textfeld: ein Formular-Selektor kann die Liste
  der Abholpersonen nicht dynamisch anbieten.
- Weiterhin nur Dry-Run, nichts wird gesendet.

## [0.45.1] - 2026-12-23
### Changed
- **Untergeräte werden echte Child Devices:** Die sechs Gruppen-Geräte je Kind
  (Abholung, Abwesenheit, Check-in Nachricht, Nachrichten, Tagesbericht, Kita)
  hängen nicht mehr per `via_device` am Kind-Gerät, sondern als Child Devices
  (`ChildDeviceInfo`, `parent_device_id` = Geräte-Id des Kind-Geräts, eine Ebene
  tief, ohne Hersteller/Modell). Identifier und Namen bleiben wie in 0.45.0, HA
  wandelt die vorhandenen Geräte laut Doku unter gleicher Geräte-Id um;
  Entity-IDs und unique_ids bleiben unverändert. Das Kind-Gerät wird beim Setup
  vor den Plattformen angelegt, damit seine Id bekannt ist.
- Ein nach der Umwandlung verbliebenes `via_device_id` wird beim Setup einmalig
  entfernt (idempotent; ob HA das selbst tut, steht nicht in der Doku).
- Ohne `ChildDeviceInfo` (Home Assistant älter als 2026.9) legt die Integration
  die Untergeräte wie in 0.45.0 per `via_device` an und schreibt eine Warnung
  ins Log.

### Hinweise
- Nur gegen Mocks getestet, nicht gegen ein echtes Home Assistant.
- Laut HA-Doku erben Child Devices den Bereich (Area) des Eltern-Geräts, sofern
  sie keinen eigenen haben; eigene Bereiche und Labels bleiben bestehen. Der
  Bereich des Kind-Geräts wird bei einem schon gesetzten Bereich des
  Untergeräts nicht überschrieben.
- Rückweg: Version 0.45.0. Bei Problemen die Geräte unter Einstellungen >
  Geräte & Dienste > Integration > Geräte prüfen (Eltern-Gerät, Untergeräte).

## [0.45.0] - 2026-12-23
### Changed
- **Untergeräte je Funktionsgruppe:** Die Entities jedes Kindes sind in
  Untergeräte gruppiert, damit die Geräteseite Kacheln je Funktion zeigt.
  Gerätename = Kindname + Gruppe, `via_device` = bisheriges Kind-Gerät, gleicher
  Hersteller/gleiches Modell, Identifier `("lkos_kita", "<kind_id>_<gruppe>")`
  (mit Kind-Id, daher getrennte Untergeräte bei mehreren Kindern). Die
  Untergeräte werden beim Setup über das Device-Registry angelegt.
  - Abholung: Datum, Person, Freitext, Kommentar, Bringzeit, Abholzeit, Melden,
    Abholpersonen, Abholpersonen Namen.
  - Abwesenheit: Typ, Grund, Von, Bis, Kommentar, Melden.
  - Check-in Nachricht: Heute, Text, Datum, Melden.
  - Nachrichten: Messenger letzte Nachricht, Messenger ungelesen, Tagesmitteilung
    zuletzt, Bulletin ungelesen, Postfach (Konto-Sensor, liegt beim ersten Kind).
  - Tagesbericht: Tagesjournal, Letztes Tagesjournal-Ereignis, Text, Essensplan Text.
  - Kita: Geöffnet, Öffnungszeiten, Ferien und Urlaubszeiten.
  - Am Kind-Gerät bleiben Kalender, Essensplan heute, Tagesbericht heute,
    Tagesmitteilungen, Anwesenheitsstatus und (erstes Kind) Ungelesene
    Nachrichten. Einen Sensor „Betreuungsplan“ gibt es nicht.
- **Entity-Namen um das Gruppenpräfix gekürzt** (Anzeigename = Gerät + Name, sonst
  doppelt): z. B. „Abwesenheit Typ“ → „Typ“, „Abholung melden“ → „Melden“,
  „Check-in Nachricht heute“ → „Heute“, „Kita geöffnet“ → „Geöffnet“,
  „Tagesbericht Text“ → „Text“. Friendly-Name z. B. „Max Abwesenheit Typ“. Die
  Gruppe Nachrichten behält Messenger/Tagesmitteilung/Bulletin/Postfach im Namen
  („Max Nachrichten Messenger ungelesen“). EN sinngemäß.
- Die Dry-Run-Services akzeptieren auch ein Untergerät als Ziel (wird auf das Kind
  aufgelöst); die Geräte-Entfernung kennt die neuen Identifier.
### Hinweise zum Update
- Beim Update wandern die Entities in die neuen Untergeräte. Die Bereichszuordnung
  (Area) des Kind-Geräts wird **nicht** automatisch auf die Untergeräte übertragen;
  bei Bedarf den Bereich je Untergerät setzen.
- **Entity-IDs, unique_ids, Zustände, Attribute, Optionen und Services bleiben
  unverändert**, Dashboards und Automationen laufen weiter. Es ändern sich die
  Anzeigenamen; selbst umbenannte Entities behalten ihren Namen. Bereits
  registrierte Entity-IDs ändern sich nicht (nur neue Installationen bekommen IDs
  aus den neuen Namen).
- Alte, leere Geräte werden nicht automatisch bereinigt (in der UI löschbar).
- Rückweg: Version 0.44.1 installieren.
- Keine `entity_category`.
### Added
- Tests: Gruppenzuordnung je Entity, eindeutige Identifier je Kind/Gruppe,
  `via_device`, unique_id-Snapshot, Mehrkind, keine doppelten Wörter im
  Anzeigenamen, gleiche Schlüssel in `strings.json`/`de.json`/`en.json`.

## [0.44.1] - 2026-12-23
### Changed
- **Geräteseite je Kind übersichtlicher:** Nur Anzeigenamen geändert, damit die
  (alphabetisch sortierte) Geräteseite zusammengehörige Entities direkt
  untereinander zeigt. Entity-IDs, unique_ids, translation_keys, Zustände,
  Attribute, Optionen und Services bleiben unverändert (bestehende IDs wie
  `*_krankmeldung_*` bleiben, weil sich IDs vorhandener Entities nicht ändern).
  Von dir selbst umbenannte Entities behalten ihren Namen.
  - Abwesenheit: „Abwesenheitstyp“ → „Abwesenheit Typ“, „Krankheit“ →
    „Abwesenheit Grund“, „Abwesend von“ → „Abwesenheit Von“, „Abwesend bis“ →
    „Abwesenheit Bis“, „Abwesenheitskommentar“ → „Abwesenheit Kommentar“.
  - Nachrichten: „Letzte Nachricht“ → „Tagesmitteilung zuletzt“,
    „Bulletin (ungelesen)“ → „Bulletin ungelesen“.
  - EN sinngemäß angepasst; `en.json` bekommt die bisher fehlenden
    Übersetzungen der Abwesenheitsgrund-Optionen.
- Keine `entity_category`: die Eingabefelder bleiben als Bedienelemente sichtbar.
### Added
- Tests für gemeinsame Namenspräfixe je Gruppe und gleiche Schlüssel in
  `strings.json`, `de.json` und `en.json`.

## [0.44.0] - 2026-12-22
### Added
- **Struktur-Probe `GET /AbsenceList`** (neues Abwesenheitssystem der App,
  nur aus der App-Analyse abgeleitet, nicht live bestätigt): Neue
  Client-Methode `get_absence_list()`, nur lesend und komplett fail-open
  (403/404/Timeout/anderes → `None`, eine DEBUG-Zeile `AbsenceList fetch
  failed (Status)`). Der Coordinator ruft sie auf derselben Basis-URL wie die
  übrige API ab (ob die App `${BaseUrl}` oder den `${RestAPI}`-Host nutzt, ist
  offen), Cache 6 h, nach Fehlschlag Negativ-Cache 10 Minuten bis 6 Stunden.
  Im DEBUG-Log steht je Abruf genau eine Zeile `AbsenceList structure: …`
  mit Typ, Länge und Schlüsselnamen, nie Inhalte. Keine neue Entity, kein
  Sensor.
### Changed
- Log-Datenschutz: `desc`, `description` und `metadata` werden zusätzlich
  geschwärzt (Comment/Cause waren es bereits).

## [0.43.2] - 2026-12-22
### Changed
- **Krankmeldung-Dry-Run an den App-Code angeglichen** (statische Analyse,
  nicht live bestätigt, es wird nichts gesendet): Body nur noch
  `{Type, UserId, FirstAbsentDay, LastAbsentDay, Comment, Cause}` (kein
  `AbsenceTypeId`, kein `Recipients`). `Comment` leer als `""`. `Cause` wird
  über eine feste Zuordnung der 16 deutschen Auswahl-Optionen auf die
  englischen Standardwerte der App gesendet (z. B. Erkältung → `Common
  cold`); Auswahl und Anzeige bleiben deutsch, die Vorschau zeigt beides.
  Unbekannter Grund → deutsche Fehlermeldung. Bei `DayOff` fehlt `Cause`.
- **Abholung-Dry-Run** bleibt beim Altpfad `POST users/{child}/schedule/overrides`,
  Body jetzt laut App-Code: `Id=0`, `ProxyId` immer als Zahl (0 ohne
  Auswahl), `DayOfTheWeek` konstant 0 (die Annahme „Sonntag=0“ war unbelegt
  und entfällt), `Comment` leer als `""`, Nullfelder entfallen, kein
  `BusName`. Preview und Benachrichtigung: „Altpfad der App,
  Server-Akzeptanz unbestätigt; die aktuelle App nutzt saveAttendanceForm
  (Feldnamen unbekannt, HAR nötig)“. Der Name der Abholperson erscheint nur
  in der Vorschau, nicht im Body.
- Doku (`docs/API.md`, `docs/reference/`, README) entsprechend korrigiert.
  Entities und IDs unverändert.

## [0.43.1] - 2026-12-22
### Fixed
- **Check-in Nachricht (Dry-Run-Body) an den App-Code angeglichen** (aus der
  statischen App-Analyse abgeleitet, nicht live bestätigt): Der Body-Schlüssel
  heißt `Date` (nicht `date`); Format `yyyy-MM-ddT00:00:00`, lokaler Tag ohne
  Zeitzonenangabe; `UserId` = Kind-Id. Es wird weiterhin nichts gesendet.
### Changed
- Das Limit von 500 Zeichen ist kein App-Limit, sondern eine reine
  Schutzgrenze der Integration (Konstante, Doku und Fehlermeldung
  entsprechend benannt); ein Serverlimit ist offen.
- Doku: Löschen wäre ein POST mit leerem `Message` (nicht umgesetzt).

## [0.43.0] - 2026-12-22
### Added
- **Check-in Nachricht (Tagesmitteilung an die Kita), nur lesend und Dry-Run:**
  - Sensor `Check-in Nachricht heute` je Kind (Text der heutigen
    Tagesmitteilung auf 255 Zeichen gekürzt, sonst `keine`; Attribute
    `message_date`, `full_text`), aus den ohnehin geholten `dailymessages`.
  - Helfer `Check-in Nachricht Text` und `Check-in Nachricht Datum`
    (Standard heute, Reset nach dem Absenden und um 00:00:05), Button
    `Check-in Nachricht melden` und Service `lkos_kita.send_checkin_message`
    (`device_id`, `message`, optional `date`). Der Dry-Run baut den Body
    `{Message, UserId, date}` für `POST /users/{childId}/dailymessages` und
    zeigt ihn als Benachrichtigung („nicht live bestätigt, es wird nichts
    gesendet“). Es wird kein HTTP-Request gesendet.
  - Prüfung mit übersetzten Fehlermeldungen: Text nicht leer, höchstens 500
    Zeichen, Datum nicht in der Vergangenheit.
  - Ungeprüfte Annahmen: Datumsformat `yyyy-MM-ddT00:00:00`, Längenlimit 500.
    Recon: `docs/recon/lkos-kita-checkin-message-recon.md`.
  - Bestehende Entity-IDs und unique_ids bleiben unverändert.

## [0.42.2] - 2026-12-22
### Changed
- **Log-Datenschutz:** Die Debug-Schwärzung deckt jetzt auch `PlainText`,
  `Title`, `Subtitle`, `Initials`, `Locations`, `Latitude` und `Longitude` ab
  (z. B. Klarname des Kindes in `MessengerThreads[].Title.PlainText`).
- **Log-Lesbarkeit:** `AppConfigurationSettings` (Konto- und Kind-Ebene) der
  `/users/me`-Antwort werden im Log nur noch als `<settings n=…>` gezählt.
### Fixed
- **Messenger-Strukturzeilen:** `Messenger threads structure: …` und
  `Messenger badges structure: …` werden je echtem Abruf genau einmal
  geschrieben, auch wenn der Abruf fehlschlägt (`fetch failed (…)`). Bisher
  fehlte die Zeile bei 403/404/Timeout komplett.

## [0.42.1] - 2026-12-22
### Changed
- **Bulletin vollständig:** Der Bulletin-Sensor zeigt im Attribut `items` jetzt
  alle abgerufenen Beiträge (bis zu 10, vorher 5), gelesene und ungelesene,
  jeweils mit `read`-Flag. Der Teaser bleibt auf 200 Zeichen gekürzt, damit das
  Attribut klein bleibt (der HA-Recorder verwirft Attribute über 16 KB).
  Zustand (Anzahl ungelesen), Entity-IDs und unique_ids unverändert.

## [0.42.0] - 2026-12-22
### Added
- **Messenger lesend (Kita-Nachrichten der App):** zwei neue Sensoren je Kind,
  `Messenger ungelesen` (Summe der Zähler der Threads des Kindes, sonst Anzahl
  Threads mit ungelesener Nachricht; ohne Daten `0`, Attribut `unread_source`)
  und `Messenger letzte Nachricht` (Zustand = Text der neuesten Nachricht, auf
  255 Zeichen gekürzt; Attribute `message_date`, `sender`, `sender_is_staff`,
  `unread`, `full_text`, `threads` mit den neuesten 10 Threads, Text auf 200
  Zeichen gekürzt, keine Ids). Ohne Daten `unknown`, nie ein Fehler.
- Neue API-Aufrufe (nur lesend, aus der App-Analyse, **nicht live bestätigt**):
  `get_messenger_threads` (`GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups`,
  ohne Query) und `get_messenger_badges` (`GET /users/bagdecount/{parentId}?childIds=…`,
  wiederholter Parameter). Der Thread-Verlauf (`GetContactBookByChatId`) wird
  bewusst nie abgerufen, da er serverseitig als gelesen markieren könnte;
  keine schreibenden Endpunkte.
- Coordinator `_fetch_messenger`: ein Abruf pro Poll (Cache = Poll-Intervall
  minus 5 s), fail-open bei 403/404/Timeout/jedem Fehler, Negativ-Cache
  (Wiederholung nach 10 Minuten). Das DEBUG-Log zeigt nur die Struktur (Typ,
  Länge, Schlüsselnamen), nie Inhalte.
- Neues Modul `messenger.py` (reine Logik): case-insensitives Lesen, Sortierung
  nach Datum, Kürzung, Zeitzone über `dt_util.DEFAULT_TIME_ZONE` (Datumswerte
  sind zeitzonenlos). Kind-Zuordnung über `objectId`; Threads ohne passende
  `objectId` (Gruppen, Feld fehlt) erscheinen bei jedem Kind.
### Changed
- Log-Redaction erweitert um `message`, `lastMessage`, `publisherName`, `text`.
- Entity-IDs und unique_ids bestehender Entities unverändert.

## [0.41.3]## [0.41.3] - 2026-12-22
### Fixed
- **Feldnamen case-insensitiv:** Die Live-API liefert PascalCase, mehrere
  Leser prüften nur eine Schreibweise (gleiche Fehlerklasse wie bei den
  Abholpersonen in 0.37.2). Neuer Helfer `common.get_ci(mapping, *names,
  default=None)` (Aliasse, exakter Schlüssel zuerst, fail-open); `mails` und
  `pickups` delegieren dorthin, keine zweite Kopie. Jetzt case-insensitiv:
  `bulletin`, `holidays` (Ferien, Urlaubsperioden, attendanceWeeks,
  Kalender-Fallback), `checkin`, `absences`, `openinghours`, Zähler
  `unread_mail` im Sensor, Kind-Id im Coordinator und
  `api.flatten_calendar_items` (`ItemType` in beliebiger Schreibweise).
- Verhalten für die live bestätigten PascalCase-Antworten bleibt identisch;
  Zustände, Attribute, Entity-IDs und unique_ids unverändert. Neue Tests
  (`tests/test_case_insensitive_fields.py`) prüfen PascalCase, Kleinschreibung,
  gemischte Schreibweise, fehlende Felder und unerwartete Typen.

## [0.41.2] - 2026-12-22
### Changed
- **Tagesbericht lesbar:** Der Bericht steckt live als HTML in `Content`
  (`Teaser` ist `null`). Neue reine Funktion `common.html_to_text` (nur
  Standardbibliothek) macht daraus Klartext: Absätze und `<br>` werden
  Zeilenumbrüche, Tags entfallen, Entities werden dekodiert, Mehrfach-
  Leerzeichen und Leerzeilen zusammengefasst; bei `None` oder unerwartetem
  Typ ergibt sich `""`.
- **Tagesbericht Text:** Zustand bleibt der Titel; `full_text` ist der
  bereinigte Text aus `Content` (Fallback `Teaser`, dann Titel), gekürzt auf
  8000 Zeichen (`MAX_FULL_TEXT_LENGTH`); `truncated` wie bisher (Text länger
  als 255 Zeichen).
- **Tagesbericht heute:** Attribut `text` ist der bereinigte Text statt HTML;
  `raw` enthält `Content` nicht mehr (keine Doppelung), alle anderen
  `raw`-Felder bleiben. Entity-IDs, unique_ids und Zustände unverändert.

## [0.41.1] - 2026-12-22
### Fixed
- **Absence-Detail-Fallback aus 0.41.0 entfernt:** Das DEBUG-Log zeigt, dass
  `GET /absence/{id}` live mit HTTP 405 antwortet („does not support http
  method 'GET'“, der Pfad kennt nur PUT/DELETE). Der Fallback brachte nichts
  und verursachte je Abwesenheit zwei sinnlose Anfragen (`Id`, dann
  `AbsenceTypeId`) mit Wiederholung nach 10 Minuten. Entfernt:
  `api.get_absence`, `coordinator.async_fetch_absence_detail`, die
  Kalender-Aufrufe und die zugehörigen Tests. Grund und Kommentar kommen
  weiterhin nur über die Historie, die live aber `[]` liefert.
- Bleiben unverändert: ganztägige Abwesenheits-Ereignisse (0.40.1),
  Zusammenführung von Grund/Kommentar aus der Historie (falls sie einmal
  Daten liefert) und die Log-Schwärzung von `comment`/`cause`.

### Changed
- Doku: `GET /absence/{id}` ist als „live: 405, nur PUT/DELETE“ gekennzeichnet,
  die Recon-Tabelle ist korrigiert.

## [0.41.0] - 2026-12-22
### Added
- **Absence-Detail-Fallback:** Live liefern `absence?type=Illness|DayOff` eine
  leere Liste, deshalb fehlten Grund und Kommentar der Abwesenheits-Ereignisse.
  Ist die Historie leer oder enthält den Eintrag nicht, ruft der Kalender für
  Abwesenheiten ohne Grund/Kommentar die Einzelabfrage `GET /absence/{Id}` ab
  (neu: `api.get_absence`, `coordinator.async_fetch_absence_detail`). Bei leerer
  Antwort oder Fehler wird mit `AbsenceTypeId` erneut versucht. Mehrtägige
  Abwesenheiten teilen sich die Id und verursachen einen Abruf; höchstens 10
  Abrufe je Kalenderanfrage; Cache 6 Stunden, Fehler werden negativ gecacht
  (Wiederholung nach 10 Minuten); fail-open.
- `Cause` und `Comment` werden case-insensitiv und mit mehreren möglichen
  Schlüsselnamen gelesen; `Cause` als Text, Objekt oder Enum-Name, bekannte
  Gründe werden mit den vorhandenen Übersetzungen auf den deutschen Text
  abgebildet. Titel „Abwesend: Krankheit (Grund)“, Beschreibung „Kommentar: …“.
  Antworten, deren `UserId`/`ChildId` ein anderes Kind nennt, werden verworfen.
- Das DEBUG-Log nennt nur die Struktur („Absence detail response structure“:
  Typ, Länge, Schlüsselnamen), keine Inhalte.
- **Hinweis:** Welche Id gilt und wie die Antwort aufgebaut ist, ist **nicht
  live bestätigt** (nur App-Analyse).

### Changed
- Log-Schwärzung zusätzlich für Schlüssel mit `comment` und `cause`.

## [0.40.1] - 2026-12-22
### Fixed
- **Abwesenheiten ganztägig:** Kalender-Ereignisse vom Typ `Absence` erschienen
  als 00:00–01:00-Termine. Sie sind jetzt ganztägige Ereignisse (`date`, Ende
  exklusiv, wie die Ferien-Ereignisse seit 0.37.0), ausgewertet in der
  HA-Zeitzone. Ein `EndDate` genau um 00:00 Uhr zählt als exklusiv, jedes
  andere Ende gehört zu seinem Tag. `uid` und Titel bleiben unverändert.

## [0.40.0] - 2026-12-22
### Added
- **Neuer Sensor „Abholpersonen Namen“** (`pickup_person_names`, EN „Pickup
  person names“, Icon `mdi:account-details`) pro Kind: Zustand = Namen
  kommagetrennt („Anna Beispiel, Bernd Muster“), auf 255 Zeichen gekürzt
  (Auslassungszeichen „…“), ohne Personen `keine` (nie `unknown`). Attribut
  `names` = Liste der Namen, keine Ids oder Bild-Ids. Datenquelle sind die
  bereits geholten `GetPickupPersons`-Daten (kein zusätzlicher API-Abruf,
  Ergebnis von `summarize_pickup_persons`).
- Sensor „Abholpersonen“: zusätzliches Attribut `names_text` (kommagetrennt,
  gleiche Kürzung). Zustand (Anzahl), `unique_id`, Entity-ID und Attribut
  `persons` bleiben unverändert.

## [0.39.0] - 2026-12-21
### Added
- **Ferien-Fallback:** Liefern `holidayperiods` und `vacationperiods` eine leere
  Liste, nutzt der Sensor „Ferien und Urlaubszeiten“ stattdessen Ferien aus
  bereits geholten Daten: Kalender-Items `InstitutionHoliday` (Titel aus
  `AdditionalInformation`, `StartDate`/`EndDate`, ohne Datum der abgefragte Tag)
  und `Attendance_Vacation`-Tage aus `attendanceWeeks`, aufeinanderfolgende
  Tage (Wochenenden überbrückt) zu Zeiträumen „Urlaub“ zusammengefasst.
  Duplikate und von Ferien überdeckte Urlaubszeiträume entfallen,
  Datumsangaben werden in der HA-Zeitzone ausgewertet. Es gibt keinen
  zusätzlichen API-Abruf: der vorhandene `attendanceWeeks`-Abruf liefert jetzt
  zusätzlich die Rohwochen, die Kalender-Items sind die der Tagesabfrage
  (nur heute, daher zeigt der Sensor aus dem Kalender höchstens heutige
  Ferien-Items; weitere Ferien kommen aus den Anwesenheitswochen).
- Der Kalender (0.37.0) bleibt unverändert und doppelt keine Ereignisse.

## [0.38.0] - 2026-12-21
### Added
- **Postfach:** Neuer kontoweiter Sensor „Postfach“ (`mailbox`) auf dem
  Konto-Gerät. Zustand = Anzahl ungelesener interner Mails, Attribute
  `total`, `unread_source` und `mails` (die letzten 5: Betreff, Datum, `read`,
  Kürzel des Absenders nur wenn vorhanden – nie der Inhalt). Quelle ist der
  lesende Abruf `GET /mails` (`api.get_mails`, fail-open, bei 4xx/Timeout kein
  Fehler, Cache höchstens einmal pro Poll-Intervall); ohne erkennbares
  Gelesen-Feld wird `/mailsunread` genutzt.
- Das DEBUG-Log nennt für `/mails` nur Typ, Länge und Schlüsselnamen des
  ersten Eintrags („Mails response structure“), damit die echte Struktur
  erkennbar wird.
- **Hinweis:** Die Struktur der `/mails`-Antwort ist **nicht live bestätigt**;
  Feldnamen (Betreff, Datum, Gelesen-Flag, Kürzel) werden defensiv mit mehreren
  Kandidaten gelesen.

### Changed
- Log-Schwärzung zusätzlich für Schlüssel mit `subject`, `body`, `sender`,
  `recipient`.

## [0.37.3] - 2026-12-21
### Changed
- **Letzte Nachricht:** Der Sensor zeigt die neueste Tagesmitteilung auch dann,
  wenn sie nicht von heute ist (live lagen nur ältere Tage vor, der Sensor
  stand auf `unknown`). Neue Attribute `message_date` (Datum der Nachricht)
  und `is_today`. Zustand weiterhin der Text, auf 255 Zeichen gekürzt, voller
  Text in `full_text`. Der Zähler `daily_messages` ist unverändert.

## [0.37.2] - 2026-12-21
### Fixed
- **Abholpersonen leer:** Die Live-Antwort von `GetPickupPersons` nutzt
  PascalCase-Felder (`Id`, `Name`, `ProfileImageId`); der Parser las nur
  `name`/`id` und überging deshalb alle Einträge (Sensor 0, Select nur „keine
  Auswahl“). Felder werden jetzt ohne Beachtung der Groß-/Kleinschreibung
  gelesen. Attribut `persons` enthält weiterhin nur Namen, keine Ids.
  Entity-IDs unverändert.

## [0.37.1] - 2026-12-21
### Fixed
- **Log-Schwärzung:** Das DEBUG-Log schwärzt jetzt rekursiv (Dicts und Listen)
  zusätzlich Name, DisplayName, Vor-/Nachnamen (Schlüssel auf `…name`),
  MobilePhone, Phone, Email, Username, ProfileImageUrl sowie Adress- und
  Kontaktfelder. Schlüsselnamen, Verschachtelung, Statuscodes, Pfade und
  Listenlängen bleiben erhalten.

## [0.37.0] - 2026-12-17
### Added
- **Ferien und Urlaub im Kalender:** Ferienzeiträume (`holidayperiods`) und
  Urlaubszeiträume (`vacationperiods`) erscheinen als ganztägige Ereignisse
  „Ferien: …“ bzw. „Urlaub: …“ im Kalender des jeweiligen Kindes. Datenbasis
  sind die bereits gecachten Daten des Ferien-Sensors (kein zusätzlicher
  Abruf). Datumsangaben werden in der HA-Zeitzone ausgewertet; Ende ist
  inklusive, Urlaub reicht vom ersten bis zum letzten Urlaubstag. Ein
  Zeitraum entfällt, wenn der Kalender bereits ein Ereignis mit gleichen Tagen
  und passendem Titel enthält (z. B. `InstitutionHoliday`). Fehler oder
  unerwartete Formen lassen die Ferien-Ereignisse weg, der Rest bleibt
  unverändert. Endpunkte nur aus der App-Analyse, nicht live bestätigt.
- Reine Funktion `holidays.holiday_periods` und `calendar.holiday_events`.

### Changed
- Das nächste Ereignis (`event`) und die Sortierung des Kalenders kommen mit
  ganztägigen (`date`) Ereignissen zurecht. Entity-IDs und unique_ids sind
  unverändert.

## [0.36.0] - 2026-12-17
### Added
- **Kita geöffnet** (`binary_sensor`, `translation_key` `open_now`): pro Kind
  eine Entität, die anzeigt, ob die Einrichtung jetzt geöffnet ist (aus den
  gecachten Öffnungszeiten und der HA-Zeitzone; Öffnen inklusive, Schließen
  exklusive). Attribute `next_open` und `next_close` (ISO-Zeitstempel).
  Fehlen die Öffnungszeiten oder sind sie unbrauchbar, steht der Sensor auf
  `unknown`. Der Zustand wird bei jedem Coordinator-Update neu berechnet.
  Ferien und Schließtage werden bewusst nicht einbezogen (keine eindeutige
  Datenquelle). Endpunkt weiterhin nur aus der App-Analyse, nicht live
  bestätigt. Entity-IDs und unique_ids bestehender Entitäten sind unverändert.
- Neue Plattform `binary_sensor` und reine Funktion
  `openinghours.compute_open_now`.

## [0.34.2] - 2026-12-17
### Fixed
- **Zeitzone Tagesbestimmung:** Essensplan-Text, Nachrichten-Filter
  („Letzte Nachricht“) und Wochentag-Auswahl im Sensor nutzen jetzt den
  heutigen Tag in HA-Zeit (`common.local_today()`) statt `date.today()` der
  Systemzeit. Zwischen 00:00 und 01:00 Ortszeit (Server in UTC) wurde sonst der
  Vortag verwendet. Der Kalender vergleicht „jetzt“ für das nächste Ereignis
  mit `dt_util.now()` (zeitzonenbewusst) statt `datetime.now()`.
  Entity-IDs und unique_ids sind unverändert.

## [0.34.1] - 2026-12-17
### Fixed
- **Zeitzone Krankmeldung:** Die Prüfung „Abwesend von liegt zu weit in der
  Vergangenheit“ nutzt jetzt den heutigen Tag in HA-Zeit (`dt_util.now()`)
  statt `date.today()` der Container-Zeitzone. Der tägliche Abruf des
  Coordinators (Essensplan, Tagesbericht, Kalender) fragt ebenfalls den Tag
  in HA-Zeit ab; rund um Mitternacht kann damit nicht mehr der Vortag
  abgefragt werden.
- **Mail-Zähler:** `Ungelesene Nachrichten` (`unread_mail`) liefert bei einem
  Zähler von 0 jetzt `0` statt „unbekannt“. Nur wirklich fehlende Daten
  bleiben `None`. Entity-IDs und unique_ids sind unverändert.

## [0.34.0] - 2026-12-17
### Added
- `Abholung Abholzeit` wird automatisch mit der **heutigen Auscheckzeit** des
  Kindes vorbelegt (späteste `EndDate` eines `CheckinStatus`-Kalender-Items
  mit `Status` `CheckedOut` am heutigen Tag in HA-Zeit, aus den bereits
  geladenen Kalenderdaten, kein zusätzlicher API-Abruf). Bei `CheckedIn` ist
  `EndDate` keine echte Auscheckzeit und wird ignoriert; bei mehreren
  Check-ins am Tag gilt die späteste Auscheckzeit. Verhalten wie bei der
  Bringzeit: ein Nutzerwert wird nie überschrieben, nach erfolgreichem Dry-Run
  und um 00:00:05 geht das Feld zurück auf leer und füllt sich wieder
  automatisch, nach einem Neustart wird nichts wiederhergestellt, fehlende
  Daten lassen das Feld leer. Die Prüfung „Abholzeit nicht vor Bringzeit“
  gilt unverändert auch für die automatischen Werte.
  **Annahme, nicht für alle Einrichtungen bestätigt:** `EndDate` eines
  `CheckedOut`-Items ist die Auscheckzeit.
- Coordinator-Daten je Kind enthalten zusätzlich `checkout_time` und
  `checkout_date`.

## [0.33.0] - 2026-12-17
### Changed
- Der Helfer `Abholung Ankunft` heißt jetzt **`Abholung Bringzeit`**
  (englisch „Pickup drop-off time“): die Uhrzeit, zu der das Kind an dem Tag in
  die Kita gebracht wird (API-Feld `Arrive`). Nur der Anzeigename ändert sich,
  Entity-Key, unique_id und Entity-ID bleiben stabil. Fehlermeldungen und
  Service-Beschreibung sprechen jetzt von „Bringzeit“.

### Added
- `Abholung Bringzeit` wird automatisch mit der **heutigen Eincheckzeit** des
  Kindes vorbelegt (früheste `StartDate` eines `CheckinStatus`-Kalender-Items
  des Kindes am heutigen Tag in HA-Zeit, aus den bereits geladenen
  Kalenderdaten, kein zusätzlicher API-Abruf). Ein vom Nutzer gesetzter Wert
  wird nie überschrieben. Nach erfolgreichem Dry-Run und um 00:00:05 geht das
  Feld zurück auf leer und füllt sich wieder automatisch; nach einem Neustart
  wird nichts wiederhergestellt. Fehlen Daten, bleibt das Feld leer.
  **Annahme, nicht für alle Einrichtungen bestätigt:** `StartDate` des
  `CheckinStatus`-Items ist die Eincheckzeit. Die Abholzeit wird nicht
  automatisch gesetzt.

## [0.32.0] - 2026-12-17
### Added
- Abweichende Abholung für einen einzelnen Tag, **ausschließlich als
  Dry-Run** (es wird nichts an die API gesendet): pro Kind die Helfer
  `Abholung Datum` (Standard heute, Mitternachts-Reset), `Abholung Person`
  (Namen aus der gecachten Abholpersonen-Liste plus „keine Auswahl“),
  `Abholung Freitext`, `Abholung Kommentar`, `Abholung Ankunft`,
  `Abholung Abholzeit` (HH:MM, optional) und der Button `Abholung melden`;
  dazu der Service `lkos_kita.abholung_dry_run`. Beide Wege nutzen dieselbe
  Validierung (Datum heute bis 60 Tage voraus, Person oder Freitext, Zeiten
  HH:MM, Abholzeit nicht vor Ankunft) und zeigen den Request
  (`POST /users/{id}/schedule/overrides`) in einer persistenten
  Benachrichtigung mit „DRY RUN“ im Titel. Die ProxyId der gewählten Person
  wird intern aufgelöst und nie angezeigt. Nach Erfolg setzen sich die Helfer
  zurück, bei Fehlern bleiben die Eingaben. Fail-open: ohne Abholpersonen-Liste
  bleibt der Freitext nutzbar.
- **Nicht live bestätigt:** Der Body stammt aus der App-Analyse der alten API;
  die aktuelle App nutzt ein Server-Formular (attendanceForm /
  saveAttendanceForm). Annahmen: `Type=Pickup`, `DayOfTheWeek` Sonntag=0,
  Datum über `Arrive`/`Leave`. Für echten Versand ist ein HAR-Mitschnitt nötig.
- Krankmeldungs-Verhalten unverändert.

## [0.31.0] - 2026-12-17
### Added
- Kalender: Abwesenheiten vom Typ Krankheit zeigen jetzt Grund und
  Kommentar (Titel `Abwesend: Krankheit (Grund)`, Beschreibung
  `Kommentar: ...`). Die Daten stammen aus der Abwesenheits-Historie
  (`GET /users/{id}/absence?type=Illness|DayOff`), die nur abgerufen wird,
  wenn der angefragte Zeitraum eine Abwesenheit enthält, und 15 Minuten
  gecacht wird. Zuordnung per Id, ersatzweise per Kind, Typ und Datum; bei
  Mehrdeutigkeit oder Abruffehler bleibt das Ereignis unverändert.

## [0.30.0] - 2026-12-17
### Added
- Neuer Sensor pro Kind "Abholpersonen" (`pickup_persons`): State = Anzahl
  der hinterlegten Abholpersonen (`/users/{id}/GetPickupPersons`), Attribut
  `persons` mit ausschließlich den Namen (keine Kontaktdaten, keine Ids; die
  API-Daten enthalten keine Beziehungsangabe). Die Liste ist kontoweit und
  bei allen Kindern gleich. Fail-open, höchstens einmal pro Stunde
  abgerufen; bei Fehlern `unknown`.

## [0.29.0] - 2026-12-17
### Added
- Neuer Sensor pro Kind "Öffnungszeiten" (`opening_hours`): State = heutige
  Öffnungszeit der Einrichtung als Kurztext (`07:00-16:00` oder
  `geschlossen`), Attribut `week` mit der Wochenübersicht
  (`/institutions/{id}/openinghours`). Fail-open, höchstens einmal pro Stunde
  abgerufen; bei Fehlern `unknown`.

## [0.28.0] - 2026-12-17
### Added
- Neuer Sensor pro Kind "Ferien und Urlaubszeiten" (`holidays`): State =
  Anzahl kommender Ferien-/Urlaubszeiträume (`/users/{id}/holidayperiods`
  und `/vacationperiods`), Attribute `next_title`/`next_from`/`next_to` und
  `items` (nächste 5). Abruf fail-open und höchstens einmal pro Stunde
  (Cache im Coordinator); bei Fehlern `unknown`. Datumswerte werden mit der
  HA-Zeitzone versehen.

## [0.27.0] - 2026-12-16
### Changed
- Nach einer erfolgreich gemeldeten Abwesenheit (Button "Abwesenheit
  melden") springen alle fünf Eingabefelder auf ihre Ausgangswerte zurück:
  von = heute, bis = heute + 1, Abwesenheitstyp = Urlaub/Frei,
  Krankheit (Grund) = leer, Kommentar = leer. Schlägt die Validierung fehl,
  bleiben die Eingaben zur Korrektur erhalten.
- "Abwesend von" und "Abwesend bis" werden um 00:00:05 (HA-Zeitzone) immer
  auf heute bzw. heute + 1 gesetzt, auch wenn ein anderes Datum gewählt war.

## [0.26.3] - 2026-12-16
### Fixed
- Standardwerte von "Abwesend von"/"Abwesend bis" und der
  Mitternachts-Wechsel nutzen jetzt die in Home Assistant eingestellte
  Zeitzone (`dt_util.now()`) statt der Systemzeit des Containers. Sonst
  hätte der Wechsel um 00:00:05 bei abweichender Container-Zeitzone noch den
  Vortag geliefert.

## [0.26.2] - 2026-12-16
### Fixed
- `date.<kind>_krankmeldung_bis` ("Abwesend bis") ist nach einem
  HA-Neustart immer der aktuelle Tag + 1 und wird wie "von" nicht mehr
  wiederhergestellt. Unveränderte Werte springen weiterhin um Mitternacht
  auf den neuen Tag, ein im laufenden Betrieb gewähltes Datum bleibt bis
  zum nächsten Neustart bestehen.

## [0.26.1] - 2026-12-15
### Fixed
- `date.<kind>_krankmeldung_von` ("Abwesend von") zeigt jetzt immer den
  aktuellen Tag. Ursache: der zuletzt gespeicherte Wert wurde nach einem
  HA-Neustart wiederhergestellt und blieb so auf einem alten Tag stehen.
  "Von" wird nicht mehr wiederhergestellt. Unveränderte Werte ("von" und
  "bis") springen um Mitternacht auf den neuen Tag. Ein manuell gewähltes
  "bis"-Datum bleibt erhalten und wird nur wiederhergestellt, wenn es nicht
  in der Vergangenheit liegt.

## [0.26.0] - 2026-12-15
### Added
- Neuer Sensor pro Kind: `bulletin` ("Bulletin"). State = Anzahl
  ungelesener Bulletin-Beiträge (Abruf `GET /users/<Eltern-ID>/bulletin`
  mit `limitToUser=<Kind-ID>`, die 10 neuesten Beiträge). Attribute:
  `latest_title`, `latest_type`, `latest_published` und `items` (die 5
  neuesten mit Typ, Titel, auf 200 Zeichen gekürztem Teaser,
  Veröffentlichungsdatum und gelesen-Flag). Der Abruf ist fail-open: bei
  Fehler, leerer oder unerwarteter Antwort zeigt der Sensor `unknown`
  bzw. 0, alle anderen Sensoren bleiben unberührt. Veröffentlichungsdaten
  der API (ohne Zeitzone) werden auf die HA-Zeitzone lokalisiert. Der
  Endpunkt ist bisher nur aus der APK-Analyse abgeleitet und nicht live
  bestätigt.

## [0.25.0] - 2026-12-15
### Changed
- Anwesenheitsstatus (`attendance_status`): die Zustandswerte werden jetzt
  über `translation_key` auf Deutsch angezeigt (z.B. "Eingecheckt",
  "Ausgecheckt", "Auf Ausflug", "Schläft", "Im Urlaub", "Krank"). Abgedeckt
  sind alle Werte der App (`StatusType` und `CheckInStatusType`). Der
  State selbst bleibt der Rohwert, Entity-ID und unique_id sind unverändert,
  Automationen mit `CheckedIn` o.ä. laufen weiter. Unbekannte Werte werden
  unverändert angezeigt.
- `Sleeping` (schläft) zählt jetzt wie `CheckedIn` als anwesend (Icon und
  "Anzahl eingecheckter Kinder"), wie in der offiziellen App.

## [0.24.0] - 2026-12-15
### Changed
- Kalender-Anzeige für Abwesenheiten (`calendar.*`) komplett eingedeutscht:
  `AbsenceType "Illness"` erschien bisher wörtlich englisch im Titel
  ("Abwesend: Illness") statt übersetzt zu werden - jetzt "Abwesend:
  Krankheit". Bei einer Krankheit wird zusätzlich der Grund (Cause, falls
  von der API im Absence-Item mitgeliefert) direkt im Titel ergänzt, z.B.
  "Abwesend: Krankheit (Durchfall)". Ein vorhandener Kommentar (Comment)
  wird zusätzlich in der Beschreibung angezeigt ("Kommentar: ..."). Fehlen
  Cause/Comment, bleibt der Titel schlicht "Abwesend: Krankheit" statt
  ein "(None)" anzuhängen.

## [0.23.1] - 2026-12-15
### Fixed
- **Kritisch, live-bestätigt:** Der Kalender (`calendar.*`) zeigte 0
  Ereignisse an, obwohl die rohen API-Daten echte Termine enthielten
  (z.B. Winterferien 23.12.-03.01., eine Abwesenheitsmeldung). Ursache:
  die API liefert naive ISO-Datumsstrings ohne Zeitzone (z.B.
  `"2026-12-23T00:00:00"`); Home Assistants echte `CalendarEvent`-
  Validierung lehnt zeitzonenlose Werte kategorisch ab
  (`Expected all values to have a timezone`), wurde aber vom
  `except Exception`-Fallback in `item_to_calendar_event` nur still
  auf DEBUG-Ebene geloggt und als "kein Event" behandelt - exakt dieselbe
  Fehlerklasse wie der `button.py`-MRO-Absturz in 0.18.0/0.18.1: der
  Mock-`CalendarEvent` in der Testsuite erzwang diese Regel nicht, daher
  blieb die gesamte Suite trotz des Live-Bugs grün. Fix: `_parse_dt` in
  `calendar.py` versieht jedes zeitzonenlose Ergebnis jetzt mit Home
  Assistants konfigurierter lokaler Zeitzone (`dt_util.DEFAULT_TIME_ZONE`).
  Der Mock in `tests/conftest.py` erzwingt die Zeitzone-Pflicht jetzt
  ebenfalls, damit diese Fehlerklasse künftig in Tests auffällt statt
  erst live. Neuer Regressionstest
  (`test_naive_start_date_gets_localized_not_rejected`).

## [0.23.0] - 2026-12-15
### Changed
- Defaults der Krankmeldung-Helfer-Entities sinnvoller gesetzt:
  `date.<kind>_krankmeldung_bis` startet jetzt bei heute+1 Tag statt heute
  (so bilden untouched Defaults direkt eine gültige Ein-Tag-Spanne,
  `von` bleibt unverändert bei heute); `select.<kind>_krankmeldung_typ`
  startet bei "DayOff" (Urlaub/Frei) statt "Illness" (Krankheit) - nur
  der Entity-Default in `select.py`/`const.py`, der eigene
  `SERVICE_SCHEMA`-Default von `services.py`s
  `lkos_kita.krankmeldung_dry_run`-Service bleibt bewusst unverändert bei
  "Illness", beide Bedienwege dürfen unterschiedliche Defaults haben;
  `select.<kind>_krankmeldung_grund` startet jetzt ohne Auswahl (`None`)
  statt vorausgewähltem "Durchfall" - ein Krankheitsgrund soll eine
  bewusste Auswahl sein, kein Zufallstreffer.
### Added
- Drei neue Validierungen in `services.py`s gemeinsamer Dry-Run-Logik
  (`_async_perform_krankmeldung_dry_run`), die dadurch für **beide**
  Bedienwege (Button und `lkos_kita.krankmeldung_dry_run`-Service)
  identisch greifen: (1) bei Abwesenheitstyp "Illness" (Krankheit) muss
  jetzt ein Grund gesetzt sein, sonst `ServiceValidationError` ("Bei
  Krankheit muss ein Grund ausgewaehlt werden."); bei "DayOff" bleibt der
  Grund weiterhin ignoriert. (2) "Abwesend bis" darf nicht vor "Abwesend
  von" liegen (bestehende Prüfung, jetzt mit klarerer deutscher Meldung).
  (3) "Abwesend von" darf nicht mehr als 7 Tage in der Vergangenheit
  liegen (`KRANKMELDUNG_MAX_PAST_DAYS` in `const.py`), sonst
  `ServiceValidationError` - verhindert versehentlich falsch eingegebene
  Jahre/Monate.

## [0.22.0] - 2026-12-15
### Changed
- Die eingekreisten Ziffern-Präfixe (①-⑥, Unicode-Zeichen) aus 0.21.0 bei
  allen sechs Krankmeldung-Helfer-Entities (`date` von/bis, `select` Typ/
  Grund, `text` Kommentar, `button` senden) wieder entfernt - in
  `date.py`/`select.py`/`text.py`/`button.py` sowie `strings.json` und
  beiden Übersetzungen (`de.json`/`en.json`). Die Anzeigenamen selbst
  ("Abwesend von/bis", "Abwesenheitstyp", "Abwesenheitskommentar",
  "Krankheit", "Abwesenheit melden") bleiben unverändert, nur ohne
  Präfix-Zeichen. `entity_id`/`unique_id` unberührt.
### Added
- `select.<kind>_krankmeldung_typ` übersetzt jetzt auch die angezeigten
  Dropdown-Werte "Illness"/"DayOff" ins Deutsche ("Krankheit"/
  "Urlaub/Frei"), über ein neues `_attr_translation_key` auf der
  Select-Entity plus passende `state`-Einträge in `strings.json`/
  `translations/de.json` (und spiegelbildlich in `translations/en.json`:
  "Illness"/"Day off"). Die zugrunde liegenden Options-Werte in
  `const.py` (`KRANKMELDUNG_TYPE_OPTIONS`) sowie der technische
  Entity-State bleiben unverändert "Illness"/"DayOff" - nur die Anzeige im
  HA-Dropdown ist jetzt lokalisiert.

## [0.21.0] - 2026-12-15
### Changed
- Allen sechs Krankmeldung-Helfer-Entities (`date` von/bis, `select` Typ/
  Grund, `text` Kommentar, `button` senden) einen eingekreisten
  Ziffern-Präfix (①-⑥, Unicode-Zeichen) im Anzeigenamen vorangestellt und
  die Namen auf "Abwesend von/bis", "Abwesenheitstyp", "Abwesenheits-
  kommentar", "Krankheit", "Abwesenheit melden" vereinheitlicht. Grund: HA
  sortiert Entities auf der automatischen Geräteseite zwingend alphabetisch
  nach Anzeigename (keine andere Konfiguration möglich) - der Präfix
  erzwingt die gewünschte logische Reihenfolge. `entity_id`/`unique_id`
  bleiben unverändert. Englische Übersetzung (`translations/en.json`)
  ebenfalls mit Präfix und auf Nummer ⑥ zusätzlich umbenannt zu
  "Report absence" für Konsistenz.

## [0.20.1] - 2026-12-15
### Fixed
- Veralteter Test (`test_press_uses_current_edited_values_not_defaults`)
  erwartete noch das Vor-0.19.0-Verhalten (Cause wird bei DayOff
  übernommen). Assertion auf `Cause is None` korrigiert, passend zur
  bewussten DayOff-Logik aus 0.19.0 - kein Produktivcode geändert.

## [0.20.0] - 2026-12-15
### Changed
- Krankmeldung-Helfer-Entities umbenannt (nur Anzeigename, `entity_id`/
  `unique_id` bleiben stabil): `select.<kind>_krankmeldung_typ` heißt jetzt
  "Abwesenheitstyp" (vormals "Krankmeldung Typ"),
  `text.<kind>_krankmeldung_kommentar` heißt jetzt "Abwesenheitskommentar"
  (vormals "Krankmeldung Kommentar"), `select.<kind>_krankmeldung_grund`
  heißt jetzt "Krankheit" (vormals "Krankmeldung Grund") - `strings.json`
  und beide Übersetzungen (`de.json`/`en.json`) entsprechend angepasst.

## [0.19.2] - 2026-12-15
### Removed
- Mockup-Screenshot der Geräteseite (0.19.1) wieder entfernt - auf
  Nutzerwunsch ("passen nicht"), da die nachgebaute Illustration dem
  tatsächlichen HA-Look/Layout nicht ausreichend entsprach. Echte
  Screenshots folgen stattdessen, sobald ein echter Login verfügbar ist.

## [0.19.1] - 2026-12-15
### Added
- README: nachgebautes Mockup-Bild der HA-Geräteseite ergänzt (zeigt Sensoren
  und die Krankmeldung-Dry-Run-Bedienelemente im Original-HA-Look), da ein
  echter Live-Screenshot private Kinddaten offenlegen würde - klar als
  Illustration mit erfundenen Beispielwerten gekennzeichnet.

## [0.19.0] - 2026-12-15
### Added
- UI-Labels und Dropdown-Werte der Krankmeldung-Helfer-Entities (Typ, Grund,
  Von, Bis, Kommentar, alle 16 Cause-Werte) ins Deutsche übersetzt
  (`strings.json`, `translations/de.json`).
### Changed
- Bei `type == "DayOff"` (Urlaub/Frei) wird der `cause`/Grund-Wert jetzt
  immer als leer an die Dry-Run-Logik übergeben, unabhängig davon, was im
  Grund-Dropdown noch angezeigt wird - ein Grund ist bei Urlaub fachlich
  nicht sinnvoll. README entsprechend ergänzt.

## [0.18.2] - 2026-12-15
### Fixed
- **Kritische Regression: Integration liess sich nach v0.18.0 gar nicht mehr
  laden** ("Error setting up entry ... for lkos_kita"). Ursache:
  `button.py` erbte als `class LkosKitaKrankmeldungDryRunButton(RestoreEntity,
  ButtonEntity)` - diese Reihenfolge erzeugt einen Python-MRO-Konflikt
  (`TypeError: Cannot create a consistent method resolution order (MRO) for
  bases RestoreEntity, ButtonEntity`), der beim Import der `button`-Plattform
  auftrat und das Laden des gesamten Config Entry abbrach. Die Mock-Testsuite
  hatte das nicht erkannt, da sie ohne das echte `homeassistant`-Paket läuft.
  Fix: Vererbungsreihenfolge auf `class ...(ButtonEntity, RestoreEntity)`
  getauscht (lokal gegen eine echte `homeassistant`-Installation verifiziert,
  nicht nur gegen die Mocks). `select.py`/`date.py`/`text.py` waren von
  diesem MRO-Konflikt nicht betroffen (beide Reihenfolgen dort unproblematisch).

## [0.18.1] - 2026-12-15
### Fixed
- Krankmeldungs-Grund-Dropdown (`select.<kind>_krankmeldung_grund`) listete
  "Fieber, unbekannte Ursache" (ein einzelner Original-App-Wert mit Komma im
  Text) fälschlich als zwei getrennte Optionen "Fieber" und
  "unbekannte Ursache" auf (16 statt 17 Eintraege). Zusammengefuehrt zu
  `"Fieber, unbekannte Ursache"`, wieder alle 16 Original-Werte korrekt.

## [0.18.0] - 2026-12-15
### Added
- Krankmeldung (Dry-Run) ist jetzt auch komplett über die
  Integrations-Geräteansicht bedienbar, ohne eigenes Skript/Dashboard.
  Jedes Kind bekommt auf seinem bestehenden Gerät (gleiche
  device_info/unique_id-Konvention wie `sensor.py`/`calendar.py`) fünf
  neue Helfer-Entities plus einen Button:
  - `select.<kind>_krankmeldung_typ` (Illness/DayOff, Standard Illness)
  - `select.<kind>_krankmeldung_grund` (die 17 jadx-verifizierten
    `R.array.illnesses`-Werte der Original-App, exakte Reihenfolge, feste
    Optionen ohne Freitext)
  - `date.<kind>_krankmeldung_von` / `date.<kind>_krankmeldung_bis`
    (Standard: heutiges Datum)
  - `text.<kind>_krankmeldung_kommentar` (optional, Standard leer)
  - `button.<kind>_krankmeldung_dry_run_senden` - liest beim Drücken die
    aktuellen Werte der fünf Helfer-Entities aus und ruft intern exakt
    dieselbe Dry-Run-Logik wie der bestehende Service
    `lkos_kita.krankmeldung_dry_run` auf (keine Logik-Duplikation -
    `services.py` wurde dafür um
    `async_krankmeldung_dry_run_for_identifier()`/
    `_async_perform_krankmeldung_dry_run()` erweitert, von beiden Wegen
    genutzt). Neue Dateien `entity.py` (gemeinsame
    device_info/unique_id-Herleitung + kleine In-Memory-Registry, damit
    der Button seine Geschwister-Entities findet), `select.py`, `date.py`,
    `text.py`, `button.py`; `const.py` registriert die vier neuen
    Plattformen. Alle fünf Helfer-Entities nutzen `RestoreEntity` und
    überleben damit einen HA-Neustart, ohne dass Werte neu eingetippt
    werden müssen. Übersetzungen (`strings.json`,
    `translations/de.json`, `translations/en.json`) ergänzt. Der
    bestehende Service/Skript-Weg bleibt unverändert bestehen - siehe
    README, Abschnitt "Experimentelle Krankmeldung (Dry-Run) → Zwei
    Bedienwege".

## [0.17.1] - 2026-12-14
### Fixed
- README-Architektur-Dateibaum nannte noch "30 Min Poll-Intervall" (Stand vor
  dem 15-Min-Fix aus v0.3.0, nie nachgezogen) - jetzt korrekt als
  "konfigurierbar, Standard 15 Min" beschrieben.

## [0.17.0] - 2026-12-14
### Added
- Options Flow: das Poll-/Abfrageintervall ist jetzt über die normale HA-UI
  (**Einstellungen → Geräte & Dienste → LK Osnabrück Kita → Konfigurieren**)
  einstellbar, statt nur per Code-Änderung an der fest einkompilierten
  Konstante `DEFAULT_UPDATE_INTERVAL` in `const.py`. Zahlenfeld zwischen 5
  und 240 Minuten (Validierung via `vol.Range`), Default 15 Minuten.
  `coordinator.py` liest den Wert aus `config_entry.options` mit Fallback
  auf `DEFAULT_UPDATE_INTERVAL`, wenn die Option (noch) nicht gesetzt ist -
  bestehende Installationen bleiben dadurch ohne jegliches Zutun beim
  bisherigen 15-Minuten-Standard. `__init__.py` registriert einen
  `update_listener` (`async_reload_entry`), der den Config Entry bei einer
  Options-Änderung automatisch neu lädt, damit ein neues Intervall sofort
  (ohne HA-Neustart) wirkt. Übersetzungen (`strings.json`,
  `translations/de.json`, `translations/en.json`) für das neue
  Options-Formular ergänzt.

## [0.16.4] - 2026-12-14
### Changed
- README.md rein handwerklich/optisch überarbeitet (keine inhaltlichen
  Änderungen): Badges (HACS, GitHub-Release, CI-Status, Lizenz) ergänzt,
  kurze Tagline vor den Disclaimer gesetzt, Inhaltsverzeichnis mit
  Anker-Links ergänzt (Datei > 150 Zeilen), konsistente H1/H2/H3-Hierarchie,
  Entity-Listen in Tabellen (Entity | Beschreibung | Seit) überführt,
  Codeblock-Sprachannotationen vereinheitlicht (` ```bash `, ` ```text `).

## [0.16.3] - 2026-12-14
### Changed
- CI-Workflow (`.github/workflows/tests.yml`) nachgezogen: läuft die volle
  pytest-Suite bei jedem Push/PR auf `main` (`actions/checkout@v4`,
  `actions/setup-python@v5`, minimale `permissions: contents: read`, keine
  Secrets nötig). War bereits in Vorbereitung (siehe 0.11.1-Eintrag), scheiterte
  am Push bis das gespeicherte GitHub-Token um den `workflow`-Scope erweitert
  wurde (OAuth-App-Token, Scope-Änderung erforderte Neu-Autorisierung über
  Settings → Applications → Authorized OAuth Apps, nicht über die
  "Personal access tokens"-Seite).

## [0.16.2] - 2026-12-14
### Fixed
- **Kalender-Entität `calendar.lkos_kita_*` zeigte Absence-/InstitutionHoliday-
  Termine über mehrere Wochen hinweg NICHT an, obwohl die Rohdaten
  nachweislich vorhanden waren.** Live per Debug-Log verifiziert: für den
  Zeitraum 2026-12-14 bis 2027-01-13 lieferte die API einen `Absence`-Eintrag
  (`AbsenceType: "DayOff"`, 14.12.) und mehrere `InstitutionHoliday`-Einträge
  ("Winterferien", 23.12.-03.01.), aber `calendar.get_events` gab `{"events":
  [], "count": 0}` zurück.
- **Root Cause**: `api.flatten_calendar_items()` (0.9.0-Fix für den
  "Day-Wrapper"-Bug) erkannte nur EINE feste Verschachtelungstiefe - einen
  flachen Top-Level-`list` aus Day-Wrappern (`{"Day": ..., "CalendarItems":
  [...]}`). Für einen Zeitraum, der mehr als eine Kalenderwoche umfasst,
  paginiert das Backend die Antwort stattdessen nach WOCHE - eine weitere
  Verschachtelungsebene: eine Liste von Week-Wrapper-Dicts, die ihre
  Day-Wrapper jeweils unter einem `Days`-Key verschachteln (`[{"WeekStart":
  ..., "Days": [{"Day": ..., "CalendarItems": [...]}]}]`). Die alte
  Autodetektion prüfte nur, ob ein Top-Level-Element direkt einen
  `CalendarItems`-Key trägt - ein Week-Wrapper hat nur `WeekStart`/`Days`,
  also fiel die Erkennung auf "schon flach" zurück und gab die
  Week-Wrapper-Dicts selbst zurück, die wiederum kein `ItemType` haben -
  jedes Item wurde dadurch stillschweigend verworfen, unabhängig vom
  `ItemType` oder einer Recipients-Filterung (letztere war bereits vorher
  korrekt fail-open implementiert und NICHT die Ursache).
- **Fix**: `flatten_calendar_items()` durchläuft die Struktur jetzt
  rekursiv und sammelt jedes Dict mit einem `ItemType`/`itemType`-Key,
  unabhängig von der Verschachtelungstiefe - statt eine feste Day-Wrapper-
  Ebene vorauszusetzen. Deckt damit die flache Liste, den Day-Wrapper
  (0.9.0) und den hier live bestätigten Week-Wrapper-von-Day-Wrappern ab,
  sowie jede künftige Verschachtelungsvariante, ohne weitere
  Sonderbehandlung pro Form.
- **Regressionsschutz**: neuer Testfall
  (`test_multiweek_range_week_nested_response_shape_produces_events` in
  `tests/test_calendar.py`, plus `test_flatten_calendar_items_week_nested_day_wrapper_shape`
  in `tests/test_api.py`) bildet exakt das live beobachtete Response-Shape
  nach (InstitutionHoliday ohne `Recipients`, Absence mit `AbsenceType:
  "DayOff"`, Zeitraum über mehrere Wochen) - schlug vor dem Fix mit `0 ==
  2` fehl, ist jetzt grün. Alle 282 bestehenden Tests (inkl. der
  Absence-Tests aus 74caa57) bleiben unverändert grün.

## [0.16.1] - 2026-12-14
### Documentation
- **README.md auf den tatsächlichen Funktionsstand (0.2.0–0.16.0) gebracht**,
  kein Code geändert. Die README war seit dem initialen 0.1.0 nicht mehr
  vollständig gepflegt worden; der Abgleich gegen `CHANGELOG.md` und den
  Code (`sensor.py`/`calendar.py`/`services.py`) ergab folgende Lücken,
  die jetzt geschlossen sind:
  - Vollständige, gruppierte Liste aller Entities ("pro Kind" vs.
    "account-weit/Aggregat"): `calendar.*` (0.4.0), Aggregat-Device
    "Alle Kinder" (0.6.0), `daily_journal` (0.8.0), `messages`-Attribut
    bei `daily_messages` (0.8.1), `last_message` inkl. täglichem Reset
    (0.10.0/0.15.0), `last_journal_event` (0.11.0), `essensplan_text`/
    `tagesbericht_text` (0.14.0) fehlten bisher komplett in der README.
  - Neuer Abschnitt zur Kalender-Entität (seit 0.4.0, inkl. Absence/DayOff
    seit 0.12.0 und Hinweis auf den Day-Wrapper-Bugfix 0.9.0).
  - Neuer Abschnitt "Mehrkind-Support" (seit 0.5.0).
  - Neue Mindestanforderungs-Angabe in "Installation" (HA Core ≥ 2024.1.0
    laut `hacs.json`, ≥ 2026.3 zusätzlich fürs lokale Icon) - vorher
    nirgends in der README genannt.
  - Neuer Abschnitt "Breaking Changes / Migration-Hinweise" für die
    `mealplan_today`/`diary_today`-State-Änderung+Revert (0.13.0/0.14.0)
    und das `last_message`-Tagesreset-Verhalten (0.15.0).
  - Architektur-Dateibaum ergänzt um `calendar.py`, `services.py`,
    `services.yaml` und `brand/logo.png` (fehlten in der alten Übersicht).
  - Der bestehende Landkreis-Branding-Disclaimer (Abschnitt "Icon / Logo")
    und der experimentelle Krankmeldungs-Dry-Run-Abschnitt (0.16.0) bleiben
    inhaltlich unverändert erhalten.

## [0.16.0] - 2026-12-14
### Added
- **Neuer Service `lkos_kita.krankmeldung_dry_run` — EXPERIMENTELL,
  DRY-RUN-ONLY, sendet NICHTS an die echte API.** Erster Baustein für
  eine künftige schreibende Krankmeldungs-Automatisierung gegen die
  private LKOS-Kita-API (`POST /users/{UserId}/absence`,
  `AbsenceData`-DTO), aber bewusst ohne jeden echten Versand-Code-Pfad:
  - Felder: `device_id` (Kind-Auswahl über einen Geräte-Selektor dieser
    Integration), `type` (`Illness`/`DayOff`), `first_absent_day`,
    `last_absent_day`, optional `comment`, `cause`.
  - Baut den vollständigen Request (Methode, URL mit der echten `UserId`
    des gewählten Kindes, Headers inkl. derselben
    Auth-/Session-Token-Vorbereitung wie bei normalen Lesezugriffen,
    JSON-Body exakt nach `AbsenceData`-Feldschema) über die neue,
    synchrone, seiteneffektfreie `LkosKitaApiClient.build_request_preview()`
    (`api.py`) - spiegelt `_request()`s eigene Vorbereitung, ruft aber
    niemals `aiohttp`/die echte API.
  - Ergebnis landet als `persistent_notification`
    (`LKOS Kita – Krankmeldung (DRY RUN, nichts gesendet)`), deutlich als
    Dry-Run gekennzeichnet, Session-Token im angezeigten Header redacted.
    Bewusst keine Sensor-Attribut-Variante: ein einmaliges Service-
    Ergebnis ist kein laufend zu beobachtender Zustand, eine Notification
    ist die etabliertere HA-Konvention für "Ergebnis einer einzelnen
    Aktion anzeigen".
  - Mehrkind-Fall: jedes Kind hat sein eigenes HA-Gerät
    (legacy/`entry_id`, weitere Kinder `entry_id_{child_id}`); die
    Sammel-Übersicht (`entry_id_aggregate`) wird explizit abgelehnt
    (`ServiceValidationError`), da sie kein echtes Kind ist.
  - Fehlende Pflichtfelder (Schema-Validierung), ungültige Datumsformate,
    `last_absent_day` vor `first_absent_day`, unbekannte/ungültige
    `device_id` -> jeweils ein klarer `ServiceValidationError`, nie ein
    stiller Fehlschlag.
  - Grund: Die Schreib-Endpunkte (`POST/PUT/DELETE .../absence`) sind nur
    aus zweifach verifizierter APK-Dekompilierung bekannt
    (`lkos-kita-illness-write-recon.md`), nie gegen die echte API
    getestet. Auth-Transport (Cookie vs. Header) und die reale
    Response-Shape (Rückgabe der neuen Absence-Id) sind NICHT durch einen
    echten Netzwerk-Mitschnitt verifiziert. Ein echter Sende-Pfad folgt
    erst nach einem HAR-/mitmproxy-Mitschnitt, siehe README Abschnitt
    "Experimentelle Krankmeldung (Dry-Run)".
  - Tests (`tests/test_services.py`, 19 neue Tests): korrekte
    Payload-Struktur/Feldnamen/Typen, kein echter HTTP-Call (per
    `aiohttp`-Session-Mock verifiziert, der bei jedem `request()`-Aufruf
    den Test fehlschlagen lässt), Mehrkind-UserId-Auflösung,
    Aggregat-Geräte-Ablehnung, alle Fehlerfälle oben, sowie
    Service-Registrierung idempotent über mehrere Config Entries hinweg.

## [0.15.0] - 2026-12-14
### Changed
- **"Letzte Nachricht" (`last_message`) setzt sich jetzt taeglich
  zurueck**: nur eine Nachricht, deren Timestamp auf den HEUTIGEN Tag
  faellt, darf noch als State erscheinen. Vorher wurde die zeitlich
  neueste `dailymessage` ueber ALLE Tage hinweg gezeigt - eine Nachricht
  von vor ein paar Tagen blieb faelschlich als "letzte Nachricht"
  stehen, auch wenn an einem neuen Tag noch keine neue Nachricht
  eingetroffen war.
  - Neue Funktionen `_message_date()`/`_filter_messages_for_today()`:
    Filterung anhand `date.today()` (ueberschreibbar fuer Tests, wie
    bei `_pick_todays_meal()`), angewendet in
    `LkosKitaLastMessageSensor._newest_message()` VOR der
    Neueste-Nachricht-Auswahl (`_pick_newest_message()`). Eine
    Nachricht ohne auswertbaren Timestamp kann nicht als "heutig"
    bestaetigt werden und wird daher ausgeschlossen (nicht geraten).
  - Kein zusaetzlicher Mitternachts-Timer/Listener noetig: der
    Coordinator pollt ohnehin alle 15 Minuten
    (`DEFAULT_UPDATE_INTERVAL`), was `native_value` bei jedem Poll neu
    auswertet und damit automatisch ueber Mitternacht hinweg
    korrigiert.
  - Keine Nachricht von heute -> State `unknown` (vorher: die letzte
    bekannte Nachricht, egal von wann). Die bestehende
    `daily_messages`-Zaehler-Sensor-Logik ist unveraendert (zaehlt
    weiterhin ALLE Nachrichten, nicht nur die von heute).
  - `last_journal_event` wurde geprueft, aber NICHT angepasst: seine
    Datenquelle (`journal`, aus `extract_journal_events()`) basiert auf
    `calendar_items`, die der Coordinator ausschliesslich fuer den
    Zeitraum `get_calendar_items(today, today)` abruft (siehe
    `coordinator.py::_fetch_mealplan_and_diary`) - es kann technisch
    gar keine Ereignisse von einem anderen Tag als heute enthalten,
    das Problem existiert dort also nicht.
  - Tests: Nachricht von heute wird angezeigt, Nachricht nur von
    gestern/vor mehreren Tagen -> `unknown` trotz Vorhandensein, mehrere
    Nachrichten von heute -> neueste gewinnt, Mehrkind-Fall (jedes Kind
    wertet seine eigene Today-Zugehoerigkeit unabhaengig von
    Geschwistern aus), sowie ein Test, der das Verhalten ueber einen
    simulierten Tageswechsel hinweg (naechster Coordinator-Poll) prueft.

## [0.14.0] - 2026-12-14
### Changed (Revert)
- **Revert von 0.13.0: State von `mealplan_today`/`diary_today` ist
  wieder `verfügbar`/`unknown`**, nicht mehr der heutige Menü-/
  Berichtstext. Der 0.13.0-Wechsel war ein Breaking Change für
  Automationen/Dashboard-Cards, die auf den alten `"verfügbar"`-Wert
  prüfen - die neue Content-Funktionalität bleibt erhalten, ist aber
  jetzt in zwei neuen, zusätzlichen Sensoren untergebracht (siehe
  unten), statt den bestehenden Sensor-Vertrag zu brechen.
  - `mealplan_today`/`diary_today` nutzen wieder `_summarize()` (State
    = `"verfügbar"` wenn ein Eintrag für heute existiert, sonst
    `unknown`) - exakt das Verhalten von vor 0.13.0.
  - `extra_state_attributes` dieser beiden Sensoren verlieren wieder
    die in 0.13.0 hinzugefügten `full_text`/`truncated`-Attribute; das
    bestehende `raw`-Attribut (voller Wochenplan-/Diary-Payload) und
    die strukturierten Felder (`_extract_structured()`) bleiben
    unverändert erhalten.
  - `_pick_todays_meal()`/`_pick_diary_text()`/`_truncate_for_state()`
    bleiben als Funktionen bestehen (jetzt verwendet von den neuen
    Sensoren unten statt von `mealplan_today`/`diary_today`).

### Added
- **Zwei neue Sensoren `essensplan_text`/`tagesbericht_text`**
  ("Essensplan Text"/"Tagesbericht Text") tragen jetzt den Inhalt, den
  0.13.0 fälschlich in `mealplan_today`/`diary_today` selbst gezeigt
  hatte - analog zum bestehenden "Letzte Nachricht"
  (`last_message`)/"Letztes Tagesjournal-Ereignis"
  (`last_journal_event`)-Muster: eigene Entity-Klassen
  (`LkosKitaMealplanTextSensor`/`LkosKitaDiaryTextSensor`), gleiches
  Device wie die Geschwister-Sensoren des jeweiligen Kindes, keine
  zusätzlichen API-Calls (wiederverwendet denselben
  `mealplan`/`diary`-Coordinator-Payload).
  - State = heutiger Menütext (`_pick_todays_meal()`) bzw.
    Berichtstext (`_pick_diary_text()`), auf 255 Zeichen gekürzt (HA
    State-Limit); voller Text zusätzlich im Attribut `full_text`
    (`truncated: true/false`). Kein Eintrag für heute -> State
    `unknown`, Attribute `{}`.
  - Account-weiter Inhalt (wie bei `mealplan_today`/`diary_today`
    selbst), daher für jedes aktive Kind identisch, aber pro Kind als
    eigene Entität auf dessen eigenem Device angelegt - konsistent mit
    dem bestehenden Muster.
  - Tests: alte `verfügbar`/`unknown`-Erwartung für
    `mealplan_today`/`diary_today` wiederhergestellt; neue Tests für
    `essensplan_text`/`tagesbericht_text` (Content als State, Kürzung +
    `full_text`, leer -> `unknown`, Mehrkind-Fall identischer Inhalt).

## [0.13.0] - 2026-12-14
### Changed
- **Breaking: State von `mealplan_today` (und `diary_today`) zeigt jetzt
  Inhalt statt `verfügbar`** - Automationen die auf den alten
  State-Wert (`"verfügbar"`) prüfen, müssen angepasst werden.
  - `mealplan_today` ("Essensplan heute"): die Backend-Antwort ist ein
    einziges Objekt für die GANZE Woche mit Tag+Mahlzeit-Feldern
    (`MondayLunch`/`TuesdayLunch`/.../`MondayBreakfast`/
    `MondayDinner`/`MondayAfternoon`, live verifiziert - seit dem
    Day-Wrapper-Fix 0.9.0 bereits korrekt im `raw`-Attribut enthalten,
    nur der State nutzte es bisher nicht). Der State ist jetzt der
    heutige Menütext, neue Funktion `_pick_todays_meal()`: Wochentag aus
    `date.today().weekday()`, Fallback-Reihenfolge Lunch -> Breakfast ->
    Dinner -> Afternoon (erstes nicht-null Feld gewinnt). Sind an diesem
    Wochentag alle vier Felder `null`, bleibt der State `unknown`.
  - `diary_today` ("Tagesbericht heute"): dasselbe Problem lag hier
    bisher verdeckt vor - die alte `_summarize()`-Logik prüfte beim
    State nur `Text`/`Description`/`Message` (nicht `Content`/`Title`),
    während `extra_state_attributes` (`_extract_structured()`) bereits
    `Content` korrekt auslas. Ein Diary-Payload mit `Content`-Feld hätte
    also im Attribut Text gezeigt, im State aber den generischen
    `"verfügbar"`-Platzhalter. Neue Funktion `_pick_diary_text()`:
    State = `Title`, sonst erstes gefundenes Textfeld
    (`Content`/`Text`/`Teaser`/...), sonst `unknown`.
  - **255-Zeichen-Limit**: HA begrenzt den State hart auf 255 Zeichen
    (neue Hilfsfunktion `_truncate_for_state()`, gleiche Konvention wie
    beim `last_message`-Sensor, 0.10.0). Ein längerer Menü-/Diary-Text
    wird gekürzt im State gezeigt; der volle Text bleibt zusätzlich
    unverändert im neuen Attribut `full_text` erhalten
    (`truncated: true/false` zeigt an, ob gekürzt wurde).
  - Das bestehende `raw`-Attribut (voller Wochenplan-/Diary-Payload)
    bleibt unverändert zusätzlich erhalten.
  - `_summarize()` (die alte State-Logik) bleibt als Funktion bestehen
    (eigene Tests, `TestSummarizeStillWorks`), wird aber von
    `mealplan_today`/`diary_today` nicht mehr aufgerufen.
  - Bestehende Tests, die `"verfügbar"` als erwarteten State prüften,
    wurden auf den neuen Inhalt umgestellt (beabsichtigte
    Verhaltensänderung, kein Regressions-Fix); neue Tests decken
    Wochentags-Auswahl, Fallback-Reihenfolge, Kürzung+`full_text`,
    leerer Plan -> `unknown`, und den Mehrkind-Fall (account-weiter
    Essensplan identisch für jedes Kind) ab.

## [0.12.0] - 2026-12-14
### Added
- **Absence/DayOff-Kalendertermine**: `ItemType: "Absence"` wird jetzt
  als echter Kalendertermin behandelt (`calendar.py::EVENT_ITEM_TYPES`),
  z.B. ein gemeldeter Abwesenheitstag ("Max hat frei"). Vorher wurden
  Absence-Eintraege bewusst nicht angezeigt - das Feld `AbsenceType`
  (z.B. `"DayOff"`) war in realen Live-Daten bereits bekannt
  (`tests/fixtures/real_calendar_sample_2026-12-09.json`), wurde aber
  nicht konsumiert.
  - **Titel aus echten Feldern**: `"Abwesend: " + <uebersetzter
    AbsenceType>`, z.B. `"Abwesend: Frei"` fuer `AbsenceType: "DayOff"`.
    Neue Mapping-Tabelle `_ABSENCE_TYPE_LABELS` (aktuell nur
    `"DayOff" -> "Frei"`). Ein unbekannter/noch nicht gemappter
    `AbsenceType` wird NICHT versteckt, sondern roh im Titel angezeigt
    (`"Abwesend: <RawValue>"`) - Fail-open, wie der Rest dieses Moduls.
    Fehlt `AbsenceType` ganz, lautet der Titel schlicht `"Abwesend"`.
  - **Zeitraum** aus `StartDate`/`EndDate` wie bei den anderen
    Termintypen (gleiche `_parse_dt`/1h-Fallback-Logik).
  - **Pro-Kind-Filterung** ueber `Recipients` funktioniert unveraendert
    mit (`_event_matches_child`) - ein Absence-Eintrag fuer ein Kind
    taucht nicht im Kalender eines Geschwisterkinds auf.
  - Neue Tests in `tests/test_calendar.py`: Absence wird als
    CalendarEvent erkannt, bekanntes (`DayOff`) vs. unbekanntes
    AbsenceType-Mapping, Mehrkind-Fall mit Recipients-Filterung. Die
    reale Fixture `real_calendar_sample_2026-12-09.json` wurde um einen
    echten Absence-Eintrag (`AbsenceType: "DayOff"`) ergaenzt; die
    zugehoerige Day-Wrapper-Regressionstest-Erwartung wurde von "0
    Events" auf "1 Event (die neue Absence)" angepasst.
### Changed
- **`uv.lock` in `.gitignore` aufgenommen (bewusst NICHT committed)**:
  `pyproject.toml` hat kein `[project]`-Dependency-Table in diesem Repo
  (Test-Dependencies werden stattdessen in `requirements_test.txt`
  gepinnt), daher enthaelt das von `uv` erzeugte Lockfile keine echte
  Dependency-/Reproduzierbarkeitsinformation (nur die
  Python-Versionsanforderung) - es wird als lokales Tool-Artefakt
  behandelt, nicht als Teil des Repo-Zustands.
- **CI-Workflow vorbereitet, aber noch NICHT gepusht**:
  `.github/workflows/tests.yml` (volle pytest-Suite bei jedem Push/PR
  auf `main`) ist lokal fertig und committet
  (Branch `backup-ci-workflow-unpushed`), konnte aber wegen fehlendem
  `workflow`-OAuth-Scope des gespeicherten Tokens nicht nach
  `origin/main` gepusht werden - siehe Bericht fuer die konkrete
  Fehlermeldung und den Loesungsweg.

## [0.11.1] - 2026-12-14
### Fixed
- **e2e-Test-Regression behoben (`tests/test_e2e_flow.py`, 3 von 220 Tests
  rot seit 0.9.0)**: entgegen der ursprünglichen Vermutung lag die
  Ursache NICHT an einer veralteten flachen Mock-Struktur für
  Kalender-Items (`flatten_calendar_items()` verarbeitet eine flache
  Liste seit jeher korrekt unverändert durch). Der tatsächliche
  Root-Cause: die Mock-URL für `/calendar/calendaritems/{start}/{end}`
  war auf das zum Schreibzeitpunkt aktuelle Datum (`2026-12-09`)
  HARTCODIERT, während die Produktivlogik (`coordinator.py`) immer
  `date.today()` verwendet. Sobald die Systemuhr weiterlief, passte die
  gemockte URL nicht mehr zur tatsächlich aufgerufenen URL -
  `aioresponses` warf daraufhin einen Verbindungsfehler statt den
  vorbereiteten Response zu liefern. `_safe_call()` behandelt einen
  solchen Netzwerkfehler als nicht-fatalen Endpoint-Fehler (nicht als
  `LkosKitaAuthError`), wodurch weder `mealplan`/`diary` befüllt noch
  ein Re-Login/`ConfigEntryAuthFailed` bei abgelaufenem Token ausgelöst
  wurde. Fix: die Mock-URL wird jetzt dynamisch aus `date.today()`
  gebaut (`CALENDAR_ITEMS_URL`). Zusätzlich wurde die Mock-Payload für
  Kalender-Items testweise auf die echte Day-Wrapper-Form
  (`{"Day": ..., "CalendarItems": [...]}`) umgestellt, damit die Tests
  auch diese reale API-Form abdecken statt nur einer flachen Liste.
  Kein Produktivcode geändert - `flatten_calendar_items()` und Co.
  waren bereits korrekt.

## [0.11.0] - 2026-12-13
### Added
- **Neuer Sensor „Letztes Tagesjournal-Ereignis" pro Kind
  (`last_journal_event`)**: State ist eine kurze, lesbare
  Zusammenfassung des zeitlich neuesten Journal-Ereignisses (z.B.
  `Frühstück - gut`, `Wickeln (Stuhlgang) - gut`,
  `Kommentar: Hat viel gelacht`). Der bestehende Tagesjournal-Sensor
  (`sensor.*_tagesjournal`, `daily_journal`) bleibt unverändert
  (State = Anzahl Ereignisse, Attribut `events` = volle Liste).
  - **Entity pro Kind, gleiches Device**: eigene Entity-Klasse
    `LkosKitaLastJournalEventSensor` auf Basis von
    `LkosKitaChildEntityBase`, für JEDES aktive Kind auf demselben
    HA-Device wie dessen übrige Sensoren. unique_id:
    `{entry_id}_last_journal_event` bzw.
    `{entry_id}_{child_id}_last_journal_event`.
  - **Keine zusätzlichen API-Calls**: liest exakt dieselben
    Coordinator-Daten (`journal`, erzeugt von
    `api.extract_journal_events()`) wie der Zähler-Sensor.
  - **Textdarstellung aus den ECHTEN, live verifizierten Feldern**
    (`tests/fixtures/real_calendar_sample_2026-12-09.json`):
    `StatusType` (`MealTime`/`DiaperChange`), `TypeSpecificInformation`
    (`Breakfast`/`Lunch`/`Stool`), `Quality` (`Good`), `Comment`,
    `TimeOfStatus` (`"09:06:44"` - NUR Uhrzeit, kein Datum),
    `StartDate` (volle ISO-Zeit). Neue Mapping-Tabellen
    (`_JOURNAL_STATUS_LABELS`/`_JOURNAL_INFO_LABELS`/
    `_JOURNAL_QUALITY_LABELS`/`_JOURNAL_SLEEP_LABELS`) und
    `_summarize_journal_event()`; unbekannte Werte werden wörtlich
    durchgereicht statt zu verschwinden, `SleepRegistration` (nie live
    beobachtet) bleibt best-effort.
  - **Neuestes Ereignis per Zeit, nicht per Listenposition**:
    `_pick_newest_journal_event()` sortiert primär über den vollen
    `start`-Zeitstempel, ersatzweise über die reine Uhrzeit `time`
    (`TimeOfStatus`; zulässig, weil das Journal immer nur einen Tag
    umfasst, neue Hilfsfunktion `_parse_time_of_day()`) und erst
    danach - dokumentiert - über den LETZTEN Listeneintrag, weil die
    Live-Kalenderantwort aufsteigend nach Tag/Uhrzeit sortiert ist
    (09:06 -> 09:50 -> 11:13 -> 12:02 im Fixture).
  - **Attribute mit denselben Feldnamen wie die `events`-Einträge**:
    `item_type`, `id`, `start`, `status_type`, `quality`, `info`,
    `comment`, `time` (entspricht `TimeOfStatus`), bei
    SleepRegistration zusätzlich `sleep_status`/`unknown_wakeup_time` -
    plus `summary` (ungekürzter Text) und `truncated`. `None`-Werte
    werden weggelassen. State wird bei 255 Zeichen gekürzt
    (`MAX_STATE_LENGTH`).
  - **0 Ereignisse / kaputtes Payload** -> State `unknown`, Attribute
    leer, nie ein Fehler.
- **Tests**: neue Datei `tests/test_last_journal_event_sensor.py` mit 26
  Tests - inkl. eines End-to-End-Tests gegen das echte
  Kalender-Fixture (4 HealthStatus-Einträge -> neuestes ist der
  12:02:45-Wickel-Eintrag), mehrere Ereignisse (neuestes gewinnt, auch
  bei umgekehrter Reihenfolge), Fallback auf `TimeOfStatus`, 0
  Ereignisse -> `unknown`, Kürzung bei langen Kommentaren, Mehrkind
  (eigene unique_id/Device/Inhalt pro Kind) und ein Regressionstest,
  dass der Zähler-Sensor weiter die Anzahl liefert.

## [0.10.0] - 2026-12-13
### Added
- **Neuer Sensor „Letzte Nachricht" pro Kind (`last_message`)**: zeigt den
  TEXT der zeitlich neuesten Tagesmitteilung als State, statt nur ihrer
  Anzahl. Der bestehende Zähler-Sensor
  (`sensor.*_tagesmitteilungen`, `daily_messages`) bleibt dabei
  vollständig unverändert (State = Anzahl, Attribut `messages` =
  komplette Liste) - der neue Sensor kommt zusätzlich dazu.
  - **Entity pro Kind, gleiches Device**: eigene Entity-Klasse
    `LkosKitaLastMessageSensor`, erzeugt für JEDES aktive Kind (Legacy-/
    erstes Kind wie auch alle weiteren), jeweils auf demselben
    HA-Device wie die übrigen Sensoren dieses Kindes. unique_id:
    `{entry_id}_last_message` (Legacy-Kind) bzw.
    `{entry_id}_{child_id}_last_message` - kollisionsfrei zum
    Zähler-Sensor.
  - **Keine zusätzlichen API-Calls**: liest exakt dieselben
    Coordinator-Daten (`daily_messages`) wie der Zähler-Sensor.
  - **Neueste Nachricht wird über den Zeitstempel bestimmt**, nicht über
    die Listenposition: die API-Sortierreihenfolge von
    `GET /users/{childId}/dailymessages` ist nicht verifiziert (der
    bestehende Zähler-Sensor sortiert gar nicht und reicht die Liste
    unverändert durch). Neue Hilfsfunktionen `_parse_timestamp()`
    (ISO-Varianten inkl. `Z`-Suffix/Offset, `YYYY-MM-DD`,
    `DD.MM.YYYY`; tz-aware wird auf naive UTC normalisiert, damit
    gemischte Listen vergleichbar bleiben) und `_pick_newest_message()`
    (größter parsebarer `timestamp` gewinnt; Gleichstand -> der spätere
    Listeneintrag; ohne JEDEN parsebaren Zeitstempel bewusster Fallback
    auf den ersten Listeneintrag statt `unknown`).
  - **Attribute konsistent zum `messages`-Attribut**: `timestamp`,
    `sender`, `source` (und `read`, falls die API es je liefert) mit
    exakt denselben Feldnamen wie die Einträge dort.
  - **255-Zeichen-Grenze von HA-States berücksichtigt**: längere Texte
    werden im State bei 255 Zeichen abgeschnitten
    (`MAX_STATE_LENGTH`), der VOLLE Text steht immer zusätzlich im
    Attribut `full_text`, dazu ein `truncated`-Flag - es geht also nie
    Text verloren.
  - **Keine Nachrichten (leere Liste, fehlender Key, kaputtes Payload)**
    -> State `unknown` (nicht leerer String, kein Fehler), Attribute
    leer.
- **Refactoring (rein intern, kein Verhaltensunterschied)**: die
  gemeinsame Pro-Kind-Logik (unique_id-/Device-Aufbau,
  Legacy-flat-vs-nested-Datenzugriff `_child_payload()`, `available`)
  liegt jetzt in der Basisklasse `LkosKitaChildEntityBase`, von der
  `LkosKitaSensor` und `LkosKitaLastMessageSensor` als Geschwister
  erben (bewusst KEINE Ableitung des neuen Sensors von
  `LkosKitaSensor`, damit `isinstance(x, LkosKitaSensor)` weiterhin
  genau die bisherigen Key-Switch-Sensoren meint).
- **Tests**: neue Datei `tests/test_last_message_sensor.py` mit 23 Tests
  (mehrere Nachrichten -> neueste gewinnt, auch bei umgekehrter
  Listenreihenfolge; 0 Nachrichten/kaputtes Payload -> `unknown`; sehr
  langer Text -> Kürzung auf 255 + `full_text`; Mehrkind -> pro Kind
  eine eigene Entity mit eigener unique_id, eigenem Device und eigenem
  Inhalt; Zeitstempel-Parsing inkl. Fallbacks; Regressionstest, dass
  der Zähler-Sensor weiterhin die Anzahl liefert).

## [0.9.0] - 2026-12-09
### Fixed
- **KRITISCHER ROOT-CAUSE-BUG: Day-Wrapper der Kalender-API wurde nie
  aufgelöst.** Live-Daten haben bestätigt, dass `GET
  /calendar/calendaritems/{start}/{end}` KEINE flache Liste von
  CalendarItems liefert, sondern eine Liste von Tag-Wrappern
  (`[{"Day": "...", "CalendarItems": [ {...einzelne Items...} ],
  "DayIcon": ...}, {naechster Tag}, ...]`). Drei Stellen haben
  fälschlich direkt über diese Wrapper-Liste iteriert, als wären es
  schon einzelne Items: `api.py`
  `LkosKitaApiClient.find_calendar_item_id()`,
  `LkosKitaApiClient.extract_journal_events()` und `calendar.py`
  `LkosKitaCalendar.async_get_events()`. Jeder Wrapper hat nur die Keys
  `Day`/`CalendarItems`/`DayIcon`/..., kein `ItemType` - daher lieferte
  `item.get("ItemType")` IMMER `None`, unabhängig davon, ob echte,
  passende Daten existierten.
- **Konkrete Auswirkung (alle Betroffenen, jetzt behoben)**:
  `sensor.*_essensplan`/`sensor.*_tagesbericht` (`mealplan_today`/
  `diary_today`) waren IMMER `unknown`; das Tagesjournal-Sensor-Attribut
  (`SleepRegistration`/`HealthStatus`-Events) war IMMER eine leere
  Liste; die Kalender-Entität `calendar.lkos_kita_*` hatte NIE echte
  Termine (`Activity`/`Invitation`/`Playdate`/`ParentDialog`/
  `InstitutionHoliday`) angezeigt, obwohl auf dem Account echte Diary-,
  HealthStatus-, InstitutionHoliday- und Absence-Einträge existieren
  (live verifiziert).
- **Fix**: neue gemeinsame Hilfsfunktion `api.flatten_calendar_items()`
  löst die Day-Wrapper-Struktur in eine flache Item-Liste auf (alle
  `CalendarItems` über alle zurückgegebenen Tage hinweg konkateniert).
  Autodetektion: trägt mindestens ein Element im Top-Level einen
  `CalendarItems`-Key, wird die Liste als Wrapper-Modus behandelt;
  andernfalls wird die Eingabe unverändert als bereits-flache Liste
  zurückgegeben (Abwärtskompatibilität zu bestehenden Tests/einer
  künftigen flachen API-Variante bleibt erhalten). `api.py`s
  `find_calendar_item_id()`/`extract_journal_events()` und `calendar.py`s
  `async_get_events()` wenden diese Funktion jetzt zuerst an, bevor sie
  über die Items iterieren.
- **Regressionsschutz**: eine echte, live mitgeschnittene Beispielantwort
  (`tests/fixtures/real_calendar_sample_2026-12-09.json`, Tag
  2026-12-09, 6 CalendarItems: `Diary` "Morgenkreis", `CheckinStatus`,
  4x `HealthStatus` MealTime/DiaperChange) wird jetzt in allen drei
  Konsumenten als Testfixture verwendet, plus synthetische Fälle für
  `InstitutionHoliday` (`AdditionalInformation`, z.B. "Winterferien"
  23./24.12.) und `Absence` (`AbsenceType`/`AbsenceTypeId`, z.B.
  "DayOff" 14.12.) mit echten Feldnamen.

## [0.8.2] - 2026-12-09
### Changed
- **Integrations-Icon ersetzt**: statt des App-Icons (Chat-Blase aus der APK)
  wird jetzt das offizielle Logo des Landkreis Osnabrück verwendet
  (`brand/icon.png`/`icon@2x.png` = Ring-Symbol, `brand/logo.png`/`logo@2x.png`
  = Ring + Schriftzug "Landkreis Osnabrück"). Quelle: SVG von
  https://www.landkreis-osnabrueck.de/ (öffentliche Website, Logo
  `logo-lkos-2025.svg`), lokal zu PNG konvertiert. Begründung: der
  Landkreis ist Träger/Auftraggeber der Kitas und für Nutzer die
  naheliegendere visuelle Zuordnung als das Branding des
  App-Herstellers Assemble/Nemborn.
- Hinweis: Dies ist eine inoffizielle Integration; die Verwendung des
  Landkreis-Logos impliziert keine offizielle Unterstützung oder
  Billigung durch den Landkreis Osnabrück.

## [0.8.1] - 2026-12-09
### Added
- **`messages`-Attribut für `sensor.*_tagesmitteilungen` (`daily_messages`)**:
  die einzelnen Tagesmitteilungen als Liste in `extra_state_attributes`,
  nicht mehr nur die Anzahl als State. Feldnamen aus erneuter, gezielter
  jadx-Dekompilierung von `dk.assemble.bnet.models.DailyMessage` bestätigt:
  `GET /users/{childId}/dailymessages` liefert ein reines JSON-Array dieser
  Objekte (`Date`, `Message`, `UserId`, `InstitutionId`) - `UserId` ist dabei
  die User-ID des/der **Absenders/Absenderin**, keine Message-ID (das Model
  selbst nutzt `UserId` fälschlich auch als `getId()`). Es gibt **kein**
  gelesen/ungelesen-Feld auf diesem Model (bewusst geprüft, nicht übersehen -
  `DailyMessageFragment` filtert nur auf leeren `Message`-Text + Datums-Cutoff).
  Neue `sensor.py`-Funktionen `_extract_message_entry()`/`_extract_messages()`
  normalisieren jeden Eintrag defensiv zu `{text, timestamp, sender, source,
  read}` (nur tatsächlich vorhandene Keys; `read` nur falls eine zukünftige
  API-Antwort doch ein entsprechendes Feld mitschickt) - analog zum
  bestehenden `_extract_structured()`-Muster für `mealplan_today`/
  `diary_today`. Nie ein Crash: unbekannte/fehlende Felder werden übersprungen,
  eine leere/unerwartete Payload (kein Array, Array mit Nicht-Dict-Einträgen)
  ergibt einfach eine leere `messages`-Liste. Der State (Anzahl) bleibt
  unverändert `len(daily_messages)`. Dies wurde noch nicht gegen eine echte
  Response mit tatsächlichen Nachrichten verifiziert (nur `state=11` live
  beobachtet, der Listeninhalt selbst wurde noch nicht inspiziert) - bleibt
  daher best-effort wie bei `mealplan`/`diary`. Neue Tests in
  `tests/test_sensor.py` (`TestExtractMessageEntry`, `TestExtractMessages`,
  `TestDailyMessagesSensorAttributes`): volle Nachrichtenliste, leere Liste,
  teilweise/unbekannte Struktur, Nicht-Dict-Einträge.

## [0.8.0] - 2026-12-09
### Added
- **Neuer Sensor `sensor.tagesjournal` ("Tagesjournal")** - ein eigenständiges,
  vom bereits vorhandenen `diary_today`/"Tagesbericht" (freitextliches
  Diary) UNTERSCHIEDLICHES Feature: einzelne Aktivitäts-Log-Ereignisse über
  den Tagesverlauf (Wickeln/Essen/Schlafen/Temperatur/Kommentar via
  `CalendarItemType.HealthStatus`, sowie Schlaf/Wach-Zeiten via
  `CalendarItemType.SleepRegistration`). Gefunden durch erneute
  APK-Dekompilierung: beide ItemTypes waren bereits aus früherer Recon
  bekannt, wurden aber bewusst ignoriert - jetzt bestätigt als eigenes
  Feature, das NICHT mit "Diary" überlappt (siehe
  `docs/recon/lkos-kita-tagesjournal-recon.md`).
  Kein zusätzlicher Netzwerk-Call nötig: anders als MealPlan/Diary liefert
  `/calendar/calendaritems/{start}/{end}` die vollen Felder für diese
  beiden ItemTypes direkt inline mit (bestätigt durch den dekompilierten
  `CalendarDetailsFragment`, der `HealthStatus`-Items ohne weiteren
  Detail-Request direkt aus der Liste rendert) - es wird nur gefiltert,
  kein `/details/{id}/...`-Aufruf ergänzt.
  Neue `LkosKitaApiClient.extract_journal_events()` (api.py) filtert die
  schon abgerufene Kalenderliste defensiv nach Child-Zugehörigkeit
  (`ChildId`-Feld bei HealthStatus, `Recipients`-Fallback bei
  SleepRegistration, "fail open" bei fehlendem Signal) und normalisiert
  jedes Ereignis zu einem Dict mit `item_type`/`id`/`start`/`end` plus
  typ-spezifischen Feldern (`status_type`/`quality`/`info`/`comment`/`time`
  bzw. `sleep_status`/`unknown_wakeup_time`). `coordinator.py` reicht die
  bereits für Mealplan/Diary abgerufene Kalenderliste weiter (keine
  doppelte Netzwerkanfrage). Der neue Sensor zeigt die Ereignisanzahl als
  State und die vollständige Liste als `events`-Attribut, pro Kind (legacy
  + zusätzliche Kinder, analog zu `diary_today`). Neue Tests in
  `tests/test_api.py` (Extraktion, Child-Filter, Fehlertoleranz) und
  `tests/test_sensor.py` (`TestDailyJournalSensor`); Zähl-Assertions in
  `tests/test_multichild.py` angepasst (ein zusätzlicher Sensor pro Kind).

## [0.7.0] - 2026-12-09
### Added
- **`async_remove_config_entry_device` implementiert** (`__init__.py`):
  Ohne diesen Standard-Hook lehnte HA jeden Versuch, ein Gerät über die
  normale UI/API zu löschen, pauschal mit "Config entry does not support
  device removal" ab - unabhängig davon, ob das Gerät wirklich noch aktiv
  war. Die Integration erlaubt die Löschung jetzt nur, wenn das Gerät nach
  dem aktuellen, live abgefragten `coordinator.children`-Stand zu keinem
  aktiven Kind/Aggregat-Gerät mehr gehört; bei einer gerade nicht auflösbaren
  Kinderliste (z.B. transienter `/users/me`-Fehler) wird die Löschung
  sicherheitshalber abgelehnt statt geraten. Siehe README-Abschnitt
  "Verwaistes Gerät über die HA-UI löschen". Neue Tests in
  `tests/test_device_removal.py` (7 Fälle: aktives Legacy-/Zusatz-Kind-/
  Aggregat-Device, verwaistes Device, fremder Domain-Identifier, leere/
  fehlende Kinderliste).

### Fixed
- **Icon wird jetzt tatsächlich in der HA-UI angezeigt**: `icon.png` lag
  bisher direkt im Integrations-Ordner (`custom_components/lkos_kita/`) -
  das wurde von HA nie aufgegriffen (Icons kamen bis Core 2026.2 ausschließlich
  aus dem zentralen `home-assistant/brands`-Repo). Seit Core 2026.3 gibt es
  die "Brands Proxy API": ein lokaler `brand/`-Unterordner **innerhalb** des
  Integrations-Ordners wird direkt von HA über
  `/api/brands/integration/{domain}/{image}` serviert und hat Vorrang vor
  dem zentralen Brands-Repo. Datei nach `custom_components/lkos_kita/brand/icon.png`
  verschoben. **Voraussetzung: HA Core ≥ 2026.3** - auf älteren Versionen
  bleibt nur eine Einreichung gegen `home-assistant/brands` (siehe README
  "Icon / Logo" für die ehrliche Einordnung, was wo wirklich funktioniert).

## [0.6.2] - 2026-12-09
### Fixed
- **Verwaiste Entities aus der alten Duplikat-Kind-Instanz dokumentiert**:
  Vor dem Archiv-Filter-Fix (`96e2d5f`) konnte eine fälschlich
  durchgerutschte zweite Kind-Id (z.B. `calendar.lkos_kita_<username>_<kindname>`,
  `sensor.lkos_kita_<username>_<kindname>_*`) eigene Entities/ein eigenes
  Device erzeugt haben. Seit dem Fix werden diese nicht mehr neu erzeugt,
  bleiben aber als `unavailable` in der HA-Entity-Registry stehen, weil
  HA sie nicht automatisch entfernt. Bewusst **keine automatische
  Bereinigung** beim Setup eingebaut: `coordinator._ensure_children()`
  liefert bei einem transienten `/users/me`-Fehler non-fatal eine leere
  Kinderliste, ohne den Entry-Setup abzubrechen - eine automatische
  Geräte-/Entity-Löschung auf dieser Basis könnte dadurch im
  ungünstigen Fall ein echtes, nur kurzzeitig nicht erreichbares
  Zusatz-Kind-Device mitreißen. Stattdessen: neuer README-Abschnitt
  "Verwaiste Entities ... manuell entfernen" mit Schritt-für-Schritt-
  Anleitung über Einstellungen → Geräte & Dienste → Entitäten.

## [0.6.1] - 2026-12-09
### Fixed
- **Device-Name-Logik korrigiert**: Das erste/Legacy-Kind-Device zeigte
  weiterhin nur den Username statt des Kind-Namens, obwohl dieser inzwischen
  bekannt ist. Der vorherige Fix (0.6.0/751fca4) hatte fälschlich zwischen
  "Legacy-Device = Username" und "Zusatz-Kind = Kind-Name" unterschieden -
  das war die falsche Logik. Jetzt gilt einheitlich für JEDES Kind
  (Legacy UND Zusatz-Kinder): der Device-Name ist IMMER der Kind-Name, wenn
  er bekannt ist; der Username ist nur noch ein Fallback, falls aus
  irgendeinem Grund kein Kind-Name vorliegt (z.B. `/users/me` schlägt vor
  dem ersten erfolgreichen Refresh fehl). Betrifft `sensor.py` und
  `calendar.py`. Unique_ids/Device-Identifier sind unverändert - nur der
  angezeigte Name ändert sich.
- Neue Unit-Tests für das Legacy-Device (Kind-Name bekannt und
  Username-Fallback) in `tests/test_multichild.py` und erstmals auch in
  `tests/test_calendar.py`.

## [0.6.0] - 2026-12-09
### Added
- **Neues Account-Ebene-Aggregat-Device** ("Alle Kinder (Übersicht)",
  `DeviceInfo(identifiers={(DOMAIN, f"{entry_id}_aggregate")})`) mit drei
  neuen Sensoren, die über ALLE aktuell aktiven (nicht-archivierten)
  Kinder aggregieren statt pro Kind zu existieren:
  - `active_children_count` ("Anzahl aktiver Kinder")
  - `total_daily_messages` ("Gesamt Tagesmitteilungen (alle Kinder)") -
    Summe der `daily_messages`-Längen aller Kinder
  - `checked_in_children_count` ("Anzahl eingecheckter Kinder") - Count
    von `Child.State == "CheckedIn"`
  Funktioniert bereits sinnvoll mit nur 1 aktivem Kind (aktuell der
  einzige Live-Fall) und ist vorbereitend für mehrere Kinder ausgelegt.
  Der bestehende `unread_mail`-Sensor bleibt bewusst unangetastet auf
  seinem bisherigen (Legacy-Kind-)Device - kein Breaking Change an seiner
  `unique_id`/seinem Device; die neuen Aggregat-Sensoren bekommen
  stattdessen ein eigenes, neues Device.
  Quelle für die Aggregation: `coordinator.data["children"]`, das
  bereits ALLE aktiven Kinder (inkl. Legacy-Kind) abdeckt (siehe
  `coordinator.py::_fetch_all_children_data`/`_async_update_data`).
- 4 neue Unit-Tests (`tests/test_multichild.py::TestAggregateSensors`):
  1 Kind, 2 Kinder, 0-Kinder-Edge-Case (keine Entities, kein Crash) und
  ein defensiver Check für `coordinator.data is None` vor dem ersten
  erfolgreichen Refresh.

## [0.5.3] - 2026-12-09
### Added
- Lokales Integrations-Icon (`custom_components/lkos_kita/icon.png`, 192×192),
  extrahiert aus dem offiziellen App-Launcher-Icon der APK
  (`res/mipmap-xxxhdpi-v4/ic_launcher.webp`, höchste verfügbare Auflösung).
  Siehe README-Abschnitt "Icon / Logo" dazu, warum das allein noch NICHT im
  HA-Config-Flow-Dialog erscheint (dafür bräuchte es einen separaten PR
  gegen `home-assistant/brands`) und was dafür nötig wäre.

## [0.5.2] - 2026-12-09
### Changed
- **Device-Name zeigt nur noch den Kind-Namen, keinen Benutzernamen mehr.**
  Bisher: `"LKOS Kita (nutzer)"` (Legacy-Kind) bzw.
  `"LKOS Kita (nutzer - Max Muster)"` (Zusatz-Kind). Jetzt: einfach
  `"Max Muster"` fürs Zusatz-Kind; das Legacy-Device zeigt den
  Benutzernamen als Name (es gibt dafür keinen Kind-Namen - der Account
  selbst identifiziert das Device), aber ohne das `"LKOS Kita (...)"`-
  Wrapper. Betrifft nur den **Anzeigenamen** in `sensor.py`/`calendar.py`s
  `DeviceInfo`-Konstruktion - `unique_id`/`entity_id`/Device-`identifiers`
  bleiben unverändert, kein Breaking Change an bestehenden IDs/History.
- 2 neue Unit-Tests (`tests/test_multichild.py`): Device-Name für das
  Legacy-Device (= Username) und für ein Zusatz-Kind-Device (= Kind-Name,
  kein Username/Wrapper mehr).

## [0.5.1] - 2026-12-09
### Fixed
- **Archivierter-Kind-Filter griff nicht (Duplikat-Entities)**: `is_child_archived()`
  prüfte `Institution.Name`/`Institution.name`, die echte API liefert den
  Archiv-Status aber (zusätzlich zum ggf. gar nicht gesetzten `IsArchived`) im Feld
  `Institution.InstitutionName`. Live beobachtet: ein Account mit 2 `Children[]`-
  Einträgen für **dasselbe Kind** ("Max Muster") - ein aktiver
  (`InstitutionName: "Kath. Kita St. Dionysius"`, `State: "CheckedIn"`) und ein
  alter mit `IsArchived: false` aber `Institution.InstitutionName: "Archive"`. Der
  alte Eintrag galt dadurch fälschlich als aktiv und erzeugte ein verwirrendes
  zweites Entity-/Device-Set ("LKOS Kita (nutzer - Max Muster)") für dasselbe
  Kind. `is_child_archived()` prüft jetzt `InstitutionName` (case-insensitive,
  `Name`/`name` bleiben als Fallback erhalten) UND weiterhin unabhängig
  `IsArchived` - beides allein ist bereits ein Ausschlussgrund.
- **Regression: erstes/Legacy-Kind nutzte für `dailymessages` wieder die
  Eltern-User-ID statt die Kind-ID** (403 live beobachtet auf
  `GET /users/{parent_user_id}/dailymessages`, bereits in `62eb90a`/v0.2.1 auf die
  Kind-ID gefixt). Ursache war derselbe Filter-Bug: weil der alte
  "Archive"-Duplikat-Eintrag nicht ausgeschlossen wurde, konnte er (je nach
  Reihenfolge in `Children[]`) als `children[0]` - "das" Legacy-Kind - landen,
  dessen `Id` im beobachteten Live-Fall mit der Eltern-User-ID
  identisch war. Mit dem korrigierten Filter landet zuverlässig die echte aktive
  Kind-Instanz als `children[0]`, deren `Id` für `dailymessages` verwendet wird -
  `coordinator.py`s `_fetch_all_children_data()`-Schleife selbst nutzte bereits
  für jedes Kind korrekt `child["id"]`, nie die Account-User-ID.
- 9 neue Unit-Tests (`tests/test_multichild.py`): `InstitutionName`-Feld
  (case-insensitiv), das exakte Live-Duplikat-Szenario (gleicher Kindname, eine
  Instanz mit `Institution.InstitutionName == "Archive"`), sowie
  `TestDailyMessagesUseChildId` - prüft für 1 Kind, 2 Kinder und das
  Duplikat-Szenario explizit, dass `get_daily_messages()` ausschließlich mit der
  jeweiligen Kind-Id aufgerufen wird, nie mit der Account-User-Id.

## [0.5.0] - 2026-12-09
### Added
- **Mehrkind-Unterstützung**: `/users/me` liefert `Children[]` als Liste -
  bislang nutzte `coordinator.py` nur das erste Kind (`get_first_child()`).
  Der Coordinator löst jetzt alle NICHT-archivierten Kinder auf
  (`LkosKitaCoordinator._ensure_children()`,
  `LkosKitaApiClient.extract_active_children()`/`is_child_archived()`) und
  legt pro Kind ein eigenes Sensor-Set
  (Essensplan/Tagesbericht/Nachrichten/Anwesenheit) sowie eine eigene
  `calendar.*`-Entität an, jeweils mit eigenem HA-Device
  (`DeviceInfo(identifiers={(DOMAIN, f"{entry_id}_{child_id}")})`) und
  Kind-Namen im Entity-/Gerätenamen.
- Archivierte Kinder werden zuverlässig ausgeschlossen: ein Kind zählt als
  archiviert, wenn `IsArchived` gesetzt ist ODER `Institution.Name ==
  "Archive"` (live beobachtete Form bei einem Account mit 2 Children: ein
  aktives `CheckedIn`-Kind, ein archiviertes mit Institution `"Archive"`).
- **Rückwärtskompatibilität**: das erste nicht-archivierte Kind
  (`children[0]`) bleibt "das" alte Kind - seine Entity-/`unique_id`s und
  sein Device bleiben exakt wie vor der Mehrkind-Unterstützung
  (`{entry_id}_{sensor_key}` bzw. `{entry_id}_calendar`, Device-Identifier
  `(DOMAIN, entry_id)`). Zusätzliche Kinder bekommen neue, zusätzliche
  Entities mit `{entry_id}_{child_id}_{sensor_key}` bzw.
  `{entry_id}_{child_id}_calendar` - keine unique_id-Kollisionen, keine
  Änderung bestehender IDs.
- `unread_mail` (Account-weite ungelesene Nachrichten) sowie
  `mealplan_today`/`diary_today` (Account-weiter Essensplan/Tagesbericht -
  die zugrunde liegende API kennt keine Kind-ID für diese Endpunkte)
  bleiben bewusst einmalig bzw. identisch für alle Kinder; nur
  `daily_messages` und `attendance_status` sind pro Kind unterschiedlich
  (eigener `/users/{child_id}/dailymessages`-Call bzw. eigener
  `Child.State`/`get_attendance_weeks()` je Kind).
- Die neue Kalender-Entität pro Zusatz-Kind filtert die (API-seitig nicht
  Kind-spezifische) Terminliste best-effort über das `Recipients`-Feld
  gegen den Kindnamen (`calendar.py::_event_matches_child()`); Termine ohne
  `Recipients`-Feld werden sicherheitshalber bei jedem Kind angezeigt statt
  verworfen.
- 0-Kinder-Edge-Case (z. B. `/users/me` schlägt fehl oder alle Kinder sind
  archiviert): `sensor.py`/`calendar.py` legen dann keine Entities an -
  kein Crash.
- 23 neue Unit-Tests (`tests/test_multichild.py`): Archivierungs-Filter
  (`extract_active_children`/`is_child_archived`), Coordinator-Auflösung
  und Entity-Setup für die vier Szenarien 1 Kind (Status quo), 2 aktive
  Kinder, 1 aktiv + 1 archiviert, 0 Kinder.

## [0.4.0] - 2026-12-09
### Added
- Neue `calendar.*`-Entität (`custom_components/lkos_kita/calendar.py`):
  echte Termine aus `GET /calendar/calendaritems/{start}/{end}` werden jetzt
  als HA-Kalenderereignisse dargestellt, zusätzlich zu den bestehenden
  `mealplan_today`/`diary_today`-Sensoren. Als Termin erkannt werden die
  `ItemType`-Werte `Activity` (Kita-Aktivität), `Invitation` (Einladung,
  z. B. Elternabend), `Playdate` (Spieltermin), `ParentDialog`
  (Elterngespräch) und `InstitutionHoliday` (Kita-Schließzeit) - identifiziert
  aus einer erneuten jadx-Dekompilierung der APK
  (`dk.assemble.bnet.calendar.models.CalendarItemType`-Enum und die
  zugehörigen `*CalendarItem`-Modellklassen). `MealPlan`/`Diary` bleiben
  bewusst Sensoren (unverändert); alle anderen `ItemType`-Werte
  (`SleepRegistration`, `CheckinStatus`, `HealthStatus`, `Absence`,
  `DailyMessage`, `SectionHeader`, `WorkHours`, `Generic`, `Unknown`, sowie
  jeder künftige unbekannte Wert) werden von der Kalender-Entität ignoriert,
  nicht gecrasht.
- `LkosKitaCoordinator.async_fetch_calendar_range()` (coordinator.py): neue
  Methode, die `api.py`s bereits generische `get_calendar_items(start, end)`
  für einen beliebigen HA-Zeitraum aufruft und dabei die bestehende
  Login-/Session-Refresh-Logik wiederverwendet (kein Duplikat) - inkl.
  `ConfigEntryAuthFailed`, falls ein erneuter Login ebenfalls fehlschlägt.
- 19 neue Unit-Tests (`tests/test_calendar.py`): mehrere Termin-Varianten
  (Activity/Invitation/Playdate/ParentDialog/InstitutionHoliday), gemischte
  Item-Listen mit MealPlan/Diary/unbekannten Typen (müssen ignoriert
  werden), leerer Zeitraum, fehlende/kaputte Felder (kein `EndDate`, kein
  `Title`, kaputtes Datum) - durchgehend ohne Crash.

## [0.3.1] - 2026-12-09
### Added
- `mealplan_today`/`diary_today`-Sensoren liefern jetzt zusätzlich strukturierte
  `extra_state_attributes` statt nur den rohen `raw`-Payload: `title`, `text`,
  `date`, `category`, `meals` (breakfast/lunch/dinner/afternoon, nur bei
  Essensplan), `image_url`, `attachments` (Liste aus Title/image_url/file_name)
  und `recipients` (Namen). Der State bleibt der bisherige Kurztext
  (`_summarize()`, unverändert). Feldnamen-Kandidaten wurden aus den
  dekompilierten APK-Modellklassen rekonstruiert (`BaseCalendarItem`,
  `MealPlanDayCalendarItem`, `DiaryCalendarItem`, `FeedItem`,
  `MealPlanFeedItem`, `DiaryFeedItem`, `MediaItem`, `CalendarRecipient` -
  siehe `docs/recon/lkos-kita-api-recon-decompiled.md`). **Es gibt bisher
  KEINE verifizierte Live-Antwort** für mealplan/diary (kein Kalendereintrag
  für "heute" gefunden) - die neue `_extract_structured()`-Funktion ist daher
  bewusst defensiv: unbekannte/fehlende Felder führen nie zu einem Crash,
  nur zu fehlenden Attributen; bei komplett unbekannter Struktur liefert sie
  `{}` und der bisherige Kurztext-Fallback bleibt die einzige Information.
  Explizit geprüft und NICHT vorhanden: ein Autor-/Ersteller-Feld existiert
  in keiner der betrachteten APK-Modellklassen.
- 20 neue Unit-Tests (`tests/test_sensor.py`) für `_extract_structured()` mit
  mehreren Payload-Varianten: vollständig strukturiert (Kalender- und
  Feed-Item-Form), teilweise (nur einzelne Felder), und komplett unbekannt/
  fehlerhaft (u.a. ein dict-artiges Objekt mit kaputter `.get()`-Methode) -
  alle erwarten `{}`/keinen Crash statt einer Exception.

## [0.3.0] - 2026-12-09
### Added
- Neuer Sensor `attendance_status` (Anwesenheitsstatus, `mdi:account-check`/`mdi:account-off`
  je nach Status): nutzt das bereits in `/users/me` enthaltene `Child.State`-Feld
  (live beobachtet: `"CheckedIn"`) - **ohne zusätzlichen API-Call** für den Basis-Status,
  `/users/me` wird dafür jetzt jeden Update-Zyklus erneut abgefragt statt nur einmal beim
  Setup, damit Check-in/Check-out-Wechsel über den Tag sichtbar werden.
- Optionaler Detail-Call `GET /users/{childId}/schedule/attendanceWeeks/{institutionId}`
  (API-Client-Methode `get_attendance_weeks`, Datenmodell `AttendanceOverviewDay` laut
  APK-Recon: `date`/`actions`/`media`) liefert, falls verfügbar, den heutigen
  Anwesenheits-Tageseintrag als `raw`-Attribut des neuen Sensors (Check-in/Check-out-Details).
  Nicht-fatal bei 404/403 oder unbekannter Institution-Id (gleiches Pattern wie
  Essensplan/Diary) - der Pfad existierte bereits unbenutzt in `api.py`, wird jetzt verdrahtet.

## [0.2.2] - 2026-12-09
### Fixed
- `sensor.py` importierte `DeviceInfo` aus dem falschen Modul (`homeassistant.helpers.device_info`,
  existiert in dieser HA-Version nicht). Korrekt ist `homeassistant.helpers.device_registry`. Ohne
  diesen Fix scheiterte das Laden der Sensor-Plattform komplett (`ModuleNotFoundError`). (`7470c6f`)

## [0.2.1] - 2026-12-09
### Fixed
- Ein 403 auf `/users/{id}/dailymessages` (live beobachtet mit einer frischen, gültigen Session,
  `/users/me` lieferte unmittelbar davor/danach 200) wurde pauschal wie ein 401 als
  `LkosKitaAuthError` behandelt und riss dadurch die gesamte Integration mit
  `ConfigEntryAuthFailed` ab. `api.py` unterscheidet jetzt 401/406/410/251 (`LkosKitaAuthError`,
  löst Re-Login/Reauth aus) von einem generischen 403 außerhalb des OTP-Flows (neue
  `LkosKitaForbiddenError`, Subklasse von `LkosKitaApiError`, nicht-fatal für den Coordinator).
  Die OTP-spezifische Bedeutung von 403 auf `/auth/challenge` ("SMS-Code falsch") bleibt erhalten.
- `/calendar/details/{date}/mealplan` und `.../diary` lieferten live 404 mit einem rohen
  `yyyy-MM-dd`-Datum. Erneute APK-Analyse (`CalendarDetailsFragment`/`VolleyFeedHandles`) ergab:
  der Pfad braucht die **`Id` eines Kalender-Items** aus
  `/calendar/calendaritems/{start}/{end}` (`BaseCalendarItem.Id`), nicht das Datum selbst.
  `coordinator.py` holt jetzt zuerst die Kalender-Items für heute und sucht darin den Eintrag mit
  `ItemType == "MealPlan"`/`"Diary"`.
- `getDailyMessages` wird laut `DailyMessageFragment` im dekompilierten Code mit der **Kind-Id**
  aufgerufen (`Child.id` aus `/users/me` → `Children[]`), nicht mit der eigenen Parent-User-Id.
  `coordinator.py` löst die Kind-Id jetzt beim Setup auf und nutzt sie für diesen Call.

## [0.2.0] - 2026-12-09
### Fixed
- SessionToken wurde nach erfolgreichem Login nicht im ConfigEntry gespeichert und somit nicht an den
  DataUpdateCoordinator übergeben, was sofort nach Setup zu "Session expired, please re-authenticate"
  führte, ohne dass je ein echter API-Request erfolgte. Token wird jetzt persistiert; der Coordinator
  meldet sich bei 401 automatisch erneut an statt sofort abzubrechen. (`a7bef42`)

## [0.1.3] - 2026-12-09
### Fixed
- Alle API-Responses von `apilkos.nemborn.com` enthalten ein führendes UTF-8-BOM-Zeichen, das die
  JSON-Parsing-Logik stolpern ließ. Ein korrekt eingegebener OTP-Code wurde dadurch fälschlich als
  "ungültig oder abgelaufen" gemeldet, obwohl der Login serverseitig erfolgreich war. BOM wird jetzt
  zentral vor jedem JSON-Parse entfernt. (`7134340`)

## [0.1.2] - 2026-12-09
### Added
- Ausführliches Debug-Logging für den gesamten Auth-/OTP-Flow (Request/Response, redacted Secrets)
  in `api.py` und `config_flow.py`, inkl. bisher stillschweigend verschluckter Exceptions. (`d745e0e`)

## [0.1.1] - 2026-12-09
### Fixed
- Fehlerbehandlung beim OTP-Einlösen hat jeden API-Fehler (409, 5xx, Netzwerkfehler) pauschal als
  "Code ungültig/abgelaufen" angezeigt statt des tatsächlichen Fehlers. Nur noch echte Auth-Fehler
  (401/403/406/410/251) zeigen diese Meldung. (`e4c68b3`)

## [0.1.0] - 2026-12-09
### Added
- Initiale, reverse-engineerte Home-Assistant-Integration für "LK Osnabrück Kita" (Assemble/Nembørn-
  Plattform): mehrstufiger Config-Flow (Username/Passwort → OTP), DataUpdateCoordinator, Sensoren für
  Essensplan, Tagesbericht, Nachrichten, Anwesenheit. (`e0f1cbf`)
