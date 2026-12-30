"""Generate a swap in an otherwise identical key set, then time the check."""
import argparse
import csv
import json
import tempfile
from pathlib import Path
from time import perf_counter

import keyseus


def benchmark(n):
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        for name in ("before", "after", "queue"):
            with (base / name).open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                if name == "queue":
                    writer.writerow(["scope", "job", "key", "expected_anchor"])
                    writer.writerows(("shop", i, i, f"x{i}") for i in range(n))
                else:
                    writer.writerow(["scope", "key", "anchor"])
                    for i in range(n):
                        j = 1-i if name == "after" and i < 2 else i
                        writer.writerow(["shop", i, f"x{j}"])
        args = keyseus.arguments().parse_args([str(base / f) for f in ("before", "after", "queue")])
        start = perf_counter()
        report, code = keyseus.run(args)
        elapsed = perf_counter()-start
        if code != 1 or report["held"] != 2 or report["counts"]["wrong_target"] != 2:
            raise RuntimeError("unexpected result")
        print(json.dumps(dict(seconds=round(elapsed, 3), jobs=n, held=report["held"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=100_000)
    args = parser.parse_args()
    if args.jobs < 2:
        parser.error("at least two jobs required")
    benchmark(args.jobs)
