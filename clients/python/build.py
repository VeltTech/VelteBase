"""Build the wheel people install: clients/dist/velte_client-<version>-py3-none-any.whl.
Run: python build.py   (standard library only; the result is the same each time)"""

import base64
import hashlib
import re
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSION = re.search(r'^VERSION = "([^"]+)"', (HERE / "velte_client/_http.py").read_text(), re.M).group(1)
NAME = "velte_client-" + VERSION
INFO = NAME + ".dist-info/"

files = {
    "velte_client/" + path.name: path.read_bytes().replace(b"\r\n", b"\n")
    for path in sorted((HERE / "velte_client").iterdir())
    if path.suffix == ".py" or path.name == "py.typed"
}
files[INFO + "METADATA"] = (
    "Metadata-Version: 2.1\n"
    "Name: velte-client\n"
    "Version: %s\n"
    "Summary: The client for Python applications that use a Velte project.\n"
    "Requires-Python: >=3.9\n"
    "Description-Content-Type: text/markdown\n"
    "\n" % VERSION
).encode() + (HERE / "README.md").read_bytes().replace(b"\r\n", b"\n")
files[INFO + "WHEEL"] = (
    b"Wheel-Version: 1.0\nGenerator: velte-client-build\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
)
files[INFO + "top_level.txt"] = b"velte_client\n"


def digest(data):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


record = "".join("%s,%s,%d\n" % (name, digest(data), len(data)) for name, data in files.items())
files[INFO + "RECORD"] = (record + INFO + "RECORD,,\n").encode()

out = HERE.parent / "dist" / (NAME + "-py3-none-any.whl")
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as wheel:
    for name, data in files.items():
        entry = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
        entry.compress_type = zipfile.ZIP_DEFLATED
        entry.external_attr = 0o644 << 16
        wheel.writestr(entry, data)
print(out.name, out.stat().st_size, "bytes")
