import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

import keyseus as k

ROOT = Path(__file__).resolve().parents[1]


class CutoverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.args = k.arguments().parse_args([str(self.folder/n) for n in ["b", "a", "q"]])

    def run_check(self, after, before="s,001,x", queue="s,j,001,x"):
        for name, content in [("b", before), ("a", after), ("q", queue)]:
            head = "scope,job,key,expected_anchor" if name == "q" else "scope,key,anchor"
            (self.folder/name).write_text(head + "\n" + content, encoding="utf-8")
        return k.run(self.args)

    def test_identical(self):
        self.assertEqual(self.run_check("s,001,x")[1], 0)

    def test_leading_zero_and_scope(self):
        self.args.details = True
        result, code = self.run_check("s,1,x\nother,001,x")
        self.assertEqual(code, 1)
        self.assertEqual(result["findings"][0]["review_key"], "1")
        self.assertEqual(result["counts"], {"missing_key": 1})

    def test_aliases(self):
        self.args.details = True
        result, _ = self.run_check("s,001,z\ns,2,x\ns,3,x")
        item = result["findings"][0]
        self.assertNotIn("review_key", item)
        self.assertEqual(item["candidate_keys_for_anchor"], 2)

    def test_stale_queue(self):
        self.args.details = True
        result, code = self.run_check("s,001,x", before="s,001,z")
        self.assertEqual(code, 1)
        self.assertEqual(result["counts"], {"baseline_mismatch": 1})
        self.assertNotIn("review_key", result["findings"][0])

    def test_no_sampling_of_counts(self):
        self.args.limit = 0
        data, code = self.run_check("s,001,z")
        self.assertEqual((data["omitted"], code), (1,1))
        self.assertEqual(data["findings"], [])

    def test_invalid_inputs(self):
        for bad in ("", "s,001,x\ns,001,z", "s,001, ", "s,001,x,", "s,001,\x00"):
            with self.assertRaises(k.Invalid):
                self.run_check(bad)
        for queue in ("", "s,j,001,x\ns,j,002,x"):
            with self.assertRaises(k.Invalid):
                self.run_check("s,001,x", queue=queue)

    def test_cli_example(self):
        cmd = [sys.executable, "keyseus.py", "examples/before.csv",
               "examples/after.csv", "examples/jobs.csv"]
        result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("lathe", result.stdout)
        self.assertEqual(json.loads(result.stdout)["held"], 2)

    def test_seeded_permutations(self):
        rng = random.Random(7)
        for n in range(1, 30):
            order = list(range(n))
            rng.shuffle(order)
            result, _ = self.run_check(
                "\n".join(f"s,{i},x{j}" for i, j in enumerate(order)),
                "\n".join(f"s,{i},x{i}" for i in range(n)),
                "\n".join(f"s,j{i},{i},x{i}" for i in range(n)))
            self.assertEqual(result["held"], sum(i != j for i,j in enumerate(order)))

    def test_error_redaction(self):
        path = self.folder/"bad"
        path.write_text("scope,key,anchor\ns,12,SECRET\ns,12,SECRET\n")
        result = subprocess.run([sys.executable, str(ROOT/"keyseus.py"), *[str(path)]*3],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertNotIn("SECRET", result.stderr)
