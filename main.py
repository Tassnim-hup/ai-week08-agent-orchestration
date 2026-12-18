"""Recipe Box — starter app for Week 8.

A tiny FastAPI service for recipes and tags, with a static frontend. Use it as the
playground for concurrent multi-agent work and a generator-critic loop.

Run:
    pip install -r requirements.txt
    uvicorn main:app --reload
    # open http://localhost:8000/
Test:
    pytest
"""
import json
import math
import re
import sqlite3
import sys
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

BASE = Path(__file__).parent
DB_PATH = BASE / "recipes.db"
# SQLite INTEGER is signed 64-bit. Passing a larger Python int to sqlite3 raises
# OverflowError (an HTTP 500), so ids outside this range are treated as unknown.
_SQLITE_MIN_INT = -(2**63)
_SQLITE_MAX_INT = 2**63 - 1

app = FastAPI(title="Recipe Box")


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(get_db()) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS recipes (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT NOT NULL,
                ingredients TEXT NOT NULL,  -- JSON list of strings
                tags        TEXT NOT NULL   -- JSON list of strings
            )"""
        )
        conn.commit()


init_db()


class RecipeIn(BaseModel):
    title: str
    ingredients: list[str] = []
    tags: list[str] = []


def _row_to_recipe(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "ingredients": json.loads(row["ingredients"]),
        "tags": json.loads(row["tags"]),
    }


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/recipes")
def create_recipe(recipe: RecipeIn):
    with closing(get_db()) as conn:
        cur = conn.execute(
            "INSERT INTO recipes (title, ingredients, tags) VALUES (?, ?, ?)",
            (recipe.title, json.dumps(recipe.ingredients), json.dumps(recipe.tags)),
        )
        conn.commit()
        rid = cur.lastrowid
    return {"id": rid, **recipe.model_dump()}


@app.get("/recipes")
def list_recipes(tag: str | None = None):
    with closing(get_db()) as conn:
        rows = conn.execute("SELECT * FROM recipes ORDER BY id").fetchall()
    recipes = [_row_to_recipe(r) for r in rows]
    if tag:  # None or empty string means no filter
        recipes = [rec for rec in recipes if tag in rec["tags"]]
    return recipes


def _fetch_recipe_row(conn: sqlite3.Connection, recipe_id: int) -> sqlite3.Row | None:
    """Return the recipe row, or None if no row matches. An id outside the SQLite
    64-bit range cannot match any row, so it is not sent to the database."""
    if not _SQLITE_MIN_INT <= recipe_id <= _SQLITE_MAX_INT:
        return None
    return conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()


@app.get("/recipes/{recipe_id}")
def get_recipe(recipe_id: int):
    with closing(get_db()) as conn:
        row = _fetch_recipe_row(conn, recipe_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    return _row_to_recipe(row)


# Supported Unicode vulgar fractions. Others, e.g. "⅕" "⅖" "⅗" "⅙" "⅚", are not
# scaled and stay unchanged. The regex character class is built from this dict.
_UNICODE_FRACTIONS = {
    "¼": Fraction(1, 4), "½": Fraction(1, 2), "¾": Fraction(3, 4),
    "⅓": Fraction(1, 3), "⅔": Fraction(2, 3),
    "⅛": Fraction(1, 8), "⅜": Fraction(3, 8), "⅝": Fraction(5, 8), "⅞": Fraction(7, 8),
}
# Leading quantity, tried in order so the longest form wins:
#   mixed number "1 1/2" (any whitespace between the parts), Unicode vulgar fraction
#   "½" / "1½" / "1 ½" (a whole number is required before any whitespace; " ½" is not
#   matched), fraction "1/2", integer "200", decimal "1.5", leading-dot ".5".
# Must be followed by whitespace or end of string, so "2x", "2-3" and "5." are left alone.
# The trailing guard leaves a quantity unchanged when another fraction follows it, so
# "1 1/2cup" and "2 ½cup" are not read as "1" with a stray fraction after it.
# A leading minus sign or whitespace is not matched, so "-2 eggs" and " 2 eggs" are left alone.
_UNICODE_FRACTION_CHARS = "".join(_UNICODE_FRACTIONS)
_LEADING_QTY_RE = re.compile(
    r"^([0-9]+\s+[0-9]+/[0-9]+"
    rf"|(?:[0-9]+\s*)?[{_UNICODE_FRACTION_CHARS}]"
    r"|[0-9]+/[0-9]+"
    r"|[0-9]+(?:\.[0-9]+)?"
    r"|\.[0-9]+)"
    rf"(?=\s|\Z)(?!\s+(?:[0-9]+/|[{_UNICODE_FRACTION_CHARS}]))"
)


class IngredientQuantityError(ValueError):
    """An ingredient's leading quantity cannot be represented, e.g. a digit string
    longer than Python's int-to-str limit. The endpoint maps this to 422."""


def _parse_qty(token: str) -> Fraction:
    """Parse a token matched by _LEADING_QTY_RE into an exact Fraction.

    Fraction is used for exact arithmetic (no float rounding, no float overflow), not
    just for parsing: "1/3 cup" x3 is exactly 1, and "1e308" x 10 stays exact.
    """
    if token[-1] in _UNICODE_FRACTIONS:
        whole = token[:-1].strip()
        return (Fraction(whole) if whole else Fraction(0)) + _UNICODE_FRACTIONS[token[-1]]
    if len(token.split()) == 2:  # mixed number, e.g. "1 1/2", "1\t1/2", "1\n1/2"
        whole, frac = token.split()
        return Fraction(whole) + Fraction(frac)
    return Fraction(token)


def _format_qty(value: Fraction) -> str:
    """Format a non-negative exact quantity for display.

    Rounding contract: round half-up to 2 decimal places, exactly (ties go up, so
    0.005 -> "0.01"; no binary float error). Whole results print with no decimal point
    ("3"); otherwise trailing zeros are stripped ("2.25", "0.5"). Values below 0.005
    round to "0". Raises IngredientQuantityError if the whole part has more digits than
    sys.get_int_max_str_digits allows, so the str() call below cannot fail.
    """
    hundredths = math.floor(value * 100 + Fraction(1, 2))
    whole, frac = divmod(hundredths, 100)
    limit = sys.get_int_max_str_digits()
    if limit and whole >= 10**limit:  # str(whole) would have more than `limit` digits
        raise IngredientQuantityError("scaled quantity has too many digits")
    if frac == 0:
        return str(whole)
    return f"{whole}.{frac:02d}".rstrip("0")


def scale_ingredient(ingredient: str, factor: float) -> str:
    """Multiply the leading quantity of an ingredient by factor; keep the rest unchanged.

    Decisions:
    - factor must be finite and > 0, else ValueError (the endpoint validates this first).
    - Every factor, including 1, goes through the same parse-and-round rule, so at
      factor 1 "1/2 tsp" becomes "0.5 tsp", "1.50 cups" becomes "1.5 cups", and "1 1/2"
      becomes "1.5". Ingredients whose quantity is too large are rejected at every factor.
    - Supported leading quantities: integers, decimals, ".5", fractions "1/2", mixed
      numbers "1 1/2" (any whitespace between the parts), and the Unicode fractions
      ¼ ½ ¾ ⅓ ⅔ ⅛ ⅜ ⅝ ⅞, alone or after a whole number ("1½"). Others, such as ⅕, are
      not scaled. Leading zeros are accepted.
    - Not scaled, left unchanged: ranges ("2-3 eggs"), negatives ("-2 eggs", "-0.5 tsp"),
      leading whitespace (" 2 eggs", " ½ cup"), zero-denominator fractions ("1/0 cup",
      "1 1/0 cup"), no-space suffixes ("1/2cup", "1 1/2cup", "2x"), a quantity followed by
      another fraction ("1/2 1/4 cup", "1 1/2 1/4 cup"), "5." (a decimal needs digits after
      the dot), and numbers not at the start ("salt, 2 pinches").
    - Known quirk, kept: a bare integer followed by a space and another integer is scaled
      only on the first number, so "2 3 eggs" x 2 -> "4 3 eggs".
    - factor is read through its shortest repr, so 1.015 means exactly 1.015 (not the
      nearby binary float): "1 egg" x 1.015 -> "1.02", x 1.005 -> "1.01".
    - Results round as in _format_qty, so tiny factors can yield "0" (e.g. "1 egg"
      x 1e-9 -> "0 egg").
    Raises IngredientQuantityError if the input quantity has more digits than
    sys.get_int_max_str_digits allows (counting every digit in the quantity, including
    zeros after a decimal point), or if the scaled quantity does. Both checks run before
    any int conversion, so the endpoint never returns 500 for these. The endpoint reports
    this as 422 "ingredient quantity cannot be scaled safely".
    """
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError("factor must be finite and positive")
    m = _LEADING_QTY_RE.match(ingredient)
    if m is None:
        return ingredient
    limit = sys.get_int_max_str_digits()
    if limit and sum(ch in "0123456789" for ch in m.group(1)) > limit:
        raise IngredientQuantityError(ingredient)
    try:
        qty = _parse_qty(m.group(1))
    except ZeroDivisionError:  # e.g. "1/0 cup": leave as written
        return ingredient
    scale = Fraction(repr(float(factor)))  # shortest round-trip decimal, exact
    return _format_qty(qty * scale) + ingredient[m.end():]


@app.get("/recipes/{recipe_id}/scaled")
def get_scaled_recipe(
    recipe_id: int,
    factor: float = Query(default=1.0, gt=0, allow_inf_nan=False),
):
    """Return the recipe with each leading ingredient quantity multiplied by factor.

    factor is a float query parameter; an integer such as "2" is accepted and read as 2.0.
    It defaults to 1 and must be finite and > 0, else 422. Every factor, including 1, uses
    the same normalising rule ("1/2 tsp" x 1 -> "0.5 tsp", "1/2 tsp" x 2 -> "1 tsp").
    Quantities are rounded as described in scale_ingredient. 404 for an unknown id
    (including an id outside the SQLite 64-bit range). 422 with detail
    "ingredient quantity cannot be scaled safely" if a quantity has too many digits to
    scale at any factor, which can happen for a very long number or an output that
    would be too long. Never 500.
    """
    with closing(get_db()) as conn:
        row = _fetch_recipe_row(conn, recipe_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    recipe = _row_to_recipe(row)
    try:
        recipe["ingredients"] = [scale_ingredient(ing, factor) for ing in recipe["ingredients"]]
    except IngredientQuantityError:
        raise HTTPException(status_code=422, detail="ingredient quantity cannot be scaled safely")
    return recipe


@app.get("/shopping-list")
def shopping_list(ids: str):
    tokens = [tok.strip() for tok in ids.split(",")]
    if not all(tok.isascii() and tok.isdigit() for tok in tokens):
        raise HTTPException(status_code=422, detail="ids must be comma-separated integers")
    merged: list[str] = []
    seen: set[str] = set()
    with closing(get_db()) as conn:
        for tok in tokens:
            rid = int(tok)
            row = None
            if rid <= _SQLITE_MAX_INT:
                row = conn.execute("SELECT * FROM recipes WHERE id = ?", (rid,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="unknown recipe")
            for ingredient in _row_to_recipe(row)["ingredients"]:
                item = ingredient.strip()
                if item and item not in seen:
                    seen.add(item)
                    merged.append(item)
    return merged
