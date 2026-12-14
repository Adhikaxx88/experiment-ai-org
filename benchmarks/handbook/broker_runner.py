"""Trusted, isolated process invoked only after office action authorization."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,sys.argv[1])
from benchmarks.handbook.office_pack import transition

request = json.load(sys.stdin)
state, result = transition(request["state"],request["tool"],request["arguments"],request["allowed_reads"])
print(json.dumps({"state":state,"result":result},allow_nan=False))
