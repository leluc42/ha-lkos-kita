"""Tests for sensor.py's structured-field extraction (_extract_structured).

mealplan/diary have NEVER returned a live non-null payload (see repo
context: no calendar entry found for "today" during live testing), so
none of these payload shapes are verified against a real backend
response. These tests therefore cover PLAUSIBLE shapes reconstructed
from the decompiled APK model classes (docs/recon/lkos-kita-api-recon-
decompiled.md) - full calendar-item shape, feed-item shape, a partial/
minimal shape, and completely unknown/garbage shapes - and assert the
extraction never raises and always degrades gracefully.
"""
import sys

import pytest

sensor = sys.modules["custom_components.lkos_kita.sensor"]


class TestExtractStructuredFullCalendarShape:
    """BaseCalendarItem + MealPlanDayCalendarItem-style payload."""

    def test_mealplan_calendar_item(self):
        payload = {
            "Id": "abc-123",
            "StartDate": "2026-12-09T00:00:00",
            "EndDate": "2026-12-09T23:59:59",
            "ItemType": "MealPlan",
            "Title": "Essensplan Dienstag",
            "Breakfast": "Müsli",
            "Lunch": "Nudeln mit Tomatensauce",
            "Dinner": "Brot und Käse",
            "Afternoon": "Obst",
            "Recipients": [
                {"Id": 1, "Name": "Max Mustermann", "ProfileImageUrl": "https://x/1.jpg"}
            ],
        }
        result = sensor._extract_structured(payload)
        assert result["title"] == "Essensplan Dienstag"
        assert result["date"] == "2026-12-09T00:00:00"
        assert result["category"] == "MealPlan"
        assert result["meals"] == {
            "breakfast": "Müsli",
            "lunch": "Nudeln mit Tomatensauce",
            "dinner": "Brot und Käse",
            "afternoon": "Obst",
        }
        assert result["recipients"] == ["Max Mustermann"]
        # No author field exists in the APK models - must never appear.
        assert "author" not in result

    def test_diary_calendar_item(self):
        payload = {
            "Id": "def-456",
            "StartDate": "2026-12-09T00:00:00",
            "ItemType": "Diary",
            "Title": "Heute im Kindergarten",
        }
        result = sensor._extract_structured(payload)
        assert result["title"] == "Heute im Kindergarten"
        assert result["category"] == "Diary"
        assert "meals" not in result


class TestExtractStructuredFeedShape:
    """FeedItem/DiaryFeedItem/MealPlanFeedItem-style payload with media."""

    def test_feed_item_with_media_and_attachments(self):
        payload = {
            "FeedItemId": "feed-1",
            "Title": "Tagesbericht",
            "Teaser": "Kurzfassung",
            "Content": "Wir haben heute im Garten gespielt und Blätter gesammelt.",
            "PublishDate": "2026-12-09T08:30:00",
            "Type": "Diary",
            "IsRead": False,
            "Media": [
                {
                    "Title": "Foto 1",
                    "ImageUrl": "https://cdn.example/photo1.jpg",
                    "ThumbnailUrl": "https://cdn.example/thumb1.jpg",
                    "FileName": "photo1.jpg",
                }
            ],
            "Attachments": [{"FileName": "info.pdf", "Id": 1, "Title": "Elterninfo"}],
        }
        result = sensor._extract_structured(payload)
        assert result["title"] == "Tagesbericht"
        # Content wins over Teaser (first match in _TEXT_FIELDS order).
        assert result["text"] == "Wir haben heute im Garten gespielt und Blätter gesammelt."
        assert result["date"] == "2026-12-09T08:30:00"
        assert result["category"] == "Diary"
        assert result["image_url"] == "https://cdn.example/photo1.jpg"
        assert len(result["attachments"]) == 2
        titles = {a.get("title") for a in result["attachments"]}
        assert titles == {"Foto 1", "Elterninfo"}

    def test_feed_item_teaser_only_no_content(self):
        payload = {"Title": "Mitteilung", "Teaser": "Kurztext ohne Content-Feld"}
        result = sensor._extract_structured(payload)
        assert result["text"] == "Kurztext ohne Content-Feld"


class TestExtractStructuredPartialShape:
    """Payload with only some fields present - must not fail on the rest."""

    def test_only_title(self):
        result = sensor._extract_structured({"Title": "Nur ein Titel"})
        assert result == {"title": "Nur ein Titel"}

    def test_only_lowercase_text(self):
        result = sensor._extract_structured({"text": "lowercase variant"})
        assert result == {"text": "lowercase variant"}

    def test_empty_dict(self):
        assert sensor._extract_structured({}) == {}

    def test_nested_media_not_a_list(self):
        # Media present but malformed (not a list) - must be ignored, not crash.
        payload = {"Title": "x", "Media": "not-a-list"}
        result = sensor._extract_structured(payload)
        assert result == {"title": "x"}

    def test_recipients_with_non_dict_entries(self):
        payload = {"Title": "x", "Recipients": ["not-a-dict", 123, None]}
        result = sensor._extract_structured(payload)
        assert result == {"title": "x"}


class TestExtractStructuredUnknownShape:
    """Completely unexpected payload shapes - must always return {} safely."""

    @pytest.mark.parametrize(
        "payload",
        [
            None,
            "a plain string response",
            123,
            3.14,
            True,
            [],
            [1, 2, 3],
            {"CompletelyUnknownField": "whatever", "another_one": 42},
        ],
    )
    def test_never_raises_and_returns_dict(self, payload):
        result = sensor._extract_structured(payload)
        assert isinstance(result, dict)

    def test_unknown_dict_shape_returns_empty(self):
        payload = {"CompletelyUnknownField": "whatever", "another_one": 42}
        assert sensor._extract_structured(payload) == {}

    def test_object_with_broken_get_does_not_raise(self):
        class WeirdDictLike(dict):
            def get(self, *args, **kwargs):
                raise RuntimeError("boom")

        # isinstance(x, dict) is True, but .get() blows up - the
        # function must still catch this and return {}, never propagate.
        result = sensor._extract_structured(WeirdDictLike({"Title": "x"}))
        assert result == {}


class TestSummarizeStillWorks:
    """_summarize() (state/short text) must keep working unchanged."""

    def test_summarize_dict_with_text_field(self):
        assert sensor._summarize({"Text": "hallo"}) == "hallo"

    def test_summarize_none(self):
        assert sensor._summarize(None) is None

    def test_summarize_unknown_dict_falls_back_to_generic_text(self):
        assert sensor._summarize({"Unknown": "x"}) == "verfügbar"

    def test_summarize_list(self):
        assert sensor._summarize([1, 2]) == "2 Einträge"


class _FakeCoordinatorForJournal:
    """Minimal coordinator stand-in, just enough for LkosKitaSensor."""

    def __init__(self, data):
        self.data = data


class TestDailyJournalSensor:
    """native_value/extra_state_attributes for the new 'Tagesjournal' sensor.

    Distinct from diary_today (free-text report): daily_journal exposes
    the count + list of individual SleepRegistration/HealthStatus events
    produced by api.py's extract_journal_events(), as plumbed by
    coordinator.py into data["journal"] (legacy child) / data["children"]
    [child_id]["journal"] (additional children).
    """

    def _make_sensor(self, data):
        description = sensor.SensorEntityDescription(key="daily_journal", name="Tagesjournal")
        coordinator = _FakeCoordinatorForJournal(data)
        return sensor.LkosKitaSensor(coordinator, description, "user@example.com", "entryA")

    def test_native_value_is_event_count(self):
        events = [
            {"item_type": "HealthStatus", "id": "a"},
            {"item_type": "SleepRegistration", "id": "b"},
        ]
        s = self._make_sensor({"journal": events})
        assert s.native_value == 2

    def test_native_value_zero_when_empty_list(self):
        s = self._make_sensor({"journal": []})
        assert s.native_value == 0

    def test_native_value_none_when_missing(self):
        s = self._make_sensor({})
        assert s.native_value is None

    def test_native_value_none_when_not_a_list(self):
        # Defensive: an unexpected shape must not raise or miscount.
        s = self._make_sensor({"journal": "unexpected-string"})
        assert s.native_value is None

    def test_extra_state_attributes_exposes_events_list(self):
        events = [{"item_type": "HealthStatus", "id": "a", "status_type": "DiaperChange"}]
        s = self._make_sensor({"journal": events})
        assert s.extra_state_attributes == {"events": events}

    def test_extra_state_attributes_empty_when_missing_or_malformed(self):
        assert self._make_sensor({}).extra_state_attributes == {"events": []}
        assert self._make_sensor({"journal": None}).extra_state_attributes == {"events": []}
        assert self._make_sensor(None).extra_state_attributes == {"events": []}


class TestExtractMessageEntry:
    """_extract_message_entry()/_extract_messages() - DailyMessage shape.

    Field names reconstructed from the decompiled APK model class
    dk.assemble.bnet.models.DailyMessage (Date, Message, UserId,
    InstitutionId - no read/unread field exists on that model, confirmed
    deliberately, see sensor.py comment) - these tests cover that exact
    shape plus partial/unknown/garbage input, asserting the extraction
    never raises and always degrades gracefully.
    """

    def test_full_dailymessage_shape(self):
        entry = {
            "Date": "2026-12-09T08:30:00",
            "Message": "Bitte Wechselwäsche mitbringen.",
            "UserId": 42,
            "InstitutionId": 7,
        }
        assert sensor._extract_message_entry(entry) == {
            "text": "Bitte Wechselwäsche mitbringen.",
            "timestamp": "2026-12-09T08:30:00",
            "sender": "42",
            "source": "7",
        }

    def test_read_status_true_and_false_both_captured(self):
        assert sensor._extract_message_entry({"Message": "a", "IsRead": True})["read"] is True
        assert sensor._extract_message_entry({"Message": "a", "IsRead": False})["read"] is False

    def test_lowercase_field_variants(self):
        entry = {"text": "Hallo", "date": "2026-12-09", "senderId": "99"}
        result = sensor._extract_message_entry(entry)
        assert result == {"text": "Hallo", "timestamp": "2026-12-09", "sender": "99"}

    def test_partial_shape_only_text(self):
        assert sensor._extract_message_entry({"Message": "Nur Text"}) == {"text": "Nur Text"}

    def test_empty_dict_yields_none(self):
        assert sensor._extract_message_entry({}) is None

    def test_non_dict_entry_yields_none(self):
        assert sensor._extract_message_entry("unexpected-string") is None
        assert sensor._extract_message_entry(None) is None
        assert sensor._extract_message_entry(123) is None

    def test_empty_message_text_is_omitted_not_crashed(self):
        # Mirrors DailyMessageFragment.removeEmptyDailyMessages() filtering
        # on Message == "" - here it just means no "text" key, not a crash.
        result = sensor._extract_message_entry({"Message": "", "UserId": 1})
        assert result == {"sender": "1"}


class TestExtractMessages:
    def test_full_message_list(self):
        raw = [
            {"Date": "2026-12-01", "Message": "Erste Mitteilung", "UserId": 1, "InstitutionId": 7},
            {"Date": "2026-12-02", "Message": "Zweite Mitteilung", "UserId": 2, "InstitutionId": 7},
        ]
        result = sensor._extract_messages(raw)
        assert result == [
            {"text": "Erste Mitteilung", "timestamp": "2026-12-01", "sender": "1", "source": "7"},
            {"text": "Zweite Mitteilung", "timestamp": "2026-12-02", "sender": "2", "source": "7"},
        ]

    def test_empty_list_yields_empty_list(self):
        assert sensor._extract_messages([]) == []

    def test_none_yields_empty_list(self):
        assert sensor._extract_messages(None) == []

    def test_non_list_payload_yields_empty_list(self):
        assert sensor._extract_messages("unexpected-string") == []
        assert sensor._extract_messages({"not": "a list"}) == []

    def test_partial_and_unknown_entries_skipped_defensively(self):
        raw = [
            {"Message": "gueltig"},
            {"SomeUnknownField": "value"},  # no usable field -> dropped
            "not-a-dict",  # wrong type -> dropped
            None,  # wrong type -> dropped
            {"text": "lowercase variant"},
        ]
        result = sensor._extract_messages(raw)
        assert result == [{"text": "gueltig"}, {"text": "lowercase variant"}]


class TestDailyMessagesSensorAttributes:
    """extra_state_attributes["messages"] for the 'Tagesmitteilungen' sensor."""

    def _make_sensor(self, data):
        description = sensor.SensorEntityDescription(key="daily_messages", name="Tagesmitteilungen")
        coordinator = _FakeCoordinatorForJournal(data)
        return sensor.LkosKitaSensor(coordinator, description, "user@example.com", "entryA")

    def test_full_message_list_exposed(self):
        raw = [{"Date": "2026-12-09", "Message": "Hallo", "UserId": 1, "InstitutionId": 7}]
        s = self._make_sensor({"daily_messages": raw})
        assert s.extra_state_attributes == {
            "messages": [{"text": "Hallo", "timestamp": "2026-12-09", "sender": "1", "source": "7"}]
        }
        # State (count) stays the plain length, unaffected by attributes.
        assert s.native_value == 1

    def test_empty_list_yields_empty_messages_attribute(self):
        s = self._make_sensor({"daily_messages": []})
        assert s.extra_state_attributes == {"messages": []}
        assert s.native_value == 0

    def test_missing_or_malformed_never_crashes(self):
        assert self._make_sensor({}).extra_state_attributes == {"messages": []}
        assert self._make_sensor({"daily_messages": None}).extra_state_attributes == {"messages": []}
        assert self._make_sensor({"daily_messages": "unexpected"}).extra_state_attributes == {
            "messages": []
        }
        assert self._make_sensor(None).extra_state_attributes == {"messages": []}

    def test_partial_unknown_entries_still_degrade_gracefully(self):
        raw = [{"Message": "ok"}, {"garbage": True}, "not-a-dict"]
        s = self._make_sensor({"daily_messages": raw})
        assert s.extra_state_attributes == {"messages": [{"text": "ok"}]}
        # native_value counts raw list entries, independent of extraction.
        assert s.native_value == 3
