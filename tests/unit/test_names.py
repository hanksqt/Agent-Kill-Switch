"""The names of Section 3.2: nodes, and the ID of an entry."""

import pytest

from arlp.names import EntryId, check_name

LONGEST = f"{'a' * 60}.bc"  # 63 octets


@pytest.mark.parametrize(
    "text",
    ["gw1.corp.example", "soc1.corp.example", "a.b", "tools-hq.corp.example", "gw1", LONGEST],
)
def test_a_dns_name_in_lower_case_comes_back_unchanged(text):
    assert check_name(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "",
        ".",
        "GW1.corp.example",
        "gw1.corp.example.",
        ".corp.example",
        "gw1..example",
        "gw1.corp.example\n",
        " gw1.corp.example",
        "gw_1.corp.example",
        "-gw1.corp.example",
        "gw1-.corp.example",
        "*.corp.example",
        "gw\u00fc1.corp.example",
        "gw\u0661.corp.example",  # an Arabic digit, which \d would take
        "10.1.1.2",
        "corp.1",
        "corp.1-2",
        f"a{LONGEST}",
    ],
)
def test_everything_else_is_refused(text):
    with pytest.raises(ValueError, match="not the name of a node"):
        check_name(text)


def test_the_id_of_an_entry_is_read_and_written():
    entry = EntryId.parse("soc1.corp.example/10/8a4ddf08")
    assert entry == EntryId("soc1.corp.example", 10, "8a4ddf08")
    assert (entry.issuer, entry.number, entry.digest) == ("soc1.corp.example", 10, "8a4ddf08")
    assert str(entry) == "soc1.corp.example/10/8a4ddf08"


@pytest.mark.parametrize(
    "text",
    [
        "soc1.corp.example/10",  # without the hash, which tells two histories apart
        "soc1.corp.example/0/8a4ddf08",
        "soc1.corp.example/010/8a4ddf08",
        "soc1.corp.example/10/8A4DDF08",
        "soc1.corp.example/10/8a4ddf0",
        "SOC1.corp.example/10/8a4ddf08",
    ],
)
def test_a_broken_id_is_refused(text):
    with pytest.raises(ValueError, match="not the ID of an entry"):
        EntryId.parse(text)


def test_an_id_can_be_looked_up_and_nobody_changes_it():
    known = EntryId.parse("soc1.corp.example/10/8a4ddf08")
    assert {known: "a stop"}[EntryId("soc1.corp.example", 10, "8a4ddf08")] == "a stop"
    with pytest.raises(AttributeError):
        known.number = 11


def test_more_of_the_hash_is_no_better_id():
    with pytest.raises(ValueError, match="not the ID of an entry"):
        EntryId.parse("soc1.corp.example/10/8a4ddf080")


@pytest.mark.parametrize(
    ("number", "good"),
    [
        ("4294967295", True),
        ("4294967296", False),
        ("1" * 5000, False),  # int() raises its own error for a text of this length
        ("\u0661", False),
        ("", False),
    ],
)
def test_a_number_has_at_most_four_octets(number, good):
    text = f"soc1.corp.example/{number}/8a4ddf08"
    if good:
        assert str(EntryId.parse(text)) == text
    else:
        with pytest.raises(ValueError, match="not the ID of an entry"):
            EntryId.parse(text)


@pytest.mark.parametrize("text", ["", "/", "//", "a/1/8a4ddf08/", "a/1/8a4ddf08\n", "/1/8a4ddf08"])
def test_odd_input_is_refused_too(text):
    with pytest.raises(ValueError, match="not the ID of an entry"):
        EntryId.parse(text)
