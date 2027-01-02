"""
Regression tests: rows must be decoded with the codec they were written with,
not with the codec the checkpointer was opened with.
"""

import os
import sqlite3
import tempfile

import pytest

from fast_langgraph import RustSQLiteCheckpointer


def _checkpoint():
    return {
        "channel_values": {"messages": ["message_" + str(i) for i in range(50)]},
        "channel_versions": {"messages": 1},
        "versions_seen": {},
        "step": 3,
    }


def test_zstd_row_reads_back_with_uncompressed_checkpointer():
    """A zstd-written row is read back intact by a checkpointer opened without compression."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        checkpoint = _checkpoint()

        RustSQLiteCheckpointer(db_path, compression="zstd").put(
            "thread1", "cp1", checkpoint
        )

        loaded = RustSQLiteCheckpointer(db_path).get("thread1", "cp1")

        assert loaded is not None
        assert loaded["step"] == 3
        assert (
            loaded["channel_values"]["messages"]
            == checkpoint["channel_values"]["messages"]
        )


def test_corrupted_blob_raises_decompression_error():
    """A row whose data cannot be decompressed raises an error naming the codec."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        RustSQLiteCheckpointer(db_path, compression="zstd").put(
            "thread1", "cp1", _checkpoint()
        )

        conn = sqlite3.connect(db_path)
        conn.execute(
            "UPDATE checkpoints SET data = ? WHERE checkpoint_id = 'cp1'",
            (b"not zstd",),
        )
        conn.commit()
        conn.close()

        with pytest.raises(ValueError, match=r"Decompression failed .*codec 'zstd'"):
            RustSQLiteCheckpointer(db_path).get("thread1", "cp1")


def test_unknown_codec_raises_error():
    """A row naming a codec this build does not know raises a clear error."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        RustSQLiteCheckpointer(db_path).put("thread1", "cp1", _checkpoint())

        conn = sqlite3.connect(db_path)
        conn.execute(
            "UPDATE checkpoints SET codec = 'bogus' WHERE checkpoint_id = 'cp1'"
        )
        conn.commit()
        conn.close()

        with pytest.raises(ValueError, match=r"Unknown codec 'bogus'"):
            RustSQLiteCheckpointer(db_path).get("thread1", "cp1")


def test_legacy_database_without_codec_column_still_reads():
    """Rows from a database created before the codec column still read with the checkpointer's codec."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        checkpoint = _checkpoint()
        RustSQLiteCheckpointer(db_path, compression="zstd").put(
            "thread1", "cp1", checkpoint
        )

        conn = sqlite3.connect(db_path)
        conn.execute("ALTER TABLE checkpoints DROP COLUMN codec")
        conn.commit()
        conn.close()

        # Opening the database runs the migration that adds the codec column
        loaded = RustSQLiteCheckpointer(db_path, compression="zstd").get(
            "thread1", "cp1"
        )

        assert loaded is not None
        assert (
            loaded["channel_values"]["messages"]
            == checkpoint["channel_values"]["messages"]
        )


def _make_legacy_database(db_path):
    """Write a zstd row, then drop the codec column to mimic a database created before it existed."""
    RustSQLiteCheckpointer(db_path, compression="zstd").put(
        "thread1", "cp1", _checkpoint()
    )
    conn = sqlite3.connect(db_path)
    conn.execute("ALTER TABLE checkpoints DROP COLUMN codec")
    conn.commit()
    conn.close()


def test_reopening_legacy_database_is_idempotent():
    """Opening a legacy database twice runs the migration once and keeps its rows readable."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        _make_legacy_database(db_path)

        RustSQLiteCheckpointer(db_path, compression="zstd")
        loaded = RustSQLiteCheckpointer(db_path, compression="zstd").get(
            "thread1", "cp1"
        )

        assert loaded is not None
        assert loaded["step"] == 3


def _open_checkpointer(db_path, barrier):
    """Worker: open the database once every worker is ready. Returns None on success or the error text."""
    barrier.wait()
    try:
        RustSQLiteCheckpointer(db_path, compression="zstd")
    except Exception as exc:  # noqa: BLE001 - reported back to the test
        return str(exc)
    return None


def test_concurrent_open_of_legacy_database_migrates_once():
    """Several processes opening the same legacy database at once all succeed."""
    import multiprocessing

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "codec.db")
        _make_legacy_database(db_path)

        ctx = multiprocessing.get_context("spawn")
        workers = 6
        with ctx.Manager() as manager:
            barrier = manager.Barrier(workers)
            with ctx.Pool(workers) as pool:
                results = pool.starmap(
                    _open_checkpointer, [(db_path, barrier)] * workers, chunksize=1
                )

        assert results == [None] * workers

        loaded = RustSQLiteCheckpointer(db_path, compression="zstd").get(
            "thread1", "cp1"
        )
        assert loaded is not None
