# Keyseus

Every foreign key resolves. Your work orders still point to the wrong machines.

**Will the work order still hit the right machine?**

by [XoniAdemi](https://github.com/XoniAdemi) · Python 3.11+ · MIT

The north depot has two lathes. During a cutover, someone swaps their inventory numbers. The import passes. Every foreign key resolves. On Monday the crew gets a perfectly valid work order for the wrong lathe.

Keyseus checks the pending jobs against both inventories. It asks which physical machine each job was meant for when someone booked it.

## Catch the swap

From the repository root, run this with Python 3.11 or later.

```sh
python3 keyseus.py examples/before.csv examples/after.csv examples/jobs.csv --details
```

Expect exit 1. Job WO-41 still points at 007, which now means lathe-B. The expected lathe-A is at 008. WO-42 has the reverse problem. The job for 007 at the south depot is fine.

Run the same queue against the original inventory twice. Expect exit 0.

```sh
python3 keyseus.py examples/before.csv examples/before.csv examples/jobs.csv
```

## Before a real cutover

1. Pause dispatch or pin all three exports to a consistent cutover boundary. Take the old and proposed lookup tables, then the outstanding jobs. Include every job that could run after the switch.
2. Export each lookup as `scope,key,anchor`. Use the actual namespace the dispatcher uses, the external key on the ticket, and a stable entity ID such as a permanent asset UUID. Keep leading zeros.
3. Export the queue as `scope,job,key,expected_anchor`. Recover the last field from the booking event or a trusted historical mapping. Deriving it from the proposed inventory defeats the check.
4. Run the check in the release job before resuming dispatch. Only proceed on exit 0. Recheck after any change to inputs. Confirm the released inventory is the version checked.

```sh
umask 077
python3 keyseus.py old.csv proposed.csv pending.csv --limit 100 > audit.json
```

Two aliases may point at the same entity. Each scoped key must resolve exactly once in a snapshot. Job IDs must be unique per scope. For multi-line work orders use the line ID. Anchors represent the identity you care about, so a recycled serial number makes a poor anchor.

## Read the report

A job gets one verdict in this order.

- `baseline_mismatch` means the old lookup already disagrees with the ticket or lacks its key. Check the booking history first.
- `missing_key` means the key would stop resolving after the cutover.
- `wrong_target` means dispatch would find a different entity.
- `unchanged` means both lookups agree with the ticket.

Exit 1 means at least one job needs review. Exit 2 indicates invalid input or an I/O problem. Treat all other nonzero exits as errors. The tool never rewrites a job or pauses a queue itself.

JSON includes totals and up to 25 findings in queue order. Record 1 is the first row after the header. Set `--limit` from 0 to 10000. Check `omitted` before using the sample as a worklist. For larger investigations split the queue into disjoint batches and keep both full snapshots. With `--details`, a unique replacement key appears as `review_key` only if the old binding was sound. A person should check the proposed repair, especially if two keys traded places.

## Cost and limits

The checker streams CSV into a private temporary SQLite database. It indexes each lookup, groups candidate aliases once, then joins the queue by scope and key. Allow local space for the three inputs, indexes and SQLite working files. Use `--scratch` to choose a private parent directory and set SQLite's temporary directory separately if required. Use an encrypted disposable volume for sensitive inputs. Cleanup after a hard kill is the operator's responsibility.

The check covers pending jobs only. It cannot detect a bad anchor shared by all three sources or changes between check and dispatch. Header-only queues and snapshots are rejected to catch empty exports. This is an offline tool for trusted files.

```sh
python3 bench.py --jobs 1000000
```

The benchmark creates a million jobs plus two inventories, swaps exactly two keys, times the check and verifies both findings. Input generation is outside the timer.

The name borrows the identity puzzle from [Plutarch's ship of Theseus](https://staff.washington.edu/smcohen/320/theseus.html). Here the ship stays put and someone changes the key.

## Installation and testing

The single file `keyseus.py` runs with the Python standard library. For a command on your PATH, use a virtual environment and run the following in this directory.

```sh
python3 -m pip install .
keyseus --version
python3 -m unittest discover -s tests -v
```

CSV files must have exactly the named columns in any order. Use UTF-8, with an optional BOM. Values are case-sensitive printable strings of 1 to 512 characters without surrounding whitespace. More specific field limits above take precedence. Use controlled local exports, protect the reports and keep raw data out of source control. Run on a host with appropriate disk, memory and time limits. The program makes no network requests.
