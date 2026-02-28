# 📋 Invoice Report Generator — Setup Guide

No passwords or Azure registration needed! The app reads directly from your **Outlook desktop app** via Windows automation.

---

## Prerequisites

- ✅ **Microsoft Outlook** desktop app installed and open
- ✅ **Python 3** installed
- ✅ **Windows** (required for Outlook COM automation)

---

## Step 1 — Install Dependencies

Open a terminal / Command Prompt in this folder and run:

```bash
pip install -r requirements.txt
```

This installs `flask`, `pywin32`, and `python-dotenv`.

---

## Step 2 — Make sure Outlook is open

The app connects to the Outlook desktop application that is already running and logged in on your PC. Just make sure Outlook is open before starting the app.

---

## Step 3 — Run the app

```bash
python app.py
```

Then open your browser to 👉 **[http://localhost:5000](http://localhost:5000)**

---

## Step 4 — Generate your report

1. The app will automatically detect your Outlook connection
2. Click **"🔄 Sync Mailbox"** — it will scan your Inbox for emails with `INV-*` invoice numbers in the subject
3. The report table fills with: **From, To, CC, Subject, Invoice #, Date (IST), Time (IST), Document Name**
4. Click **"📥 Export CSV"** to download the report

---

## 🔒 Privacy & Security

- Runs **100% locally** — no data leaves your computer
- Reads emails through the **Outlook desktop app** you're already logged into
- **Read-only** — cannot send, delete or modify anything

---

## 🏢 Works with Apexon Company Email

When using the company Outlook account, everything works the same way — simply use the company Outlook desktop app profile. No configuration changes needed.

---

## ❓ Common Issues

| Issue | Fix |
|---|---|
| `Cannot connect to Outlook` | Make sure Outlook desktop app is open |
| `pywintypes` error | Run `pip install pywin32` again |
| No emails showing after sync | Check that your Inbox has emails with `INV-` in the subject |
| Outlook security prompt | Click "Allow" or "Yes" if Outlook asks if Python can access your data |
