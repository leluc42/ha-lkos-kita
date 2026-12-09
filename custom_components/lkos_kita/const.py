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
HEADER_USER_AGENT = "User-Agent"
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
DEFAULT_UPDATE_INTERVAL = timedelta(minutes=15)

# --- Config flow step ids ---
STEP_USER = "user"
STEP_OTP = "otp"

# --- Errors / abort reasons used across config_flow.py ---
ERR_INVALID_AUTH = "invalid_auth"
ERR_CANNOT_CONNECT = "cannot_connect"
ERR_INVALID_OTP = "invalid_otp"
ERR_UNKNOWN = "unknown"

# Platforms provided by this integration.
PLATFORMS = ["sensor", "calendar"]
