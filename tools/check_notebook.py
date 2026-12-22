"""Checks the notebook of an experiment folder in CI (.github/workflows/verify.yml). Python 3 standard library only.

  python3 -I tools/check_notebook.py pins <folder>
      Before the notebook runs: analysis.py and the first three code cells (load, reproduce, claims-check) match a
      SHA-256 pinned in tools/notebook_pins.json, no other code cell runs before them, and cell ids are unique.
      A historical analysis.py ("analysis.py:historical" in the pins) is accepted only in the folder of a plan it is
      authorised for, by the SHA-256 of the plan file; any other folder needs a current one ("analysis.py").

  python3 -I tools/check_notebook.py outputs <executed folder> <committed folder>
      After the notebook ran: the printed output (stdout) of the executed `reproduce` cell has the REPRODUCED line and
      the one of `claims-check` has the CLAIMS CHECKED line (the output, not the code), neither cell raised, and every
      figure the notebook wrote has the same pixels as the committed one.

Figures are compared by pixels (the PNG header, palette and decompressed image data), not by file bytes: the
compressed stream can differ between zlib builds on different machines while the image is the same.
"""
from __future__ import annotations

import hashlib
import json
import sys
import zlib
from pathlib import Path

PINS = Path(__file__).resolve().parent / "notebook_pins.json"
FIRST_CODE_CELLS = ("load", "reproduce", "claims-check")
# "analysis.py" in the pins: the engines a new study may use. HISTORICAL: engine sha256 -> the SHA-256 of the plan
# files it is authorised for (an empty list authorises none); the plan file of a folder is one of PLAN_FILES.
HISTORICAL = "analysis.py:historical"
PLAN_FILES = ("experiment-plan.json", "reanalysis-plan.json")
REPRODUCED = "REPRODUCED: results/analysis.json matches a fresh run of analysis.py"
CLAIMS_CHECKED = "CLAIMS CHECKED: "
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PIXEL_CHUNKS = (b"IHDR", b"PLTE", b"tRNS")


class CheckError(Exception):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def as_text(value, where: str) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return "".join(value)
    raise CheckError(f"{where}: not text")


def read_notebook(folder: Path) -> list:
    nb = json.loads((folder / "analysis.ipynb").read_text(encoding="utf-8"))
    cells = nb.get("cells") if isinstance(nb, dict) else None
    if not isinstance(cells, list) or not all(isinstance(c, dict) for c in cells):
        raise CheckError(f"{folder.name}/analysis.ipynb: no list of cells")
    ids = [c.get("id") for c in cells]
    repeated = sorted({str(i) for i in ids if ids.count(i) > 1})
    if repeated:
        raise CheckError(f"{folder.name}/analysis.ipynb: repeated cell ids {repeated}")
    return cells


def historical_engine_problem(folder: Path, got: str, historical: dict) -> str | None:
    """analysis.py is not a current engine. A historical engine is accepted only in the folder of a plan it is
    authorised for: every plan file of the folder (PLAN_FILES) has its SHA-256 in the list of that engine. A new study
    never validates with it. Returns the problem, or None when the folder is one of those."""
    if not isinstance(historical, dict) or got not in historical:
        return f"{folder.name}/analysis.py: sha256 {got} is not pinned in tools/notebook_pins.json"
    allowed = historical[got]
    plans = {name: sha256((folder / name).read_bytes()) for name in PLAN_FILES if (folder / name).is_file()}
    refused = [f"{name} sha256 {h}" for name, h in plans.items() if not isinstance(allowed, list) or h not in allowed]
    if plans and not refused:
        return None
    return (f"{folder.name}/analysis.py: sha256 {got} is a historical engine, accepted only in the folder of a plan it is "
            f"authorised for in tools/notebook_pins.json ({HISTORICAL}); "
            + (f"the plan of this folder is not one of them ({', '.join(refused)})" if refused else "this folder has no plan file")
            + ". A new study uses the current analysis.py")


def check_pins(folder: Path) -> list:
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    problems = []
    got = sha256((folder / "analysis.py").read_bytes())
    if got not in pins["analysis.py"]:
        problem = historical_engine_problem(folder, got, pins.get(HISTORICAL, {}))
        if problem is not None:
            problems.append(problem)
    code = [c for c in read_notebook(folder) if c.get("cell_type") == "code"]
    first = [c.get("id") for c in code[:len(FIRST_CODE_CELLS)]]
    if first != list(FIRST_CODE_CELLS):
        problems.append(f"{folder.name}/analysis.ipynb: the first code cells must be {list(FIRST_CODE_CELLS)}, found {first}")
        return problems
    for c in code[:len(FIRST_CODE_CELLS)]:
        got = sha256(as_text(c.get("source"), f"cell {c['id']}").encode("utf-8"))
        if got not in pins["cells"][c["id"]]:
            problems.append(f"{folder.name}/analysis.ipynb: cell {c['id']} has sha256 {got}, not a pinned one")
    return problems


def stdout_of(cells: list, cell_id: str, where: str) -> str:
    cell = next((c for c in cells if c.get("id") == cell_id), None)
    if cell is None or not isinstance(cell.get("outputs"), list):
        raise CheckError(f"{where}: no executed cell {cell_id}")
    text = []
    for o in cell["outputs"]:
        if not isinstance(o, dict):
            raise CheckError(f"{where}: cell {cell_id} has an output that is not an object")
        if o.get("output_type") == "error":
            raise CheckError(f"{where}: cell {cell_id} raised {o.get('ename')}: {o.get('evalue')}")
        if o.get("output_type") == "stream" and o.get("name") == "stdout":
            text.append(as_text(o.get("text"), f"{where}: cell {cell_id} output"))
    return "".join(text)


def pixels(path: Path) -> str:
    data = path.read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        raise CheckError(f"{path}: not a PNG")
    pos, kept, idat = len(PNG_SIGNATURE), [], []
    while True:
        if pos + 8 > len(data):
            raise CheckError(f"{path}: PNG ends before IEND")
        length = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise CheckError(f"{path}: truncated chunk")
        if kind in PIXEL_CHUNKS:
            kept.append(kind + body)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
        pos += 12 + length
    if not kept or not kept[0].startswith(b"IHDR") or not idat:
        raise CheckError(f"{path}: no IHDR or IDAT")
    try:
        image = zlib.decompress(b"".join(idat))
    except zlib.error as e:
        raise CheckError(f"{path}: image data does not decompress ({e})") from None
    return sha256(b"".join(kept) + image)


def figures(folder: Path) -> dict:
    d = folder / "figures"
    return {p.name: p for p in sorted(d.glob("*.png"))} if d.is_dir() else {}


def check_outputs(executed: Path, committed: Path) -> list:
    problems = []
    cells = read_notebook(executed)
    where = f"{committed.name}/analysis.ipynb (executed)"
    if REPRODUCED not in stdout_of(cells, "reproduce", where).splitlines():
        problems.append(f"{where}: the output of cell reproduce has no line {REPRODUCED!r}")
    if not any(line.startswith(CLAIMS_CHECKED) for line in stdout_of(cells, "claims-check", where).splitlines()):
        problems.append(f"{where}: the output of cell claims-check has no {CLAIMS_CHECKED.strip()!r} line")
    new, old = figures(executed), figures(committed)
    for name in sorted(set(new) ^ set(old)):
        problems.append(f"{committed.name}/figures/{name}: {'written by the notebook but not committed' if name in new else 'committed but not written by the notebook'}")
    for name in sorted(set(new) & set(old)):
        if pixels(new[name]) != pixels(old[name]):
            problems.append(f"{committed.name}/figures/{name}: the re-run figure has different pixels from the committed one")
    return problems


def main(argv: list) -> int:
    try:
        if len(argv) == 2 and argv[0] == "pins":
            problems = check_pins(Path(argv[1]))
        elif len(argv) == 3 and argv[0] == "outputs":
            problems = check_outputs(Path(argv[1]), Path(argv[2]))
        else:
            print("usage: check_notebook.py pins <folder> | outputs <executed folder> <committed folder>", file=sys.stderr)
            return 2
    except (CheckError, OSError, ValueError, KeyError, TypeError) as e:
        problems = [f"{type(e).__name__}: {e}"]
    for p in problems:
        print(f"error: {p}")
    if problems:
        return 1
    print(f"ok: {argv[0]} {argv[-1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
