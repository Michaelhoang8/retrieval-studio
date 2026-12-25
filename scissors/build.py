"""Pack the page into one file that opens anywhere. python -m scissors.build"""

import base64
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONTS = ("Alfa", "Bungee", "Shrikhand", "Limelight", "Courier", "Bricolage")


def page():
    def read(name):
        return (HERE / name).read_text(encoding="utf-8")

    out = read("page/source.html")
    parts = {f"@@{f}@@": base64.b64encode((HERE / f"page/{f}.woff2").read_bytes()).decode() for f in FONTS}
    parts["@@RESULTS@@"] = read("results.json").strip()
    parts["@@EXAMPLES@@"] = read("examples.json").strip().replace("<", "\\u003c")
    parts["@@CODE@@"] = re.sub(r"^export ", "", read("pick.js") + read("page/page.js"), flags=re.M)
    for key, value in parts.items():
        out = out.replace(key, value)
    return out


if __name__ == "__main__":
    (HERE / "index.html").write_text(page(), encoding="utf-8", newline="\n")
