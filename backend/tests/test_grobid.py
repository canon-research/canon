"""GROBID-assisted extraction: TEI parsing, ingest with a mocked server, fallbacks, offline."""
import io
from pathlib import Path

import httpx
import pytest

from canon import grobid_extract
from canon.integrations import config, http, registry
from canon.models import CitationEvent, Work
from canon.db import SessionLocal

TEI = (Path(__file__).parent / "fixtures" / "grobid_sample.tei.xml").read_text()


def make_pdf(text="Plain paper text. As Polanyi (1944) argued, markets were embedded.") -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 750, text)
    c.save()
    return buf.getvalue()


def test_parse_tei_cites_events_and_pages():
    res = grobid_extract.parse_tei(TEI)
    refs = {raw: cites for _, raw, cites in res.references}
    assert len(res.references) == 3 and all(p == 3 for p, _, _ in res.references)
    thompson = next(c for cs in refs.values() for c in cs if c.surname == "Thompson")
    assert thompson.given == "E P" and thompson.year == 1971 and "moral economy" in thompson.title
    assert "Polanyi, K. (1944)" in next(iter(refs))

    in_text = [e for e in res.events if e.location == "in_text"]
    assert [(e.cite.surname, e.page, e.form) for e in in_text] == [
        ("Polanyi", 1, "parenthetical"), ("Thompson", 1, "explicit"), ("Thompson", 2, "parenthetical")]
    assert in_text[0].cite.title == "The Great Transformation" and "political project" in in_text[0].snippet

    foots = [e for e in res.events if e.location == "footnote"]
    assert [(e.marker, e.cite.surname, e.page) for e in foots] == [("1", "Polanyi", 1), ("2", "Polanyi", 2)]
    assert foots[0].cite.title == "The Great Transformation" and foots[0].cite.year == 1944
    # the Ibid. note inherits the previous note's cite; its pointer is on page 2
    assert foots[1].note_text.startswith("Ibid") and foots[1].cite.title == "The Great Transformation"
    # Marx is only in the reference list
    assert [(e.cite.surname, e.page) for e in res.events if e.location == "reference_list"] == [("Marx", 3)]


def test_parse_tei_rejects_garbage():
    with pytest.raises(Exception):
        grobid_extract.parse_tei("not xml")


def _thinker(db):
    from canon.store import get_thinker

    return get_thinker(db, "Reader, Ada")


def test_ingest_pdf_uses_grobid(web, monkeypatch):
    monkeypatch.setenv("GROBID_URL", "http://localhost:8070")
    web.add("localhost", lambda r: (200, TEI))
    from canon.store import add_work

    pdf = make_pdf()
    with SessionLocal() as db:
        w = add_work(db, _thinker(db), "1975 Paper.pdf", pdf)
        evs = db.query(CitationEvent).filter_by(work_id=w.id).all()
        assert evs and {e.method for e in evs} == {"grobid"}
        assert {e.location for e in evs} >= {"in_text", "footnote", "reference_list"}
        sha = w.sha256
        db.commit()
    post = [c for c in web.calls if c.method == "POST"]
    assert len(post) == 1 and post[0].url.path == "/api/processFulltextDocument"
    body = post[0].content
    for name in (b"consolidateCitations", b"includeRawCitations", b"teiCoordinates", b"biblStruct"):
        assert name in body
    # re-extraction needs no PDF bytes and no HTTP: the TEI is cached by sha256
    from canon.store import extract_work

    n = len(web.calls)
    with SessionLocal() as db:
        w = db.query(Work).filter_by(sha256=sha).one()
        assert extract_work(db, w) > 0
        assert {e.method for e in db.query(CitationEvent).filter_by(work_id=w.id)} == {"grobid"}
    assert len(web.calls) == n


def test_grobid_error_falls_back_to_rules(web, monkeypatch):
    monkeypatch.setenv("GROBID_URL", "http://localhost:8070")
    web.add("localhost", lambda r: (500, "boom"))
    from canon.store import add_work

    with SessionLocal() as db:
        w = add_work(db, _thinker(db), "1975 Paper.pdf", make_pdf())
        evs = db.query(CitationEvent).filter_by(work_id=w.id).all()
        assert evs and {e.method for e in evs} == {"rules"}


def test_garbled_or_empty_tei_falls_back(web, monkeypatch):
    monkeypatch.setenv("GROBID_URL", "http://localhost:8070")
    web.add("localhost", lambda r: (200, '<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body/></text></TEI>'))
    from canon.store import add_work

    with SessionLocal() as db:
        w = add_work(db, _thinker(db), "1975 Paper.pdf", make_pdf())
        assert {e.method for e in db.query(CitationEvent).filter_by(work_id=w.id)} == {"rules"}


def test_unset_makes_no_http_call(web):
    from canon.store import add_work

    assert registry()["grobid"].status() == "needs_key"
    with SessionLocal() as db:
        w = add_work(db, _thinker(db), "1975 Paper.pdf", make_pdf())
        assert {e.method for e in db.query(CitationEvent).filter_by(work_id=w.id)} == {"rules"}
    assert web.calls == []


def test_grobid_works_offline_and_check(web, monkeypatch):
    monkeypatch.setenv("GROBID_URL", "http://localhost:8070")
    monkeypatch.setenv("CANON_OFFLINE", "1")
    web.add("localhost", lambda r: (200, "true"))
    src = registry()["grobid"]
    assert src.status() == "ready" and src.usable()
    assert src.check()["ok"] is True
    assert web.calls[0].url.path == "/api/isalive"


def test_offline_still_blocks_remote_sources(monkeypatch):
    monkeypatch.setenv("CANON_OFFLINE", "1")
    assert registry()["openalex"].status() == "offline"
    with pytest.raises(http.Offline):
        http.get("x", "http://localhost:1/x", cache=False)
