"""Guarded entry point for rerunning the collection with your own API key.

Use this file, not `run.py`, when you rerun the collection:

    RUN_ID=... EXPERIMENT_ID=... OPENAI_API_KEY=... python -I collect.py

(`-I` is Python's isolated mode: the interpreter ignores the `PYTHON*` environment variables and does not import
code from the current directory or from the user's site directory. The collector uses the standard library only.)

`run.py` is the collector of this study. It is published byte for byte as it was recorded when the plan was
approved (its SHA-256 is fixed in `preregistration.json`), so it cannot be edited. A collector that attaches
an API key to a request and follows HTTP redirects with the default handler of `urllib` would copy the
`Authorization` header to the redirect target: if the API ever answered an authenticated request with a
redirect to another host, the key would follow it.

This entry point closes that gap without changing `run.py`:

1. it reads `run.py` once and checks that those bytes have the SHA-256 recorded in `preregistration.json`
   (`run_py_sha256`; in a folder without that file, the SHA-256 listed for `run.py` in `manifest.json`);
2. it installs a process-wide `urllib` opener that follows a redirect only when every header of the request is
   in a short list of harmless ones (`HARMLESS_HEADERS`), the address of the request carries no user name or
   password, and no query parameter of it is named like a credential (key, token, secret). Any other request
   is treated as carrying a credential: its redirect is refused, the request fails, and nothing is sent to the
   redirect target. The body of a request is not a reason to refuse: `urllib` never sends the body of a
   redirected request to the target (it refuses to redirect a POST answered with 307 or 308, and turns the
   others into a GET without body);
3. it runs exactly the bytes it checked, unchanged, with the same arguments and environment.

Requests without credentials (the dataset download) still follow redirects as before.

What this does and does not guarantee:

- The check in step 1 guarantees that the `run.py` that runs has the bytes of the hash recorded in this folder.
  It does not protect against someone who changes `run.py` and the record together. The anchor against that
  is the git history of the public repository: compare this folder with the published commit.
- The guard in step 2 covers the default opener of `urllib` (`urllib.request.urlopen`), which is what the
  recorded `run.py` uses for every request. It does not cover other HTTP libraries.

Exit code: the exit code of `run.py`; 2 if `run.py` does not match the recorded hash (nothing is run); 3 if
any redirect was refused during the run, whatever else happened in it.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import threading
import traceback
import types
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
COLLECTOR = HERE / "run.py"
PREREGISTRATION = HERE / "preregistration.json"
MANIFEST = HERE / "manifest.json"

# The only headers a request may have for its redirect to be followed. Any other header (Authorization, Cookie,
# an API key header under any name) makes the request count as carrying a credential.
HARMLESS_HEADERS = frozenset({"content-type", "accept", "accept-encoding", "user-agent", "host", "content-length", "connection"})
# A query parameter with one of these words in its name (key, api_key, apikey, access_token, client_secret...)
# makes the request count as carrying a credential.
CREDENTIAL_PARAMETER = re.compile(r"key|token|secret")
_PRINTABLE = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:[]/+")

EXIT_COLLECTOR_MODIFIED = 2
EXIT_REDIRECT_REFUSED = 3

_refused: list[str] = []
_refused_lock = threading.Lock()


def _origin(url: str) -> str:
    """scheme://host:port of an address, for messages: no user name or password, no path, no control characters.
    The redirect target is chosen by the server, so nothing of it is printed as it came."""
    try:
        p = urllib.parse.urlsplit(url)
        host, port = p.hostname or "", p.port
    except ValueError:
        return "an address that could not be read"
    if ":" in host:
        host = f"[{host}]"
    text = f"{p.scheme}://{host}" + (f":{port}" if port is not None else "")
    return "".join(c if c in _PRINTABLE else "?" for c in text)[:200]


def carries_credentials(req: urllib.request.Request) -> bool:
    """True unless every header of the request is harmless and its address has no user name, no password and
    no query parameter named like a credential."""
    try:
        p = urllib.parse.urlsplit(req.full_url)
        in_address = p.username is not None or p.password is not None or any(
            CREDENTIAL_PARAMETER.search(name.lower()) for name, _ in urllib.parse.parse_qsl(p.query, keep_blank_values=True))
    except ValueError:
        in_address = True
    return in_address or any(name.lower() not in HARMLESS_HEADERS for name, _ in req.header_items())


class RefuseAuthenticatedRedirect(urllib.request.HTTPRedirectHandler):
    """Refuses any redirect (301, 302, 303, 307, 308) of a request that may carry a credential."""

    # Python before 3.11 does not route 308 through the redirect handler: the answer would surface as a plain
    # HTTP error (the credential is not sent either way) and the refusal would not be counted. Routing it here
    # makes 308 behave like the other redirects on every supported Python (3.9 or later).
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if carries_credentials(req):
            note = (f"redirect refused: a request to {_origin(req.full_url)} that may carry a credential was answered "
                    f"with HTTP {int(code)} pointing to {_origin(newurl)}; nothing was sent there")
            with _refused_lock:
                _refused.append(note)
            # HTTPError, not URLError: a collector that retries connection errors does not repeat the request.
            raise urllib.error.HTTPError(req.full_url, code, note, headers, io.BytesIO(note.encode()))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def install_guard() -> None:
    """Every later `urllib.request.urlopen` call in this process goes through the guard."""
    urllib.request.install_opener(urllib.request.build_opener(RefuseAuthenticatedRedirect))


def refused_redirects() -> list[str]:
    with _refused_lock:
        return list(_refused)


def recorded_sha256() -> tuple[str | None, str]:
    """The SHA-256 recorded for run.py and the file that records it. An unreadable record counts as no record."""
    try:
        if PREREGISTRATION.is_file():
            value = json.loads(PREREGISTRATION.read_text(encoding="utf-8")).get("run_py_sha256")
            return (value if isinstance(value, str) else None), PREREGISTRATION.name
        if MANIFEST.is_file():
            files = json.loads(MANIFEST.read_text(encoding="utf-8")).get("files", [])
            value = next((f.get("sha256") for f in files if f.get("path") == COLLECTOR.name), None)
            return (value if isinstance(value, str) else None), MANIFEST.name
    except (OSError, ValueError, AttributeError, TypeError):
        return None, "the record could not be read"
    return None, "no record found"


def collector_matches_record(source: bytes) -> tuple[bool, str]:
    """Whether these bytes of run.py have the recorded SHA-256."""
    actual = hashlib.sha256(source).hexdigest()
    expected, where = recorded_sha256()
    return expected is not None and actual == expected, f"run.py sha256 {actual}, recorded {expected} ({where})"


def run_collector(source: bytes, argv: list[str]) -> int:
    """Runs the checked bytes as the main program (what `python run.py` would do) and returns its exit code."""
    module = types.ModuleType("__main__")
    module.__file__ = str(COLLECTOR)
    saved_main, saved_argv = sys.modules["__main__"], sys.argv
    sys.modules["__main__"] = module
    sys.argv = [str(COLLECTOR), *argv]
    try:
        exec(compile(source, str(COLLECTOR), "exec", dont_inherit=True), module.__dict__)
        return 0
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)   # sys.exit("message"): Python prints the message and exits with 1
        return 1
    finally:
        sys.modules["__main__"], sys.argv = saved_main, saved_argv


def main(argv: list[str]) -> int:
    try:
        source = COLLECTOR.read_bytes()
    except OSError:
        print("collect.py: run.py could not be read; nothing was run", file=sys.stderr)
        return EXIT_COLLECTOR_MODIFIED
    ok, detail = collector_matches_record(source)
    if not ok:
        print(f"collect.py: run.py is not the recorded collector ({detail}); nothing was run", file=sys.stderr)
        return EXIT_COLLECTOR_MODIFIED
    install_guard()
    try:
        code = run_collector(source, argv)
    except BaseException:  # noqa: BLE001 - an error or an interruption of run.py: a refusal still decides the exit code
        if not refused_redirects():
            raise
        traceback.print_exc()
        code = 1
    refused = refused_redirects()
    if refused:
        print(f"collect.py: {len(refused)} redirect(s) of requests that may carry a credential were refused. "
              f"First: {refused[0]}", file=sys.stderr)
        return EXIT_REDIRECT_REFUSED
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
