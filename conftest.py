import pytest

import main


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    # Every test gets its own empty SQLite file, so test rows never reach recipes.db.
    # get_db() reads main.DB_PATH at call time, so patching it isolates all endpoints.
    # main.init_db() creates the schema in the temporary file.
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "recipes.db")
    main.init_db()
