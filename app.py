from flask import Flask, render_template, jsonify, request
from compiler.pipeline import compile_code  # noqa: F401  (kept for tests / scripts)
from compiler.analysis import analyze_code
from compiler.runtime import run_code, available_runtimes
from tests.test_suite import run_test_suite

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 256 * 1024  # 256 KB source limit available


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"status": "success", "message": "PolyCompile backend is connected!"})


@app.route("/test-suite", methods=["GET"])
def test_suite():
    return jsonify(run_test_suite())


@app.route("/runtimes", methods=["GET"])
def runtimes():
    return jsonify(available_runtimes())


@app.route("/run", methods=["POST"])
def run_program():
    data = request.get_json(silent=True) or {}
    try:
        result = run_code(data.get("code", ""), data.get("language", "python"), data.get("stdin", ""))
        status_code = 200 if result.get("success") else (503 if result.get("phase") == "setup" else 400)
        return jsonify(result), status_code
    except (ValueError, TypeError) as error:
        return jsonify({"success": False, "phase": "validation", "message": str(error), "stderr": str(error)}), 400
    except RuntimeError as error:
        return jsonify({"success": False, "phase": "setup", "message": str(error), "stderr": str(error)}), 503


@app.route("/compile", methods=["POST"])
def compile_program():
    data = request.get_json(silent=True) or {}
    source_code = data.get("code", "")
    language = data.get("language", "python")

    if not isinstance(source_code, str):
        return jsonify({"success": False, "error": "Source code must be text."}), 400
    if not isinstance(language, str):
        return jsonify({"success": False, "error": "Language must be a string."}), 400
    if not source_code.strip():
        return jsonify({"success": False, "error": "Please enter source code."}), 400

    try:
        # analyze_code never raises for faulty user code: it returns the stage where compilation stopped.
        result = analyze_code(source_code, language)
        return jsonify({"success": True, "result": result})
    except (SyntaxError, NameError, TypeError, ValueError, ZeroDivisionError) as error:
        return jsonify({"success": False, "error": str(error), "error_type": type(error).__name__}), 400
    except RuntimeError as error:
        return jsonify({"success": False, "error": str(error), "error_type": "FrontendUnavailable"}), 503
    except Exception:
        app.logger.exception("Unexpected compiler error")
        return jsonify({"success": False, "error": "An internal compiler error occurred. Check the terminal for details."}), 500


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify({"success": False, "error": "Source code is too large. Maximum size is 256 KB."}), 413


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
