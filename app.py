import os
import re
import json
import csv
import io
import threading
import requests
from datetime import datetime, timezone, timedelta
from flask import Flask, jsonify, render_template, send_file, request
from dotenv import load_dotenv
import msal

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "invoice-secret-2024")

# ── Config ────────────────────────────────────────────────────────────────────
CLIENT_ID   = os.getenv("CLIENT_ID", "")
AUTHORITY   = "https://login.microsoftonline.com/consumers"
SCOPES      = ["Mail.Read", "User.Read"]
MAX_EMAILS  = int(os.getenv("MAX_EMAILS", 500))
REPORT_FILE = os.path.join(os.path.dirname(__file__), "report_data.json")
TOKEN_FILE  = os.path.join(os.path.dirname(__file__), "token_cache.json")
IST         = timezone(timedelta(hours=5, minutes=30))

INVOICE_RE = re.compile(r'\bINV-[A-Z0-9]+-[A-Z0-9]+-\d+\b', re.IGNORECASE)

# ── Device code flow state (shared across requests) ───────────────────────────
_device_flow_state = {
    "active":       False,
    "user_code":    "",
    "device_code":  None,
    "message":      "",
    "thread":       None,
    "token":        None,
    "user":         "",
    "error":        "",
}


# ── Token cache helpers ───────────────────────────────────────────────────────
def _load_cache():
    cache = msal.SerializableTokenCache()
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            cache.deserialize(f.read())
    return cache


def _save_cache(cache):
    if cache.has_state_changed:
        with open(TOKEN_FILE, "w") as f:
            f.write(cache.serialize())


def _build_app(cache=None):
    return msal.PublicClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        token_cache=cache or _load_cache(),
    )


# ── Auth helpers ──────────────────────────────────────────────────────────────
def get_access_token():
    """Try silent token first, else return None."""
    if not CLIENT_ID:
        return None
    cache = _load_cache()
    msal_app = _build_app(cache)
    accounts = msal_app.get_accounts()
    if accounts:
        result = msal_app.acquire_token_silent(SCOPES, account=accounts[0])
        _save_cache(cache)
        if result and "access_token" in result:
            return result["access_token"]
    return None


def _poll_device_code_in_background(flow, msal_app):
    """Run in a background thread — polls until user approves or timeout."""
    cache = _load_cache()
    result = msal_app.acquire_token_by_device_flow(flow)
    _save_cache(msal_app.token_cache)

    if "access_token" in result:
        # Fetch user info
        try:
            r = requests.get(
                "https://graph.microsoft.com/v1.0/me",
                headers={"Authorization": f"Bearer {result['access_token']}"},
                timeout=10,
            )
            user_info = r.json()
            _device_flow_state["user"] = user_info.get("mail") or user_info.get("userPrincipalName", "")
        except Exception:
            _device_flow_state["user"] = "Connected"
        _device_flow_state["token"] = result["access_token"]
        _device_flow_state["error"] = ""
    else:
        _device_flow_state["error"] = result.get("error_description", "Authentication failed")
        _device_flow_state["token"] = None

    _device_flow_state["active"] = False


def is_configured():
    return bool(CLIENT_ID and CLIENT_ID != "YOUR_CLIENT_ID_HERE")


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/config-status")
def config_status():
    return jsonify({"configured": is_configured()})


@app.route("/auth-status")
def auth_status():
    if not is_configured():
        return jsonify({"authenticated": False, "user": ""})

    # Check active device flow result
    if _device_flow_state["token"]:
        return jsonify({"authenticated": True, "user": _device_flow_state["user"]})

    # Try silent token
    token = get_access_token()
    if token:
        cache = _load_cache()
        msal_app_obj = _build_app(cache)
        accounts = msal_app_obj.get_accounts()
        user = accounts[0].get("username", "Connected") if accounts else "Connected"
        _device_flow_state["token"] = token
        _device_flow_state["user"] = user
        return jsonify({"authenticated": True, "user": user})

    return jsonify({"authenticated": False, "user": ""})


@app.route("/start-login", methods=["POST"])
def start_login():
    """Initiate the device code flow — returns the user code and verification URL."""
    if not is_configured():
        return jsonify({"error": "CLIENT_ID not set in .env"}), 400

    msal_app_obj = _build_app()
    flow = msal_app_obj.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        return jsonify({"error": "Failed to start device flow: " + str(flow)}), 500

    _device_flow_state.update({
        "active":      True,
        "user_code":   flow["user_code"],
        "message":     flow["message"],
        "token":       None,
        "error":       "",
    })

    # Poll in background so the browser stays responsive
    t = threading.Thread(target=_poll_device_code_in_background, args=(flow, msal_app_obj), daemon=True)
    t.start()
    _device_flow_state["thread"] = t

    return jsonify({
        "user_code":        flow["user_code"],
        "verification_uri": flow["verification_uri"],
        "message":          flow["message"],
        "expires_in":       flow.get("expires_in", 900),
    })


@app.route("/login-status")
def login_status():
    """Polls the result of the device code flow."""
    if _device_flow_state["token"]:
        return jsonify({"status": "authenticated", "user": _device_flow_state["user"]})
    if _device_flow_state["error"]:
        return jsonify({"status": "error", "error": _device_flow_state["error"]})
    if _device_flow_state["active"]:
        return jsonify({"status": "pending"})
    return jsonify({"status": "idle"})


@app.route("/logout", methods=["POST"])
def logout():
    _device_flow_state.update({"token": None, "user": "", "active": False, "error": ""})
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)
    return jsonify({"success": True})


@app.route("/sync", methods=["POST"])
def sync():
    token = _device_flow_state.get("token") or get_access_token()
    if not token:
        return jsonify({"error": "Not authenticated. Please sign in first."}), 401

    headers = {
        "Authorization": f"Bearer {token}",
        "ConsistencyLevel": "eventual",
    }
    all_emails = []
    url = (
        "https://graph.microsoft.com/v1.0/me/messages"
        "?$select=id,from,toRecipients,ccRecipients,subject,receivedDateTime,hasAttachments"
        "&$top=50"
        "&$orderby=receivedDateTime desc"
    )

    fetched = 0
    while url and fetched < MAX_EMAILS:
        resp = requests.get(url, headers=headers, timeout=30)
        if resp.status_code == 401:
            _device_flow_state["token"] = None
            return jsonify({"error": "Session expired. Please sign in again."}), 401
        if not resp.ok:
            return jsonify({"error": f"Graph API error {resp.status_code}: {resp.text[:200]}"}), 500

        data = resp.json()
        messages = data.get("value", [])
        url = data.get("@odata.nextLink")

        for msg in messages:
            if fetched >= MAX_EMAILS:
                break
            subject = msg.get("subject", "")
            inv_match = INVOICE_RE.search(subject)
            if not inv_match:
                continue

            invoice_number = inv_match.group(0).upper()
            fetched += 1

            from_email = (msg.get("from") or {}).get("emailAddress", {}).get("address", "")
            to_emails  = "; ".join(r["emailAddress"]["address"] for r in (msg.get("toRecipients") or []))
            cc_emails  = "; ".join(r["emailAddress"]["address"] for r in (msg.get("ccRecipients") or []))

            raw_dt = msg.get("receivedDateTime", "")
            try:
                dt_utc = datetime.strptime(raw_dt, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                dt_ist = dt_utc.astimezone(IST)
                date_str = dt_ist.strftime("%d-%m-%Y")
                time_str = dt_ist.strftime("%I:%M %p")
            except Exception:
                date_str, time_str = raw_dt[:10], ""

            # Fetch attachment names if any
            att_names = []
            if msg.get("hasAttachments"):
                try:
                    att_resp = requests.get(
                        f"https://graph.microsoft.com/v1.0/me/messages/{msg['id']}/attachments"
                        "?$select=name",
                        headers=headers, timeout=15,
                    )
                    if att_resp.ok:
                        att_names = [a.get("name", "") for a in att_resp.json().get("value", [])]
                except Exception:
                    pass

            all_emails.append({
                "from":           from_email,
                "to":             to_emails,
                "cc":             cc_emails,
                "subject":        subject,
                "invoice_number": invoice_number,
                "date":           date_str,
                "time":           time_str,
                "attachments":    "; ".join(att_names) if att_names else "—",
            })

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(all_emails, f, indent=2, ensure_ascii=False)

    return jsonify({"success": True, "count": len(all_emails)})


@app.route("/report")
def report():
    if not os.path.exists(REPORT_FILE):
        return jsonify([])
    with open(REPORT_FILE, encoding="utf-8") as f:
        return jsonify(json.load(f))


@app.route("/export")
def export():
    if not os.path.exists(REPORT_FILE):
        return jsonify({"error": "No report data. Run a sync first."}), 404
    with open(REPORT_FILE, encoding="utf-8") as f:
        data = json.load(f)
    if not data:
        return jsonify({"error": "Report is empty."}), 404

    output = io.StringIO()
    fields = ["from", "to", "cc", "subject", "invoice_number", "date", "time", "attachments"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    writer.writerows(data)
    output.seek(0)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"invoice_report_{ts}.csv",
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", 5000))
    print("\n" + "=" * 55)
    print("  Invoice Report Generator — Starting...")
    print(f"  Local URL: http://localhost:{port}")
    print("=" * 55 + "\n")
    app.run(host="0.0.0.0", port=port, debug=False)


