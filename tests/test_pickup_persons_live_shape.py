"""Abholpersonen: echte Antwortform nutzt PascalCase (Id, Name, ProfileImageId)."""
import sys

pickups = sys.modules["custom_components.lkos_kita.pickups"]

LIVE = [
    {"Id": 101, "Name": "Anna Beispiel", "ProfileImageId": 5},
    {"Id": 102, "Name": "Bernd Muster", "ProfileImageId": 0},
]


def test_summary_reads_pascal_case_names():
    s = pickups.summarize_pickup_persons(LIVE)
    assert s["count"] == 2
    assert s["persons"] == [{"name": "Anna Beispiel"}, {"name": "Bernd Muster"}]


def test_ids_resolved_for_select_from_pascal_case():
    assert pickups.pickup_person_ids(LIVE) == {"Anna Beispiel": 101, "Bernd Muster": 102}


def test_lowercase_still_works_and_no_id_leak():
    s = pickups.summarize_pickup_persons([{"id": 1, "name": "Cora Test"}])
    assert s["persons"] == [{"name": "Cora Test"}]
    assert "101" not in repr(pickups.summarize_pickup_persons(LIVE))
