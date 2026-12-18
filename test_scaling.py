import sys

import pytest
from fastapi.testclient import TestClient

from main import IngredientQuantityError, app, scale_ingredient

client = TestClient(app)


def _make(title: str, ingredients: list[str]) -> int:
    r = client.post("/recipes", json={"title": title, "ingredients": ingredients, "tags": ["scaletest"]})
    assert r.status_code == 200
    return r.json()["id"]


def _scaled(ingredients: list[str], factor) -> list[str]:
    rid = _make("Scaling Helper Zq", ingredients)
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": factor})
    assert r.status_code == 200
    return r.json()["ingredients"]


# --- endpoint: core behaviour -------------------------------------------------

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


def test_factor_omitted_defaults_to_one_and_keeps_text():
    # factor 1 returns each ingredient verbatim: no fraction-to-decimal rewrite.
    rid = _make("Scaling Default Bread Zq6", ["1.5 cups flour", "1/2 tsp salt"])
    r = client.get(f"/recipes/{rid}/scaled")
    assert r.status_code == 200
    assert r.json()["ingredients"] == ["1.5 cups flour", "1/2 tsp salt"]


def test_factor_one_leaves_integers_decimals_and_mixed_unchanged():
    ings = ["200 g flour", "1.50 cups milk", "1 1/2 cups water", "½ tsp salt"]
    assert _scaled(ings, 1) == ings


def test_unknown_recipe_404():
    r = client.get("/recipes/987654/scaled", params={"factor": 2})
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown recipe"


# --- endpoint: factor validation ----------------------------------------------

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


@pytest.mark.parametrize("factor", ["nan", "inf", "-inf", "1e400"])
def test_factor_non_finite_422(factor):
    rid = _make("Scaling Non Finite Pie Zq10", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": factor})
    assert r.status_code == 422


# --- endpoint: large results never 500 ----------------------------------------

def test_huge_factor_scales_exactly_not_500():
    # 1e308 is a finite float; the result is exact and needs no float arithmetic.
    r = client.get(f"/recipes/{_make('Scaling Huge Zq11', ['10 g x'])}/scaled", params={"factor": 1e308})
    assert r.status_code == 200
    assert r.json()["ingredients"] == [f"{10 * int(1e308)} g x"]


def test_long_digit_string_scales_exactly_not_500():
    r = client.get(f"/recipes/{_make('Scaling Digits Zq12', ['1' * 400 + ' eggs'])}/scaled", params={"factor": 2})
    assert r.status_code == 200
    assert r.json()["ingredients"] == [f"{2 * int('1' * 400)} eggs"]


def test_digit_string_beyond_python_limit_422_not_500():
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    rid = _make("Scaling Digits Limit Zq13", ["9" * (limit + 1) + " eggs"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 422
    assert r.json()["detail"] == "ingredient quantity too large to scale"


# --- helper: mixed numbers and Unicode fractions ------------------------------

def test_mixed_number_scaled():
    assert _scaled(["1 1/2 cups flour"], 2) == ["3 cups flour"]


def test_mixed_number_with_non_integer_result():
    assert scale_ingredient("2 3/4 cups milk", 2) == "5.5 cups milk"


def test_unicode_fractions_scaled():
    assert _scaled(["½ cup milk", "1½ cups water", "1 ½ tsp salt", "¼ tsp pepper"], 2) == [
        "1 cup milk",
        "3 cups water",
        "3 tsp salt",
        "0.5 tsp pepper",
    ]


def test_unicode_fraction_unspaced_suffix_unchanged():
    # "½cup" has no whitespace after the quantity, so it is left alone like "2x".
    assert scale_ingredient("½cup milk", 2) == "½cup milk"


# --- helper: ranges, negatives, leading zeros, leading dot --------------------

def test_range_unchanged():
    # Ranges are not scaled: "2-3 eggs" is ambiguous (range or part number), so it is kept.
    assert _scaled(["2-3 eggs"], 2) == ["2-3 eggs"]


def test_negative_quantity_unchanged():
    assert _scaled(["-2 eggs"], 2) == ["-2 eggs"]


def test_leading_zeros_scaled():
    assert _scaled(["007 cloves garlic"], 2) == ["14 cloves garlic"]


def test_leading_dot_decimal_scaled():
    assert _scaled([".5 cup sugar"], 2) == ["1 cup sugar"]


# --- helper: rounding and tiny factors ----------------------------------------

def test_rounding_half_up_at_0_005():
    # Exact arithmetic: 0.0025 * 2 = 0.005 exactly, which rounds half-up to 0.01.
    assert scale_ingredient("0.0025 tsp salt", 2) == "0.01 tsp salt"


def test_rounding_below_half_cent_becomes_zero():
    assert scale_ingredient("0.0024 tsp salt", 2) == "0 tsp salt"


def test_tiny_factor_rounds_to_zero():
    # Documented behaviour: a result under 0.005 is shown as "0".
    assert _scaled(["1 egg"], 1e-9) == ["0 egg"]


# --- helper: edge cases (split so failures are readable) ----------------------

def test_helper_zero_denominator_unchanged():
    assert scale_ingredient("1/0 cup water", 2) == "1/0 cup water"


def test_helper_no_leading_number_unchanged():
    assert scale_ingredient("2x butter", 2) == "2x butter"


def test_helper_empty_string_unchanged():
    assert scale_ingredient("", 2) == ""


def test_helper_fraction_scaled():
    assert scale_ingredient("1/3 cup oil", 3) == "1 cup oil"


def test_helper_digit_string_beyond_limit_raises():
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    with pytest.raises(IngredientQuantityError):
        scale_ingredient("9" * (limit + 1) + " eggs", 2)
