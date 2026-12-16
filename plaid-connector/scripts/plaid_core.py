"""Shared code for the Plaid bridge: the encrypted vault and the Plaid API client.

Keys and bank access tokens live in ~/.plaid-bridge/vault.bin, encrypted with
Windows DPAPI, so only this Windows user on this computer can read them. They are
kept apart from the code, so copying or backing up this folder never copies them.
"""

import contextlib
import json
import msvcrt
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

import win32crypt

HOME = Path(os.environ.get("PLAID_BRIDGE_HOME", Path.home() / ".plaid-bridge"))
VAULT = HOME / "vault.bin"
LOCK = HOME / "vault.lock"
TRIAL_SLOTS = 10

HOSTS = {
    "production": "https://production.plaid.com",
    "sandbox": "https://sandbox.plaid.com",
}

# The only endpoints this program can call. None of them can move money, and
# /auth/get (full account and routing numbers) is left out on purpose.
# /user/create only makes the Plaid user record that lets one Link page add
# several banks (Multi-Item Link); it reads and moves nothing.
READ_ENDPOINTS = frozenset({
    "/user/create",
    "/link/token/create",
    "/link/token/get",
    "/item/public_token/exchange",
    "/item/get",
    "/accounts/get",
    "/accounts/balance/get",
    "/transactions/get",
    "/liabilities/get",
    "/institutions/get_by_id",
})
REMOVE_ENDPOINT = "/item/remove"  # manage.py only


class PlaidError(Exception):
    def __init__(self, code, message, kind=""):
        self.code = code
        self.kind = kind
        super().__init__(f"{code}: {message}")


class SetupNeeded(Exception):
    pass


# ---- vault -----------------------------------------------------------------

def _empty():
    return {"client_id": "", "secret": "", "env": "production",
            "items": [], "pending": [], "hand_cards": [], "slots_used": 0,
            "plaid_user": {}}


def load():
    if not VAULT.exists():
        return _empty()
    _, raw = win32crypt.CryptUnprotectData(VAULT.read_bytes(), None, None, None, 0)
    return {**_empty(), **json.loads(raw.decode("utf-8"))}


def _save(v):
    blob = win32crypt.CryptProtectData(
        json.dumps(v).encode("utf-8"), "plaid-bridge", None, None, None, 0)
    tmp = VAULT.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, VAULT)


@contextlib.contextmanager
def edit():
    """Load the vault, let the caller change it, save it. Locked, because each
    open Claude session runs its own copy of the server."""
    HOME.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+b") as f:
        f.seek(0)
        for attempt in range(50):
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if attempt == 49:
                    raise
                time.sleep(0.1)
        try:
            v = load()
            yield v
            _save(v)
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


# ---- API -------------------------------------------------------------------

def call(path, body=None, *, allow_remove=False, timeout=60):
    if path not in READ_ENDPOINTS and not (allow_remove and path == REMOVE_ENDPOINT):
        raise PermissionError(f"{path} is not allowed by this read-only bridge")
    v = load()
    if not v["client_id"] or not v["secret"]:
        raise SetupNeeded("Plaid keys are not saved yet. Run setup_keys.py in a terminal.")
    req = urllib.request.Request(
        HOSTS[v["env"]] + path,
        data=json.dumps(body or {}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "PLAID-CLIENT-ID": v["client_id"],
            "PLAID-SECRET": v["secret"],
            "Plaid-Version": "2020-09-14",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            d = json.load(e)
        except ValueError:
            d = {}
        raise PlaidError(d.get("error_code") or f"HTTP_{e.code}",
                         d.get("error_message") or e.reason,
                         d.get("error_type") or "") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise PlaidError("NETWORK", str(getattr(e, "reason", e))) from None


def pick(items, bank):
    """Items whose bank name contains `bank`; all of them when it's empty."""
    if not bank:
        return items
    hit = [i for i in items if bank.lower() in i["institution"].lower()]
    if not hit:
        names = ", ".join(i["institution"] for i in items) or "none"
        raise ValueError(f"No linked bank matches '{bank}'. Linked: {names}")
    return hit
