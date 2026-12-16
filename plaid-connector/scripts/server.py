"""Plaid bridge: a local, read-only MCP server for your own bank accounts.

It reads balances, transactions and card details through Plaid. It cannot move
money: plaid_core.READ_ENDPOINTS lists every endpoint it can call. You sign in to
each bank on Plaid's own page, so bank passwords never reach this program.
Transactions are fetched when asked for and are not stored."""

import functools
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import plaid_core as pc

mcp = MCPServer("plaid")


def explain(e):
    if isinstance(e, pc.PlaidError) and e.code == "ITEM_LOGIN_REQUIRED":
        return "The bank wants you to sign in again. Use fix_link for this bank (it doesn't use a new slot)."
    if isinstance(e, pc.PlaidError) and e.code == "PRODUCT_NOT_READY":
        return "Plaid is still pulling this bank's history. Try again in a few minutes."
    return str(e)


def tool(fn):
    """Register fn as an MCP tool. The library hides the text of any error except ToolError,
    so expected problems are passed on as one, letting Claude see the reason."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (pc.PlaidError, pc.SetupNeeded, ValueError) as e:
            raise ToolError(explain(e)) from None
    mcp.tool()(run)
    return fn


def account_row(item, a, source):
    b = a.get("balances") or {}
    row = {
        "bank": item["institution"],
        "account": a.get("name"),
        "ending": a.get("mask"),
        "type": a.get("subtype") or a.get("type"),
        "current": b.get("current"),
        "available": b.get("available"),
        "source": source,
    }
    if a.get("type") == "credit":
        row["limit"] = b.get("limit")
        if b.get("limit") and b.get("current") is not None:
            row["used_percent"] = round(100 * b["current"] / b["limit"], 1)
    if b.get("last_updated_datetime"):
        row["bank_updated"] = b["last_updated_datetime"]
    return row


@tool
def status() -> dict:
    """What is set up: whether keys are saved, which banks are linked, and how many of
    the Trial plan's 10 bank links have been used. Never returns keys or tokens."""
    v = pc.load()
    return {
        "keys_saved": bool(v["client_id"] and v["secret"]),
        "environment": v["env"],
        "banks": [{"bank": i["institution"], "linked_at": i["linked_at"]} for i in v["items"]],
        "cards_by_hand": [m["name"] for m in v["hand_cards"]],
        "waiting_to_finish": len(v["pending"]),
        "links_used": v["slots_used"],
        "trial_links_total": pc.TRIAL_SLOTS,
    }


def create_link(extra):
    body = {
        "client_name": "Personal Finance",
        "language": "en",
        "country_codes": ["US"],
        "user": {"client_user_id": "owner"},
        "hosted_link": {"url_lifetime_seconds": 1800},
        **extra,
    }
    return pc.call("/link/token/create", body)


def plaid_user():
    """The Plaid user record that Multi-Item Link needs, made once and kept in the vault.
    Plaid returns the same record for the same client_user_id, so a lost copy is harmless."""
    saved = pc.load().get("plaid_user")
    if saved:
        return saved
    r = pc.call("/user/create", {"client_user_id": "owner"})
    ident = {"user_id": r["user_id"]} if r.get("user_id") else {"user_token": r["user_token"]}
    with pc.edit() as v:
        v["plaid_user"] = ident
    return ident


def start_link(extra):
    """One Plaid page for several banks (one Plaid sign-in, one phone code). If Plaid
    refuses that, fall back to a page for a single bank. Returns (reply, several, why)."""
    try:
        return create_link({**extra, **plaid_user(), "enable_multi_item_link": True}), True, ""
    except pc.PlaidError as e:
        if e.code == "NETWORK" or "liabilities" in str(e).lower():
            raise
        return create_link(extra), False, explain(e)


@tool
def link_bank() -> dict:
    """Start linking new banks or cards. Returns ONE Plaid page where the USER signs in to
    every bank they want, back to back, then finishes; never enter bank credentials for
    them. Each bank finished permanently uses one of 10 Trial slots, even if unlinked later,
    so check status() first and never relink a bank that is already linked (use fix_link).
    Call finish_link once the user has finished the page."""
    extra = {
        "products": ["transactions"],
        "optional_products": ["liabilities"],
        "transactions": {"days_requested": 730},
    }
    try:
        r, several, why = start_link(extra)
    except pc.PlaidError as e:
        if "liabilities" not in str(e).lower():
            raise
        extra.pop("optional_products")
        r, several, why = start_link(extra)
    with pc.edit() as v:
        v["pending"].append({"link_token": r["link_token"], "kind": "new", "multi": several,
                             "created": datetime.now(timezone.utc).isoformat()})
    free = pc.TRIAL_SLOTS - v["slots_used"]
    out = {
        "open_this_page": r["hosted_link_url"],
        "expires": r["expiration"],
        "several_banks_on_this_page": several,
        "already_linked": [i["institution"] for i in v["items"]],
        "links_used": f"{v['slots_used']} of {pc.TRIAL_SLOTS}",
        "next": ("The user can add every bank on this one page, then finish it. Call "
                 "finish_link when they say they're done. After 30 minutes the page is lost."
                 if several else
                 "Call finish_link as soon as the user has finished. After 30 minutes the "
                 "link is lost and its Trial slot is wasted."),
    }
    if several:
        out["links_free"] = f"{free}: tell the user not to add more banks than this"
    else:
        out["why_one_bank_only"] = why
    return out


@tool
def fix_link(bank: str) -> dict:
    """Start a repair sign-in for a bank that is already linked but needs the user to log in
    again. This does not use a new Trial slot. The USER signs in on the page it returns."""
    items = pc.pick(pc.load()["items"], bank)
    if not bank or len(items) != 1:
        raise ValueError("Name exactly one linked bank")
    r = create_link({"access_token": items[0]["access_token"]})
    with pc.edit() as v:
        v["pending"].append({"link_token": r["link_token"], "kind": "fix",
                             "created": datetime.now(timezone.utc).isoformat()})
    return {"open_this_page": r["hosted_link_url"], "expires": r["expiration"],
            "next": "After the user signs in, call balances to confirm the repair."}


@tool
def finish_link() -> dict:
    """Save any bank links the user has completed on Plaid's page. Safe to call repeatedly:
    on a several-bank page, banks added so far are saved and the page counts as still
    waiting until the user finishes it."""
    added, waiting, problems = [], 0, []
    for p in pc.load()["pending"]:
        done = False
        try:
            info = pc.call("/link/token/get", {"link_token": p["link_token"]})
        except pc.PlaidError as e:
            if e.code != "NETWORK" and e.kind in ("INVALID_INPUT", "INVALID_REQUEST"):
                done = True  # Plaid no longer knows this link session
            problems.append(explain(e))
            info = {}
        results, finished, retry = [], False, False
        for s in info.get("link_sessions") or []:
            results += (s.get("results") or {}).get("item_add_results") or []
            finished = finished or bool(s.get("finished_at"))
        if p["kind"] == "fix":
            done = done or finished
        if p["kind"] == "new":
            exchanged = set(p.get("exchanged") or [])
            for res in results:
                pub = res["public_token"]
                if pub in exchanged:
                    continue
                name = (res.get("institution") or {}).get("name") or "Unknown bank"
                try:
                    tok = pc.call("/item/public_token/exchange", {"public_token": pub})
                except pc.PlaidError as e:
                    problems.append(f"{name}: {explain(e)}")
                    retry = retry or e.code != "INVALID_PUBLIC_TOKEN"
                    continue
                # Save straight away: losing this token would waste a Trial slot.
                with pc.edit() as v:
                    if all(i["item_id"] != tok["item_id"] for i in v["items"]):
                        v["items"].append({
                            "item_id": tok["item_id"],
                            "access_token": tok["access_token"],
                            "institution": name,
                            "linked_at": datetime.now().isoformat(timespec="seconds"),
                        })
                        v["slots_used"] += 1
                    for q in v["pending"]:
                        if q["link_token"] == p["link_token"]:
                            q.setdefault("exchanged", []).append(pub)
                added.append(name)
            # A one-bank page is done once its bank is saved. A several-bank page stays
            # open until the user finishes it, because more banks can still arrive.
            ready = finished if p.get("multi") else bool(results)
            done = done or (ready and not retry)
        expired = info.get("expiration") and (
            datetime.fromisoformat(info["expiration"].replace("Z", "+00:00"))
            < datetime.now(timezone.utc) - timedelta(hours=1))
        if done or (expired and not retry):
            with pc.edit() as v:
                v["pending"] = [q for q in v["pending"] if q["link_token"] != p["link_token"]]
        else:
            waiting += 1
    v = pc.load()
    return {"added": added, "still_waiting": waiting, "problems": problems,
            "links_used": f"{v['slots_used']} of {pc.TRIAL_SLOTS}"}


@tool
def balances(bank: str = "") -> dict:
    """Balances for all linked accounts, or one bank. Asks the bank for a live number first.
    If the bank can't answer, it returns Plaid's last saved number, marked 'saved', which can
    be hours old: say so when reporting it. For cards, 'current' is what is owed."""
    rows, problems = [], []
    for item in pc.pick(pc.load()["items"], bank):
        tok = {"access_token": item["access_token"]}
        try:
            if item.get("saved_only"):
                r, source = pc.call("/accounts/get", tok), "saved"
            else:
                r, source = pc.call("/accounts/balance/get", tok, timeout=90), "live"
        except pc.PlaidError as live:
            try:
                r, source = pc.call("/accounts/get", tok), "saved"
                problems.append(f"{item['institution']}: no live balance ({explain(live)})")
            except pc.PlaidError as e:
                problems.append(f"{item['institution']}: {explain(e)}")
                continue
        rows += [account_row(item, a, source) for a in r["accounts"]]
    return {"checked_at": datetime.now().isoformat(timespec="seconds"),
            "accounts": rows, "problems": problems}


@tool
def transactions(start: str = "", end: str = "", bank: str = "", search: str = "",
                 min_amount: float = 0, limit: int = 200) -> dict:
    """Transactions between two YYYY-MM-DD dates (default: last 30 days), newest first.
    Filter by bank, by text in the merchant or description, or by minimum size. 'out' is
    money leaving the account or a card charge; 'in' is a deposit, refund or card payment.
    Totals cover every match, even when the list is cut at `limit`, and include transfers
    and card payments, so they are not the same as spending."""
    last = date.fromisoformat(end) if end else date.today()
    first = date.fromisoformat(start) if start else last - timedelta(days=30)
    if first > last:
        raise ValueError("start must be on or before end")
    found, problems = [], []
    for item in pc.pick(pc.load()["items"], bank):
        offset, names = 0, {}
        try:
            while True:
                r = pc.call("/transactions/get", {
                    "access_token": item["access_token"],
                    "start_date": first.isoformat(), "end_date": last.isoformat(),
                    "options": {"count": 500, "offset": offset}})
                names.update({a["account_id"]: f"{a['name']} {a.get('mask') or ''}".strip()
                              for a in r["accounts"]})
                for t in r["transactions"]:
                    found.append({
                        "date": t["date"],
                        "merchant": t.get("merchant_name") or t["name"],
                        "description": t["name"],
                        "amount": abs(t["amount"]),
                        "direction": "out" if t["amount"] > 0 else "in",
                        "category": (t.get("personal_finance_category") or {}).get("primary"),
                        "pending": t["pending"],
                        "bank": item["institution"],
                        "account": names.get(t["account_id"]),
                    })
                offset += len(r["transactions"])
                if not r["transactions"] or offset >= r["total_transactions"]:
                    break
        except pc.PlaidError as e:
            problems.append(f"{item['institution']}: {explain(e)}"
                            + (" (list is incomplete)" if offset else ""))
    q = search.lower()
    found = [t for t in found if t["amount"] >= min_amount
             and (not q or q in f"{t['merchant']} {t['description']}".lower())]
    found.sort(key=lambda t: t["date"], reverse=True)
    by_cat = defaultdict(float)
    for t in found:
        if t["direction"] == "out":
            by_cat[t["category"] or "UNCATEGORIZED"] += t["amount"]
    return {
        "from": first.isoformat(), "to": last.isoformat(),
        "matches": len(found), "shown": min(len(found), max(limit, 0)),
        "total_out": round(sum(by_cat.values()), 2),
        "total_in": round(sum(t["amount"] for t in found if t["direction"] == "in"), 2),
        "out_by_category": {k: round(x, 2) for k, x in
                            sorted(by_cat.items(), key=lambda kv: -kv[1])},
        "transactions": found[:max(limit, 0)],
        "problems": problems,
    }


@tool
def live_check(bank: str, allowed: bool) -> dict:
    """Turn live balance checks on or off for one linked bank. Some banks (Prosper, for one)
    ask for a new one-time code whenever Plaid fetches a live balance, which breaks the link
    until the user signs in again. With live checks off, balances() returns Plaid's saved
    number for that bank instead, marked 'saved'. Cards and transactions are unaffected."""
    hit = pc.pick(pc.load()["items"], bank)
    if not bank or len(hit) != 1:
        raise ValueError("Name exactly one linked bank")
    with pc.edit() as v:
        for i in v["items"]:
            if i["item_id"] == hit[0]["item_id"]:
                i["saved_only"] = not allowed
    return {"bank": hit[0]["institution"], "live_balance_checks": allowed}


@tool
def cards() -> dict:
    """Every credit card in one list: balance, limit, percent used, minimum payment and due
    date, plus APRs and statement details where the bank shares them. Cards from linked banks
    have source 'saved' (Plaid's last update, can be hours old; balances() asks the bank live).
    Cards typed in with set_card have source 'by hand' and an as_of date: report that date,
    because the number is only as fresh as it is. A missing detail is null, not zero."""
    v = pc.load()
    rows, problems = [], []
    for item in v["items"]:
        tok = {"access_token": item["access_token"]}
        details = {}
        try:
            r = pc.call("/liabilities/get", tok)
            details = {c["account_id"]: c for c in r["liabilities"].get("credit") or []}
        except pc.PlaidError as e:
            if e.code not in ("PRODUCTS_NOT_SUPPORTED", "NO_LIABILITY_ACCOUNTS"):
                problems.append(f"{item['institution']}: no statement details ({explain(e)})")
            try:
                r = pc.call("/accounts/get", tok)
            except pc.PlaidError as e2:
                problems.append(f"{item['institution']}: {explain(e2)}")
                continue
        for a in r["accounts"]:
            if a.get("type") != "credit":
                continue
            c = details.get(a["account_id"], {})
            rows.append({
                **account_row(item, a, "saved"),
                "minimum_payment": c.get("minimum_payment_amount"),
                "due_date": c.get("next_payment_due_date"),
                "overdue": c.get("is_overdue"),
                "statement_date": c.get("last_statement_issue_date"),
                "statement_balance": c.get("last_statement_balance"),
                "aprs": {x["apr_type"]: x["apr_percentage"] for x in c.get("aprs") or []},
            })
    for m in v["hand_cards"]:
        rows.append({
            "bank": m["name"], "account": m["name"], "type": "credit card",
            "current": m["balance"], "limit": m["limit"],
            "used_percent": round(100 * m["balance"] / m["limit"], 1) if m["limit"] else None,
            "minimum_payment": m["minimum"], "due_date": m["due_date"],
            "source": "by hand", "as_of": m["as_of"],
        })
    rows.sort(key=lambda c: -(c.get("used_percent") or 0))
    both = [c for c in rows if c.get("limit") and c.get("current") is not None]
    owed, limit = sum(c["current"] for c in both), sum(c["limit"] for c in both)
    return {
        "cards": rows,
        "total_owed": round(sum(c["current"] or 0 for c in rows), 2),
        "total_used_percent": round(100 * owed / limit, 1) if limit else None,
        "left_out_of_percent": [c["account"] for c in rows if c not in both],
        "problems": problems,
    }


@tool
def set_card(name: str, balance: float, limit: float = 0, minimum: float = 0,
             due_date: str = "", as_of: str = "") -> dict:
    """Save or update a card Plaid can't reach, using numbers the user gave. Leave limit,
    minimum or due_date out to keep what was saved before. Dates are YYYY-MM-DD; as_of
    defaults to today. Never ask for or store a full card number."""
    name = name.strip()
    if not name:
        raise ValueError("The card needs a name")
    if sum(ch.isdigit() for ch in name) > 6:
        raise ValueError("Use a card name, not a card number")
    if limit < 0 or minimum < 0:
        raise ValueError("Limit and minimum can't be negative")
    for d in (due_date, as_of):
        if d:
            date.fromisoformat(d)
    with pc.edit() as v:
        old = next((m for m in v["hand_cards"] if m["name"].lower() == name.lower()), {})
        new = {
            "name": old.get("name") or name,
            "balance": balance,
            "limit": limit or old.get("limit"),
            "minimum": minimum or old.get("minimum"),
            "due_date": due_date or old.get("due_date"),
            "as_of": as_of or date.today().isoformat(),
        }
        v["hand_cards"] = [m for m in v["hand_cards"] if m is not old] + [new]
    return {"saved": new}


@tool
def remove_card(name: str) -> dict:
    """Delete a card that was typed in with set_card, for example once its bank is linked.
    This never affects linked banks."""
    with pc.edit() as v:
        keep = [m for m in v["hand_cards"] if m["name"].lower() != name.strip().lower()]
        if len(keep) == len(v["hand_cards"]):
            raise ValueError(f"No hand-entered card named '{name}'")
        v["hand_cards"] = keep
    return {"removed": name, "left": [m["name"] for m in keep]}


if __name__ == "__main__":
    mcp.run()
