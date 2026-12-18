from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def _create(title: str, tags: list[str]) -> int:
    r = client.post("/recipes", json={"title": title, "tags": tags})
    assert r.status_code == 200
    return r.json()["id"]


def _titles(params: dict | None = None) -> list[str]:
    r = client.get("/recipes", params=params)
    assert r.status_code == 200
    return [rec["title"] for rec in r.json()]


def test_tag_filter_returns_only_matching_recipes():
    _create("TagFilterOmelette", ["tffbreakfast", "eggs"])
    _create("TagFilterSoup", ["tffdinner"])
    titles = _titles({"tag": "tffbreakfast"})
    assert "TagFilterOmelette" in titles
    assert "TagFilterSoup" not in titles
    r = client.get("/recipes", params={"tag": "tffbreakfast"})
    assert all("tffbreakfast" in rec["tags"] for rec in r.json())


def test_no_tag_returns_all_recipes():
    _create("TagFilterAllA", ["tfaall"])
    _create("TagFilterAllB", [])
    titles = _titles()
    assert "TagFilterAllA" in titles
    assert "TagFilterAllB" in titles


def test_unknown_tag_returns_empty_list():
    _create("TagFilterKnown", ["tfknown"])
    r = client.get("/recipes", params={"tag": "tfnosuchtagzzz"})
    assert r.status_code == 200
    assert r.json() == []


def test_tag_match_is_case_sensitive():
    _create("TagFilterCase", ["tfcase"])
    assert "TagFilterCase" in _titles({"tag": "tfcase"})
    assert "TagFilterCase" not in _titles({"tag": "TFCASE"})
    assert "TagFilterCase" not in _titles({"tag": "Tfcase"})


def test_empty_tag_returns_all_recipes():
    _create("TagFilterEmptyA", ["tfempty"])
    _create("TagFilterEmptyB", ["tfempty2"])
    titles = _titles({"tag": ""})
    assert "TagFilterEmptyA" in titles
    assert "TagFilterEmptyB" in titles
    assert titles == _titles()
