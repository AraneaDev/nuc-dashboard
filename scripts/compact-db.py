#!/usr/bin/env python3
"""
Shrink the dashboard database.

Older versions saved crypto, FX and weather values every couple of seconds even
though they change every few minutes. This backs the database up, drops the
repeats (keeping every change and at least one row an hour), and compacts the
file. Stop the dashboard first.

    scripts/compact-db.py [path to dashboard.db]
"""
import os
import sqlite3
import sys
import time

TABLES = {
    # table: (what a series is, the values that must differ)
    'crypto_prices': ('coin_name', ('price', 'change_24h', 'market_cap')),
    'fx_rates': ('pair', ('rate',)),
    'weather_snapshots': ("''", ('current_temp', 'weather_code', 'humidity', 'forecast_json')),
}


def size(path):
    """Megabytes, with what still waits in the write-ahead log."""
    return sum(os.path.getsize(path + s) for s in ('', '-wal') if os.path.exists(path + s)) / 1e6


def back_up(conn, backup):
    """A copy beside it, and the end of it all when that isn't sound."""
    print(f"Backing up to {backup}", flush=True)
    copy = sqlite3.connect(backup)
    conn.backup(copy)
    ok = copy.execute("PRAGMA integrity_check").fetchone()[0]
    for table in TABLES:
        a, b = (c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for c in (conn, copy))
        if a != b:
            ok = f"{table} has {b} rows, expected {a}"
    copy.close()
    if ok != 'ok':
        sys.exit(f"The backup is not sound ({ok}). Nothing was changed.")


def thin_out(conn, table, key, values):
    """Keep only the rows that say something new."""
    total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    # Keep a row when its values changed or a new hour began
    last, keep = {}, []
    for row_id, series, hour, *seen in conn.execute(
            f"SELECT id, {key}, substr(timestamp, 1, 13), {', '.join(values)} FROM {table} ORDER BY id"):
        if last.get(series) != (hour, seen):
            last[series] = (hour, seen)
            keep.append((row_id,))
    # Almost every row goes, so set the keepers aside, empty the table and put
    # them back; deleting row by row would rewrite the indexes millions of times
    conn.execute("CREATE TEMP TABLE keep (id INTEGER PRIMARY KEY)")
    conn.executemany("INSERT INTO keep VALUES (?)", keep)
    conn.execute(f"CREATE TEMP TABLE kept AS SELECT * FROM {table} WHERE id IN (SELECT id FROM keep)")
    conn.execute(f"DELETE FROM {table}")
    conn.execute(f"INSERT INTO {table} SELECT * FROM kept ORDER BY id")
    kept = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    conn.execute("DROP TABLE keep")
    conn.execute("DROP TABLE kept")
    print(f"{table}: kept {kept:,} of {total:,} rows", flush=True)


def main():
    """Back up, thin out and shrink the database named on the command line, or the dashboard's own."""
    path = os.path.abspath(sys.argv[1] if len(sys.argv) > 1
                           else os.path.join(os.path.expanduser(os.environ.get("NUCDASH_HOME") or "~/.nuc-dashboard"), "dashboard.db"))
    if not os.path.exists(path):
        sys.exit(f"No database at {path}")
    before = size(path)
    folder = os.path.join(os.path.dirname(path), "backups")
    os.makedirs(folder, exist_ok=True)
    backup = os.path.join(folder, time.strftime("dashboard_%Y%m%d_%H%M%S.db"))

    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    # Taking the exclusive lock proves nothing else is using the file
    conn.execute("PRAGMA locking_mode=EXCLUSIVE")
    try:
        conn.execute("BEGIN EXCLUSIVE")
        conn.execute("COMMIT")
    except sqlite3.OperationalError:
        sys.exit("The database is in use. Stop the dashboard first.")

    back_up(conn, backup)
    conn.execute("BEGIN IMMEDIATE")
    for table, (key, values) in TABLES.items():
        thin_out(conn, table, key, values)
    conn.execute("COMMIT")
    conn.execute("VACUUM")
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
    conn.close()
    print(f"Integrity: {ok}. {before:,.0f} MB is now {size(path):,.0f} MB")
    if ok != 'ok':
        sys.exit(f"Restore the backup: {backup}")


if __name__ == "__main__":
    main()
