#!/usr/bin/python3
"""MIRTE login and password service.

nginx asks this service whether a request may pass (auth_request), see
nginx_login.conf. Endpoints (all on 127.0.0.1:8081, proxied by nginx):

  GET  /auth/check       200 when the request carries a valid login cookie, else 401
  POST /auth/login       {"password"} -> checks the password with PAM, sets the cookie
  POST /auth/logout      clears the cookie
  POST /password/update  {"old_password", "new_password"} -> changes the password

The login cookie is a signed timestamp (itsdangerous). The signing key is
created on first start and replaced whenever the password changes, which
logs out every browser.
"""
import json
import os
import re
import secrets
import subprocess
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pamela
from itsdangerous import BadSignature, URLSafeTimedSerializer

USERNAME = "mirte"
PAM_SERVICE = "login"
COOKIE_NAME = "mirte_auth"
SESSION_SECONDS = 7 * 24 * 60 * 60  # 7 days
SECRET_KEY_FILE = "/etc/mirte/auth_secret_key"
LISTEN = ("127.0.0.1", 8081)


# ---------------------------------------------------------------------------
# Signed login cookie
# ---------------------------------------------------------------------------
class CookieSigner:
    def __init__(self, key_file):
        self.key_file = key_file
        self.lock = threading.Lock()
        self.serializer = self._make_serializer(self._load_or_create_key())

    @staticmethod
    def _make_serializer(key):
        return URLSafeTimedSerializer(key, salt="mirte-auth")

    def _write_key(self, key):
        os.makedirs(os.path.dirname(self.key_file), exist_ok=True)
        fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key)

    def _load_or_create_key(self):
        try:
            with open(self.key_file) as f:
                key = f.read().strip()
            if key:
                return key
        except FileNotFoundError:
            pass
        key = secrets.token_hex(32)
        self._write_key(key)
        return key

    def rotate_key(self):
        """New key: every cookie signed with the old key becomes invalid."""
        key = secrets.token_hex(32)
        self._write_key(key)
        with self.lock:
            self.serializer = self._make_serializer(key)

    def make_token(self):
        with self.lock:
            return self.serializer.dumps(USERNAME)

    def is_valid(self, token):
        with self.lock:
            serializer = self.serializer
        try:
            return serializer.loads(token, max_age=SESSION_SECONDS) == USERNAME
        except BadSignature:  # also raised when the cookie is too old
            return False


signer = None  # created in main()


# ---------------------------------------------------------------------------
# Password checks (PAM, the same check SSH and the console use)
# ---------------------------------------------------------------------------
# Linux-PAM return code: password is correct but has expired and must be
# changed first (the default password is expired on a new image).
PAM_NEW_AUTHTOK_REQD = 12


def check_password(password):
    """Returns (ok, expired). expired: password is correct but must be changed."""
    try:
        # 1. Is the password correct?
        pamela.authenticate(USERNAME, password, service=PAM_SERVICE, resetcred=0)
    except pamela.PAMError:
        return False, False
    try:
        # 2. May the account log in (not expired, not locked)?
        pamela.check_account(USERNAME, service=PAM_SERVICE)
    except pamela.PAMError as e:
        return False, e.errno == PAM_NEW_AUTHTOK_REQD
    return True, False


def change_password(old_password, new_password):
    # using su is not possible as expired passwords will not allow su to work, so we use sudo passwd instead
    # This'll ask for the old password, then the new password twice, and will return 0 on success
    try:
        result = subprocess.run(
            ["sudo", "-u", USERNAME, "passwd"],
            input=f"{old_password}\n{new_password}\n{new_password}\n",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=10,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "Password change timed out."}
    if result.returncode != 0:
        if "Authentication token manipulation error" in result.stdout:
            return {
                "ok": False,
                "msg": "Old password is incorrect.",
                "log": result.stdout.strip(),
            }
        return {
            "ok": False,
            "msg": f"Password change failed: {result.stdout.strip()} (return code: {result.returncode})",
        }
    # Log out every browser that logged in with the old password.
    signer.rotate_key()
    return {"ok": True, "msg": "Password changed successfully."}


# ---------------------------------------------------------------------------
# Request handling
# ---------------------------------------------------------------------------
def parse_json(body):
    try:
        fields = json.loads(body)
    except json.JSONDecodeError:
        return None
    return fields if isinstance(fields, dict) else None


def handle_password_update(fields):
    old_password = str(fields.get("old_password") or "")
    new_password = str(fields.get("new_password") or "")

    if not old_password or not new_password:
        return {"ok": False, "msg": "Please fill in all fields."}
    if len(new_password) < 8:
        return {"ok": False, "msg": "New password must be at least 8 characters long."}
    if old_password == new_password:
        return {"ok": False, "msg": "New password cannot be the same as the old password."}
    if re.fullmatch(r"[a-zA-Z0-9_-]+", new_password) is None:
        return {"ok": False, "msg": "New password can only contain letters, numbers, - and _ ."}

    return change_password(old_password, new_password)


def handle_login(fields):
    """Returns (response, cookie_token or None)."""
    password = str(fields.get("password") or "")
    if not password:
        return {"ok": False, "expired": False, "msg": "Please enter the password."}, None

    ok, expired = check_password(password)
    if ok:
        return {"ok": True, "expired": False, "msg": "Logged in."}, signer.make_token()
    if expired:
        return {
            "ok": False,
            "expired": True,
            "msg": "This password has to be changed before you can log in.",
        }, None
    return {"ok": False, "expired": False, "msg": "Incorrect password."}, None


class AuthHandler(BaseHTTPRequestHandler):
    max_content_length = 16_384

    def _cookie_token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return None
        morsel = cookie.get(COOKIE_NAME)
        return morsel.value if morsel else None

    def _send_json(self, response, set_cookie=None):
        body = json.dumps(response).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if set_cookie is not None:
            self.send_header("Set-Cookie", set_cookie)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return None
        if content_length < 0 or content_length > self.max_content_length:
            self.send_error(413, "Request body too large")
            return None
        body = self.rfile.read(content_length).decode("utf-8", errors="replace")
        fields = parse_json(body)
        if fields is None:
            self._send_json({"ok": False, "msg": "Invalid JSON request body."})
        return fields

    def do_GET(self):
        if urlsplit(self.path).path != "/auth/check":
            self.send_error(404)
            return
        token = self._cookie_token()
        status = 200 if token and signer.is_valid(token) else 401
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in ("/auth/login", "/auth/logout", "/password/update"):
            self.send_error(404)
            return

        if path == "/auth/logout":
            self._send_json(
                {"ok": True, "msg": "Logged out."},
                set_cookie=f"{COOKIE_NAME}=; Max-Age=0; Path=/; HttpOnly; SameSite=Lax",
            )
            return

        fields = self._read_json()
        if fields is None:
            return

        if path == "/auth/login":
            response, token = handle_login(fields)
            cookie = None
            if token:
                cookie = f"{COOKIE_NAME}={token}; Max-Age={SESSION_SECONDS}; Path=/; HttpOnly; SameSite=Lax"
            self._send_json(response, set_cookie=cookie)
        else:
            self._send_json(handle_password_update(fields))

    def log_message(self, format, *args):
        return


def main():
    global signer
    signer = CookieSigner(SECRET_KEY_FILE)
    ThreadingHTTPServer(LISTEN, AuthHandler).serve_forever()


if __name__ == "__main__":
    main()
