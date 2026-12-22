"""Constants for the LK Osnabrück Kita integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "lkos_kita"

# Base URL confirmed by static analysis of the Android APK
# (dk.assemble.bnet.api.Config.baseUrl). See recon docs referenced in the
# repository README for provenance.
BASE_URL = "https://apilkos.nemborn.com"

# "Assemble-Metadata" header sent on every request by the official app.
# JSON keys are short/non-obvious (verified from AppMetaManager.java):
#   platform -> "android" (we use "home_assistant" instead, see api.py)
#   app      -> app type identifier
#   v        -> app version string
#   language -> UI language
#   token    -> current SessionToken, empty before login
HEADER_METADATA = "Assemble-Metadata"
# The real app sends "NemDialogApp/0.4 (Foobar)" (hardcoded constant found in
# NBAPISingleton.userAgent). We reuse it verbatim since the server may allow-list
# on this value; change here in one place if that assumption turns out wrong.
USER_AGENT = "NemDialogApp/0.4 (Foobar)"
APP_VERSION = "3.3.2002-0d312fd"
APP_TYPE = "ha-lkos-kita"
DEFAULT_LANGUAGE = "de"

# --- Config entry data keys ---
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_INSTANCE_GUID = "instance_guid"
CONF_SESSION_TOKEN = "session_token"

# --- Options ---
# Fallback used until a config entry has no update-interval option set yet
# (new installs default to this via the options-flow schema's own default;
# existing installs without the option simply keep polling at this rate -
# see coordinator.py).
DEFAULT_UPDATE_INTERVAL = timedelta(minutes=15)
DEFAULT_UPDATE_INTERVAL_MINUTES = 15
CONF_UPDATE_INTERVAL_MINUTES = "update_interval_minutes"
MIN_UPDATE_INTERVAL_MINUTES = 5
MAX_UPDATE_INTERVAL_MINUTES = 240

# --- Errors / abort reasons used across config_flow.py ---
ERR_INVALID_AUTH = "invalid_auth"
ERR_CANNOT_CONNECT = "cannot_connect"
ERR_INVALID_OTP = "invalid_otp"
ERR_UNKNOWN = "unknown"

# Platforms provided by this integration.
PLATFORMS = ["sensor", "binary_sensor", "calendar", "select", "date", "text", "button"]

# --- Krankmeldung helper entities (select/date/text/button) ---

# Same restriction services.py's ABSENCE_TYPES already documents: both
# values share one endpoint/DTO per the recon, so offering "DayOff" too
# is not an arbitrary addition.
KRANKMELDUNG_TYPE_OPTIONS = ("Illness", "DayOff")
# Default for the select.py ENTITY only (what a freshly-added device shows
# before anyone touches it). "DayOff" (Urlaub/Frei) is the safer default
# here because it needs no Grund/Cause at all, unlike "Illness" which now
# requires one (see services.py's Illness-without-Grund validation) - so a
# never-touched button press does not immediately fail for picking Illness
# by default. This is intentionally INDEPENDENT of services.py's own
# SERVICE_SCHEMA default ("Illness", for the separate
# lkos_kita.krankmeldung_dry_run service call path) - the two UIs are
# allowed to default differently, do not "fix" one from the other.
KRANKMELDUNG_DEFAULT_TYPE = "DayOff"

# AbsenceData.Cause: the UI (select options, notification) stays German. The
# app itself sends the ENGLISH default text of R.array.illnesses (same array
# position, Locale.ROOT resources), see
# docs/recon/lkos-kita-pickup-sick-details-recon.md section 2.3 (static APK
# analysis, NOT live confirmed; whether the server also takes German values
# is open). Fixed mapping German option -> English API value, EXACT array
# order - do not alphabetize or reorder. Only the built request body uses
# the English value.
KRANKMELDUNG_CAUSE_API = {
    "Durchfall": "Diarrhea",
    "Erbrechen": "Vomiting",
    "Durchfall + Erbrechen": "Diarrhea + vomit",
    "Eiterflechte": "Impetigo",
    "Erkältung": "Common cold",
    "Mittelohrentzündung": "Otitis",
    "Asthmatische Bronchitis": "Asthmatic bronchitis",
    "Lungenentzündung": "Pneumonia",
    "Asthma": "Asthma",
    "Halsentzündung": "Laryngitis",
    "Fieber, unbekannte Ursache": "Fever with unknown cause",
    "Grippe": "Influenza",
    "Windpocken": "Chickenpox",
    "Sonstiges": "Other",
    "Covid-19 Quarantäne": "Covid-19 Quarantine",
    "Augenentzündung": "Conjunctivitis",
}
KRANKMELDUNG_CAUSE_OPTIONS = tuple(KRANKMELDUNG_CAUSE_API)
KRANKMELDUNG_DEFAULT_CAUSE = KRANKMELDUNG_CAUSE_OPTIONS[0]

# Krankmeldungen are meant to be reported close to when the absence
# actually happens; a "von"/first_absent_day further in the past than
# this is almost certainly a fat-fingered year/month rather than a real
# backdated report, so it is rejected instead of silently accepted. One
# week covers a typical "I forgot to report Monday's illness until
# Friday" case without allowing arbitrarily old dates through.
KRANKMELDUNG_MAX_PAST_DAYS = 7


# --- Abholung (abweichende Abholung, DRY-RUN only) ---
# "keine Auswahl" option of the Abholung Person select (an empty select
# option is not representable in HA); never a real person.
ABHOLUNG_NO_PERSON = "keine Auswahl"
# A deviating pickup may be announced at most this many days ahead.
ABHOLUNG_MAX_FUTURE_DAYS = 60
# ASSUMPTION (not live confirmed): PickupOverride.Type is the enum
# ScheduleDays$PickupType (None, Pickup, Bus, CanLeaveBy, MustLeaveBy,
# AfternoonActivity); "Pickup" is the closest fit for "someone else picks up".
ABHOLUNG_OVERRIDE_TYPE = "Pickup"

# --- Check-in Nachricht (Tagesmitteilung an die Kita, DRY-RUN only) ---
# Schutzgrenze der Integration (safety limit of this integration): NOT an
# app limit. The app code has no length limit (only "not empty"); a server
# limit is unknown. Only prevents absurdly long dry-run input.
CHECKIN_MESSAGE_MAX_LENGTH = 500
