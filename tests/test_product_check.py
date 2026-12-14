import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest


class ProductCheckTest(unittest.TestCase):
    def test_independent_halves_and_dependency_closure(self):
        def check(data, limit):
            rows = []
            for task,units,deps in data:
                content = json.dumps({"units":units})
                rows.append(dict(task=task,dependencies=deps,content=content,
                    sha256=hashlib.sha256(content.encode()).hexdigest()))
            request = dict(rows=rows,profile=dict(rule="sum-v1",field="units",limit=limit))
            path = Path(__file__).resolve().parents[1]/"worker/release/batch_check.py"
            actual = subprocess.check_output([sys.executable,"-I","-S","-B",str(path)],
                input=json.dumps(request).encode(),timeout=6)
            return json.loads(actual)
        report = check([("a",4,[]),("b",4,[]),("c",4,[]),("d",4,[])],10)
        self.assertEqual(report["attempts"],[
            {"tasks":["a","b","c","d"],"passed":False},
            {"tasks":["a","b"],"passed":True},{"tasks":["c","d"],"passed":True}])
        self.assertEqual(report["excluded"],{})
        self.assertEqual(report["unresolved"],[["a","b","c","d"]])
        report = check([("a",11,[]),("b",2,["a"]),("c",3,[]),("d",4,["c"])],10)
        self.assertEqual(report["excluded"],{"a":"profile_violation","b":"excluded_dependency"})
        for attempt in report["attempts"]:
            for child,parent in (("b","a"),("d","c")):
                if child in attempt["tasks"]:
                    self.assertIn(parent,attempt["tasks"])
