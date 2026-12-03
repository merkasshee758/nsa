from pathlib import Path

from app.drop_place import parse_text


def test_pasted_text_finds_expected_fields():
    text = open('tests/fixtures/drop/pasted.txt').read()
    found, unknown = parse_text(text, source_kind='pasted_text', file_name='pasted.txt')
    by = {(f.field, str(f.value)) for f in found}
    assert ('capacity', '8') in by
    assert ('bedrooms', '3') in by
    assert ('beds', '4') in by
    assert ('bathrooms', '3') in by
    assert ('check_in_time', '3:00 PM') in by
    assert ('check_out_time', '11:00 AM') in by
    assert ('min_days', '5') in by
    assert ('value_cents', '55000') in by
    assert ('address', '12 Reef Bay, Cruz Bay, St. John 00830') in by
    assert any(f.field == 'amenity' and f.value == 'wi_fi' for f in found)
    assert any(f.field == 'amenity' and f.value == 'air_conditioning' for f in found)
    assert any(f.field == 'amenity' and f.value == 'pool' for f in found)
    assert not any(u.line.startswith('Guests:') for u in unknown)


def test_description_line_is_found_and_kept_whole():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "drop" / "pasted-description.txt"
    text = fixture.read_text(encoding="utf-8")
    found, unknown = parse_text(text, source_kind="pasted_text", file_name="pasted-description.txt")
    desc = [f for f in found if f.field == "description"]
    assert len(desc) == 1
    assert desc[0].target == "listing"
    assert desc[0].value.startswith("A hillside villa above Cruz Bay")
    assert desc[0].value.endswith("over Hurricane Hole.")
    assert not any("Description" in u.line for u in unknown)


def test_space_lines_are_labelled_once():
    found, _ = parse_text("Bedroom 1: King bed, ensuite bathroom", source_kind="pdf", file_name="x.pdf")
    spaces = [f for f in found if f.field == "space"]
    assert len(spaces) == 1
    assert spaces[0].value == "Bedroom 1"
    assert spaces[0].label == "Space"
