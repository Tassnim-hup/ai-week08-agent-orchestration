import sys

import pytest
from fastapi.testclient import TestClient

from main import _UNICODE_FRACTIONS, IngredientQuantityError, app, scale_ingredient

client = TestClient(app)

TOO_LARGE_DETAIL = "ingredient quantity cannot be scaled safely"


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


def test_factor_omitted_defaults_to_one_and_normalises():
    # factor defaults to 1, and factor 1 goes through the same rounding rule as any factor.
    rid = _make("Scaling Default Bread Zq6", ["1.5 cups flour", "1/2 tsp salt"])
    r = client.get(f"/recipes/{rid}/scaled")
    assert r.status_code == 200
    assert r.json()["ingredients"] == ["1.5 cups flour", "0.5 tsp salt"]


def test_factor_one_normalises_integers_decimals_and_mixed():
    ings = ["200 g flour", "1.50 cups milk", "1 1/2 cups water", "½ tsp salt"]
    assert _scaled(ings, 1) == ["200 g flour", "1.5 cups milk", "1.5 cups water", "0.5 tsp salt"]


def test_factor_one_fraction_text_normalised():
    assert _scaled(["1/2 tsp", "1 1/2 cup", "1/3 cup"], 1) == ["0.5 tsp", "1.5 cup", "0.33 cup"]


def test_unknown_recipe_404():
    r = client.get("/recipes/987654/scaled", params={"factor": 2})
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown recipe"


def test_recipe_with_no_ingredients_returns_empty_list():
    assert _scaled([], 2) == []


# --- endpoint: path and factor validation -------------------------------------

def test_non_integer_recipe_id_422():
    r = client.get("/recipes/abc/scaled", params={"factor": 2})
    assert r.status_code == 422


def test_factor_empty_string_422():
    rid = _make("Scaling Empty Factor Zq17", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": ""})
    assert r.status_code == 422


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
    # factor 1e308 is read as its shortest decimal repr, i.e. exactly 10**308.
    r = client.get(f"/recipes/{_make('Scaling Huge Zq11', ['10 g x'])}/scaled", params={"factor": 1e308})
    assert r.status_code == 200
    assert r.json()["ingredients"] == [f"{10 * 10**308} g x"]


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
    assert r.json()["detail"] == TOO_LARGE_DETAIL


def test_fraction_denominator_beyond_python_limit_422_not_500():
    # Same limit, different parse path: the digits sit in a fraction denominator.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    rid = _make("Scaling Fraction Digits Zq18", ["1/" + "9" * (limit + 1) + " cup"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 422
    assert r.json()["detail"] == TOO_LARGE_DETAIL


# --- helper: mixed numbers and Unicode fractions ------------------------------

def test_mixed_number_scaled():
    assert _scaled(["1 1/2 cups flour"], 2) == ["3 cups flour"]


def test_helper_mixed_number_with_non_integer_result():
    assert scale_ingredient("2 3/4 cups milk", 2) == "5.5 cups milk"


_UNICODE_FRACTION_X2 = {
    "¼": "0.5", "½": "1", "¾": "1.5", "⅓": "0.67", "⅔": "1.33",
    "⅛": "0.25", "⅜": "0.75", "⅝": "1.25", "⅞": "1.75",
}


def test_unicode_fraction_table_is_complete():
    # Keeps the expected values above in step with the supported set in main.py.
    assert set(_UNICODE_FRACTION_X2) == set(_UNICODE_FRACTIONS)


@pytest.mark.parametrize("char", list(_UNICODE_FRACTIONS))
def test_each_unicode_fraction_scaled(char):
    assert scale_ingredient(f"{char} cup milk", 2) == f"{_UNICODE_FRACTION_X2[char]} cup milk"


def test_multiple_fractions_before_unit_unchanged():
    # A quantity followed by another fraction is left alone.
    assert _scaled(["1/2 1/4 cup", "1 1/2 1/4 cup"], 2) == ["1/2 1/4 cup", "1 1/2 1/4 cup"]


def test_bare_integer_then_integer_scales_first_only():
    # Documented quirk: "2 3 eggs" reads as quantity "2" followed by text "3 eggs".
    assert _scaled(["2 3 eggs"], 2) == ["4 3 eggs"]


def test_trailing_newline_after_quantity_is_whitespace():
    # A newline counts as the whitespace after the quantity, the same as a space.
    assert scale_ingredient("2\n", 2) == "4\n"
    assert scale_ingredient("2 ", 2) == "4 "


def test_unicode_fractions_scaled():
    assert _scaled(["½ cup milk", "1½ cups water", "1 ½ tsp salt", "¼ tsp pepper"], 2) == [
        "1 cup milk",
        "3 cups water",
        "3 tsp salt",
        "0.5 tsp pepper",
    ]


def test_helper_unicode_fraction_unspaced_suffix_unchanged():
    # "½cup" has no whitespace after the quantity, so it is left alone like "2x".
    assert scale_ingredient("½cup milk", 2) == "½cup milk"


def test_helper_mixed_number_no_space_suffix_unchanged():
    # "1 1/2cup" is not "1" plus a stray fraction: the whole quantity is left alone.
    assert scale_ingredient("1 1/2cup milk", 2) == "1 1/2cup milk"
    assert scale_ingredient("1 1/2cup", 2) == "1 1/2cup"


def test_endpoint_mixed_number_no_space_suffix_unchanged():
    assert _scaled(["1 1/2cup", "1 1/2cup milk", "2 ½cup"], 2) == [
        "1 1/2cup",
        "1 1/2cup milk",
        "2 ½cup",
    ]


def test_helper_mixed_number_tab_and_newline_scaled():
    # Any whitespace separates the parts of a mixed number, not only a space.
    assert scale_ingredient("1\t1/2 cups flour", 2) == "3 cups flour"
    assert scale_ingredient("1\n1/2 cups flour", 2) == "3 cups flour"


def test_endpoint_mixed_number_tab_and_newline_scaled():
    assert _scaled(["1\t1/2 cups flour", "1\n1/2 cups flour"], 2) == [
        "3 cups flour",
        "3 cups flour",
    ]


def test_leading_whitespace_ingredient_unchanged():
    # Leading whitespace is not stripped, so the quantity is not matched, for any form.
    ings = [" ½ cup milk", " 2 eggs", "\t1/2 tsp salt", " 1 1/2 cups water"]
    assert _scaled(ings, 2) == ings


def test_helper_leading_whitespace_unchanged():
    assert scale_ingredient(" ½ cup milk", 2) == " ½ cup milk"
    assert scale_ingredient(" 2 eggs", 2) == " 2 eggs"


def test_unsupported_vulgar_fraction_unchanged():
    # ⅕ ⅖ ⅗ ⅙ ⅚ are not in the supported set, so they are not scaled.
    assert _scaled(["⅕ cup milk"], 2) == ["⅕ cup milk"]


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


def test_negative_decimal_unchanged():
    assert _scaled(["-0.5 tsp salt"], 2) == ["-0.5 tsp salt"]


def test_trailing_dot_number_unchanged():
    # A decimal needs digits after the dot, so "5." is not a quantity.
    assert _scaled(["5. eggs"], 2) == ["5. eggs"]


def test_mid_string_number_unchanged():
    assert _scaled(["salt, 2 pinches"], 2) == ["salt, 2 pinches"]


def test_fraction_without_space_before_unit_unchanged():
    assert _scaled(["1/2cup milk"], 2) == ["1/2cup milk"]


def test_zero_denominator_endpoint_unchanged():
    assert _scaled(["1/0 cup", "1 1/0 cup"], 2) == ["1/0 cup", "1 1/0 cup"]


# --- helper: rounding and tiny factors ----------------------------------------

def test_helper_rounding_half_up_at_0_005():
    # Exact arithmetic: 0.0025 * 2 = 0.005 exactly, which rounds half-up to 0.01.
    assert scale_ingredient("0.0025 tsp salt", 2) == "0.01 tsp salt"


def test_helper_rounding_below_half_cent_becomes_zero():
    assert scale_ingredient("0.0024 tsp salt", 2) == "0 tsp salt"


def test_helper_decimal_factor_tie_1_015_rounds_up():
    # 1.015 is a tie at the second decimal. Read as the decimal 1.015, not the binary float
    # (which sits just below it), so it rounds half-up to 1.02.
    assert scale_ingredient("1 egg", 1.015) == "1.02 egg"


def test_helper_decimal_factor_tie_1_005_rounds_up():
    assert scale_ingredient("1 egg", 1.005) == "1.01 egg"


def test_endpoint_decimal_factor_tie_rounds_up():
    assert _scaled(["1 egg"], 1.015) == ["1.02 egg"]


def test_tiny_factor_rounds_to_zero():
    # Documented behaviour: a result under 0.005 is shown as "0".
    assert _scaled(["1 egg"], 1e-9) == ["0 egg"]


def test_subnormal_factor_rounds_to_zero():
    assert _scaled(["1 egg"], 5e-324) == ["0 egg"]


def test_underflow_factor_422():
    # "1e-400" parses to 0.0 as a float, which fails gt=0.
    rid = _make("Scaling Underflow Zq14", ["1 egg"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": "1e-400"})
    assert r.status_code == 422


def test_output_overflow_422_not_500():
    # Input is under the digit limit, but the scaled result is over it.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    rid = _make("Scaling Output Overflow Zq15", ["1" * (limit - 300) + " eggs"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 1e308})
    assert r.status_code == 422
    assert r.json()["detail"] == TOO_LARGE_DETAIL


def test_factor_one_does_not_bypass_digit_limit():
    # The digit limit applies at every factor, including 1: an over-limit quantity is 422.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    ing = "9" * (limit + 1) + " eggs"
    rid = _make("Scaling Bypass Zq16", [ing])
    for factor in (1, 2):
        r = client.get(f"/recipes/{rid}/scaled", params={"factor": factor})
        assert r.status_code == 422
        assert r.json()["detail"] == TOO_LARGE_DETAIL


def test_decimal_with_zeros_beyond_digit_limit_422():
    # Zeros after the decimal point count toward the digit limit, even though the value is 1.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    rid = _make("Scaling Zero Decimal Zq19", ["1." + "0" * limit + " cup"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 422
    assert r.json()["detail"] == TOO_LARGE_DETAIL


# --- helper: factor validation ------------------------------------------------

@pytest.mark.parametrize("factor", [float("inf"), float("-inf"), float("nan"), 0, -2])
def test_helper_invalid_factor_raises_value_error(factor):
    with pytest.raises(ValueError):
        scale_ingredient("1 egg", factor)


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


def test_helper_fraction_denominator_beyond_limit_raises():
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    with pytest.raises(IngredientQuantityError):
        scale_ingredient("1/" + "9" * (limit + 1) + " cup", 2)


# --- endpoint: ids outside the SQLite 64-bit range are 404, never 500 ----------

@pytest.mark.parametrize("rid", [2**63, 10**30, -(2**63) - 1, -(10**30)])
def test_scaled_id_outside_sqlite_range_404_not_500(rid):
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 404
    assert r.json()["detail"] == "unknown recipe"


def test_quantity_at_digit_limit_factor_one_scales():
    # Exactly `limit` digits is allowed: 10**limit - 1 still fits the str() limit.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    ing = "9" * limit + " eggs"
    rid = _make("Scaling Boundary Ok Zq20", [ing])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 1})
    assert r.status_code == 200
    assert r.json()["ingredients"] == [ing]


def test_quantity_at_digit_limit_doubling_overflows_limit_422():
    # 9…9 (limit digits) * 2 = 1…8 (limit + 1 digits): the result is over the limit.
    limit = sys.get_int_max_str_digits()
    if limit == 0:
        pytest.skip("this Python has no int-to-str digit limit")
    rid = _make("Scaling Boundary Double Zq20", ["9" * limit + " eggs"])
    r = client.get(f"/recipes/{rid}/scaled", params={"factor": 2})
    assert r.status_code == 422
    assert r.json()["detail"] == TOO_LARGE_DETAIL
