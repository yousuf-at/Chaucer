"""Sign in with ChatGPT (plan usage) for a locally hosted app.

A Python port of the flow in OpenAI's sign-in-with-chatgpt-devkit
(packages/local/src/oauth.ts): OAuth 2.0 authorization code + PKCE against
auth.openai.com, dynamic client registration via `dynamic_agent_client`, a
loopback redirect on 127.0.0.1, and the `chatgpt.tokens.use.direct` scope so
Responses API calls are billed to the user's ChatGPT plan instead of an API key.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

from .config import APP_NAME, SECRETS_DIR

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
CALLBACK_PATH = "/auth/callback"   # same loopback path as OpenAI's DevKit
STORE = SECRETS_DIR / "chatgpt.json"
_lock = threading.RLock()
_pending: dict[str, dict] = {}       # state -> {verifier, nonce, redirect_uri, created}
_discovery: dict | None = None
_jwks: dict[str, jwt.PyJWKClient] = {}


class AuthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _random() -> str:
    return _b64url(secrets.token_bytes(32))


def discovery() -> dict:
    global _discovery
    if _discovery is None:
        try:
            r = httpx.get(f"{ISSUER}/.well-known/openid-configuration", timeout=15)
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise AuthError("network_error", f"Couldn't reach auth.openai.com ({e}). Check your connection.")
        if r.status_code != 200 or data.get("issuer") != ISSUER:
            raise AuthError("discovery_failed", "ChatGPT sign-in configuration could not be verified.")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not str(data.get(key, "")).startswith(ISSUER + "/"):
                raise AuthError("discovery_failed", "ChatGPT sign-in configuration could not be verified.")
        _discovery = data
    return _discovery


# ---------------------------------------------------------------- storage

def _load() -> dict:
    with _lock:
        if STORE.exists():
            try:
                return json.loads(STORE.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
        return {}


def _save(data: dict) -> None:
    with _lock:
        tmp = STORE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, STORE)


def status() -> dict:
    data = _load()
    connected = bool(data.get("credentials", {}).get("refresh_token") or data.get("credentials", {}).get("access_token"))
    return {
        "connected": connected,
        "email": data.get("identity", {}).get("email"),
        "name": data.get("identity", {}).get("name"),
        "plan_usage": "chatgpt.tokens.use.direct" in data.get("scopes", []),
    }


# ---------------------------------------------------------------- authorize

def begin(redirect_base: str, reconsent: bool = False) -> str:
    """Return the URL to send the browser to. redirect_base must be http://127.0.0.1:<port>."""
    if not redirect_base.startswith("http://127.0.0.1:"):
        raise AuthError("bad_host", "Open Chaucer at http://127.0.0.1:<port> (not localhost) to sign in with ChatGPT.")
    prev = _load()
    state, nonce, verifier = _random(), _random(), _random()
    redirect_uri = redirect_base.rstrip("/") + CALLBACK_PATH
    with _lock:
        now = time.time()
        for s in [s for s, p in _pending.items() if now - p["created"] > 900]:
            _pending.pop(s, None)
        _pending[state] = {"verifier": verifier, "nonce": nonce, "redirect_uri": redirect_uri, "created": now}
    params = {
        "client_id": prev.get("client_id") or "dynamic_agent_client",
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "resource": RESOURCE,
        "state": state,
        "nonce": nonce,
        "code_challenge_method": "S256",
        "code_challenge": _b64url(hashlib.sha256(verifier.encode()).digest()),
    }
    if not prev.get("client_id"):
        params["agent_name_hint"] = APP_NAME
    if prev.get("identity", {}).get("email"):
        params["login_hint"] = prev["identity"]["email"]
    if reconsent:
        params["prompt"] = "consent"
    return str(httpx.URL(discovery()["authorization_endpoint"], params=params))


def _token_request(body: dict) -> dict:
    r = httpx.post(discovery()["token_endpoint"], data=body,
                   headers={"accept": "application/json"}, timeout=30)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200:
        code = data.get("error") if isinstance(data, dict) else None
        raise AuthError(code or "token_error", data.get("error_description") or f"Token request failed ({r.status_code}).")
    return data


def _verify_id_token(id_token: str, client_id: str, nonce: str | None) -> dict:
    uri = discovery()["jwks_uri"]
    client = _jwks.setdefault(uri, jwt.PyJWKClient(uri, timeout=15))
    try:
        key = client.get_signing_key_from_jwt(id_token)
        payload = jwt.decode(id_token, key.key, algorithms=["RS256"], audience=client_id,
                             issuer=ISSUER, leeway=5,
                             options={"require": ["iss", "aud", "exp", "iat", "sub"]})
    except jwt.PyJWTError as e:
        raise AuthError("invalid_id_token", f"The ChatGPT identity could not be verified ({e}).")
    if nonce is not None and payload.get("nonce") != nonce:
        raise AuthError("invalid_id_token", "Sign-in nonce mismatch. Please try again.")
    if payload.get("azp") not in (None, client_id):
        raise AuthError("invalid_id_token", "Token was issued to a different app.")
    return payload


def _credentials(data: dict, prev_creds: dict | None = None) -> dict:
    if str(data.get("token_type", "")).lower() != "bearer" or not data.get("access_token"):
        raise AuthError("invalid_token_response", "ChatGPT returned incomplete credentials. Please sign in again.")
    return {
        "access_token": data["access_token"],
        "expires_at": time.time() + float(data.get("expires_in", 3600)),
        "refresh_token": data.get("refresh_token") or (prev_creds or {}).get("refresh_token"),
        "earliest_refresh_at": data.get("earliest_refresh_at"),
    }


def complete(params: dict[str, str]) -> dict:
    """Handle the redirect back from auth.openai.com."""
    state = params.get("state", "")
    with _lock:
        pending = _pending.pop(state, None)
    if not pending:
        raise AuthError("invalid_state", "Invalid or expired sign-in state. Start sign-in again from Chaucer.")
    if params.get("error"):
        raise AuthError(params["error"], params.get("error_description") or "Sign-in was not completed.")
    prev = _load()
    client_id = params.get("client_id") or prev.get("client_id")
    code = params.get("code")
    if not code or not client_id or client_id == "dynamic_agent_client":
        raise AuthError("registration_incomplete", "ChatGPT did not complete app registration. Please try again.")
    # Keep the issued client id even if the code exchange fails, so we don't re-register.
    prev["client_id"] = client_id
    _save(prev)
    data = _token_request({
        "grant_type": "authorization_code", "client_id": client_id, "code": code,
        "code_verifier": pending["verifier"], "redirect_uri": pending["redirect_uri"],
        "resource": RESOURCE,
    })
    if not isinstance(data.get("id_token"), str):
        raise AuthError("invalid_id_token", "ChatGPT did not return a verifiable identity.")
    claims = _verify_id_token(data["id_token"], client_id, pending["nonce"])
    if prev.get("subject") and prev["subject"] != claims["sub"]:
        # different account: start a fresh profile
        prev = {"client_id": client_id}
    scopes = str(data.get("scope", "")).split()
    record = {
        "client_id": client_id,
        "subject": claims["sub"],
        "identity": {k: claims[k] for k in ("email", "name") if isinstance(claims.get(k), str)},
        "scopes": scopes,
        "credentials": _credentials(data),
        "saved_at": time.time(),
    }
    _save(record)
    return status()


# ---------------------------------------------------------------- tokens

def access_token() -> str:
    """A valid bearer token, refreshing if needed."""
    with _lock:
        data = _load()
        creds = data.get("credentials") or {}
        if not creds.get("access_token"):
            raise AuthError("not_signed_in", "Sign in with ChatGPT first (Settings → ChatGPT).")
        if creds.get("expires_at", 0) > time.time() + 60:
            return creds["access_token"]
        if not creds.get("refresh_token"):
            raise AuthError("invalid_grant", "Your ChatGPT connection has expired. Sign in again.")
        resp = _token_request({
            "grant_type": "refresh_token", "client_id": data["client_id"],
            "refresh_token": creds["refresh_token"], "resource": RESOURCE,
        })
        new_creds = _credentials(resp, creds)
        if isinstance(resp.get("id_token"), str):
            claims = _verify_id_token(resp["id_token"], data["client_id"], None)
            if claims["sub"] != data.get("subject"):
                raise AuthError("account_mismatch", "Refreshed identity does not match. Sign in again.")
        data["credentials"] = new_creds
        if resp.get("scope"):
            data["scopes"] = str(resp["scope"]).split()
        _save(data)
        return new_creds["access_token"]


def sign_out() -> None:
    data = _load()
    token = (data.get("credentials") or {}).get("refresh_token")
    disc = None
    try:
        disc = discovery()
    except Exception:
        pass
    if token and disc and disc.get("revocation_endpoint"):
        try:
            httpx.post(disc["revocation_endpoint"], timeout=10, data={
                "token": token, "token_type_hint": "refresh_token", "client_id": data.get("client_id", "")})
        except httpx.HTTPError:
            pass
    # Keep client_id so the app isn't registered again next time.
    _save({"client_id": data.get("client_id")} if data.get("client_id") else {})
