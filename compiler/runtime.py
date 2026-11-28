"""Run source with the real language toolchain installed on the host.

This is a local educational runner, not a security sandbox. Only run code you trust.
"""
from __future__ import annotations
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

LANGUAGES = {"python", "c", "cpp", "java", "javascript"}
TIMEOUT_SECONDS = 12
MAX_SOURCE_BYTES = 128 * 1024
MAX_OUTPUT_CHARS = 40_000


def _tool(name: str) -> str | None:
    return shutil.which(name)


def available_runtimes() -> dict:
    checks = {
        "python": ("python", "python3"),
        "c": ("gcc", "clang"),
        "cpp": ("g++", "clang++"),
        "java": ("javac", "java"),
        "javascript": ("node",),
    }
    result = {}
    for lang, tools in checks.items():
        detected = {name: bool(_tool(name)) for name in tools}
        result[lang] = {"available": all(detected.values()) if lang == "java" else any(detected.values()),
                        "tools": detected}
    return result


def _run(command: list[str], cwd: Path, stdin: str = "") -> dict:
    """Run a tool with bounded file-backed output; this is not a sandbox."""
    import tempfile
    preexec = None
    if os.name == "posix":
        def _limits():
            import resource
            resource.setrlimit(resource.RLIMIT_FSIZE, (2 * 1024 * 1024, 2 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        preexec = _limits
    with tempfile.TemporaryFile(mode="w+b") as stdout_file, tempfile.TemporaryFile(mode="w+b") as stderr_file:
        try:
            child_env=os.environ.copy()
            child_env["NO_COLOR"]="1"
            child_env["FORCE_COLOR"]="0"
            completed = subprocess.run(command, cwd=str(cwd), input=stdin.encode("utf-8"),
                stdout=stdout_file, stderr=stderr_file, timeout=TIMEOUT_SECONDS,
                check=False, shell=False, env=child_env, preexec_fn=preexec)
            stdout_file.seek(0); stderr_file.seek(0)
            out=stdout_file.read(MAX_OUTPUT_CHARS+1); err=stderr_file.read(MAX_OUTPUT_CHARS+1)
            stdout_text=out[:MAX_OUTPUT_CHARS].decode("utf-8",errors="replace").replace(str(cwd), "<workdir>")
            stderr_text=err[:MAX_OUTPUT_CHARS].decode("utf-8",errors="replace").replace(str(cwd), "<workdir>")
            return {"success": completed.returncode == 0, "exit_code": completed.returncode,
                "stdout": stdout_text,
                "stderr": stderr_text,
                "timed_out": False, "truncated": len(out)>MAX_OUTPUT_CHARS or len(err)>MAX_OUTPUT_CHARS}
        except subprocess.TimeoutExpired:
            stdout_file.seek(0); stderr_file.seek(0)
            out=stdout_file.read(MAX_OUTPUT_CHARS).decode("utf-8",errors="replace").replace(str(cwd), "<workdir>")
            err=stderr_file.read(MAX_OUTPUT_CHARS).decode("utf-8",errors="replace").replace(str(cwd), "<workdir>")
            return {"success": False, "exit_code": None, "stdout": out,
                "stderr": (err + f"\nExecution stopped: time limit ({TIMEOUT_SECONDS}s) exceeded.")[:MAX_OUTPUT_CHARS],
                "timed_out": True, "truncated": False}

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
        raise ValueError("Source code exceeds the 128 KB limit.")
    if not isinstance(stdin, str):
        raise ValueError("Program input must be text.")
    if len(stdin.encode("utf-8")) > 64 * 1024:
        raise ValueError("Program input exceeds the 64 KB limit.")

    with tempfile.TemporaryDirectory(prefix="polycompile_") as tmp:
        folder = Path(tmp)
        if language == "python":
            tool = _tool("python") or _tool("python3")
            if not tool: return _missing("Python 3", "python")
            file = folder / "main.py"; file.write_text(source, encoding="utf-8")
            command = [tool, "-I", str(file)]
        elif language == "javascript":
            tool = _tool("node")
            if not tool: return _missing("Node.js", "node")
            file = folder / "main.js"; file.write_text(source, encoding="utf-8")
            command = [tool, str(file)]
        elif language in ("c", "cpp"):
            compiler = (_tool("gcc") or _tool("clang")) if language == "c" else (_tool("g++") or _tool("clang++"))
            if not compiler: return _missing("GCC/Clang" if language == "c" else "G++/Clang++", "gcc" if language == "c" else "g++")
            suffix = ".c" if language == "c" else ".cpp"
            file = folder / ("main" + suffix); file.write_text(source, encoding="utf-8")
            binary = folder / ("program.exe" if os.name == "nt" else "program")
            flags = ["-std=c11", "-Wall", "-Wextra"] if language == "c" else ["-std=c++17", "-Wall", "-Wextra"]
            built = _run([compiler, *flags, str(file), "-o", str(binary)], folder)
            if not built["success"]:
                return {**built, "phase": "compile", "message": "Compilation failed. See compiler diagnostics in stderr."}
            command = [str(binary)]
        else:  # Java
            javac, java = _tool("javac"), _tool("java")
            if not javac or not java: return _missing("JDK (javac and java)", "javac")
            # A package-free Main class is the standard single-file entry point for this runner.
            file = folder / "Main.java"; file.write_text(source, encoding="utf-8")
            built = _run([javac, str(file)], folder)
            if not built["success"]:
                return {**built, "phase": "compile", "message": "Java compilation failed. Use a package-free Main class."}
            command = [java, "-cp", str(folder), "Main"]
        result = _run(command, folder, stdin)
        result["phase"] = "run"
        result["message"] = "Program finished." if result["success"] else "Program exited with an error."
        return result


def _missing(label: str, executable: str) -> dict:
    return {"success": False, "phase": "setup", "exit_code": None,
            "stdout": "", "stderr": f"{label} is not installed or not available on PATH. Install it, restart the terminal, and try again.",
            "timed_out": False, "truncated": False, "message": f"Missing runtime: {executable}."}
