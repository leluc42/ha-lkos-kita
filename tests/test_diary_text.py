"""0.41.2: Tagesbericht lesbar (HTML -> Text). Alle Daten erfunden."""
import sys

common = sys.modules["custom_components.lkos_kita.common"]
sensor = sys.modules["custom_components.lkos_kita.sensor"]

HTML = (
    '<div class="card"><div class="inner">'
    '<p>Heute waren wir im <span style="color:#ff0000">Garten</span> \U0001F333.</p>'
    "<p>Zum Mittag gab es  Gem&uuml;sesuppe &amp; Brot.<br>Danach Ruhezeit.</p>"
    "<p>&nbsp;</p><p></p>"
    "<ul><li>Matschhose</li><li>Wechselkleidung</li></ul>"
    "</div></div>"
)
EXPECTED = (
    "Heute waren wir im Garten \U0001F333.\n"
    "Zum Mittag gab es Gem\u00fcsesuppe & Brot.\n"
    "Danach Ruhezeit.\n"
    "- Matschhose\n"
    "- Wechselkleidung"
)


# --- common.html_to_text ---------------------------------------------------------


def test_html_to_text_full_example():
    assert common.html_to_text(HTML) == EXPECTED


def test_html_to_text_br_variants_and_entities():
    assert common.html_to_text("a<br/>b<BR>c &lt;x&gt; &#228;") == "a\nb\nc <x> \u00e4"


def test_html_to_text_collapses_spaces_and_blank_lines():
    assert common.html_to_text("<p>a   \t b</p>\n\n\n<p>  c  </p>") == "a b\nc"


def test_html_to_text_plain_text_unchanged():
    assert common.html_to_text("Nur Text\nzweite Zeile") == "Nur Text\nzweite Zeile"


def test_html_to_text_drops_script_and_style():
    assert common.html_to_text("<style>p{color:red}</style><p>Hallo</p><script>x()</script>") == "Hallo"


def test_html_to_text_empty_and_whitespace():
    assert common.html_to_text("") == ""
    assert common.html_to_text("  <p> </p> ") == ""


def test_html_to_text_fail_open_on_unexpected_types():
    for value in (None, 5, 1.5, [], {}, b"<p>x</p>", object()):
        assert common.html_to_text(value) == ""


def test_html_to_text_broken_markup_does_not_raise():
    assert "Text" in common.html_to_text("<p>Text <b>fett <div")


# --- Sensor Tagesbericht Text ----------------------------------------------------


class _Coord:
    def __init__(self, data):
        self.data = data


def _text_sensor(diary):
    return sensor.LkosKitaDiaryTextSensor(
        _Coord({"mealplan": None, "diary": diary}), sensor.DIARY_TEXT_DESCRIPTION, "user@example.com", "entryA"
    )


def _today_sensor(diary):
    desc = sensor.SensorEntityDescription(key="diary_today", name="x")
    return sensor.LkosKitaSensor(_Coord({"mealplan": None, "diary": diary}), desc, "user@example.com", "entryA")


def test_text_sensor_state_stays_title_and_full_text_is_clean_content():
    s = _text_sensor({"Title": "Tagesbericht", "Teaser": None, "Content": HTML})
    assert s.native_value == "Tagesbericht"
    attrs = s.extra_state_attributes
    assert attrs["full_text"] == EXPECTED
    assert attrs["truncated"] is False


def test_text_sensor_falls_back_to_teaser_then_title():
    assert _text_sensor({"Title": "T", "Teaser": "<p>Kurz</p>", "Content": ""}).extra_state_attributes["full_text"] == "Kurz"
    assert _text_sensor({"Title": "T", "Content": "<p> </p>"}).extra_state_attributes["full_text"] == "T"


def test_text_sensor_long_content_truncated_flag_and_limit():
    long_html = "<p>" + "Garten " * 2000 + "</p>"
    s = _text_sensor({"Title": "Garten " * 60, "Content": long_html})
    attrs = s.extra_state_attributes
    assert attrs["truncated"] is True
    assert len(attrs["full_text"]) == sensor.MAX_FULL_TEXT_LENGTH
    assert len(s.native_value) == 255


def test_text_sensor_empty_diary_unchanged():
    s = _text_sensor({})
    assert s.native_value is None
    assert s.extra_state_attributes == {}


# --- Sensor Tagesbericht heute ---------------------------------------------------


def test_diary_today_text_is_clean_and_raw_has_no_content():
    diary = {"Title": "Tagesbericht", "Content": HTML, "Teaser": None, "Type": "Diary", "IsRead": False}
    s = _today_sensor(diary)
    assert s.native_value == "verf\u00fcgbar"
    attrs = s.extra_state_attributes
    assert attrs["text"] == EXPECTED
    assert "Content" not in attrs["raw"]
    assert attrs["raw"]["Title"] == "Tagesbericht"
    assert attrs["raw"]["IsRead"] is False
    assert "<div" not in repr(attrs)
    assert diary["Content"] == HTML  # Eingabe nicht veraendert


def test_diary_today_without_html_content_has_no_text_key():
    attrs = _today_sensor({"Title": "T", "Content": "<p> </p>"}).extra_state_attributes
    assert "text" not in attrs
    assert "Content" not in attrs["raw"]


def test_mealplan_today_raw_keeps_content():
    desc = sensor.SensorEntityDescription(key="mealplan_today", name="x")
    s = sensor.LkosKitaSensor(_Coord({"mealplan": {"Content": "<p>x</p>"}, "diary": None}), desc, "u@example.com", "e")
    assert s.extra_state_attributes["raw"]["Content"] == "<p>x</p>"
