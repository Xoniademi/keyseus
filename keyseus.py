"""Check whether pending work would still hit the intended entity after a cutover."""
import argparse
import csv
import json
import sqlite3
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path


class Invalid(ValueError):
    """Only static messages and record numbers should enter logs."""


def rows(path, schema):
    """Strict, order-independent column contract. Records start at one."""
    fields = schema.split()
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if sorted(header) != sorted(fields):
            raise Invalid("expected exactly these columns: " + ", ".join(fields))
        indices = [header.index(name) for name in fields]
        for number, row in enumerate(reader, 1):
            if len(row) != len(fields) or any(
                not value or value.strip() != value or len(value) > 512
                or not value.isprintable() for value in row
            ):
                raise Invalid(f"invalid {fields[-1]} input at record {number}")
            yield number, tuple(row[i] for i in indices)


def arguments():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("queue")
    p.add_argument("--details", action="store_true", help="include sensitive IDs")
    p.add_argument("--limit", type=int, default=25, help="sample findings, 0 to 10000")
    p.add_argument("--scratch", help="private parent directory for temporary database")
    return p


def snapshot(db, table, path):
    # Only internal constants enter SQL identifiers.
    db.execute(f"""CREATE TABLE {table} (
        scope TEXT, slot TEXT, anchor TEXT,
        PRIMARY KEY (scope, slot)
    ) WITHOUT ROWID""")
    total = 0
    for total, values in rows(path, "scope key anchor"):
        try:
            db.execute(f"INSERT INTO {table} VALUES (?,?,?)", values)
        except sqlite3.IntegrityError:
            raise Invalid(f"duplicate scoped key in {table} at record {total}") from None
    if not total:
        raise Invalid(f"empty {table} snapshot")
    return total


def check(db, args):
    sizes = {t: snapshot(db, t, path) for t, path in
             [("prior", args.before), ("candidate", args.after)]}
    db.executescript("""
        CREATE INDEX reverse_idx ON candidate(scope, anchor);
        CREATE TABLE moves AS
            SELECT scope, anchor, COUNT(*) AS n, MIN(slot) AS dest
            FROM candidate GROUP BY scope, anchor;
        CREATE UNIQUE INDEX moves_idx ON moves(scope, anchor);
        CREATE TABLE pending (
            rownum INTEGER PRIMARY KEY, scope TEXT, job TEXT, slot TEXT,
            expected TEXT, UNIQUE(scope, job)
        );
    """)
    count = 0
    for count, values in rows(args.queue, "scope job key expected_anchor"):
        try:
            db.execute("INSERT INTO pending VALUES (?,?,?,?,?)", (count, *values))
        except sqlite3.IntegrityError:
            raise Invalid(f"duplicate scoped job at record {count}") from None
    if not count:
        raise Invalid("empty job queue")
    query = """
        SELECT p.rownum, p.scope, p.job, p.slot, p.expected, b.anchor, a.anchor,
               COALESCE(m.n, 0), m.dest
        FROM pending p
        LEFT JOIN prior b ON b.scope=p.scope AND b.slot=p.slot
        LEFT JOIN candidate a ON a.scope=p.scope AND a.slot=p.slot
        LEFT JOIN moves m ON m.scope=p.scope AND m.anchor=p.expected
        ORDER BY p.rownum
    """
    verdicts, sample = Counter(), []
    for row, scope, job, key, expected, old, new, hits, dest in db.execute(query):
        if old != expected:
            status = "baseline_mismatch"
        elif new is None:
            status = "missing_key"
        elif new != expected:
            status = "wrong_target"
        else:
            status = "unchanged"
        verdicts[status] += 1
        if status == "unchanged" or len(sample) >= args.limit:
            continue
        item = dict(record=row, finding=status, candidate_keys_for_anchor=hits)
        if args.details:
            item.update(scope=scope, job=job, key=key, expected=expected,
                        before=old, after=new)
            if hits == 1 and old == expected:
                item["review_key"] = dest
        sample.append(item)
    held = count - verdicts["unchanged"]
    return dict(schema=1, rows=sizes, jobs=count, held=held, counts=verdicts,
                findings=sample, omitted=held-len(sample)), int(bool(held))


def run(args):
    if not 0 <= args.limit <= 10000:
        raise Invalid("limit must be between 0 and 10000")
    with tempfile.TemporaryDirectory(dir=args.scratch) as folder:
        with closing(sqlite3.connect(Path(folder) / "check.db")) as db:
            return check(db, args)


def main():
    parser = arguments()
    parser.add_argument("--version", action="version", version="%(prog)s 1.0.0")
    args = parser.parse_args()
    try:
        report, status = run(args)
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False), flush=True)
        return status
    except Invalid as error:
        parser.error(str(error))
    except (OSError, csv.Error, ValueError, sqlite3.Error, OverflowError, RecursionError):
        parser.error("invalid or inaccessible input, database or output stream")


if __name__ == "__main__":
    raise SystemExit(main())
