from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def _make(title, ingredients):
    r = client.post("/recipes", json={"title": title, "ingredients": ingredients})
    assert r.status_code == 200
    return r.json()["id"]


def test_shopping_list_merges_and_dedupes_in_id_order():
    a = _make("SLTest Crepes Qz1", ["flour", "milk", "eggs"])
    b = _make("SLTest Bread Qz1", ["flour", "yeast", "milk"])
    r = client.get("/shopping-list", params={"ids": f"{a},{b}"})
    assert r.status_code == 200
    assert r.json() == ["flour", "milk", "eggs", "yeast"]

    # Reversing the id order changes the first-seen order.
    r2 = client.get("/shopping-list", params={"ids": f"{b},{a}"})
    assert r2.json() == ["flour", "yeast", "milk", "eggs"]


def test_shopping_list_strips_whitespace_and_drops_empty():
    a = _make("SLTest Salad Qz2", ["  lettuce ", "", "   ", "tomato\t", "lettuce"])
    b = _make("SLTest Dressing Qz2", ["tomato", " oil"])
    r = client.get("/shopping-list", params={"ids": f" {a} , {b} "})
    assert r.status_code == 200
    assert r.json() == ["lettuce", "tomato", "oil"]


def test_shopping_list_unknown_id_404():
    a = _make("SLTest Soup Qz3", ["water"])
    r = client.get("/shopping-list", params={"ids": f"{a},987654321"})
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown recipe"


def test_shopping_list_huge_id_404_not_500():
    r = client.get("/shopping-list", params={"ids": "99999999999999999999999"})
    assert r.status_code == 404


def test_shopping_list_missing_ids_422():
    r = client.get("/shopping-list")
    assert r.status_code == 422


def test_shopping_list_non_integer_id_422():
    a = _make("SLTest Stew Qz4", ["beef"])
    for bad in [f"{a},abc", f"{a},1.5", f"{a},,", "", f"{a}, 2x"]:
        r = client.get("/shopping-list", params={"ids": bad})
        assert r.status_code == 422, bad


def test_shopping_list_repeated_id_is_not_double_counted():
    a = _make("SLTest Repeat Qz1", ["flour", "milk"])
    r = client.get("/shopping-list", params={"ids": f"{a},{a}"})
    assert r.status_code == 200
    assert r.json() == ["flour", "milk"]


def test_shopping_list_empty_token_422():
    a = _make("SLTest Empty Token Qz1", ["flour"])
    r = client.get("/shopping-list", params={"ids": f"{a},,"})
    assert r.status_code == 422


def test_shopping_list_non_ascii_digits_422():
    # Arabic-Indic digit one is a Unicode digit, but not an ASCII integer id.
    r = client.get("/shopping-list", params={"ids": "١"})
    assert r.status_code == 422
