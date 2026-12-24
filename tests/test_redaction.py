"""Log-Redaction in api._redact (erfundene Daten)."""
from __future__ import annotations

from custom_components.lkos_kita.api import _redact


def test_nested_contact_fields_redacted_structure_kept():
    body = {
        "Id": 7,
        "Name": "Erika Muster",
        "Email": "erika@example.invalid",
        "MobilePhone": "0000 000000",
        "Children": [
            {"Id": 1, "FirstName": "Kim", "DisplayName": "Kim M.", "ProfileImageUrl": "http://x/y.png"},
            {"Id": 2, "FirstName": "Lou", "Phone": None},
        ],
        "Address": {"Street": "Teststr. 1", "ZipCode": "00000"},
        "Status": 200,
    }
    out = _redact(body)
    text = repr(out)
    for secret in ("Erika", "example.invalid", "0000", "Kim", "Lou", "Teststr", "y.png", "00000"):
        assert secret not in text
    assert out["Id"] == 7 and out["Status"] == 200
    assert len(out["Children"]) == 2
    assert out["Children"][0]["Id"] == 1
    assert set(out["Children"][0]) == {"Id", "FirstName", "DisplayName", "ProfileImageUrl"}
    assert out["Children"][1]["Phone"] == "<empty>"
    assert set(out) >= {"Name", "Email", "MobilePhone", "Address"}


def test_list_top_level_and_case_insensitive():
    out = _redact([{"name": "Max Beispiel", "ProfileImageId": 5}, {"USERNAME": "u"}])
    assert "Max" not in repr(out)
    assert out[0]["ProfileImageId"] == 5
    assert out[1]["USERNAME"].startswith("<redacted")


def test_unrelated_values_untouched():
    assert _redact({"Kind": "hi", "Date": "2026-01-01"}) == {"Kind": "hi", "Date": "2026-01-01"}


def test_cause_and_comment_values_redacted_keys_kept():
    out = _redact({"Id": 1, "Cause": "Husten", "Comment": "Arzttermin morgen"})
    text = repr(out)
    assert "Husten" not in text and "Arzttermin" not in text
    assert set(out) == {"Id", "Cause", "Comment"}


def test_messenger_title_initials_locations_redacted():
    body = {
        "MessengerThreads": [
            {
                "ChatId": "chat-1",
                "ObjectId": "obj-1",
                "Title": {"PlainText": "Kim Beispiel", "Markup": "x"},
                "Subtitle": "Gruppe Sonne",
                "Initials": "KB",
                "Portrait": {"MediaId": "media-1"},
                "Locations": [{"Id": "00000000-0000-0000-0000-000000000001", "Latitude": 52.1, "Longitude": 8.2}],
                "Latitude": 52.1,
                "Longitude": 8.2,
                "PlainText": "Hallo Welt",
            }
        ]
    }
    out = _redact(body)
    text = repr(out)
    for secret in ("Kim", "Beispiel", "Sonne", "KB", "00000000", "52.1", "8.2", "Hallo"):
        assert secret not in text
    thread = out["MessengerThreads"][0]
    assert thread["ChatId"] != "chat-1" and thread["ObjectId"] == "obj-1"  # 0.49.0: Chat-Ids geschwaerzt
    assert thread["Portrait"] == {"MediaId": "media-1"}
    assert set(thread) == set(body["MessengerThreads"][0])


def test_redaction_is_case_insensitive_for_new_keys():
    out = _redact({"title": "T", "plaintext": "P", "INITIALS": "I", "locations": [1], "LATITUDE": 1.5})
    assert "T'" not in repr(out) and "P'" not in repr(out)
    assert out["locations"] == "<redacted>"


def test_app_configuration_settings_replaced_by_count_on_all_levels():
    settings = [{"Key": f"k{i}", "Value": "v"} for i in range(5)]
    body = {
        "Id": 1,
        "AppConfigurationSettings": settings,
        "Children": [{"Id": 2, "appconfigurationsettings": settings[:3], "Status": "ok"}],
    }
    out = _redact(body)
    assert out["AppConfigurationSettings"] == "<settings n=5>"
    assert out["Children"][0]["appconfigurationsettings"] == "<settings n=3>"
    assert out["Children"][0]["Status"] == "ok" and out["Id"] == 1
    assert "k0" not in repr(out)
