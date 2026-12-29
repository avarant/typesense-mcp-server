"""import_documents_from_csv must only read files inside CSV_IMPORT_DIR (issues #4, #10)."""
import asyncio
import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("TYPESENSE_API_KEY", "test")

import main  # noqa: E402


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "imports"
    sibling = tmp_path / "imports-evil"
    (root / "sub").mkdir(parents=True)
    sibling.mkdir()
    for path in (root / "ok.csv", root / "sub" / "ok.csv"):
        path.write_text("name\nallowed\n")
    for path in (tmp_path / "secret.csv", sibling / "secret.csv"):
        path.write_text("name\nSECRET\n")
    (root / "link.csv").symlink_to(tmp_path / "secret.csv")
    (root / "dirlink").symlink_to(tmp_path)
    return tmp_path


@pytest.fixture
def run_import(monkeypatch):
    def run(csv_data_or_path, import_dir=""):
        imported = []

        def fake_import(client, collection_name, batch, action):
            imported.extend(batch)
            return [{"success": True} for _ in batch]

        monkeypatch.setattr(main, "_import_documents", fake_import)
        lifespan = SimpleNamespace(
            client=MagicMock(), settings=SimpleNamespace(csv_import_dir=str(import_dir))
        )
        ctx = SimpleNamespace(request_context=SimpleNamespace(lifespan_context=lifespan))
        result = asyncio.run(main.import_documents_from_csv(ctx, "c", str(csv_data_or_path)))
        return result, imported

    return run


@pytest.mark.parametrize("path", [
    "{tmp}/secret.csv",
    "../secret.csv",
    "sub/../../secret.csv",
    "{tmp}/imports-evil/secret.csv",
    "../imports-evil/secret.csv",
    "link.csv",
    "dirlink/secret.csv",
])
def test_paths_outside_import_dir_are_not_read(tree, run_import, path):
    result, imported = run_import(path.format(tmp=tree), tree / "imports")
    assert imported == []
    assert result["success"] is False


def test_paths_are_not_read_when_import_dir_is_unset(tree, run_import):
    result, imported = run_import(tree / "imports" / "ok.csv")
    assert imported == []
    assert result["success"] is False


def test_error_does_not_reveal_whether_file_exists(tree, run_import):
    existing, _ = run_import(tree / "secret.csv", tree / "imports")
    missing, _ = run_import(tree / "missing.csv", tree / "imports")
    assert existing == missing


@pytest.mark.parametrize("path", ["ok.csv", "sub/ok.csv", "{tmp}/imports/ok.csv"])
def test_files_inside_import_dir_are_imported(tree, run_import, path):
    result, imported = run_import(path.format(tmp=tree), tree / "imports")
    assert imported == [{"name": "allowed"}]
    assert result["success"] is True


def test_inline_csv_is_imported(run_import):
    result, imported = run_import("name,n\na,1\n")
    assert imported == [{"name": "a", "n": 1}]
    assert result["success"] is True
