"""Assemble the standalone viewer. MovieLens payloads stay outside Git."""

import base64
import gzip
import sys
from pathlib import Path

src, dst = map(Path, sys.argv[1:])
here = Path(__file__).parent
page = (here / "index.html").read_text()
payload = base64.b64encode(gzip.compress(src.read_bytes(), mtime=0)).decode()
assert page.count("__SNAPSHOT__") == 1
dst.write_text(page.replace("__SNAPSHOT__", payload))
