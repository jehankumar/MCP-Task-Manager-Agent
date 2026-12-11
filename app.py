import asyncio
from flask import Flask, render_template, request, jsonify

from agent import process_message, execute_pending_action, cancel_pending_action

app = Flask(__name__)


def root_error(e):
    """Unwrap anyio/ExceptionGroup wrappers to show the real error."""
    while getattr(e, "exceptions", None):
        e = e.exceptions[0]
    return f"{type(e).__name__}: {e}"


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat():
    try:
        message = (request.get_json() or {}).get("message", "").strip()
        if not message:
            return jsonify({"success": False, "error": "Message cannot be empty."}), 400
        return jsonify({"success": True, "response": asyncio.run(process_message(message))})
    except Exception as e:
        return jsonify({"success": False, "error": root_error(e)}), 500


@app.route("/confirm", methods=["POST"])
def confirm():
    try:
        confirmed = (request.get_json() or {}).get("confirmed", False)
        result = asyncio.run(execute_pending_action()) if confirmed else cancel_pending_action()
        return jsonify({"success": True, "response": result})
    except Exception as e:
        return jsonify({"success": False, "error": root_error(e)}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)