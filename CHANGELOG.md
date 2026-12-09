# Changelog

Format orientiert an [Keep a Changelog](https://keepachangelog.com/).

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
