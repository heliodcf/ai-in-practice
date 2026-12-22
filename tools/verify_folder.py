"""Verify one experiment folder of this repository against its manifest.

Usage (from the repository root):

    python3 -I tools/verify_folder.py NNN-slug

Checks, with the Python standard library only:

1. the folder name is ``NNN-slug`` and every file in the folder is on the fixed list of allowed paths
   (no symbolic links, no other file types);
2. ``manifest.json`` is canonical: ``{"schema", "folder", "files"}`` in that order, files sorted by the UTF-8 bytes
   of their path, each ``{"path", "sha256", "bytes"}``, JSON indented by two spaces, one trailing newline;
3. every file has the SHA-256 and byte count that ``manifest.json`` declares, with no file missing and none extra;
4. in an experiment folder, the record is consistent with the files:
   - ``results/limitations.json`` lists the nine categories of limitations, each once, and names the main one;
     ``preregistration.json`` says which limitations file the folder publishes and its SHA-256, and when a results
     gate recorded the SHA-256 of a declaration made before it, that exact declaration is in the folder
     (``results/limitations-declared.json``);
   - a historical classification of the analyses is never published without the current methodological assessment
     (both fields of ``preregistration.json``, the same analyses in both, and the README shows the assessment);
   - ``analysis-history.json``, when present, matches the analysis files it lists (SHA-256, engine, inputs,
     validation), has exactly one reference analysis, never lists a blocked analysis as valid, compares each valid
     analysis with the next valid one of the same data (no comparison left out), and lists every value that changed
     between the two files, with the values of the two files;
   - ``public_export`` in ``preregistration.json``, when present, lists the files of this folder that are public
     exports of the stored files (internal labels and internal file references replaced by public ones, field by
     field). Three hashes are recorded for each of them and they are not the same thing. **Verification of the public
     file**: ``exported_sha256`` is the hash of the file in this folder, and it is checked here against the file (and
     it is the hash in ``manifest.json`` and in ``artifact_origins``). **Historical provenance**: ``original_sha256``
     (and ``historical_classification.analysis_sha256`` and ``results_gate.analysis_sha256``, which are the same hash
     for ``results/analysis.json``) is the hash of the file as it was stored before the export; the stored original is not published, so this hash is
     declared, checked only for its form and for consistency inside the record, and never compared with a file of
     the folder. **Proof that only the listed fields changed**: ``masked_sha256`` is the hash of the file with every
     text value at the listed JSON paths replaced by a fixed token; the stored original and the public file give
     the same value, and it is recomputed here from the public file. Only the fields of the fixed export rules
     (``EXPORT_RULES``) can be declared as mapped, and the count, the values and the form of the public values are
     checked against the public file. This is consistency inside the folder; the anchor against a joint change of
     file and record is the git history of the public repository. ``public_export.not_mapped`` lists the narrow exceptions (lines of the engine, fixed by the hash of
     the file and of each line), and they are checked against the file;
   - ``collect.py``, when present, is the entry point of the collection: ``run_py_sha256`` in
     ``preregistration.json`` is the SHA-256 of ``run.py`` in the folder (what ``collect.py`` checks before running
     it), and the README has the section that says to start the collection from ``collect.py``;
5. the study conclusion that the folder publishes is the copy of ``results/analysis.json``:
   - ``study_conclusion`` in ``results/claims.json`` has the ``study_decision.outcome`` of the analysis (``met``,
     ``not_met``, ``inconclusive``, or null when the analysis records no decision), the SHA-256 of that analysis file
     and the analyses above the exclusion limit of the plan with the clauses they make inconclusive, and nothing else;
     for each of those analyses, ``limit_numerator`` is the number of planned pairs counted against the limit and
     ``numerator_parts``, when the analysis records it, says how many of them were excluded, how many were kept with
     an invalid answer counted as wrong and how many were kept without a value of the measure;
   - ``README.md`` opens with exactly one study decision line, the one of that outcome, and its ``Study conclusion``
     section says whether the exclusion limit was exceeded and lists each analysis above it with those clauses;
     outside those generated lines the README never says "study decision" or "study conclusion", whatever the
     Markdown marks, the spaces or the look-alike letters;
   - a ``met`` conclusion in which not every clause of the decision rule was met (rule ``any``: one clause met decides)
     says so: ``study_conclusion.clauses`` lists the clauses met, the clauses that could not be evaluated (with the
     reason and, above the exclusion limit, the count) and the clauses not met; the study decision line names the rule
     and how many clauses were left out, and the section repeats the list; a claim read from an analysis above the
     exclusion limit carries ``valid_for_decision`` false;
   - so ``inconclusive`` or ``not_met`` published as ``met``, in the field or in the README, fails the folder;
   - an analysis file that contradicts itself fails the folder: ``met`` with an analysis above the exclusion limit
     that affects a clause (unless ``combine`` is ``any`` and another clause, not affected, is met), an analysis of
     the current track that is not blocked and records no ``study_decision``, or a key that appears twice in
     ``results/analysis.json`` or ``results/claims.json``;
   - a folder published before this field existed (``results/claims.json`` without ``study_conclusion``) passes only
     when ``results/analysis.json`` records no outcome, and then its README carries no study decision line.

Prints one line per problem and exits 1, or one ``OK`` line and exits 0. The notebook is re-executed by the
``verify`` workflow (``.github/workflows/verify.yml``), not by this script.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path

MANIFEST = "manifest.json"
MANIFEST_SCHEMA = "ai-in-practice.manifest/1"

# The fixed list of allowed paths. It must stay identical to the list used to build each folder; a test compares the two.
FOLDER_PATTERN = r"^(?=.{7,65}$)[0-9]{3}-[a-z0-9]+(?:-[a-z0-9]+)*$"
EXPERIMENT_FILES = (
    "README.md",
    "experiment-plan.json",
    "preregistration.json",
    "spec.public.json",
    "run.py",
    "analysis.py",
    "analysis.ipynb",
    "requirements.txt",
    "manifest.json",
    "data/README.md",
    "results/observations.csv",
    "results/run_manifest.json",
    "results/analysis.json",
    "results/claims.json",
    "results/limitations.json",
    "results/preregistered.json",
)
# Imported (earlier) experiments: no pre-registration; the analysis plan written after the data is reanalysis-plan.json.
IMPORT_FILES = (
    "README.md",
    "reanalysis-plan.json",
    "spec.public.json",
    "run.py",
    "analysis.py",
    "analysis.ipynb",
    "requirements.txt",
    "manifest.json",
    "data/README.md",
    "results/observations.csv",
    "results/run_manifest.json",
    "results/analysis.json",
    "results/claims.json",
    "results/limitations.json",
    "results/preregistered.json",
)
OPTIONAL_FILES = (
    "data/ACQUIRE.md",
    "data/LICENSE.md",
    "legacy_plans.json",
    "results/limitations-declared.json",
    "analysis-history.json",
    "collect.py",
)
FIGURE_PATTERN = r"^figures/[a-z0-9][a-z0-9-]{0,60}\.png$"
LEGACY_PATTERN = r"^legacy/[a-z0-9_]{1,40}\.py$"
# Earlier analyses of the same study, published as they were recorded (experiment folders only).
HISTORY_PATTERN = r"^analysis/history/([a-z0-9][a-z0-9-]{0,40})/analysis\.json$"

PREREGISTRATION = "preregistration.json"
ANALYSIS = "results/analysis.json"
LIMITATIONS = "results/limitations.json"
LIMITATIONS_DECLARED = "results/limitations-declared.json"
HISTORY = "analysis-history.json"
HISTORY_SCHEMA = "ai-in-practice.analysis-history/1"
LIMITATION_CATEGORIES = (
    "sample",
    "dependence_ceiling_floor",
    "contamination",
    "prompt_sensitivity",
    "api_variability",
    "failures_exclusions",
    "generalization",
    "uncertainty_multiplicity",
    "ground_truth",
)
HISTORY_ROLES = ("aborted", "superseded", "historical_reference", "current_reanalysis")
CLASSIFICATION_HEADING = "## Historical classification and current methodological assessment"
ASSESSMENT_NOTICE = "> **Current methodological assessment: "
HISTORY_HEADING = "## Statistical correction and analysis history"
EXPORT_SCHEMA = "ai-in-practice.public-export/1"
EXPORT_HEADING = "## Public export and provenance"
EXPORT_PROVENANCES = ("public_export_of_stored_artifact", "generated_at_publication")
# Files the public export never maps: the plan, the engine and the collector are published byte for byte.
NEVER_EXPORTED = ("experiment-plan.json", "analysis.py", "run.py")
COLLECT = "collect.py"
COLLECTOR = "run.py"
COLLECTION_HEADING = "## Rerunning the collection"
CLAIMS = "results/claims.json"
CONCLUSION_SCHEMA = "ai-in-practice.study-conclusion/1"
OUTCOMES = ("met", "not_met", "inconclusive")
OUTCOME_LABELS = {"met": "met", "not_met": "not met", "inconclusive": "inconclusive", None: "none declared"}
CONCLUSION_HEADING = "## Study conclusion"
EXCLUSION_LINE = "**Exclusion limit of the plan exceeded:"
# The parts of the numerator of the exclusion limit (``exclusion_limit.numerator_parts`` of the analysis): each pair once.
LIMIT_PARTS = ("excluded_by_status", "invalid_counted_as_wrong", "missing_measure_only")
# The two reasons the analysis engine writes with a null outcome: a historical plan, which declares no rule, and a plan
# of the current track without a confirmatory analysis.
REASON_LEGACY = "not_declared_legacy"
REASON_NO_CONFIRMATORY = "no_confirmatory_analysis"

# Reserved words: "study decision" and "study conclusion" appear only in the lines written by code (the line that opens
# the README, the sentence that points to the section, and the heading of the section). Each line is reduced before
# the search (_reduced), so that Markdown or HTML marks, any kind of space, a hyphen, an invisible character or a
# look-alike letter do not hide them: a character outside ASCII that is left stands for any letter of the two words and
# for the space between them (_WILD). ``study_decision``, the name of the field, is not the words: no space is left.
_WILD = "\x01"


def _wild(word: str) -> str:
    return "".join(f"[{c}{_WILD}]" for c in word)


_RESERVED = re.compile(f"{_wild('study')}(?:['{_WILD}]?s)?[ {_WILD}]+(?:{_wild('decision')}|{_wild('conclusion')})")
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_LINK_TARGET = re.compile(r"\]\([^()]*\)")
_ENTITY = re.compile(r"&#?[0-9A-Za-z]{1,31};")
_MARKS = re.compile(r"[*_`~\\#>\[\]()|\"]")

_KEYS = ["schema", "folder", "files"]
_ITEM_KEYS = ["path", "sha256", "bytes"]
_SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)


def _matches(pattern: str, text: str) -> bool:
    # fullmatch: a trailing newline never passes for the end of the name (re's `$` alone would accept it)
    return re.fullmatch(pattern, text, re.ASCII) is not None


def _shown(path: str) -> str:
    """The path as printed: JSON-escaped, so a newline or control character in a name cannot forge an output line."""
    return json.dumps(path, ensure_ascii=True)[1:-1][:200]


def folder_kind(paths: set[str]) -> str:
    """``import`` when the folder has ``reanalysis-plan.json`` and no ``experiment-plan.json``; else ``experiment``."""
    return "import" if "reanalysis-plan.json" in paths and "experiment-plan.json" not in paths else "experiment"


def required_files(kind: str) -> tuple[str, ...]:
    return IMPORT_FILES if kind == "import" else EXPERIMENT_FILES


def is_allowed(path: str, kind: str) -> bool:
    """True when ``path`` is on the fixed list for this kind of folder."""
    return (path in required_files(kind) or path in OPTIONAL_FILES or _matches(FIGURE_PATTERN, path)
            or (kind == "experiment" and _matches(HISTORY_PATTERN, path))
            or (kind == "import" and _matches(LEGACY_PATTERN, path)))


def canonical_manifest(folder: str, files: dict[str, bytes]) -> bytes:
    """The exact bytes of the canonical ``manifest.json`` for these files (``manifest.json`` itself left out)."""
    items = [{"path": p, "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
             for p, b in sorted(files.items(), key=lambda kv: kv[0].encode("utf-8")) if p != MANIFEST]
    text = json.dumps({"schema": MANIFEST_SCHEMA, "folder": folder, "files": items}, indent=2, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def _read_files(root: Path, problems: list[str]) -> dict[str, bytes]:
    """Every regular file under ``root`` by its relative POSIX path. Symbolic links and other types are problems."""
    files: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in sorted(dirnames + filenames):
            full = base / name
            rel = full.relative_to(root).as_posix()
            mode = os.lstat(full).st_mode
            if stat.S_ISLNK(mode):
                problems.append(f"{_shown(rel)}: symbolic links are not allowed")
            elif stat.S_ISREG(mode):
                files[rel] = full.read_bytes()
            elif not stat.S_ISDIR(mode):
                problems.append(f"{_shown(rel)}: not a regular file")
        dirnames[:] = [d for d in dirnames if not os.path.islink(base / d)]
    return files


class _Duplicate(ValueError):
    """A JSON object that says the same key twice."""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise _Duplicate(key)
        out[key] = value
    return out


def _loads(raw: bytes, strict: bool = False) -> object:
    """The JSON value in ``raw``. Not UTF-8, not JSON or nested too deep to read raises ValueError (or its subclass
    UnicodeDecodeError); with ``strict``, so does an object that says a key twice (_Duplicate)."""
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates if strict else None)
    except (RecursionError, MemoryError):
        raise ValueError("nested too deep") from None


def _too_deep(raw: bytes) -> bool:
    try:
        json.loads(raw.decode("utf-8"))
    except (RecursionError, MemoryError):
        return True
    except ValueError:
        return False
    return False


def _duplicate_key(files: dict[str, bytes], path: str) -> str | None:
    """The first key that an object of the JSON file ``path`` says twice, or None (also when the file is not JSON)."""
    raw = files.get(path)
    if raw is None:
        return None
    try:
        _loads(raw, strict=True)
    except _Duplicate as error:
        return str(error.args[0])
    except ValueError:
        return None
    return None


def _manifest_problems(raw: bytes, folder: str) -> tuple[list[str], dict[str, dict] | None]:
    """Structure of manifest.json. Returns problems and the declared files by path (None when unreadable)."""
    try:
        m = _loads(raw)
    except (UnicodeDecodeError, ValueError):
        return [f"{MANIFEST}: not valid UTF-8 JSON"], None
    if not isinstance(m, dict):
        return [f"{MANIFEST}: must be a JSON object"], None
    out: list[str] = []
    if list(m.keys()) != _KEYS:
        out.append(f"{MANIFEST}: not canonical (keys must be exactly schema, folder, files, in this order)")
    if m.get("schema") != MANIFEST_SCHEMA:
        out.append(f"{MANIFEST}: schema must be {MANIFEST_SCHEMA}")
    if m.get("folder") != folder:
        out.append(f"{MANIFEST}: folder must be the folder name, {folder}")
    entries = m.get("files")
    if not isinstance(entries, list):
        return [*out, f"{MANIFEST}: files must be a list"], None
    declared: dict[str, dict] = {}
    for i, f in enumerate(entries):
        if not isinstance(f, dict) or not isinstance(f.get("path"), str):
            out.append(f"{MANIFEST}: files[{i}] must be an object with a path")
            continue
        p = f["path"]
        if list(f.keys()) != _ITEM_KEYS:
            out.append(f"{MANIFEST}: not canonical ({_shown(p)} must have exactly path, sha256, bytes, in this order)")
        if p == MANIFEST or p in declared:
            out.append(f"{MANIFEST}: {_shown(p)} listed twice or lists the manifest itself")
            continue
        if not isinstance(f.get("sha256"), str) or not _SHA256.fullmatch(f["sha256"]):
            out.append(f"{MANIFEST}: {_shown(p)} sha256 must be 64 lowercase hex characters")
        if type(f.get("bytes")) is not int or f["bytes"] < 0:
            out.append(f"{MANIFEST}: {_shown(p)} bytes must be an integer >= 0")
        declared[p] = f
    paths = [p.encode("utf-8") for p in declared]
    if paths != sorted(paths):
        out.append(f"{MANIFEST}: not canonical (files must be sorted by the UTF-8 bytes of the path)")
    return out, declared


def _json_object(files: dict[str, bytes], path: str) -> dict | None:
    """The JSON object in ``path``, or None when the file is missing, is not UTF-8 JSON or is not an object."""
    raw = files.get(path)
    if raw is None:
        return None
    try:
        value = _loads(raw)
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _limitations_problems(files: dict[str, bytes], path: str) -> list[str]:
    """A limitations file lists the nine categories, each once, and names one of them as the main limitation."""
    doc = _json_object(files, path)
    if doc is None:
        return [f"{path}: must be a JSON object with the nine categories of limitations"]
    items = doc.get("items")
    found = [i.get("category") for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    out = [f"{path}: category {c} is missing" for c in LIMITATION_CATEGORIES if c not in found]
    out += [f"{path}: category {_shown(str(c))} is listed twice or is not one of the nine"
            for c in sorted({str(c) for c in found}) if found.count(c) > 1 or c not in LIMITATION_CATEGORIES]
    if doc.get("principal") not in LIMITATION_CATEGORIES:
        out.append(f"{path}: principal must name the main limitation, one of the nine categories")
    return out


def _published_limitations_problems(files: dict[str, bytes], prereg: dict) -> list[str]:
    """``preregistration.json`` says which limitations file is published; a gate hash means that exact declaration."""
    out = _limitations_problems(files, LIMITATIONS)
    block = prereg.get("limitations")
    gate = prereg.get("results_gate")
    gate_sha = gate.get("limitations_declared_before_gate_sha256") if isinstance(gate, dict) else None
    if not isinstance(block, dict) or block.get("file") not in (LIMITATIONS, LIMITATIONS_DECLARED):
        return [*out, f"{PREREGISTRATION}: limitations must say which limitations file the folder publishes"]
    path = block["file"]
    declared = path == LIMITATIONS_DECLARED
    if block.get("declared_before_results_gate") is not declared:
        out.append(f"{PREREGISTRATION}: limitations.declared_before_results_gate must be true only for {LIMITATIONS_DECLARED}")
    if isinstance(gate_sha, str):
        if not declared or block.get("sha256") != gate_sha:
            out.append(f"{PREREGISTRATION}: the results gate recorded the SHA-256 of a declaration of limitations; "
                       f"the folder must publish that exact declaration as {LIMITATIONS_DECLARED}")
    elif declared:
        out.append(f"{PREREGISTRATION}: no results gate recorded a declaration of limitations; "
                   f"limitations.file must be {LIMITATIONS}")
    if (LIMITATIONS_DECLARED in files) != declared:
        out.append(f"{LIMITATIONS_DECLARED}: present only when {PREREGISTRATION} points to it")
    raw = files.get(path)
    if raw is None:
        out.append(f"{path}: limitations file named in {PREREGISTRATION} is missing")
    else:
        if hashlib.sha256(raw).hexdigest() != block.get("sha256"):
            out.append(f"{path}: sha256 differs from limitations.sha256 in {PREREGISTRATION}")
        if declared:
            out.extend(_limitations_problems(files, path))
    return out


def _classification_problems(files: dict[str, bytes], prereg: dict) -> list[str]:
    """The historical classification is never published without the current methodological assessment."""
    hist = prereg.get("historical_classification")
    now = prereg.get("current_methodological_assessment")
    if hist is None and now is None:
        return []
    if hist is None or now is None:
        return [f"{PREREGISTRATION}: historical_classification and current_methodological_assessment go together "
                "(one of the two is missing)"]
    if not isinstance(hist, dict) or not isinstance(now, dict):
        return [f"{PREREGISTRATION}: historical_classification and current_methodological_assessment must be objects"]
    out: list[str] = []

    def ids(block: dict) -> list[str]:
        rows = block.get("analyses")
        return sorted(str(r.get("id")) for r in rows if isinstance(r, dict)) if isinstance(rows, list) else []

    if not ids(hist) or ids(hist) != ids(now):
        out.append(f"{PREREGISTRATION}: the current assessment must cover exactly the analyses of the historical classification")
    rows = now.get("analyses") if isinstance(now.get("analyses"), list) else []
    if any(not isinstance(r, dict) or r.get("label") not in ("confirmatory", "exploratory") or not r.get("reason") for r in rows):
        out.append(f"{PREREGISTRATION}: every analysis of the current assessment needs a label and a reason")
    if now.get("overall") not in ("exploratory", "confirmatory", "mixed"):
        out.append(f"{PREREGISTRATION}: current_methodological_assessment.overall must be exploratory, confirmatory or mixed")
    if not isinstance(now.get("not_proven_by_records"), list) or not now["not_proven_by_records"]:
        out.append(f"{PREREGISTRATION}: the current assessment must say what the records do not prove")
    if now.get("differs_from_historical") is True and not now.get("why_they_differ"):
        out.append(f"{PREREGISTRATION}: the two classifications differ and why_they_differ does not explain it")
    readme = files.get("README.md", b"").decode("utf-8", "replace")
    lines = readme.split("\n")
    if CLASSIFICATION_HEADING not in lines or not any(line.startswith(ASSESSMENT_NOTICE) for line in lines[:6]):
        out.append("README.md: the current methodological assessment must open the README and have its own section "
                   f"({CLASSIFICATION_HEADING[3:]})")
    return out


MASK_TOKEN = '"[mapped field]"'
# The only fields the export maps, per file: (rule, JSON path) -> what the public value must look like. A folder
# cannot declare any other field as mapped, so it cannot choose what the masked hash leaves out.
EXPORT_RULES = {
    "legacy_plans.json": {
        ("historical-plan-label", "plans.*"): "plan-identifier",
    },
    "results/analysis.json": {
        ("historical-plan-label", "plan_coverage.legacy_plan"): "plan-identifier",
    },
    "results/claims.json": {
        ("claim-source-reference", "claims.*.source_artifact"): "public-reference",
        ("study-conclusion-analysis-hash", "study_conclusion.analysis_sha256"): "analysis-hash",
    },
}
PUBLIC_REFERENCES = ("results/analysis.json", "results/run_manifest.json")
_HTTPS = re.compile(r"https://[^\s/?#]+\S*")
_JSON_SCALAR = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")


def _string_spans(text: str) -> list[tuple[tuple[str, ...], int, int]]:
    """Every string VALUE of a JSON text: (path, start, end), the quotes included. Raises ValueError on bad JSON
    and on a key repeated in one object (two fields would answer for the same path)."""
    out: list[tuple[tuple[str, ...], int, int]] = []
    n = len(text)

    def ws(i: int) -> int:
        while i < n and text[i] in " \t\r\n":
            i += 1
        return i

    def string(i: int) -> int:
        if i >= n or text[i] != '"':
            raise ValueError("expected a string")
        j = i + 1
        while j < n and text[j] != '"':
            j += 2 if text[j] == "\\" else 1
        if j >= n:
            raise ValueError("unterminated string")
        return j + 1

    def value(i: int, path: tuple[str, ...]) -> int:
        i = ws(i)
        c = text[i] if i < n else ""
        if c == "{":
            i = ws(i + 1)
            if i < n and text[i] == "}":
                return i + 1
            keys: set[str] = set()
            while True:
                i = ws(i)
                end = string(i)
                key = json.loads(text[i:end])
                if key in keys:
                    raise ValueError("repeated key")
                keys.add(key)
                i = ws(end)
                if i >= n or text[i] != ":":
                    raise ValueError("expected ':'")
                i = ws(value(i + 1, (*path, key)))
                if i < n and text[i] == ",":
                    i += 1
                    continue
                if i >= n or text[i] != "}":
                    raise ValueError("expected '}'")
                return i + 1
        if c == "[":
            i = ws(i + 1)
            if i < n and text[i] == "]":
                return i + 1
            index = 0
            while True:
                i = ws(value(i, (*path, str(index))))
                index += 1
                if i < n and text[i] == ",":
                    i += 1
                    continue
                if i >= n or text[i] != "]":
                    raise ValueError("expected ']'")
                return i + 1
        if c == '"':
            end = string(i)
            out.append((path, i, end))
            return end
        m = _JSON_SCALAR.match(text, i)
        if not m:
            raise ValueError("invalid value")
        return m.end()

    if ws(value(0, ())) != n:
        raise ValueError("text after the document")
    return out


def _at_path(path: tuple[str, ...], pattern: str) -> bool:
    parts = pattern.split(".")
    return len(parts) == len(path) and all(x == "*" or x == y for x, y in zip(parts, path))


def masked_sha256(raw: bytes, json_paths: list[str]) -> str | None:
    """SHA-256 of a JSON file after every string value at the given paths (``*`` = any key or index) is replaced by
    ``MASK_TOKEN``; nothing else is touched. The stored original and the public export give the same value when only
    those fields were mapped. None when the file cannot be read as JSON."""
    try:
        text = raw.decode("utf-8")
        spans = _string_spans(text)
    except (ValueError, RecursionError):
        return None
    hit = [(a, b) for path, a, b in spans if any(_at_path(path, p) for p in json_paths)]
    for a, b in sorted(hit, reverse=True):
        text = text[:a] + MASK_TOKEN + text[b:]
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _public_export_problems(files: dict[str, bytes], prereg: dict) -> list[str]:
    """``public_export`` against the files: the exported hash is the hash of the public file; the original hash is
    historical provenance and is never compared with a file of the folder; the masked hash, recomputed here from
    the public file, shows that nothing outside the listed fields changed."""
    origins = [o for o in prereg.get("artifact_origins", []) if isinstance(o, dict)] if isinstance(prereg.get("artifact_origins"), list) else []
    block = prereg.get("public_export")
    where = f"{PREREGISTRATION}: public_export"
    if block is None:
        if any("original_sha256" in o for o in origins):
            return [f"{PREREGISTRATION}: artifact_origins records original_sha256 and there is no public_export"]
        return []
    if (not isinstance(block, dict) or block.get("schema") != EXPORT_SCHEMA or not isinstance(block.get("files"), list)
            or not isinstance(block.get("not_mapped"), list)):
        return [f"{where} must be an object with schema {EXPORT_SCHEMA}, files and not_mapped"]
    out: list[str] = []
    roles = block.get("hash_roles")
    if (not isinstance(roles, dict) or sorted(roles) != ["historical_provenance", "public_file_verification", "unchanged_outside_mapped_fields"]
            or not all(isinstance(v, str) and v for v in roles.values())):
        out.append(f"{where}.hash_roles must say what each of the three hashes is "
                   "(historical_provenance, public_file_verification, unchanged_outside_mapped_fields)")
    plan = files.get("experiment-plan.json")
    plan_sha = hashlib.sha256(plan).hexdigest() if plan is not None else None
    ident = block.get("historical_plan_identifier")
    if ident is not None and (not isinstance(ident, dict) or plan_sha is None or ident.get("plan_sha256") != plan_sha
                              or ident.get("value") != f"historical plan {plan_sha[:12]}"):
        out.append(f"{where}.historical_plan_identifier is not the identifier of the experiment-plan.json of the folder")
    seen: set[str] = set()
    # an origin whose file is not text cannot be matched with anything: fail closed, with a message
    if any(not isinstance(o.get("file"), str) for o in origins):
        out.append(f"{PREREGISTRATION}: every entry of artifact_origins must name its file as text")
    by_file = {o["file"]: o for o in origins if isinstance(o.get("file"), str)}
    for i, f in enumerate(block["files"]):
        at = f"{where}.files[{i}]"
        if (not isinstance(f, dict) or not isinstance(f.get("file"), str) or not isinstance(f.get("exported_sha256"), str)
                or not isinstance(f.get("mapped_fields"), list)):
            out.append(f"{at} must have file, provenance, original_sha256, exported_sha256 and mapped_fields")
            continue
        path = f["file"]
        if path in seen or path in NEVER_EXPORTED:
            out.append(f"{at}: {_shown(path)} is listed twice or is a file the export never maps")
            continue
        seen.add(path)
        raw = files.get(path)
        if raw is None:
            out.append(f"{at}: {_shown(path)} is not in the folder")
            continue
        # verification of the public file: the exported hash is the hash of the file in this folder
        if hashlib.sha256(raw).hexdigest() != f["exported_sha256"]:
            out.append(f"{at}: exported_sha256 is not the SHA-256 of {_shown(path)} in this folder")
        origin = by_file.get(path)
        original = f.get("original_sha256")
        if f.get("provenance") == "generated_at_publication":
            if original is not None:
                out.append(f"{at}: a file generated at publication has no original_sha256")
            if origin is not None and (origin.get("origin") != "generated_at_publication" or "original_sha256" in origin):
                out.append(f"{at}: artifact_origins gives another origin for {_shown(path)}")
        elif f.get("provenance") == "public_export_of_stored_artifact":
            # historical provenance: only the form; the stored original is not in the folder and is never compared with it
            if not isinstance(original, str) or not _SHA256.fullmatch(original) or original == f["exported_sha256"]:
                out.append(f"{at}: original_sha256 must be the SHA-256 of the stored file, different from the exported one")
            if (origin is None or origin.get("origin") != "derived_export" or origin.get("sha256") != f["exported_sha256"]
                    or origin.get("original_sha256") != original):
                out.append(f"{at}: artifact_origins must list {_shown(path)} as a derived_export with the same two hashes")
        else:
            out.append(f"{at}.provenance must be one of {', '.join(EXPORT_PROVENANCES)}")
        fields = f["mapped_fields"]
        if not fields or not all(isinstance(m, dict) and isinstance(m.get("rule"), str) and isinstance(m.get("json_path"), str)
                                 and isinstance(m.get("fields_mapped"), int) and not isinstance(m.get("fields_mapped"), bool)
                                 and m["fields_mapped"] > 0 and isinstance(m.get("public_values"), list)
                                 and all(isinstance(v, str) for v in m["public_values"]) for m in fields):
            out.append(f"{at}.mapped_fields must list at least one rule, json_path, fields_mapped and public_values")
            continue
        # only the fields of the fixed export rules can be declared as mapped
        allowed = EXPORT_RULES.get(path, {})
        declared = [(m["rule"], m["json_path"]) for m in fields]
        if len(set(declared)) != len(declared) or any(d not in allowed for d in declared):
            out.append(f"{at}.mapped_fields names a rule or a JSON path that the export does not have for {_shown(path)} (or names one twice)")
            continue
        try:
            text = raw.decode("utf-8")
            spans = _string_spans(text)
        except (ValueError, RecursionError):
            out.append(f"{at}: {_shown(path)} is not valid UTF-8 JSON without a repeated key")
            continue
        # what the record says of each field is what the public file has: the count, the values and their form
        analysis_raw = files.get(ANALYSIS)
        for m in fields:
            values = [json.loads(text[a:b]) for where_, a, b in spans if _at_path(where_, m["json_path"])]
            if len(values) != m["fields_mapped"] or sorted(set(values)) != m["public_values"]:
                out.append(f"{at}.mapped_fields {m['json_path']}: fields_mapped and public_values are not the count and the "
                           f"text values at that path in {_shown(path)}")
            kind = allowed[(m["rule"], m["json_path"])]
            if kind == "plan-identifier":
                good = plan_sha is not None and all(v == f"historical plan {plan_sha[:12]}" for v in values)
            elif kind == "public-reference":
                good = all(v in PUBLIC_REFERENCES or _HTTPS.fullmatch(v) for v in values)
            else:
                good = analysis_raw is not None and all(v == hashlib.sha256(analysis_raw).hexdigest() for v in values)
            if not good:
                out.append(f"{at}.mapped_fields {m['json_path']}: a public value does not have the form of the rule {m['rule']}")
        # only the listed fields changed: the masked hash, recomputed from the file of this folder, is the recorded one
        masked = masked_sha256(raw, [m["json_path"] for m in fields])
        if masked is None or f.get("masked_sha256") != masked:
            out.append(f"{at}: masked_sha256 is not the SHA-256 of {_shown(path)} with the listed fields masked "
                       "(a byte outside the mapped fields differs from the stored original)")
    for o in origins:
        if "original_sha256" in o and (not isinstance(o.get("file"), str) or o["file"] not in seen):
            out.append(f"{PREREGISTRATION}: artifact_origins records original_sha256 for {_shown(str(o.get('file')))}, "
                       "which is not in public_export.files")
    # the historical classification keeps the hash of the analysis as it was stored: the original, not the exported file
    hist = prereg.get("historical_classification")
    exported_analysis = next((f for f in block["files"] if isinstance(f, dict) and f.get("file") == ANALYSIS), None)
    if isinstance(hist, dict) and exported_analysis is not None and hist.get("analysis_sha256") != exported_analysis.get("original_sha256"):
        out.append(f"{PREREGISTRATION}: historical_classification.analysis_sha256 is historical provenance: "
                   f"it must be the original_sha256 of {ANALYSIS} in public_export, not the hash of the exported file")
    # the results gate approved the stored analysis: the hash it recorded is the original one too
    gate = prereg.get("results_gate")
    if (isinstance(gate, dict) and isinstance(gate.get("analysis_sha256"), str) and exported_analysis is not None
            and gate["analysis_sha256"] != exported_analysis.get("original_sha256")):
        out.append(f"{PREREGISTRATION}: results_gate.analysis_sha256 is historical provenance: "
                   f"it must be the original_sha256 of {ANALYSIS} in public_export, not the hash of the exported file")
    for i, n in enumerate(block["not_mapped"]):
        at = f"{where}.not_mapped[{i}]"
        if (not isinstance(n, dict) or not isinstance(n.get("file"), str) or not isinstance(n.get("sha256"), str)
                or not isinstance(n.get("lines"), list) or not n["lines"] or not isinstance(n.get("reason"), str) or not n["reason"]):
            out.append(f"{at} must have file, sha256, lines and reason")
            continue
        raw = files.get(n["file"])
        if raw is None or hashlib.sha256(raw).hexdigest() != n["sha256"]:
            out.append(f"{at}: {_shown(n['file'])} is not in the folder with the declared SHA-256")
            continue
        text = raw.decode("utf-8", "replace").split("\n")
        for line in n["lines"]:
            number = line.get("line") if isinstance(line, dict) else None
            if (not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= len(text)
                    or hashlib.sha256(text[number - 1].encode("utf-8")).hexdigest() != line.get("line_sha256")):
                out.append(f"{at}: a declared line does not match {_shown(n['file'])}")
    if EXPORT_HEADING not in files.get("README.md", b"").decode("utf-8", "replace").split("\n"):
        out.append(f"README.md: a folder with public_export needs the section {EXPORT_HEADING[3:]}")
    return out


def _collection_problems(files: dict[str, bytes], prereg: dict) -> list[str]:
    """With ``collect.py`` in the folder, the record it checks is the one of ``run.py`` and the README points to it."""
    if COLLECT not in files:
        return []
    out: list[str] = []
    collector = files.get(COLLECTOR)
    if collector is None or prereg.get("run_py_sha256") != hashlib.sha256(collector).hexdigest():
        out.append(f"{PREREGISTRATION}: run_py_sha256 must be the SHA-256 of {COLLECTOR} ({COLLECT} checks it before running it)")
    if COLLECTION_HEADING not in files.get("README.md", b"").decode("utf-8", "replace").split("\n"):
        out.append(f"README.md: a folder with {COLLECT} needs the section {COLLECTION_HEADING[3:]}")
    return out


def _analysis_facts(doc: dict) -> dict:
    """What an index entry repeats from its analysis file."""
    prov = doc.get("provenance") if isinstance(doc.get("provenance"), dict) else {}
    inputs = prov.get("inputs") if isinstance(prov.get("inputs"), dict) else {}
    validation = doc.get("validation") if isinstance(doc.get("validation"), dict) else {}
    coverage = doc.get("plan_coverage") if isinstance(doc.get("plan_coverage"), dict) else {}

    def sha(value: object) -> str | None:
        return value if isinstance(value, str) and _SHA256.fullmatch(value) else None

    return {
        "engine_sha256": sha(prov.get("analysis_py_sha256")),
        "inputs": {k: sha(inputs.get(k)) for k in ("plan", "observations", "manifest", "preregistered")},
        "validation_status": validation.get("status") if isinstance(validation.get("status"), str) else None,
        "plan_read_as_historical": coverage.get("track") == "legacy",
    }


def _same_data(a: dict, b: dict) -> bool:
    """Same plan, same observations and same run manifest."""
    return all(a["inputs"][k] is not None and a["inputs"][k] == b["inputs"][k] for k in ("plan", "observations", "manifest"))


_MISSING = object()


def _same_value(a: object, b: object) -> bool:
    """Equal JSON scalars: 191 and 191.0 are the same number; true is not 1."""
    return a == b and isinstance(a, bool) == isinstance(b, bool) and (a is None) == (b is None)


def _field(doc: dict, analysis: str, field: str) -> object:
    """The value of ``field`` (``a.b[0].c``) in the analysis ``analysis`` of an analysis file, or ``_MISSING``."""
    rows = doc.get("analyses") if isinstance(doc.get("analyses"), list) else []
    value: object = next((r for r in rows if isinstance(r, dict) and r.get("id") == analysis), _MISSING)
    for token in re.findall(r"[^.\[\]]+|\[\d+\]", field):
        if token.startswith("["):
            # an index too long to be the index of a list is not converted (int() refuses a number of thousands of digits)
            index = int(token[1:-1]) if len(token) <= 12 else -1
            value = value[index] if isinstance(value, list) and 0 <= index < len(value) else _MISSING
        else:
            value = value.get(token, _MISSING) if isinstance(value, dict) else _MISSING
        if value is _MISSING:
            break
    return value


def _leaves(value: object, path: str, out: dict[str, object]) -> None:
    """Every scalar of a JSON value by its path (``a.b[0].c``)."""
    if isinstance(value, list):
        for i, x in enumerate(value):
            _leaves(x, f"{path}[{i}]", out)
    elif isinstance(value, dict):
        for key, x in value.items():
            _leaves(x, f"{path}.{key}" if path else key, out)
    else:
        out[path] = value


def _changed_fields(a: dict, b: dict) -> list[tuple[str, str]]:
    """(analysis, field) of every scalar that both analysis files have, in an analysis of the same id, with another value."""
    def by_id(doc: dict) -> dict[str, dict]:
        rows = doc.get("analyses") if isinstance(doc.get("analyses"), list) else []
        return {r["id"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}

    out: list[tuple[str, str]] = []
    after_by_id = by_id(b)
    for ident, row in by_id(a).items():
        if ident not in after_by_id:
            continue
        before: dict[str, object] = {}
        after: dict[str, object] = {}
        _leaves(row, "", before)
        _leaves(after_by_id[ident], "", after)
        out.extend((ident, field) for field, value in before.items() if field in after and not _same_value(value, after[field]))
    return sorted(out)


def _history_problems(files: dict[str, bytes]) -> list[str]:
    """``analysis-history.json`` against the analysis files of the folder."""
    listed_files = sorted(p for p in files if _matches(HISTORY_PATTERN, p))
    if HISTORY not in files:
        return [f"{_shown(p)}: analysis of the history without the index {HISTORY}" for p in listed_files]
    index = _json_object(files, HISTORY)
    if index is None or index.get("schema") != HISTORY_SCHEMA or not isinstance(index.get("entries"), list) \
            or not isinstance(index.get("comparisons"), list):
        return [f"{HISTORY}: must be a JSON object with schema {HISTORY_SCHEMA}, entries and comparisons"]
    out: list[str] = []
    by_id: dict[str, tuple[dict, dict | None, dict | None]] = {}
    seen_files: set[str] = set()
    for i, entry in enumerate(index["entries"]):
        where = f"{HISTORY}: entries[{i}]"
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not isinstance(entry.get("file"), str) \
                or not _matches(r"^[a-z0-9][a-z0-9-]{0,40}$", entry["id"]):
            out.append(f"{where} must be an object with an id and a file")
            continue
        ident, path = entry["id"], entry["file"]
        if ident in by_id or path in seen_files:
            out.append(f"{where} repeats an id or a file")
            continue
        seen_files.add(path)
        if entry.get("role") not in HISTORY_ROLES:
            out.append(f"{where} role must be one of {', '.join(HISTORY_ROLES)}")
        if path not in (ANALYSIS, f"analysis/history/{ident}/analysis.json"):
            out.append(f"{where} file must be {ANALYSIS} or analysis/history/{ident}/analysis.json")
        raw = files.get(path)
        doc = _json_object(files, path)
        facts = None
        if raw is None:
            out.append(f"{where} {_shown(path)} is in the index and not in the folder")
        elif hashlib.sha256(raw).hexdigest() != entry.get("sha256") or len(raw) != entry.get("bytes"):
            out.append(f"{where} sha256 or bytes differ from {_shown(path)}")
        if raw is not None and doc is None:
            out.append(f"{where} {_shown(path)} is not a JSON object")
        if doc is not None:
            facts = _analysis_facts(doc)
            blocked = facts["validation_status"] == "block"
            if facts["validation_status"] is None:
                out.append(f"{where} {_shown(path)} has no validation.status")
            elif blocked != (entry.get("role") == "aborted"):
                out.append(f"{where} an analysis blocked by the data contract is listed as aborted, and only such an analysis")
            if any(entry.get(k) != v for k, v in facts.items()):
                out.append(f"{where} engine, inputs, validation or plan track differ from {_shown(path)}")
        by_id[ident] = (entry, doc, facts)
    for p in listed_files:
        if p not in seen_files:
            out.append(f"{_shown(p)}: in the folder and not in {HISTORY}")

    def with_role(role: str) -> list[tuple[dict, dict | None, dict | None]]:
        return [x for x in by_id.values() if x[0].get("role") == role]

    refs, reruns = with_role("historical_reference"), with_role("current_reanalysis")
    published = next((x for x in by_id.values() if x[0]["file"] == ANALYSIS), None)
    if len(refs) != 1:
        out.append(f"{HISTORY}: exactly one reference analysis (historical_reference) is required, found {len(refs)}")
    elif index.get("reference") != refs[0][0]["id"]:
        out.append(f"{HISTORY}: reference must be the id of the reference analysis")
    if len(reruns) > 1:
        out.append(f"{HISTORY}: at most one current_reanalysis")
    if published is None or published[0].get("role") not in ("historical_reference", "current_reanalysis"):
        out.append(f"{HISTORY}: {ANALYSIS} must be listed as the reference analysis or as the current reanalysis")
    if len(reruns) == 1 and len(refs) == 1:
        rerun, ref = reruns[0], refs[0]
        if rerun[0]["file"] != ANALYSIS:
            out.append(f"{HISTORY}: the current reanalysis must be {ANALYSIS}")
        if rerun[2] is None or ref[2] is None or not rerun[2]["plan_read_as_historical"] or not _same_data(rerun[2], ref[2]):
            out.append(f"{HISTORY}: the current reanalysis must read the plan as historical and use the same plan, "
                       "observations and run manifest as the reference analysis")
    # the index lists every comparison the files give, and only those: each valid analysis with the next valid one of
    # the same plan, observations and run manifest, in the order of the index. One left out would hide what changed
    valid = [(ident, x[1], x[2]) for ident, x in by_id.items() if x[0].get("role") != "aborted" and x[1] is not None and x[2] is not None]
    pairs = [(a[0], b[0]) for a, b in zip(valid, valid[1:]) if _same_data(a[2], b[2])]
    listed = [(c.get("from"), c.get("to")) if isinstance(c, dict) else None for c in index["comparisons"]]
    if listed != pairs:
        wanted = ", ".join(f"{a} to {b}" for a, b in pairs) or "none"
        out.append(f"{HISTORY}: comparisons must be exactly the comparisons the analysis files give ({wanted}): "
                   "each valid analysis with the next valid one of the same plan, observations and run manifest")
    for i, comp in enumerate(index["comparisons"]):
        where = f"{HISTORY}: comparisons[{i}]"
        if not isinstance(comp, dict) or not isinstance(comp.get("changed"), list):
            out.append(f"{where} must be an object with from, to and changed")
            continue
        a, b = by_id.get(comp.get("from")), by_id.get(comp.get("to"))
        if a is None or b is None or a[1] is None or b[1] is None or a[2] is None or b[2] is None:
            out.append(f"{where} from and to must be ids of analyses of the index")
            continue
        if "aborted" in (a[0].get("role"), b[0].get("role")) or not _same_data(a[2], b[2]):
            out.append(f"{where} compares only valid analyses of the same plan, observations and run manifest")
            continue
        for change in comp["changed"]:
            if not isinstance(change, dict) or not isinstance(change.get("analysis"), str) or not isinstance(change.get("field"), str):
                out.append(f"{where} every changed value needs analysis, field, from and to")
                break
            before, after = _field(a[1], change["analysis"], change["field"]), _field(b[1], change["analysis"], change["field"])
            said = (change.get("from", _MISSING), change.get("to", _MISSING))
            if before is _MISSING or after is _MISSING or not _same_value(before, said[0]) \
                    or not _same_value(after, said[1]) or _same_value(before, after):
                out.append(f"{where} {_shown(change['analysis'])} {_shown(change['field'])}: the values differ from the two analysis files")
        said_changed = sorted((c.get("analysis"), c.get("field")) for c in comp["changed"]
                              if isinstance(c, dict) and isinstance(c.get("analysis"), str) and isinstance(c.get("field"), str))
        try:
            real_changed = _changed_fields(a[1], b[1])
        except RecursionError:  # an analysis file nested too deep to walk cannot be compared
            real_changed = None
        if said_changed != real_changed:
            out.append(f"{where} changed must list every value that differs between the two analysis files, once, and only those")
    readme = files.get("README.md", b"").decode("utf-8", "replace")
    if HISTORY_HEADING not in readme.split("\n"):
        out.append(f"README.md: a folder with {HISTORY} needs the section {HISTORY_HEADING[3:]}")
    return out


def _same_json(a: object, b: object) -> bool:
    """Equal JSON values: objects by key, lists in order, scalars as ``_same_value``."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same_json(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same_json(x, y) for x, y in zip(a, b))
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        return False
    return _same_value(a, b)


def _whole(value: object) -> int:
    """A count read from JSON (30 or 30.0). Anything else raises ValueError."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or value < 0:
        raise ValueError("not a count")
    return int(value)


def _limit_parts(value: object, numerator: int) -> dict:
    """``numerator_parts`` of an analysis above the limit: exactly the three counts, which add up to the numerator."""
    if not isinstance(value, dict) or set(value) != set(LIMIT_PARTS):
        raise ValueError("numerator_parts")
    parts = {key: _whole(value[key]) for key in LIMIT_PARTS}
    if sum(parts.values()) != numerator:
        raise ValueError("numerator_parts")
    return parts


def _against_limit(a: dict) -> str:
    """The README cell of the numerator of the limit: the pairs counted against it and, when published, its parts."""
    parts = a.get("numerator_parts")
    said = (f" (excluded: {parts['excluded_by_status']}; invalid counted as wrong: {parts['invalid_counted_as_wrong']}; "
            f"missing measure: {parts['missing_measure_only']})") if parts is not None else ""
    return f"{a['limit_numerator']} of {a['planned_pairs']} planned pairs counted against the limit{said}"


class _Incoherent(ValueError):
    """An analysis file whose study decision contradicts the rest of the file; the message says how."""


def _limit_contradiction(decision: object, affected: list[str]) -> bool:
    """True when the outcome is met and an analysis above the exclusion limit affects a clause, unexplained.

    One thing explains it: ``combine`` any with another clause that is met, that no analysis above the limit affects
    and that ``inconclusive_clauses`` does not list (with any, one clause met on its own data decides). With all,
    without such a clause, or with an affected clause said to be met, it is a contradiction.
    """
    if not isinstance(decision, dict) or decision.get("outcome") != "met" or not affected:
        return False

    def rows(value: object) -> list[dict]:
        return [c for c in value if isinstance(c, dict)] if isinstance(value, list) else []

    def met(clause: dict) -> bool:
        return isinstance(clause.get("result"), str) and clause["result"] == "met"

    clauses = rows(decision.get("clauses"))
    inconclusive = [c.get("id") for c in rows(decision.get("inconclusive_clauses")) if isinstance(c.get("id"), str)]
    explained = (isinstance(decision.get("combine"), str) and decision["combine"] == "any"
                 and not any(met(c) and isinstance(c.get("id"), str) and c["id"] in affected for c in clauses)
                 and any(met(c) and isinstance(c.get("id"), str) and c["id"] not in affected and c["id"] not in inconclusive
                         for c in clauses))
    return not explained


def _clauses(decision: object, above: list[dict]) -> dict | None:
    """The clauses of a ``met`` conclusion in which not every clause was met, or None (``study_conclusion.clauses``).

    Read from ``study_decision.clauses`` (id, result, reason, type) and ``study_decision.combine``. A result that is
    neither met nor not_met counts as not evaluated; when an analysis above the exclusion limit affects the clause, its
    count against the limit goes with it. A not_met clause of type ``interval_within_margin`` is an equivalence clause:
    equivalence was not demonstrated, which is not evidence of a difference. Clauses out of shape, or a ``combine``
    that is not a plain name, raise ValueError.
    """
    if not isinstance(decision, dict) or decision.get("outcome") != "met" or "clauses" not in decision:
        return None
    rows = decision["clauses"]
    if not isinstance(rows, list):
        raise ValueError("clauses")
    met: list[str] = []
    inconclusive: list[dict] = []
    not_met: list[dict] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("result"), str):
            raise ValueError("clauses")
        if row["result"] == "met":
            met.append(row["id"])
        elif row["result"] == "not_met":
            kind = row.get("type")
            not_met.append({"id": row["id"], "equivalence": isinstance(kind, str) and kind == "interval_within_margin"})
        else:
            limit = next((a for a in above if row["id"] in a["affected_clauses"]), None)
            counted = ({} if limit is None else {"analysis_id": limit["analysis_id"], "limit_numerator": limit["limit_numerator"],
                                                "planned_pairs": limit["planned_pairs"]})
            inconclusive.append({"id": row["id"], "reason": row["reason"] if isinstance(row.get("reason"), str) else None, **counted})
    if not inconclusive and not not_met:
        return None
    combine = decision.get("combine")
    if not isinstance(combine, str) or re.fullmatch(r"[a-z_]{1,20}", combine, re.ASCII) is None:
        raise ValueError("combine")
    return {"combine": combine, "all_clauses_met": False, "met": met, "inconclusive": inconclusive, "not_met": not_met}


def _in_code(text: str) -> str:
    return f"`{_cell(text)}`"


def _clauses_notice(clauses: dict) -> str:
    """The README line that says which clauses were met, which could not be evaluated and which were not met."""
    def counted(c: dict) -> str:
        reason = "no reason recorded" if c["reason"] is None else f"reason {_in_code(c['reason'])}"
        limit = (f"; {c['limit_numerator']} of {c['planned_pairs']} planned pairs counted against the exclusion limit in analysis "
                 f"{_in_code(c['analysis_id'])}") if "analysis_id" in c else ""
        return reason + limit

    return " ".join([
        f"**Met under the combination rule {_in_code(clauses['combine'])} declared in the plan, not by every clause.**",
        *(f"Clause {_in_code(c)} was met." for c in clauses["met"]),
        *(f"Clause {_in_code(c['id'])} could not be evaluated ({counted(c)}) and is NOT confirmed." for c in clauses["inconclusive"]),
        *(f"Clause {_in_code(c['id'])} was not met"
          + (": equivalence was not demonstrated within the margin, which is not evidence of a difference" if c["equivalence"] else "")
          + "." for c in clauses["not_met"]),
        "This conclusion does not say that every clause was met.",
    ])


def _outcome_label(expected: dict) -> str:
    """``met``, ``not met``, ``inconclusive`` or ``none declared``; a met conclusion with clauses that were not met
    says the combination rule and how many clauses were left out."""
    clauses = expected.get("clauses")
    if clauses is None:
        return OUTCOME_LABELS[expected["outcome"]]

    def count(n: int, what: str) -> str:
        return f"{n} {'clause' if n == 1 else 'clauses'} {what}"

    left_out = [count(len(clauses[key]), what) for key, what in (("inconclusive", "not evaluated"), ("not_met", "not met")) if clauses[key]]
    return f"{OUTCOME_LABELS['met']} (rule: {clauses['combine']}; {'; '.join(left_out)})"


def _expected_conclusion(doc: dict, raw: bytes) -> dict:
    """The study conclusion that ``results/analysis.json`` supports: what ``study_conclusion`` must be, field by field.

    The value comes only from ``study_decision.outcome``, ``study_decision.reason`` and ``analyses[].exclusion_limit``.
    No other field of the analysis (handling, execution, an approval) and no argument changes the result. An outcome
    that is not met, not_met, inconclusive or null, or an exclusion limit out of shape, raises ValueError. Three more
    fields are read only to REFUSE a file that contradicts itself (_Incoherent), never to choose a value:
    ``plan_coverage.track`` and ``validation.status`` (an analysis of the current track that is not blocked must
    record the decision; a folder whose analysis has no ``plan_coverage``, written by an earlier engine or imported,
    keeps passing without one), and ``combine``, ``clauses`` and ``inconclusive_clauses`` of the decision
    (_limit_contradiction).
    """
    decision = doc.get("study_decision")
    outcome = reason = None
    coverage, validation = doc.get("plan_coverage"), doc.get("validation")
    current = isinstance(coverage, dict) and coverage.get("track") != "legacy"
    blocked = isinstance(validation, dict) and validation.get("status") == "block"
    if decision is not None:
        if not isinstance(decision, dict) or "outcome" not in decision:
            raise ValueError("study_decision")
        outcome = decision["outcome"]
        if outcome is not None and (not isinstance(outcome, str) or outcome not in OUTCOMES):
            raise ValueError("study_decision.outcome")
        reason = decision["reason"] if isinstance(decision.get("reason"), str) else None
        # a null outcome only with the reason the engine writes: no rule in a historical plan, or no confirmatory
        # analysis in a plan of the current track
        if outcome is None and reason != REASON_NO_CONFIRMATORY and (current or reason != REASON_LEGACY):
            raise _Incoherent("study_decision.outcome is null without the reason the analysis engine writes "
                              f"({REASON_LEGACY} for a historical plan, {REASON_NO_CONFIRMATORY} in the current track)")
    elif current and not blocked:
        # the engine leaves study_decision out only when the data contract blocked the analysis or (an earlier engine)
        # before plan_coverage existed: an analysis of the current track always records the decision of the study
        raise _Incoherent("an analysis of the current track (plan_coverage.track) that is not blocked must record study_decision")
    rows = doc.get("analyses")
    if not isinstance(rows, list):
        raise ValueError("analyses")
    above = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("analyses")
        limit = row.get("exclusion_limit")
        if limit is None:
            continue
        if not isinstance(limit, dict) or not isinstance(limit.get("above_limit"), bool):
            raise ValueError("exclusion_limit")
        if not limit["above_limit"]:
            continue
        clauses = limit.get("affected_clauses")
        if not isinstance(row.get("id"), str) or not isinstance(clauses, list) or not all(isinstance(c, str) for c in clauses):
            raise ValueError("exclusion_limit")
        # the numerator of the limit is not only excluded pairs: a pair kept with an invalid answer counted as wrong and
        # a pair kept without a value of the measure count too, so it is published under its own name, with its parts
        # when the analysis records them (an analysis written before numerator_parts existed has none)
        numerator = _whole(limit.get("numerator"))
        parts = {"numerator_parts": _limit_parts(limit["numerator_parts"], numerator)} if "numerator_parts" in limit else {}
        above.append({"analysis_id": row["id"], "limit_numerator": numerator, **parts,
                      "planned_pairs": _whole(limit.get("denominator")), "affected_clauses": list(clauses)})
    if _limit_contradiction(decision, [c for a in above for c in a["affected_clauses"]]):
        raise _Incoherent("study_decision.outcome is met and an analysis above the exclusion limit of the plan affects a clause of "
                          "the decision rule, with no met clause that is not affected under combine any: above the limit a clause "
                          "is inconclusive and never counts as met")
    clauses = _clauses(decision, above)
    return {"schema": CONCLUSION_SCHEMA, "source": ANALYSIS, "source_key": "study_decision.outcome",
            "analysis_sha256": hashlib.sha256(raw).hexdigest(), "outcome": outcome, "reason": reason,
            "exclusion_limit": {"above_limit": bool(above), "analyses": above},
            **({} if clauses is None else {"clauses": clauses})}


def _cell(text: str) -> str:
    """A Markdown table cell: one line, ``|`` escaped, a backtick written as an apostrophe."""
    return re.sub(r"[\r\n]+", " ", text).replace("|", "\\|").replace("`", "'").strip()


def _reduced(line: str, swap: str) -> str:
    """``line`` as the search for the reserved words reads it. Step by step (the generator of the folder does the same):
    NFKC; combining marks are dropped; format characters (zero width, soft hyphen) and HTML tags become ``swap``
    (the search runs with "" and with " "); every space, control character and hyphen or dash becomes one space; link
    targets are dropped; an HTML entity becomes the wildcard; Markdown marks are dropped; runs of spaces become one;
    A-Z becomes lower case; every character outside ASCII that is left becomes the wildcard."""
    out: list[str] = []
    for ch in unicodedata.normalize("NFKC", line):
        category = unicodedata.category(ch)
        if category[0] == "M":
            continue
        if category == "Cf":
            out.append(swap)
        elif category[0] == "Z" or category in ("Cc", "Pd"):
            out.append(" ")
        else:
            out.append(ch)
    text = _MARKS.sub("", _ENTITY.sub(_WILD, _LINK_TARGET.sub("", _TAG.sub(swap, "".join(out)))))
    text = re.sub(r"[A-Z]", lambda m: m.group().lower(), re.sub(r" +", " ", text))
    return re.sub(r"[^\x00-\x7f]", _WILD, text)


def _has_reserved(line: str) -> bool:
    """True when the line says "study decision" or "study conclusion", whatever the marks, spaces or look-alike letters."""
    return _RESERVED.search(_reduced(line, "")) is not None or _RESERVED.search(_reduced(line, " ")) is not None


def _reserved_lines(lines: list[str]) -> list[str]:
    """The lines with the reserved words, in order. Words split over two lines (in Markdown a single line break is a
    space) count as the two lines joined by a space."""
    has = [_has_reserved(line) for line in lines]
    out: list[str] = []
    for i, line in enumerate(lines):
        if has[i]:
            out.append(line)
        elif i + 1 < len(lines) and not has[i + 1] and _has_reserved(f"{line} {lines[i + 1]}"):
            out.append(f"{line} {lines[i + 1]}")
    return out


def _said(value: object) -> str:
    return _shown(value) if isinstance(value, str) else "null" if value is None else "an unreadable value"


def conclusion_problems(files: dict[str, bytes]) -> list[str]:
    """The study conclusion published in the folder (structured field and README) against ``results/analysis.json``."""
    # a file that says a key twice has two readings (the first value or the last): the conclusion is read from neither
    for path in (ANALYSIS, CLAIMS):
        twice = _duplicate_key(files, path)
        if twice is not None:
            return [f"{path}: the key {_shown(twice)} appears twice in a JSON object; the study conclusion cannot be read "
                    "from a file with a repeated key"]
    claims = _json_object(files, CLAIMS)
    published = claims.get("study_conclusion") if claims is not None else None
    lines = files.get("README.md", b"").decode("utf-8", "replace").split("\n")
    reserved = _reserved_lines(lines)
    limits = [line for line in lines if line.startswith(EXCLUSION_LINE)]
    doc = _json_object(files, ANALYSIS)
    try:
        expected = _expected_conclusion(doc, files[ANALYSIS]) if doc is not None else None
    except _Incoherent as error:
        return [f"{ANALYSIS}: the study conclusion cannot be read ({error})"]
    except (ValueError, OverflowError):
        return [f"{ANALYSIS}: the study conclusion cannot be read (study_decision or an exclusion_limit is out of shape)"]
    if expected is None:
        # no analysis object to read: nothing can be checked, so nothing may be published
        return ([f"{ANALYSIS}: the study conclusion cannot be read, and the folder publishes one"]
                if published is not None or reserved or limits else [])
    out: list[str] = []
    if published is None:
        if expected["outcome"] is not None:
            out.append(f"{CLAIMS}: study_conclusion is missing and {ANALYSIS} records study_decision.outcome "
                       f"{_said(expected['outcome'])}; the conclusion of the analysis must be published as it is")
    elif not _same_json(published, expected):
        said = published.get("outcome") if isinstance(published, dict) else _MISSING
        if said is _MISSING or not _same_json(said, expected["outcome"]):
            out.append(f"{CLAIMS}: study_conclusion.outcome is {_said(said)} and {ANALYSIS} records study_decision.outcome "
                       f"{_said(expected['outcome'])}; the conclusion is copied from the analysis, never rewritten")
        else:
            out.append(f"{CLAIMS}: study_conclusion is not the copy of {ANALYSIS} "
                       "(the SHA-256 of the analysis file, the exclusion limit or another field differs)")
    # a claim read from an analysis above the exclusion limit is reported, and marked as not valid for a decision
    above_ids = [a["analysis_id"] for a in expected["exclusion_limit"]["analyses"]]
    listed = claims.get("claims") if claims is not None else None
    for claim in listed if isinstance(listed, list) else []:
        if (isinstance(claim, dict) and isinstance(claim.get("analysis_id"), str) and claim["analysis_id"] in above_ids
                and claim.get("valid_for_decision") is not False):
            out.append(f"{CLAIMS}: claim {_said(claim.get('claim_id'))} comes from analysis {_shown(claim['analysis_id'])}, which is above "
                       "the exclusion limit of the plan, and is not marked valid_for_decision false")
    if published is None and expected["outcome"] is None:
        if reserved or limits:
            out.append("README.md: has a study decision line or section and the folder has no study conclusion to check it against "
                       f"({CLAIMS} without study_conclusion, {ANALYSIS} without a decision)")
        return out
    above_limit = expected["exclusion_limit"]["above_limit"]
    notice = f"> **Study decision: {_outcome_label(expected)}.**"
    clauses_notice = _clauses_notice(expected["clauses"]) if "clauses" in expected else None
    # the sentence under the notice, as the generator writes it: it points to the section, so it carries the reserved words
    pointer = (f"> Copied by code from `study_decision.outcome` in [{ANALYSIS}]({ANALYSIS}); no person and no model writes "
               "this line, and no approval changes it."
               + (" Inconclusive is not a confirmation." if expected["outcome"] == "inconclusive" else "")
               + (" Not every clause of the decision rule was met." if clauses_notice is not None else "")
               + (" The exclusion limit of the plan was exceeded." if above_limit else "")
               + f" See [{CONCLUSION_HEADING[3:]}](#study-conclusion).")
    limit_line = f"{EXCLUSION_LINE} {'yes' if above_limit else 'no'}.**"
    rows = [f"| {_cell(a['analysis_id'])} | {_against_limit(a)} | {', '.join(_cell(c) for c in a['affected_clauses']) or 'none'} |"
            for a in expected["exclusion_limit"]["analyses"]]
    first_section = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
    # outside the generated lines the reserved words never appear: each generated line that carries them is taken once,
    # byte for byte, from what the README has
    outside = list(reserved)
    for generated in (notice, pointer, CONCLUSION_HEADING, *rows):
        if _has_reserved(generated) and generated in outside:
            outside.remove(generated)
    if lines.count(notice) != 1 or lines.index(notice) > first_section or outside:
        found = ", ".join(_shown(d) for d in outside[:3]) or "none"
        out.append(f"README.md: must open with exactly one study decision line, {notice[2:]} (copied from {ANALYSIS}), and must not "
                   f"say study decision or study conclusion outside the generated lines; found {found}")
    if lines.count(CONCLUSION_HEADING) != 1:
        out.append(f"README.md: the section {CONCLUSION_HEADING[3:]} must appear exactly once")
    if clauses_notice is not None and lines.count(clauses_notice) != 1:
        out.append(f"README.md: the {CONCLUSION_HEADING[3:]} section must say once which clauses were met, which could not be evaluated "
                   f"and which were not met (met under the combination rule, not by every clause): {_shown(clauses_notice[:160])}")
    if limits != [limit_line]:
        out.append(f"README.md: the {CONCLUSION_HEADING[3:]} section must say once {limit_line} (exclusion limit of the plan, from {ANALYSIS})")
    for a, row in zip(expected["exclusion_limit"]["analyses"], rows):
        if row not in lines:
            out.append(f"README.md: the {CONCLUSION_HEADING[3:]} section must list analysis {_shown(a['analysis_id'])} above the "
                       "exclusion limit, with the clauses it makes inconclusive")
    return out


def record_problems(files: dict[str, bytes]) -> list[str]:
    """Consistency of the record of an experiment folder (limitations, classification, analysis history, public export,
    collection entry point)."""
    prereg = _json_object(files, PREREGISTRATION)
    if prereg is None:
        return [f"{PREREGISTRATION}: must be a JSON object"] if PREREGISTRATION in files else []
    return [*_published_limitations_problems(files, prereg), *_classification_problems(files, prereg), *_history_problems(files),
            *_public_export_problems(files, prereg), *_collection_problems(files, prereg)]


def verify(folder_path: Path) -> list[str]:
    """All problems of one folder, one line each, without the folder prefix. Empty list = the folder is valid."""
    name = folder_path.name
    if not folder_path.is_dir() or folder_path.is_symlink():
        return ["not a folder"]
    problems: list[str] = []
    if not _matches(FOLDER_PATTERN, name):
        problems.append("folder name must be NNN-slug (three digits, a hyphen, lowercase letters, digits and hyphens)")
    files = _read_files(folder_path, problems)
    kind = folder_kind(set(files))
    for p in sorted(files, key=lambda x: x.encode("utf-8")):
        if p.endswith(".json") and _too_deep(files[p]):
            problems.append(f"{_shown(p)}: not valid JSON (nested too deep)")

    for p in sorted(files, key=lambda x: x.encode("utf-8")):
        if not is_allowed(p, kind):
            problems.append(f"{_shown(p)}: not on the list of allowed files")
    for p in required_files(kind):
        if p not in files:
            problems.append(f"{p}: required file is missing")
    if kind == "experiment":
        problems.extend(record_problems(files))
    problems.extend(conclusion_problems(files))
    if MANIFEST not in files:
        return problems

    raw = files[MANIFEST]
    found, declared = _manifest_problems(raw, name)
    problems.extend(found)
    if declared is None:
        return problems
    for p, f in declared.items():
        b = files.get(p)
        if b is None:
            if not is_allowed(p, kind):
                problems.append(f"{_shown(p)}: not on the list of allowed files (listed in {MANIFEST})")
            elif p not in required_files(kind):
                problems.append(f"{_shown(p)}: in {MANIFEST} but missing")
            continue
        if hashlib.sha256(b).hexdigest() != f.get("sha256"):
            problems.append(f"{_shown(p)}: sha256 differs from {MANIFEST}")
        if len(b) != f.get("bytes"):
            problems.append(f"{_shown(p)}: byte count differs from {MANIFEST}")
    for p in files:
        if p != MANIFEST and p not in declared and is_allowed(p, kind):
            problems.append(f"{_shown(p)}: not in {MANIFEST}")
    if not problems and raw != canonical_manifest(name, files):
        problems.append(f"{MANIFEST}: not canonical (bytes differ from the canonical manifest of the files)")
    return problems


def main(argv: list[str]) -> int:
    """Command line entry point. Returns the exit code: 0 when the folder is valid, 1 otherwise."""
    if len(argv) != 1:
        print("usage: python3 -I tools/verify_folder.py NNN-slug")
        return 1
    folder = Path(argv[0])
    label = _shown(folder.name)
    problems = verify(folder)
    for line in problems:
        print(f"{label}/{line}" if not line.startswith(("not a folder", "folder name")) else f"{label}: {line}")
    if problems:
        return 1
    count = sum(1 for p in folder.rglob("*") if p.is_file())
    print(f"{label}: OK ({count} files match {MANIFEST})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
