"""Distribution checks that need no private files, network or cloud connection."""

import duckdb
import pytest

from procureiq import public_setup as setup


def test_snapshot_inputs_and_provenance():
    with duckdb.connect() as db:
        setup.load_tables(db, "current_")
        for name, count in setup.read(setup.INPUT / "source-counts.json").items():
            assert db.execute(f'SELECT count(*) FROM bronze."{name}"').fetchone() == (count,)
        assert db.execute("SELECT count(DISTINCT source_id) FROM bronze.sources").fetchone() == (4,)
    with duckdb.connect() as db:
        setup.load_tables(db, "historical_")
        assert db.execute("SELECT count(*), count(DISTINCT source_row) FROM bronze.awards").fetchone() == (63917, 63917)
    catalog = setup.read(setup.INPUT / "catalog.json")
    assert len({doc["sha256"] for doc in catalog if doc.get("sha256")}) == 158


def test_setup_preserves_existing_data(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "DATA", tmp_path)
    monkeypatch.setattr(setup, "REPORTS", tmp_path / "reports")
    monkeypatch.delenv("PROCUREIQ_DEMO", raising=False)
    monkeypatch.delenv("PROCUREIQ_DATA_BACKEND", raising=False)
    existing = tmp_path / "keep"
    existing.write_text("existing")
    with pytest.raises(SystemExit, match="fresh checkout"):
        setup.main()
    assert existing.read_text() == "existing"


def test_invalid_publisher_file_is_never_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "DOCS", tmp_path)
    (tmp_path / "blobs").mkdir()
    row = next(x for x in setup.read(setup.INPUT / "catalog.json") if x.get("sha256"))
    cached = tmp_path / "blobs" / row["sha256"]
    cached.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Invalid cached original"):
        setup.fetch(row)
    assert cached.read_bytes() == b"invalid"
