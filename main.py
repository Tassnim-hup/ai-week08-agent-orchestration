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
import re
import sqlite3
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

BASE = Path(__file__).parent
DB_PATH = BASE / "recipes.db"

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


@app.get("/recipes/{recipe_id}")
def get_recipe(recipe_id: int):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    return _row_to_recipe(row)


# Leading quantity: a fraction "1/2", a decimal "1.5" / ".5", or an integer "200".
# Must be followed by whitespace or end of string, so "2x" is left alone.
_LEADING_QTY_RE = re.compile(r"^(\d+/\d+|\d+(?:\.\d+)?|\.\d+)(?=\s|$)")


def _format_qty(value: float) -> str:
    rounded = round(value, 2)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def scale_ingredient(ingredient: str, factor: float) -> str:
    """Multiply the leading quantity of an ingredient by factor; keep the rest unchanged."""
    m = _LEADING_QTY_RE.match(ingredient)
    if m is None:
        return ingredient
    try:
        qty = float(Fraction(m.group(1)))
    except ZeroDivisionError:  # e.g. "1/0 cup": leave as written
        return ingredient
    return _format_qty(qty * factor) + ingredient[m.end():]


@app.get("/recipes/{recipe_id}/scaled")
def get_scaled_recipe(
    recipe_id: int,
    factor: float = Query(default=1.0, gt=0, allow_inf_nan=False),
):
    with closing(get_db()) as conn:
        row = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="unknown recipe")
    recipe = _row_to_recipe(row)
    recipe["ingredients"] = [scale_ingredient(ing, factor) for ing in recipe["ingredients"]]
    return recipe


_SQLITE_MAX_INT = 2**63 - 1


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
