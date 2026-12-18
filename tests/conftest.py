import json
import shutil

import pytest

from app.store import DATA, Store


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return Store(journal_path=tmp_path / "actions_log.jsonl")


@pytest.fixture
def alter(tmp_path):
    directory = tmp_path / "data"
    shutil.copytree(DATA, directory)

    def edit(name, change):
        path = directory / f"{name}.json"
        rows = json.loads(path.read_text(encoding="utf8"))
        change(rows)
        path.write_text(json.dumps(rows), encoding="utf8")
        return directory

    return edit
