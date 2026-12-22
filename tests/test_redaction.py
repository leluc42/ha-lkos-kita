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
    assert _redact({"Message": "hi", "Date": "2026-01-01"}) == {"Message": "hi", "Date": "2026-01-01"}


def test_cause_and_comment_values_redacted_keys_kept():
    out = _redact({"Id": 1, "Cause": "Husten", "Comment": "Arzttermin morgen"})
    text = repr(out)
    assert "Husten" not in text and "Arzttermin" not in text
    assert set(out) == {"Id", "Cause", "Comment"}
