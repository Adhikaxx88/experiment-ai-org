"""Package only the official Calendar model and tools needed for local simulation."""
import argparse
from pathlib import Path
import subprocess

REVISION = "374bc876ba008169e0dc30c1a751859d525cedc4"

def materialize(checkout, output):
    for part in ("models.py","utils.py","state.py","tools/events.py"):
        remote = "docker/packages/google_calendar/google_calendar/" + part
        dest = output/"google_calendar"/part
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes(subprocess.check_output(["git","-C",str(checkout),"show",REVISION+":"+remote]))
    (output/"LICENSE").write_bytes(subprocess.check_output(["git","-C",str(checkout),"show",REVISION+":LICENSE"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    materialize(args.checkout,args.output)
