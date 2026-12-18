from fastapi.testclient import TestClient

from main import app, scale_ingredient

client = TestClient(app)


def _make(title: str, ingredients: list[str]) -> int:
    r = client.post("/recipes", json={"title": title, "ingredients": ingredients, "tags": ["scaletest"]})
    assert r.status_code == 200
    return r.json()["id"]


def test_scaled_integer_quantities():
    rid = _make("Scaling Integer Cake Zq1", ["200 g flour", "3 eggs"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == rid
    assert body["title"] == "Scaling Integer Cake Zq1"
    assert body["tags"] == ["scaletest"]
    assert body["ingredients"] == ["400 g flour", "6 eggs"]


def test_scaled_decimal_quantities():
    rid = _make("Scaling Decimal Soup Zq2", ["1.5 cups milk", "0.25 tsp pepper"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.json()["ingredients"] == ["3 cups milk", "0.5 tsp pepper"]


def test_scaled_fraction_quantities():
    rid = _make("Scaling Fraction Tea Zq3", ["1/2 tsp salt", "3/4 cup sugar"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 3})
    assert r.json()["ingredients"] == ["1.5 tsp salt", "2.25 cup sugar"]


def test_unitless_quantity_unchanged_unit_scaled():
    rid = _make("Scaling Unitless Omelette Zq4", ["2 eggs"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2.5})
    assert r.json()["ingredients"] == ["5 eggs"]


def test_non_numeric_ingredient_unchanged():
    rid = _make("Scaling Mixed Stew Zq5", ["salt to taste", "2 onions"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.json()["ingredients"] == ["salt to taste", "4 onions"]


def test_factor_omitted_defaults_to_one():
    rid = _make("Scaling Default Bread Zq6", ["1.5 cups flour", "1/2 tsp salt"])
    r = client.get(f"/recipes/{rid}/scaled")
    assert r.status_code == 200
    assert r.json()["ingredients"] == ["1.5 cups flour", "0.5 tsp salt"]


def test_unknown_recipe_404():
    r = client.get("/recipes/987654/scaled", params={"factor": 2})
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown recipe"


def test_factor_zero_422():
    rid = _make("Scaling Zero Pie Zq7", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 0})
    assert r.status_code == 422


def test_factor_negative_422():
    rid = _make("Scaling Negative Pie Zq8", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": -2})
    assert r.status_code == 422


def test_factor_non_numeric_422():
    rid = _make("Scaling Text Pie Zq9", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": "abc"})
    assert r.status_code == 422


def test_factor_non_finite_422():
    rid = _make("Scaling Inf Pie Zq10", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": "inf"})
    assert r.status_code == 422


def test_scale_ingredient_helper_edge_cases():
    assert scale_ingredient("1/0 cup water", 2) == "1/0 cup water"
    assert scale_ingredient("2x butter", 2) == "2x butter"
    assert scale_ingredient("", 2) == ""
    assert scale_ingredient("1/3 cup oil", 3) == "1 cup oil"
