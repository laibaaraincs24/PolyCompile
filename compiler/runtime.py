"""PolyCompile remote runtime using OnlineCompiler's isolated execution API."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LANGUAGES = {"python", "c", "cpp", "java", "javascript"}
COMPILERS = {
    "python": "python-3.14",
    "c": "gcc-15",
    "cpp": "g++-15",
    "java": "openjdk-25",
    "javascript": "nodejs-24",
}
API_URL = "https://api.onlinecompiler.io/api/run-code-sync/"
TIMEOUT_SECONDS = 12
MAX_SOURCE_BYTES = 100 * 1024  # Provider limit: 100 KB
MAX_INPUT_BYTES = 64 * 1024
MAX_OUTPUT_CHARS = 40_000


def _api_key() -> str | None:
    """Read the key from the host environment, or the local project .env file."""
    key = os.environ.get("ONLINECOMPILER_API_KEY", "").strip()
    if key:
        return key

    # runtime.py is in <project>/compiler/, so .env is one directory above.
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() == "ONLINECOMPILER_API_KEY":
                value = value.strip().strip('"').strip("'")
                if value:
                    os.environ["ONLINECOMPILER_API_KEY"] = value
                    return value
    return None


def available_runtimes() -> dict:
    """Report remote runtimes as available when the API key is configured."""
    configured = bool(_api_key())
    return {
        language: {
            "available": configured,
            "tools": {"OnlineCompiler API": configured},
        }
        for language in LANGUAGES
    }


def run_code(source: str, language: str, stdin: str = "") -> dict:
    if not isinstance(language, str):
        raise ValueError("Language must be a string.")
    language = language.lower().strip()
    if language not in LANGUAGES:
        raise ValueError("Unsupported language. Choose Python, C, C++, Java, or JavaScript.")
    if not isinstance(source, str):
        raise ValueError("Source code must be text.")
    if not source.strip():
        raise ValueError("Please enter source code.")
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError("Source code exceeds the 100 KB execution limit.")
    if not isinstance(stdin, str):
        raise ValueError("Program input must be text.")
    if len(stdin.encode("utf-8")) > MAX_INPUT_BYTES:
        raise ValueError("Program input exceeds the 64 KB limit.")

    key = _api_key()
    if not key:
        return _failure(
            "setup",
            "OnlineCompiler API key not found. Set ONLINECOMPILER_API_KEY in the project .env file or hosting environment.",
        )

    payload = {
        "compiler": COMPILERS[language],
        "code": source,
        "input": stdin,
        "time_limit": TIMEOUT_SECONDS,
    }
    request = Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": key,
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            details = json.loads(error.read().decode("utf-8"))
            message = details.get("error") or details.get("message") or str(details)
        except Exception:
            message = "The code execution service returned an HTTP error."
        if error.code == 401 or error.code == 403:
            message = "OnlineCompiler authentication failed. Check the API key in your .env file."
        elif error.code == 429:
            message = "OnlineCompiler rate or usage limit reached. Please wait or check your API usage."
        phase = "validation" if error.code == 400 else "setup"
        return _failure(phase, message, http_status=error.code)
    except (URLError, TimeoutError, OSError) as error:
        return _failure("setup", f"Could not connect to OnlineCompiler: {error}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _failure("setup", "OnlineCompiler returned an unreadable response. Please try again.")

    exit_code = result.get("exit_code")
    success = result.get("status") == "success" and exit_code == 0
    stdout = (result.get("output") or "")[:MAX_OUTPUT_CHARS]
    stderr = (result.get("error") or "")[:MAX_OUTPUT_CHARS]
    timed_out = exit_code == 124

    if timed_out and not stderr:
        stderr = f"Execution stopped: time limit ({TIMEOUT_SECONDS}s) exceeded."

    return {
        "success": success,
        "phase": "run",
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": timed_out,
        "truncated": bool(result.get("truncated"))
        or len(result.get("output") or "") > MAX_OUTPUT_CHARS
        or len(result.get("error") or "") > MAX_OUTPUT_CHARS,
        "message": "Program finished." if success else "Program exited with an error.",
        "execution_time": result.get("time"),
        "total_time": result.get("total"),
        "memory": result.get("memory"),
    }


def _failure(phase: str, message: str, http_status: int | None = None) -> dict:
    result = {
        "success": False,
        "phase": phase,
        "exit_code": None,
        "stdout": "",
        "stderr": message,
        "timed_out": False,
        "truncated": False,
        "message": message,
    }
    if http_status is not None:
        result["http_status"] = http_status
    return result
