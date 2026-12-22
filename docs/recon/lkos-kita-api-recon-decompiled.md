# Recon: APK-Dekompilierung "LK Osnabrück Kita" — Ergebnis (Scout-APK-2)

Stand: 2026-12-09 · Fortsetzung von `lkos-kita-api-recon.md` und `lkos-kita-api-recon-apk.md`.
APK: `/opt/obsidian-vault/Auth/LK-Osnabruck-Kita-3.3.2002-0d312fd.apk`
Package: `dk.assemble.lkos.parent`, versionName `3.3.2002-0d312fd` (versionCode 2002), minSdk 21 / targetSdk 34.

## 0. Zusammenfassung

Die APK lag vor und wurde erfolgreich analysiert — sowohl mit **androguard 4.1.4**
(String-/Manifest-/Feld-Extraktion, reines Python) als auch mit einer **vollständigen
jadx-1.5.1-Dekompilierung** zu lesbarem Java (portables OpenJDK 17 + jadx wurden ohne
Root in `$TMPDIR` installiert, da kein System-Java verfügbar war und kein `sudo`/apt-Zugriff
bestand). Das liefert jetzt **echte, aus dem Code verifizierte** Endpunkt-Pfade,
Auth-Mechanismus und Datenmodell-Feldnamen — kein Rätselraten mehr.

**Wichtigster Fund:** Die mobile Parent-App verwendet **nicht** den OAuth2/OIDC-PKCE-Flow
der Web-Cockpit-Recon (`logonlkos.nemborn.com`, `connect/authorize`, scope `external_api`).
Sie spricht eine **ältere, eigene REST-API** unter `https://apilkos.nemborn.com` mit einem
**proprietären Username/Passwort+SessionToken-Mechanismus** (klassisches Legacy-"Assemble/BNet"-
Backend, Java-Package-Namespace `dk.assemble.bnet.*` / `com.assemble.nemborn_shared.*`).
Die beiden Auth-Welten aus den Vorrecherchen sind also **getrennte Systeme**, nicht
derselbe Login mit zwei Clients.

## 1. Basis-URLs

| Konstante | Wert | Quelle |
|---|---|---|
| `dk.assemble.bnet.api.Config.baseUrl` | `https://apilkos.nemborn.com` | hartkodierte Java-Konstante (Config.java) |
| `assembleWorldLink` | `http://assemble.world` | Konstante, nur Marketing-Link, keine API |
| `${RestAPI}` (NBUrlHandler-Platzhalter) | **nicht statisch bekannt** | wird erst zur Laufzeit per `companion.brand().getPath_rest_api()` von einem Tenant-"Brand"-Config-Endpoint gesetzt (serverseitig konfiguriert, nicht in der APK fest codiert) — nutzt `api/v1/mobile/...`-Pfade (neuere REST-API-Generation, z. B. Finance/Messenger) |
| Attachment-Download | `https://apilkos.nemborn.com/attachment/` | mehrere Activities (hartkodiert) |
| Mail-Attachment-Download | `https://apilkos.nemborn.com/mailattachments?id=` | `PostMessageDetailsFragment` |
| NemID-Login (dänisches eID, für LKOS **deaktiviert**: `Config.hasNemId = false`) | `https://apilkos.nemborn.com/auth/nemlogon` | `NemIdActivity` (toter Code-Pfad für diesen Tenant) |

`${BaseUrl}` in den formatierten Pfaden (`NBUrlHandler.RequestPath`) löst zur Laufzeit
immer zu `Config.baseUrl` auf, also `https://apilkos.nemborn.com`.

## 2. Auth-Mechanismus (aus Code verifiziert)

**Kein OAuth2/OIDC.** Eigenes Login-Protokoll, Klassen `LoginRepository` /
`VolleyFeedHandles` (Legacy Apache-HttpClient via `org.apache.http.legacy`, Volley-Networking):

1. `GET/POST {baseUrl}/apps/instances` bzw. `getInstanceGuid()` → liefert ein `InstanceGuid`
   (Geräte-/Installations-Identifikator, wird mitgeschickt — vermutlich Device-Pinning/Anti-Abuse).
2. `POST {baseUrl}/auth/logon`
   Body: `{"Username": "...", "Password": "...", "InstanceGuid": "..."}`
   Response-JSON enthält `"SessionToken": "<token>"`.
3. Optional **2-Faktor über denselben Endpoint-Familie**:
   `POST {baseUrl}/auth/challenge` und `{baseUrl}/auth/challengev2`
   Body: `{"Username": "...", "Password": "...", "OneTimeCode": "..."}` → ebenfalls
   `SessionToken` in der Response. Das ist vermutlich der **mobile Gegenpart zur
   SMS-2FA**, aber ein **eigenständiger, einfacherer Mechanismus** als der Web-OIDC-Flow
   aus der Basisrecon — kein PKCE, kein `connect/authorize`.
4. `POST {baseUrl}/auth/credentials` — dritter Login-/Credential-Pfad (Zweck aus
   Methodensignaturen nicht abschließend zu klären; vermutlich "biometrische
   Wiederanmeldung" oder Passwort-Reset-Bestätigung, da `IPasswordRepository` und
   `getPasswordReset()` ebenfalls auf die `/auth/`-Familie zugreifen; `/auth/passwordreset/`
   existiert zusätzlich als eigener String).
5. `VolleySingleton.setToken(sessionToken)` speichert den Token app-weit
   (`NBVariables.sessionToken`, statisches Feld; `PrefUtils.saveToPrefs(..., "lastKnownToken", ...)`
   persistiert ihn zusätzlich in SharedPreferences).
6. **Wie der Token an nachfolgende Requests angehängt wird, bleibt im Code nicht 100%
   eindeutig als expliziter Header sichtbar** — `RequestUtils.addStandartHeaders()` setzt
   nur `User-Agent` und einen `Assemble-Metadata`-JSON-Header (App-Version/Plattform-Infos),
   **kein** `Authorization`/`Bearer`. Die wahrscheinlichste Erklärung: Die Legacy-Apache-
   HttpClient-Stack (`HttpClientStack`, `org.apache.http.legacy`) nutzt einen prozessweiten
   Cookie-Store, und der Server setzt die Session per `Set-Cookie` beim `/auth/logon`-Response
   — das `SessionToken`-Feld im JSON-Body wäre dann primär ein App-seitiger "bin ich
   eingeloggt"-Marker, die eigentliche Autorisierung läuft über die Session-Cookie.
   Ein eigener Header **`X-SessionToken`** taucht nur im **NemID-Sonderfall** auf
   (`sessionTokenObject.headers.get("X-SessionToken")` in `NemIdActivity`, liest ihn aus
   den **Response**-Headern einer WebView-Redirect-Kette) — für den LKOS-Standardlogin
   (NemID ist deaktiviert) nicht bestätigt als Request-Header.
   → **Offene Frage für die HACS-Integration**, siehe Abschnitt 6.
7. **Kein Refresh-Token/`offline_access`-Konzept** wie im Web-OIDC-Flow — die mobile
   Session scheint klassisch, vermutlich mit serverseitigem Timeout (nicht aus Code
   bestätigt, keine `expires_in`/TTL-Felder im Login-Body gefunden).

## 3. Vollständige Endpunkt-Liste

Alle Pfade sind relativ zu `{baseUrl}` = `https://apilkos.nemborn.com`, sofern nicht anders
vermerkt. `%s`/`%d` = Platzhalter (Format-Strings aus dem Code), `${Placeholder}` = Platzhalter
aus `NBUrlHandler`. HTTP-Methode ist angegeben, wo aus dem Code ablesbar (Volley-Konstante
`1`=GET, `2`=POST in `JsonObjectRequestWithNull`; wo nicht lesbar: "GET (vermutet)").

### 3.1 Auth / Login
| Methode | Pfad | Zweck |
|---|---|---|
| GET/POST | `/apps/instances` | Instanz-/Geräte-Registrierung (`InstanceGuid`) |
| POST | `/auth/logon` | Standard-Login (`Username`, `Password`, `InstanceGuid`) → `SessionToken` |
| POST | `/auth/challenge` | Login mit 2FA-Code (`Username`, `Password`, `OneTimeCode`) |
| POST | `/auth/challengev2` | wie oben, neuere Variante |
| POST | `/auth/credentials` | weiterer Credential-/Reset-Pfad (nicht abschließend geklärt) |
| — | `/auth/passwordreset/` | Passwort-Reset |
| — | `/auth/nemlogon` | dänisches NemID-eID-Login — für LKOS deaktiviert (toter Pfad) |

### 3.2 Nutzer / Kind / Profil
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/users/me` | eigenes Nutzerprofil |
| GET | `/users/%d/profile` | Profil eines Nutzers/Kindes nach ID |
| GET/POST | `/users/%d/profilepicture`, `/profilepictureurl` | Profilbild |
| GET | `/users/%d/contactinfo` | Kontaktdaten |
| GET | `${BaseUrl}/users/${ProxyObjectId}/UserInfo` | Kontaktformular (Edit) |
| POST | `${BaseUrl}/users/SubmitUserInfoMultiPart` | Kontaktdaten speichern |
| GET | `/user/userFormTypes`, `/user/invitedUsersList` | Nutzerverwaltung (Eltern/Berechtigte) |
| DELETE/POST | `/user/deleteUser/%s` | Nutzer entfernen |
| POST | `/userrole/addrelationtouser`, `/createuserinrole`, `/enduserrole/` | Rollen-/Berechtigungsverwaltung |
| GET | `/userrole/availableroles` | verfügbare Rollen |
| GET | `/users/%d/status` | Status (z. B. aktiv/archiviert) |
| GET | `${BaseUrl}/users/${UserId}/dataprotectionnotice` | DSGVO-Hinweis |

### 3.3 Kalender / Essensplan / Diary (Kernstück für HA-Sensoren)
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/calendar/calendaritems/%s/%s` | Kalendereinträge (Zeitraum) |
| GET | `/calendar/details/%s/diary` | Tagesdiary/-bericht für ein Datum |
| GET | `/calendar/details/%s/mealplan` | **Essensplan für ein Datum** |
| GET | `/institutions/%d/openinghours` | Öffnungszeiten der Kita |

### 3.4 Anwesenheit / Abholung / Urlaub
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/absence/%d`, `/users/%d/absence` | Abwesenheiten. **Korrektur (live 2026-12-22):** `GET /absence/{id}` antwortet mit HTTP 405 (nur PUT/DELETE); `GET /users/{id}/absence?type=Illness\|DayOff` liefert live `[]` |
| GET | `${BaseUrl}/users/${ChildObjectId}/schedule/attendanceWeeks/${InstitutionObjectId}` | Anwesenheits-Wochenübersicht |
| GET | `/users/%d/schedule`, `/schedule/overrides`, `/schedule/weeks`, `/schedule/weeks/%d` | Betreuungsplan |
| POST | `${BaseUrl}/users/schedule/saveAttendanceForm`, `updateAttendanceForm`, `cancelAttendance` | Anwesenheit ändern/stornieren |
| GET | `${BaseUrl}/users/${ObjectId}/GetPickupPersons` | hinterlegte Abholpersonen |
| GET/POST | `/users/%d/holidayperiods`, `/holidayperiods/%d` | Urlaubszeiten/Ferien |
| GET/POST | `/users/%d/vacationperiods`, `/vacationperiods/%d` | Urlaubsanträge |
| POST | `/pincode/generate`, `/pincode/generationdate/%d/%s` | Check-in-PIN (für LKOS laut `Config.hasCheckinPinCode=false` deaktiviert) |

### 3.5 Nachrichten / Feed / Kommunikation
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/users/%d/initfeed?take=%d` | initialer Activity-Feed (Mischung aus Diary/Mealplan/News etc.) |
| GET | `/users/%d/dailymessages` | Tagesmitteilungen der Erzieher:innen |
| GET | `/mails`, `/mails?id=%d`, `?mailOpened=true`, `?undo=1` | interne Mails/Nachrichten |
| GET | `/mailsunread`, `/users/%d/mail/notification` | ungelesene Mails/Benachrichtigung |
| GET | `/users/%d/notification`, `/notifications` | Push-/In-App-Benachrichtigungen |
| GET | `/contact/%d?limitToUser=%d` | Kontaktbuch-Eintrag |
| GET | `/users/%d/relaylogs`, `/relaylogs/%d` | interne Log-/Relay-Einträge |

### 3.6 Medien / Galerie / Dateien
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/users/%d/gallery` | Fotogalerie des Kindes |
| GET | `${BaseUrl}/images/${ObjectId}` | einfaches Bild |
| GET | `${BaseUrl}/Media/GetImageByIdAndType/${ObjectId}/${NemBornMediaType}[/${MaxResolution}]` | Medien-Thumbnail/Volldarstellung |
| GET | `${BaseUrl}/Media/GetFileByIdAndType/${ObjectId}/${NemBornMediaType}` | Datei-Download |
| GET | `/attachment/...`, `/mailattachments?id=...` | Anhänge |

### 3.7 Gesundheit / Formulare / Verträge / Gebühren
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/medicalresults/list/%s`, `/medicalresults/types` | medizinische Nachweise (z. B. Impfbescheinigung) |
| GET | `${BaseUrl}/Vaccination/VaccinationForm/...` | Impf-Dokumentations-Formular |
| GET | `${BaseUrl}/Contract/ContractForm/...`, `${BaseUrl}/Contract/ContractList/%s/%s` | Betreuungsvertrag |
| GET | `${BaseUrl}/termination/terminationPoll/...`, `/termination/terminationlist/` | Kündigung/Abmeldung |
| GET | `/voucher/VoucherList/%s/%s`, `/voucher/types/%s` | Gutschein-/Fördermittelverwaltung (für LKOS laut `role_has_voucher=false` deaktiviert) |
| GET | `${BaseUrl}/users/%d/DebtorCreditInfo` | Gebühren-/Zahlungsstatus |
| GET | `${BaseUrl}/EconomicSubsidy/List`, `/PaymentConfirmation/List/...` | Fördermittel/Zahlungsbestätigung |
| GET | `${BaseUrl}/WaitingList/List/%s`, `/Enrollment/List/%s`, `/Booking/List/%s` | Warteliste/Anmeldung/Buchung (NemPlads-Modul) |
| GET | `${BaseUrl}/NemPladsMVCAPI/%s`, `/NemPladsMVCAPI/api/enrollment/enrollmentwithenddate?...` | Anmelde-/Platzvergabe-API ("NemPlads") |

### 3.8 Sonstiges
| Methode | Pfad | Zweck |
|---|---|---|
| GET | `/languages` | verfügbare Sprachen |
| GET/POST | `/survey/%s/surveyitem`, `/survey/useranswers` | Umfragen/Elternfragebögen |
| GET/POST | `/playdate/%s/playdateitem`, `/users/%d/playdate`, `/playdate/%d/answer`, `/playdate/playmates` | Spieltermin-/Freundschaftsfeature |
| GET | `/users/%d/childreport` | Kindbericht (Entwicklungsdoku) |
| GET | `/conferences/%d/answers`, `/activities/%d/answers` | Elterngespräche/Aktivitäten-Rückmeldung |
| GET | `/users/bagdecount/%d` | unklar (vermutlich Zähler für eine Badge/"Tasche"-Funktion) |
| POST | `%s/TranslateWithAutodetection` | In-App-Übersetzung |
| GET | `${BaseUrl}/status/styleConfig` | Branding/Theme-Konfiguration pro Tenant |
| GET | `${BaseUrl}/documents/overview/${ChildObjectId}` | Dokumentenübersicht |
| GET | `${BaseUrl}/dossier/GetDossierOverview/...` | Dossier-Übersicht (Akten/Unterlagen) |
| GET (neuere API) | `${RestAPI}api/v1/mobile/finance/list` | Finanzübersicht — auf **zweiter, separater REST-API** (`${RestAPI}`, Host unbekannt, serverseitig per Tenant-Brand-Config bestimmt) |
| GET (neuere API) | `${RestAPI}api/v1/mobile/dialog/GetNotInitiatedThreads?childId=${ChildObjectId}` | Messenger-Threads — ebenfalls auf der neueren `${RestAPI}` |

## 4. Datenmodell-Felder (Auszug, strukturnamen only — keine echten Werte)

Aus `androguard`-Feldextraktion der kompilierten Klassen:

- **`Child`**: `id`, `name`, `displayName`, `gender`, `age`, `InstitutionId`, `institution`
  (→ `Institution`), `Type` (ChildType-Enum), `status` (→ `Status`), `state`, `isArchived`,
  `profileImageUrl`, `appConfigurationSettings` (Map)
- **`Institution`**: `InstitutionId`, `name`, `Latitude`, `Longitude`, `checkinGPSRegions`,
  `checkinBeaconRegions`
- **`UserObjectModel`**: `userObjectId`, `name`, `institutionObjectId`, `profileImageUrl`,
  `description` (→ `UserDescriptionModel`)
- **`AttendanceOverviewDay`**: `date`, `actions` (ArrayList), `media` (→ `DayMedia`),
  `translationKey`, `translationReplacements`
- **`CalendarDay`**: `day`, `calendarItems` (Liste, polymorph über `CalendarTypeAdapter`,
  u. a. `MealPlanDayCalendarItem`)
- **`DailyMessage`**: `Date`, `Message`, `UserId`, `InstitutionId`
- **`Illness`**: `Id`, `Type`, `Cause`, `Comment`, `Duration`, `FirstAbsentDay`,
  `LastAbsentDay`, `ReturningDate`, `UserId`
- Weitere identifizierte Domänenmodelle (nur Klassenname, Felder nicht extrahiert):
  `ChildReport`, `ConferenceAnswer`, `Contact`/`ContactParent`, `PlaydateInvitation`,
  `PlaydatePerson`, `Survey`/`SurveyQuestion`/`SurveyQuestionAnswer`, `GenericPickup`,
  `PickupPerson`/`PickupBus`, `DebitorCreditInfoDto`, `EmailNotificationSetting`

## 5. AndroidManifest — Permissions, Push, Deep-Links

- **Permissions**: `INTERNET`, `ACCESS_NETWORK_STATE`, `ACCESS_FINE_LOCATION` +
  `ACCESS_COARSE_LOCATION` + `ACCESS_BACKGROUND_LOCATION` (Geofencing für Check-in/-out),
  `BLUETOOTH_SCAN`/`BLUETOOTH_CONNECT` (Beacon-Checkin — laut `Config.hasBeacons=false`
  für LKOS nicht aktiv), `USE_BIOMETRIC`/`USE_FINGERPRINT` (biometrisches Entsperren),
  `READ_MEDIA_IMAGES`/`READ_MEDIA_VIDEO`/`WRITE_EXTERNAL_STORAGE`, `POST_NOTIFICATIONS`,
  `WAKE_LOCK`, `com.google.android.c2dm.permission.RECEIVE` (FCM).
- **Push/Firebase**: vollständige FCM-Integration (`MyFirebaseMessagingService`,
  `FirebaseMessagingService`, `FirebaseInstanceIdReceiver`) — Server-seitiges Push für
  neue Nachrichten/Diary-Einträge ist vorgesehen; für eine HACS-Integration **irrelevant**
  (HA pollt ohnehin, kein FCM-Empfang nötig/möglich ohne eigenes Firebase-Projekt).
- **Deep-Links / Custom URL Schemes**: **keine gefunden.** Alle `<intent-filter>`-Blöcke im
  Manifest gehören zu Firebase/GMS/AndroidX-System-Receivern oder dem App-Launcher
  (`MAIN`/`LAUNCHER`), kein `<data android:scheme=... android:host=...>`.
- **Tenant-/Feature-Flags** (aus `dk.assemble.bnet.api.Config`, bestätigt für LKOS-Build):
  `hasNemId=false`, `hasBeacons=false`, `hasCheckinPinCode=false`, `role_has_voucher=false`,
  `role_has_contract_signing=false`, `role_has_vaccination_documentation=false`;
  **aktiv**: `hasGeofence=true`, `role_has_checkin_out=true`, `hasCalendar=true`,
  `hasDailyMessage=true`, `hasQuestionare=true`, `hasIndexCard=true`, `hasBulletin=true`,
  `holidayPeriods=true`, `hasProfileImage=true`, `hasNotifications=true`,
  `role_has_attendance_rolling_week=true`, `role_has_gallery=true`.
  → Für eine HACS-Integration relevant: Essensplan, Kalender, Tagesmitteilungen,
  Anwesenheit/Checkin, Galerie, Fragebögen und Urlaubszeiten sind für LKOS **aktiv genutzte**
  Features; Gutschein/Vertragsunterschrift/Impfdoku/Beacon-Checkin sind es **nicht**.

## 6. Offene Fragen / Blocker für eine HACS-Integration

1. **Genauer Auth-Header/Cookie-Mechanismus nicht 100% aus dem Code bestätigt.** Der
   `SessionToken` aus dem `/auth/logon`-Response-Body wird clientseitig gespeichert, aber
   kein expliziter `Authorization`/`X-SessionToken`-Header wurde in den Standard-Requests
   gefunden — wahrscheinlichste Erklärung ist eine klassische Session-**Cookie** über die
   Apache-HttpClient-Stack. Für eine Python/`aiohttp`-Implementierung reicht das
   wahrscheinlich aus (Cookie-Jar nach Login behalten), müsste aber mit einem echten
   Login (z. B. per `mitmproxy`-Mitschnitt oder HA-seitigem Testlauf) **einmal verifiziert**
   werden, bevor produktiver Code darauf aufbaut.
2. **Zweite REST-API (`${RestAPI}`) mit unbekanntem Host.** Zwei Endpunkte
   (`api/v1/mobile/finance/list`, `api/v1/mobile/dialog/GetNotInitiatedThreads`) laufen
   über einen zur Laufzeit vom Server (`brand().getPath_rest_api()`) gelieferten zweiten
   Host — könnte `aulaapi.nemborn.com` aus der Basisrecon sein, ist aber **nicht
   verifiziert**. Für Kita-Kernfunktionen (Essensplan, Kalender, Diary, Anwesenheit)
   irrelevant, da diese alle über `apilkos.nemborn.com` laufen.
3. **2FA-Payload-Format für `/auth/challenge` vs. `/auth/challengev2`** ungeklärt — beide
   nehmen denselben Body (`Username`/`Password`/`OneTimeCode`), der Unterschied
   (API-Version? anderer Codetyp SMS/E-Mail?) ist aus den Methodensignaturen allein nicht
   erkennbar.
4. **Rate-Limits, Token-TTL, Refresh-Verhalten**: nichts dazu im Code gefunden (kein
   `expires_in`, kein Refresh-Endpoint für diese API-Familie — anders als der
   OAuth2/OIDC-Flow der Basisrecon).
5. Diese Recon beruht auf **statischer Code-Analyse**, nicht auf einem echten
   Netzwerk-Mitschnitt. Response-**Shapes** (JSON-Feldnamen über das hinaus, was als
   Java/Kotlin-Modellfelder extrahiert wurde) sind nicht vollständig verifiziert, nur
   Pfade, Methoden und Modellklassen-Felder.

## 7. Einschätzung: Reicht das jetzt für eine HACS-Integration?

**Deutlich näher als zuvor, aber noch nicht 100% startklar — ein kurzer Verifikationsschritt
mit einem echten Account bleibt empfehlenswert, ist aber kein Blocker mehr auf
Architektur-Ebene.**

**Was jetzt bekannt und ausreichend ist:**
- Konkrete Basis-URL (`https://apilkos.nemborn.com`) und ein vollständiger, aus dem Code
  verifizierter Satz an Pfaden für genau die Daten, die für Sensoren interessant sind:
  Essensplan (`/calendar/details/{date}/mealplan`), Kalender, Tagesmitteilungen/Diary,
  Anwesenheit/Check-in, Abholpersonen, Urlaubszeiten, Benachrichtigungen, Galerie.
- Login-Body-Struktur (`Username`/`Password`/`InstanceGuid`, optional `OneTimeCode`)
  und die Tatsache, dass es **kein** OAuth2/PKCE ist — wichtig, weil es den
  `homeassistant.helpers.config_entry_oauth2_flow` komplett ausschließt und einen
  simplen Custom-Config-Flow (Benutzername/Passwort [+ 2FA-Code-Feld]) nahelegt, analog
  zur Einschätzung aus der Basisrecon, aber jetzt mit konkretem Request-Format statt Vermutung.
- Relevante Datenmodell-Felder für die ersten Sensor-Entities (`Child`, `DailyMessage`,
  `AttendanceOverviewDay`, `Illness`, `CalendarDay`).

**Was noch fehlt, bevor man produktiv programmiert:**
- Einmalige Verifikation des Session-Mechanismus (Cookie vs. Header) mit echtem Login —
  am saubersten per `mitmproxy` während eines echten App-Starts, oder indem der Nutzer sich
  einmal im Browser/der App einloggt und die Recon die resultierenden Request-Header
  einsieht.
- Bestätigung, ob `/auth/challenge` wirklich der SMS-2FA-Pfad ist (vs. ein Alt-Code-Pfad),
  da `Config` keine Flag-Variable dafür zeigt.

**Fazit:** Die Architektur- und Endpunkt-Fragen sind jetzt beantwortet. Der verbleibende
Rest ist ein **Verifikationsschritt**, kein Recherche-Blocker mehr.
