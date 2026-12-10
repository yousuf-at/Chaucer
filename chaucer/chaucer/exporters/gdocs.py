"""Google Docs: connect a Google account (Drive), upload the post as a native Google Doc.

The Word export is uploaded with conversion to application/vnd.google-apps.document,
so headings, links, lists, tables and the images all come through.
Needs an OAuth client from Google Cloud Console saved as data/secrets/google_client.json
(see README). Uses the narrow drive.file scope: Chaucer can only see files it created.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from ..config import SECRETS_DIR

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
CLIENT_FILE = SECRETS_DIR / "google_client.json"
TOKEN_FILE = SECRETS_DIR / "google_token.json"
CALLBACK_PATH = "/auth/google/callback"
_flows: dict[str, object] = {}


def status() -> dict:
    return {"client_configured": CLIENT_FILE.exists(), "connected": TOKEN_FILE.exists()}


def save_client(raw: bytes) -> None:
    data = json.loads(raw)
    if not ("installed" in data or "web" in data):
        raise ValueError("That doesn't look like a Google OAuth client JSON (expected 'installed' or 'web').")
    CLIENT_FILE.write_bytes(raw)
    os.chmod(CLIENT_FILE, 0o600)


def begin(redirect_base: str) -> str:
    from google_auth_oauthlib.flow import Flow
    if not CLIENT_FILE.exists():
        raise ValueError("Upload your Google OAuth client JSON first (Settings → Google Docs).")
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")   # loopback http redirect
    flow = Flow.from_client_secrets_file(str(CLIENT_FILE), scopes=SCOPES,
                                         redirect_uri=redirect_base.rstrip("/") + CALLBACK_PATH)
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    _flows[state] = flow
    return url


def complete(full_url: str, state: str) -> None:
    flow = _flows.pop(state, None)
    if flow is None:
        raise ValueError("Google sign-in expired. Try connecting again.")
    flow.fetch_token(authorization_response=full_url)
    TOKEN_FILE.write_text(flow.credentials.to_json(), encoding="utf-8")
    os.chmod(TOKEN_FILE, 0o600)


def disconnect() -> None:
    TOKEN_FILE.unlink(missing_ok=True)


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if not TOKEN_FILE.exists():
        raise ValueError("Connect Google Drive first (Settings → Google Docs).")
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds


def upload_as_doc(docx_path: Path, title: str, folder_id: str = "") -> dict:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    service = build("drive", "v3", credentials=_creds(), cache_discovery=False)
    body = {"name": title or docx_path.stem, "mimeType": "application/vnd.google-apps.document"}
    if folder_id:
        body["parents"] = [folder_id]
    media = MediaFileUpload(str(docx_path),
                            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            resumable=True)
    f = service.files().create(body=body, media_body=media, fields="id,webViewLink").execute()
    return {"ok": True, "id": f["id"], "url": f.get("webViewLink")}
