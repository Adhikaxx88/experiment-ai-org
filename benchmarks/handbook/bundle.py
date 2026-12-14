"""Read pinned Surge task files without mounting the evaluator bundle in a worker."""
from contextlib import contextmanager
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile

REVISION = "374bc876ba008169e0dc30c1a751859d525cedc4"
PUBLIC_HR = "hr_crestwood_university_79786c46"
SERVICES = {"google_calendar":"calendar_data.json","google_mail":"inbox.json","jira":"jira_state.json","slack":"slack.json"}


def snapshot(checkout, task, revision=REVISION):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+",task) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("invalid pinned task identity")
    prefix = "tasks/" + task + "/"
    listing = subprocess.check_output(["git","-C",str(checkout),"ls-tree","-rz",revision,"--",prefix])
    files = {}
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        header, name = entry.split(b"\t",1)
        mode, kind, blob = header.split()
        path = PurePosixPath(name.decode().removeprefix(prefix))
        if mode not in (b"100644",b"100755") or kind != b"blob" or path.is_absolute() or ".." in path.parts:
            raise ValueError("unsupported task entry")
        files[str(path)] = blob.decode()
    if not {"instruction.md","tests/rubrics.json","tests/sop_verifier.py"} <= files.keys():
        raise ValueError("native task and verifier missing")
    return files


def read(checkout, files, path):
    return subprocess.check_output(["git","-C",str(checkout),"cat-file","blob",files[path]])


def initial(checkout, files):
    output = {}
    for service, name in SERVICES.items():
        path = f"environment/initial_external_services/{service}/{name}"
        if path in files:
            output[service] = json.loads(read(checkout,files,path))
    return output


class SOPText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script","style"):
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in ("script","style"):
            self.hidden -= 1

    def handle_data(self, text):
        if not self.hidden and text.strip():
            self.parts.append(text.strip())


def sop(checkout, files, filename):
    name = "environment/initial_workspace/" + filename
    if Path(filename).name != filename or name not in files:
        raise ValueError("SOP must be a listed workspace document")
    raw = read(checkout,files,name)
    if filename.lower().endswith(".html"):
        parser = SOPText()
        parser.feed(raw.decode())
        text = "\n".join(parser.parts)
    elif filename.lower().endswith(".pdf"):
        import io
        import pdfplumber
        with pdfplumber.open(io.BytesIO(raw)) as doc:
            text = "\n".join(page.extract_text() or "" for page in doc.pages)
    else:
        raise ValueError("unsupported SOP format")
    if not text.strip():
        raise ValueError("empty SOP")
    return text, hashlib.sha256(raw).hexdigest()


@contextmanager
def verification_workspace(checkout, files, final_state):
    """The operator mounts this materialized workspace only inside the private verifier."""
    with tempfile.TemporaryDirectory(prefix="nusa-handbook-") as directory:
        root = Path(directory)
        for path in files:
            if path.startswith("environment/initial_workspace/"):
                dest = root / "workdir" / path.removeprefix("environment/initial_workspace/")
            elif path.startswith("environment/initial_external_services/"):
                dest = root / "initial_data" / path.removeprefix("environment/initial_external_services/")
            elif path.startswith("tests/"):
                dest = root / path
            else:
                continue
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(read(checkout,files,path))
        (root/"data").mkdir()
        (root/"out").mkdir()
        for service,state in final_state.items():
            if service not in SERVICES:
                raise ValueError("unsupported service")
            folder = root/"data"/service
            folder.mkdir()
            (folder/"final.json").write_text(json.dumps(state))
        yield root
