from canon.extract import Page, extract, split_text_pages
from canon.names import parse_name

TEXT = """[[page 10]]

Markets were made, not found (Polanyi 1944, 57; Weber 1922). As Dobb (1946) argued, the lords pressed rents upward.[^1]
The celebrated pin factory was a parable.[^2] Its author returned to the theme later.[^3]

---

[^1]: Maurice Dobb, *Studies in the Development of Capitalism* (London: Routledge, 1946), 7.
[^2]: Adam Smith, *An Inquiry into the Nature and Causes of the Wealth of Nations* (London, 1776), bk. 1.
[^3]: Ibid., bk. 3.

[[page 11]]

References

Polanyi, Karl. 1944. *The Great Transformation*. New York: Farrar & Rinehart.
Weber, Max. 1922. *Wirtschaft und Gesellschaft*. Tübingen: Mohr.
Braudel, Fernand. 1979. *Civilisation matérielle*. Paris: Armand Colin.
"""


def by(evs, surname):
    return [e for e in evs if e.cite.surname == surname]


def test_pages_and_printed_numbers():
    pages = split_text_pages(TEXT)
    assert [p.printed for p in pages] == ["10", "11"]


def test_extracts_each_kind():
    evs = extract(split_text_pages(TEXT))
    pol = by(evs, "Polanyi")
    assert len(pol) == 1 and pol[0].form == "parenthetical" and pol[0].location == "in_text"
    assert pol[0].cite.year == 1944
    dobb = by(evs, "Dobb")
    assert {(e.location, e.form) for e in dobb} == {("in_text", "explicit"), ("footnote", "explicit")}
    smith = by(evs, "Smith")
    # pin factory allusion + Ibid. note: both 'not named' footnote events
    assert len(smith) == 2 and all(e.form == "not_named" and e.location == "footnote" for e in smith)
    assert smith[0].cite.title.startswith("An Inquiry")
    # Braudel only appears in the reference list
    br = by(evs, "Braudel")
    assert len(br) == 1 and br[0].location == "reference_list"
    # Weber is cited in the text, so the reference entry is not a separate event
    assert all(e.location == "in_text" for e in by(evs, "Weber"))


def test_snippet_is_the_sentence():
    evs = extract(split_text_pages(TEXT))
    dobb_fn = [e for e in by(evs, "Dobb") if e.location == "footnote"][0]
    assert dobb_fn.snippet.startswith("As Dobb (1946) argued")
    assert "[^1]" not in dobb_fn.snippet


def test_no_false_positive_on_titles():
    evs = extract([Page(1, None, "Marx's *Capital* (1867) was long. In 1991 (and after) prices rose.")])
    assert not [e for e in evs if e.cite.surname in ("Capital", "In")]


def test_parse_name_forms():
    assert parse_name("Karl Polanyi") == ("Polanyi", "Karl")
    assert parse_name("Polanyi, Karl") == ("Polanyi", "Karl")
    assert parse_name("R. H. Tawney") == ("Tawney", "R. H.")
    assert parse_name("Barrington Moore, Jr.") == ("Moore", "Barrington")
    assert parse_name("Dobb's") == ("Dobb", "")
    assert parse_name("Rodney Hilton, ed.") == ("Hilton", "Rodney")
