# API-Login-Testlauf: apilkos.nemborn.com (Scout-API-Test)

Stand: 2026-12-09 · Testläufe gegen die echte Produktions-API, Folgearbeit zu
`lkos-kita-api-recon-decompiled.md`.

## Ergebnis in Kürze

**Login mit den Vault-Zugangsdaten war NICHT erfolgreich — aber nicht wegen 2FA,
sondern wegen eines vorgelagerten Geräte-/Instanz-Trust-Checks.** Es wurde **kein**
`SessionToken` erhalten, daher konnte der Header-vs-Cookie-Mechanismus **nicht**
verifiziert werden. Die harte 2FA-Abbruchregel wurde nicht ausgelöst, da nie ein
2FA-Hinweis (`OneTimeCode`/`challenge`/`RequiresTwoFactor`) in der Response auftrat.

## Testablauf

1. **Baseline-Request** (`POST /auth/logon`, Body `{Username, Password,
   InstanceGuid}`, neu generierte `InstanceGuid` via `uuid.uuid4()`, nur
   `Content-Type: application/json` + generischer `User-Agent`):
   → **HTTP 500**, Body `{"Message":"General error"}` (UTF-8-BOM-präfigiert).
   Kein 2FA-Hinweis, generischer Serverfehler — Request wird offenbar ohne
   zusätzliche Header nicht korrekt verarbeitet.

2. Test von `POST /apps/instances` (laut Recon der Instanz-Registrierungs-Endpunkt):
   `GET` → 405 (Methode nicht erlaubt), `POST` → **401 Unauthorized** ohne Body.
   Dieser Endpoint verlangt also bereits selbst eine Form von Auth (API-Key/App-Secret
   aus der APK?) — er kann mit den vorhandenen Mitteln (Username/Passwort) nicht
   genutzt werden, um eine „vertrauenswürdige" InstanceGuid zu erzeugen.

3. Mit zusätzlichem Header `Assemble-Metadata: {"Platform":"Android","AppVersion":"3.3.2002"}`
   (aus der Recon als App-seitig gesetzter Header bekannt) ändert sich die Antwort auf
   `/auth/logon` deutlich:
   → **HTTP 409**, Body `{"Message":"Instance is not trusted."}`
   Ohne diesen Header bleibt es bei generischem 500. Mit Header kommt der Server
   offenbar bis zur Instanz-Prüfung durch — ein klarer Hinweis, dass dieser Header
   für eine korrekt verarbeitete Anfrage nötig ist.

4. **Kontrolltest mit absichtlich falschem Passwort** (gleiche Header, neue
   `InstanceGuid`): → **HTTP 251** (custom Statuscode, kein Standard-HTTP-Code),
   Body enthält `TranslationKey: "logon_wrong_username_or_password"`.
   Das ist eine **andere, spezifischere** Fehlerantwort als bei den korrekten
   Zugangsdaten (409 „Instance is not trusted"). Das deutet stark darauf hin,
   dass **Username/Passwort aus dem Vault gültig sind** — die Anfrage kommt mit
   korrekten Credentials weiter in der Server-Logik (bis zum Instanz-Trust-Check),
   während falsche Credentials sofort mit dem spezifischen Credential-Fehler
   abgewiesen werden.

## Warum hier abgebrochen wurde

Der Login-Flow ist durch einen **Geräte-/Instanz-Trust-Mechanismus** gesperrt, der
offenbar eine vorherige Registrierung/Freischaltung der `InstanceGuid` voraussetzt
(vermutlich via App-seitigem API-Key/App-Secret an `/apps/instances`, das selbst mit
401 ohne Body antwortet und mit Username/Passwort allein nicht nutzbar ist). Das ist
**keine 2FA-Blockade** im Sinne der Aufgabenstellung (kein `OneTimeCode`,
kein `/auth/challenge`-Verweis, kein `RequiresTwoFactor`-Feld in der Response),
sondern ein eigenständiger, vorgelagerter Blocker.

Da die Aufgabenstellung nur einen „normalen" Login-Testlauf mit den vorliegenden
Zugangsdaten autorisiert hat (kein Reverse-Engineering von App-Secrets, kein
Versuch, den Instanz-Trust künstlich zu umgehen), wurde der Test an dieser Stelle
**bewusst gestoppt**, statt nach Wegen zu suchen, die Instanz-Vertrauensprüfung zu
unterlaufen. Es wurde kein `SessionToken` erhalten; Schritt 4 (Header- vs.
Cookie-Transport-Test gegen `GET /users/me`) konnte daher **nicht** durchgeführt
werden — es existiert keine Session, die verworfen werden müsste.

## Response-Strukturen (zur Dokumentation, keine echten Werte)

**Fall A — ohne `Assemble-Metadata`-Header (jede Credential-Kombination):**
```
HTTP/1.1 500
Content-Type: application/json; charset=utf-8
Server: Microsoft-IIS/10.0
X-Powered-By: ASP.NET

{"Message":"General error"}
```

**Fall B — mit `Assemble-Metadata`-Header, korrekte Vault-Credentials:**
```
HTTP/1.1 409
Content-Type: application/json; charset=utf-8
Server: Microsoft-IIS/10.0
X-Powered-By: ASP.NET

{"Message":"Instance is not trusted."}
```
Kein `Set-Cookie`, kein `Authorization`/`X-SessionToken`-Response-Header, kein
`SessionToken`-Feld im Body — es gibt bei diesem Fehlerpfad keinen Session-
relevanten Transport zu beobachten.

**Fall C — mit `Assemble-Metadata`-Header, absichtlich falsches Passwort:**
```
HTTP/1.1 251   (nicht-standard, custom)
{"Title":{"TranslationKey":"generic_form_error",...},
 "Description":{"TranslationKey":"logon_wrong_username_or_password",...},
 "Answers":[{"Title":{"TranslationKey":"generic_form_ok",...},"ActionType":"None",...}]}
```
Dieses Fehlerformat (verschachtelte `Title`/`Description`/`Answers`-Struktur mit
`TranslationKey`) ist vermutlich das generische Client-Dialog-Format der App für
alle Formularfehler — nicht nur Login. Für die 2FA-Frage ist relevant: **dieses
Format enthält keinen Hinweis auf `OneTimeCode`/`challenge`**, es ist ein reiner
Credential-Fehler, kein 2FA-Trigger.

## Offene Fragen für einen Folge-Testlauf

1. Wie wird eine `InstanceGuid` als „trusted" registriert? Vermutlich über einen
   App-seitigen API-Key/App-Secret (hartkodiert in der APK, aus dem bisherigen
   Recon nicht extrahiert) an `/apps/instances`, oder über einen Server-seitigen
   Freigabe-Mechanismus (z. B. erste Geräte-Registrierung pro Account über die
   offizielle App/ein anderes Gateway).
2. Ob `/auth/logon` mit einer **bereits bekannten/vertrauten** InstanceGuid
   (z. B. aus einem echten App-Login auf einem physischen Gerät, per
   Proxy/mitmproxy mitgeschnitten) tatsächlich zum `SessionToken` durchkommt —
   das würde auch die ursprüngliche Recon-Empfehlung (echter Mitschnitt) bestätigen.
3. Die 2FA-Frage (`/auth/challenge` vs. `/auth/challengev2`) bleibt **weiterhin
   ungeklärt**, da der Flow nie bis zu einem möglichen 2FA-Schritt vorgedrungen ist.

## Fazit

- Zugangsdaten aus dem Vault sind mit hoher Wahrscheinlichkeit **korrekt**
  (unterschiedliche, spezifischere Fehlerantwort bei absichtlich falschem Passwort).
- Der Login ist durch einen **Instanz-Trust-Gate** vor jedem möglichen 2FA-Schritt
  blockiert — dieser Blocker ist **kein** 2FA und löst die vereinbarte
  Abbruchregel nicht aus, verhindert aber genauso einen vollständigen Login.
- **Kein SessionToken, keine Session, kein Header-/Cookie-Vergleich möglich** in
  diesem Testlauf. Keine Zugangsdaten oder Tokenwerte wurden hier oder im Chat im
  Klartext ausgegeben.
