# Instance-Trust-Analyse: Assemble-Metadata-Header & /apps/instances (Scout-APK-3)

Stand: 2026-12-09 · Folgearbeit zu `lkos-kita-api-recon-decompiled.md` und
`lkos-kita-api-auth-verified.md`. Quelle: jadx-1.5.1-Dekompilierung in
`/opt/data/cache/scratch/lkos-apk/jadx-out` (dieselbe APK, erneut durchsucht,
diesmal gezielt nach dem Instance-Trust-/409-Mechanismus statt den Endpunktpfaden).

## 0. Kernaussage

**Es gibt kein statisches App-Secret/API-Key und keine kryptographische
Signatur (kein HMAC, keine Geräte-Attestation, keine Play-Integrity-API) hinter
dem Instance-Trust-Check.** Der `409 "Instance is not trusted"`-Fehler aus dem
vorherigen Live-Test ist **kein Blocker, sondern der normale, von der App selbst
erwartete erste Schritt** bei einem neuen Gerät/einer neuen `InstanceGuid` — die
App reagiert darauf automatisch mit einem **SMS/E-Mail-2FA-Challenge-Flow**
(`/auth/challengev2` → `/auth/challenge`), nicht mit einer Fehlermeldung an den
Nutzer. Erst nach erfolgreicher Challenge-Antwort registriert die App die Instanz
regulär über zwei authentifizierte Calls. Der komplette Mechanismus ist aus dem
Code 100% nachvollziehbar und mit vertretbarem Aufwand nachbaubar — **er
erfordert aber zwingend einen echten SMS/E-Mail-OTP-Schritt pro neuem
"Gerät"**, keinen statischen Header-Wert.

## 1. Aufbau des `Assemble-Metadata`-Headers (exakt)

Quelle: `com/assemble/nemborn_shared/api/utils/AppMetaManager.java` +
`com/assemble/nemborn_shared/api/models/AppMetaModel.java`.

```java
// AppMetaManager.createAppMetaModel()
new AppMetaModel(PLATFORM, APP_TYPE, appVersion, language).setToken(sessionToken)
```

JSON-Serialisierung via Gson mit `@SerializedName`-Annotationen — die
tatsächlichen JSON-Keys sind **kurz und uneinheitlich benannt**, nicht die
Java-Feldnamen:

| Java-Feld | JSON-Key | Wert | Quelle |
|---|---|---|---|
| `platform` | `"platform"` | `"android"` (hartkodierte Konstante) | `AppMetaManager.PLATFORM` |
| `appType` | `"app"` | `NBVariables.parentApp.getAppType()` (App-Identifier, Build-spezifisch) | `AppMetaManager.APP_TYPE` |
| `appVersion` | `"v"` | `NBVariables.parentApp.getAppVersion()` (z. B. `"3.3.2002"`) | `createAppMetaModel()` |
| `language` | `"language"` | aktuelle App-Sprache (z. B. `"de"`) | `NBVariables.parentApp.getLanguage()` |
| `token` | `"token"` | aktueller `SessionToken`, oder leer/`null` vor dem Login | `NBVariables.sessionToken` |

Beispiel-Header (vor Login, ohne Token):
```
Assemble-Metadata: {"platform":"android","app":"<appType>","v":"3.3.2002-0d312fd","language":"de"}
```

**Dieser Header wird auf JEDEM Request mitgeschickt**, nicht nur beim Login —
er wird zentral in `RequestUtils.addStandartHeaders()` gesetzt und von jeder
Request-Basisklasse im Projekt automatisch aufgerufen (`JsonObjectRequestWithNull`,
`JsonArrayRequestWithNull`, `GsonRequest`-Varianten, `CustomStringRequest`,
`VolleyMultipartRequest`, `SessionTokenRequest` — alle überschreiben
`getHeaders()` und rufen `RequestUtils.addStandartHeaders(map)`). Zusätzlich
wird `User-Agent: NemDialogApp/0.4 (Foobar)` (hartkodierte Konstante,
`NBAPISingleton.userAgent`) gesetzt. **Kein** `Authorization`-Header — die
vorherige Vermutung aus der Basisrecon (Session über Cookie) bleibt offen,
ist aber für diese Frage nicht relevant: der Instance-Trust hängt nicht an
Authorization/Cookies, sondern am `InstanceGuid`-Feld im `/auth/logon`-Body.

→ Der im Live-Test verwendete Header-Inhalt
(`{"Platform":"Android","AppVersion":"3.3.2002"}`) war **nur näherungsweise
richtig** (andere Key-Namen/Case, fehlendes `app`/`language`/`token`-Feld) —
der Server scheint den Header aber nur locker zu validieren (er kam bis zur
Instance-Prüfung durch), nicht strikt schemabasiert.

## 2. Tatsächlicher Ablauf der Instance-Registrierung (korrigiert)

Die vorherige Recon (`lkos-kita-api-recon-decompiled.md`) hatte den
`/apps/instances`-Flow nur oberflächlich erfasst. Der **vollständige**, aus
`AuthActivity.java`, `LoginViewModel.java`, `LoginRepository.java` und
`VolleyFeedHandles.java` rekonstruierte Ablauf:

### Schritt 1 — Erster Login-Versuch (neues Gerät, lokal keine InstanceGuid)
```
POST /auth/logon
Body: {"Username": "...", "Password": "...", "InstanceGuid": ""}
```
`InstanceGuid` kommt aus `PrefUtils.getFromPrefs(ctx, "instanceguid", "")` —
**beim allerersten Login auf einem Gerät ist das ein Leerstring**, kein
clientseitig generiertes UUID (der vorherige Live-Test hatte stattdessen
`uuid.uuid4()` gesetzt — das ist vermutlich *nicht* der von der echten App
genutzte Pfad, aber der Server behandelt wohl jede unbekannte/nicht
freigegebene GUID gleich: `409`).

→ Server-Antwort bei unbekannter/fehlender `InstanceGuid`: **`409 "Instance is
not trusted"`** — exakt der im Live-Test beobachtete Fehler.

### Schritt 2 — App reagiert automatisch auf 409 (kein Nutzerfehler!)
`AuthActivity.postLoginObserver$lambda$1`, Zweig `statusCode == 409`:
```java
if (loginViewModel.getLoginTypeType() == LoginTypeEnum.CredentialsLogin) {
    loginViewModel.sendChallengeRequest(false, sharedPreferences); // useEmail=false -> SMS
}
```
Das löst aus:
```
POST /auth/challengev2
Body: {"Username": "...", "Password": "...", "UseEmail": false}
```
Antwort liefert einen `ActivationType` (vermutlich `twoFactorType`: SMS vs.
E-Mail) → App zeigt den Code-Eingabedialog (`buildChallengeDialog`).

### Schritt 3 — Nutzer gibt den per SMS/E-Mail erhaltenen Code ein
```
PUT /auth/challenge
Body: {"Username": "...", "Password": "...", "OneTimeCode": "<code aus SMS/Mail>"}
```
**Hier wird der `SessionToken` zum ersten Mal gesetzt** (`VolleySingleton
.getInstance().setToken(jSONObject2.getString("SessionToken"))`) — die
Session entsteht also über den 2FA-Code, nicht über den ursprünglichen
`/auth/logon`-Call. Bei Erfolg ruft die App `getMe()` (`GET /users/me`) auf.

### Schritt 4 — Instanz registrieren (jetzt authentifiziert via SessionToken)
In `userMeProfileObserver$lambda$6`: wenn lokal noch keine `InstanceGuid`
gespeichert ist, wird
```
POST /apps/instances      (Volley-Methode 1 = POST, kein Body)
```
aufgerufen. Erfolgsantwort: `{"InstanceGuid": "<server-generierte GUID>"}`.
**Das erklärt den vorherigen Live-Test-Befund exakt**: `POST /apps/instances`
ohne gültigen SessionToken → `401 Unauthorized ohne Body` — der Endpoint
verlangt also bereits eine aktive, durch die 2FA-Challenge etablierte Session,
genau wie beobachtet. `GET /apps/instances` → `405`, ebenfalls wie beobachtet
(Volley-Methodenkonstante ist `1`=POST, nicht `0`=GET — frühere Recon hatte
die Volley-Methodenkonstanten falsch zugeordnet; Standard-Volley: `0`=GET,
`1`=POST, `2`=PUT, `3`=DELETE, bestätigt durch `genericModalRequest()`'s
switch-Case).

### Schritt 5 — Instanz freigeben/approven
```java
loginViewModel.postInstanceGuid(instanceGuidAusSchritt4)
  → iLoginRepository.postInstanceGuid(deviceName, instanceGuid)
  → volleyFeedHandles.postInstanceGuid(name, instanceGuid)
```
Tatsächlicher HTTP-Call (Methode `getInstanceGuid()`/`postInstanceGuid()`
sind in `VolleyFeedHandles` **falsch benannte** Methoden — der Pfad ist NICHT
`/apps/instances`, sondern):
```
POST /users/{userId}/apps/approvals
Body: {"ApprovalName": "<Gerätename, z. B. ViewUtils.getDeviceName()>",
       "InstanceGuid": "<GUID aus Schritt 4>"}
```
`userId` ist `Profile.getInstance().id` (aus dem `getMe()`-Response in
Schritt 3). Das ist der eigentliche **"Approval"/Freigabe**-Schritt — die vom
Server ausgegebene `InstanceGuid` wird hier für den konkreten,
eingeloggten Benutzer als vertrauenswürdiges Gerät registriert
(`"ApprovalName"` ist nur ein Anzeigename, kein Secret).

### Schritt 6 — Lokale Persistenz & künftige Logins
Bei Erfolg: `PrefUtils.saveToPrefs(ctx, AppConfig.INSTANCE_GUID_KEY,
instanceGuid)` — die GUID landet in `SharedPreferences` unter dem Key
`"instanceguid"`. **Jeder nachfolgende `/auth/logon`-Call auf diesem Gerät**
nutzt diese gespeicherte, jetzt bereits freigegebene GUID und bekommt
direkt den `SessionToken` ohne erneute 2FA-Runde — bis die App-Daten gelöscht
werden oder die GUID serverseitig invalidiert wird.

## 3. Sonderfall: Hartkodierter Demo-Account (kein generelles Secret!)

In `AuthActivity.startCredentialsLoginProcess()` (dekompilierter Smali-Rest,
nicht vollständig in Kotlin rekonstruierbar, aber eindeutig lesbar):

```
if username == "assembledemo" and password == "assembleDemo1337!":
    instanceGuid = "7DB43C63-09D5-4A0D-BBBE-A5910104B7F4"   # hartkodierte GUID
else:
    instanceGuid = PrefUtils.getFromPrefs(ctx, "instanceguid", "")
```

Das ist ein **fest vorregistrierter Demo-Account** mit einer dauerhaft
freigegebenen `InstanceGuid` (Nemborn/Assemble-Vorführzwecke, nicht
LKOS-spezifisch, nicht der Vault-Account). **Kein generisches App-Secret** —
nur für `assembledemo`/`assembleDemo1337!` nutzbar, nicht für echte
Elternkonten, und kein Umgehungsweg für den vorliegenden LKOS-Account.

## 4. Statische Secrets / API-Keys / Signaturen — Suchergebnis

Durchsucht: alle `.java`-Dateien unter `dk.assemble.*` und
`com.assemble.nemborn_shared.*` nach `ApiKey|API_KEY|AppSecret|SigningKey|
HMAC|x-api-key` sowie `Config.java`, `BuildConfig.java`, `strings.xml`.

- **Keine Treffer** außer Bibliotheks-internem Code (`okio.Hashing*` — Teil
  von OkHttp/Okio, nicht App-spezifisch, nicht auth-relevant).
- **Kein** `Authorization`-Header, kein API-Key-Header, kein HMAC/Signatur-Feld
  im Request-Body von `/auth/logon`, `/auth/challenge(v2)` oder
  `/apps/instances`/`/apps/approvals`.
- **Keine Geräte-Attestation, kein Play-Integrity-API-Aufruf** — im Manifest
  und den dekompilierten Klassen keine `com.google.android.play.core.integrity.*`
  Imports, keine SafetyNet-Referenzen.
- Der einzige "Secret"-artige Fund ist die hartkodierte Demo-Account-GUID
  (Abschnitt 3) — architektonisch irrelevant für reale Accounts.

## 5. Einschätzung: Nachbaubarkeit für eine künftige Integration

**Der Mechanismus ist vollständig verstanden und mit vertretbarem Aufwand
nachbaubar — aber er ist ein interaktiver 2FA-Flow, kein statischer
Header-Trick.** Für einen eigenen (z. B. Python-/HACS-)Client bedeutet das:

1. Erster Login mit `InstanceGuid=""` im `/auth/logon`-Body → erwartbar `409`.
2. Bei `409` automatisch `POST /auth/challengev2` mit `UseEmail=false` (SMS)
   oder `true` (E-Mail) aufrufen.
3. Nutzer nach dem per SMS/E-Mail erhaltenen Code fragen (einmaliger,
   interaktiver Schritt — **kann nicht automatisiert/vorab erledigt werden**,
   da der Code pro Login-Versuch frisch vom Server generiert wird).
4. `PUT /auth/challenge` mit `OneTimeCode` → liefert `SessionToken`.
5. `POST /apps/instances` (mit aktivem `SessionToken`, ohne Body) →
   `InstanceGuid`.
6. `POST /users/{userId}/apps/approvals` mit `{ApprovalName, InstanceGuid}` →
   registriert die Instanz dauerhaft für diesen Account.
7. `InstanceGuid` lokal speichern — alle künftigen `/auth/logon`-Aufrufe
   nutzen sie direkt, ohne erneuten 2FA-Schritt.

**Der einzige architektonisch echte Mehraufwand gegenüber einem reinen
Username/Passwort-Login**: Schritt 2–6 müssen **einmal pro neuem "Gerät"**
(= pro Client-Installation/Config-Entry) interaktiv durchlaufen werden, weil
Schritt 3 einen echten, frisch zugestellten Einmalcode braucht. Das ist exakt
das Muster, das ein HA-Custom-Config-Flow mit einem zusätzlichen
"2FA-Code eingeben"-Schritt sauber abbilden kann (analog zu vielen anderen
Integrationen mit SMS-/E-Mail-2FA). Kein Blocker auf Architektur-Ebene, aber
auch **kein** Weg, den Trust-Check mit einem einzigen, vorab bekannten
Header-Wert zu umgehen — der vorherige Testlauf scheiterte, weil er Schritt
2–6 ausließ und direkt mit einer selbst erzeugten, nie freigegebenen
`InstanceGuid` startete.

## 6. Offene Punkte für einen nächsten Verifikationslauf

1. Ob `UseEmail=false` tatsächlich SMS auslöst oder ob für den LKOS-Account
   überhaupt eine Telefonnummer hinterlegt ist (sonst evtl. `UseEmail=true`
   nötig) — nicht aus dem Code, sondern nur per echtem Testlauf zu klären.
2. Exakter Rückgabewert/Enum von `ActivationType`/`twoFactorType` aus
   `/auth/challengev2` (welche Werte zeigen SMS vs. E-Mail an) — Modellklasse
   `ActivationType` wurde in dieser Session nicht mehr vertieft gelesen.
3. Ob der `SessionToken` aus Schritt 3 per Header oder Cookie an die
   Folge-Requests (`/apps/instances`, `/apps/approvals`, `/users/me`)
   übergeben wird — weiterhin ungeklärt (siehe offene Frage aus
   `lkos-kita-api-recon-decompiled.md`, Abschnitt 6.1), jetzt aber mit der
   Präzisierung, dass dieser Token aus dem Challenge-Answer-Call stammt,
   nicht aus `/auth/logon`.
</content>
