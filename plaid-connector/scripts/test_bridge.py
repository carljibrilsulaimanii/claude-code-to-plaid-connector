"""Offline tests: a fake Plaid on localhost and a throwaway vault. No real keys or accounts.

  .venv\\Scripts\\python.exe test_bridge.py
"""

import asyncio
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

TMP = tempfile.TemporaryDirectory()
os.environ["PLAID_BRIDGE_HOME"] = TMP.name

import manage  # noqa: E402
import plaid_core as pc  # noqa: E402
import server  # noqa: E402

CALLS, REPLIES = [], {}


class FakePlaid(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append((self.path, body, dict(self.headers)))
        reply = REPLIES[self.path]
        out = reply(body) if callable(reply) else reply
        code = 400 if "error_code" in out else 200
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


web = HTTPServer(("127.0.0.1", 0), FakePlaid)
threading.Thread(target=web.serve_forever, daemon=True).start()
pc.HOSTS = {"production": f"http://127.0.0.1:{web.server_port}"}

CHECKING = {"account_id": "a1", "name": "Checking", "mask": "1111", "type": "depository",
            "subtype": "checking", "balances": {"current": 100.0, "available": 90.0, "limit": None}}
CARD = {"account_id": "c1", "name": "Rewards Card", "mask": "2222", "type": "credit",
        "subtype": "credit card", "balances": {"current": 250.0, "available": 750.0, "limit": 1000.0}}


def err(code, kind="ITEM_ERROR"):
    return {"error_code": code, "error_message": "test message", "error_type": kind}


def session(*publics):
    return {"finished_at": "2026-01-01T00:00:00Z", "results": {"item_add_results": [
        {"public_token": p, "institution": {"name": n}} for p, n in publics]}}


def soon(hours=0.5):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


class Bridge(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        REPLIES.clear()
        pc.VAULT.unlink(missing_ok=True)
        with pc.edit() as v:
            v.update(client_id="test-client", secret="test-secret-xyz")

    def link(self, name="Test Bank", item="i1"):
        with pc.edit() as v:
            v["items"].append({"item_id": item, "access_token": f"access-{item}",
                               "institution": name, "linked_at": "2026-01-01"})
            v["slots_used"] += 1

    def test_vault_is_encrypted_and_status_hides_secrets(self):
        self.link()
        raw = pc.VAULT.read_bytes()
        for s in (b"test-secret-xyz", b"access-i1", b"Test Bank"):
            self.assertNotIn(s, raw)
        out = json.dumps(server.status())
        self.assertNotIn("xyz", out)
        self.assertNotIn("access-i1", out)

    def test_cannot_call_money_or_account_number_endpoints(self):
        for p in ("/transfer/create", "/payment_initiation/payment/create", "/auth/get",
                  "/processor/token/create", "/item/remove"):
            with self.assertRaises(PermissionError):
                pc.call(p)
        self.assertEqual(CALLS, [])

    def test_no_keys_gives_setup_message(self):
        pc.VAULT.unlink()
        with self.assertRaises(pc.SetupNeeded):
            pc.call("/accounts/get")

    def test_link_then_finish_saves_once(self):
        REPLIES["/user/create"] = {"user_id": "usr_1", "request_id": "r"}
        REPLIES["/link/token/create"] = {"link_token": "L1", "hosted_link_url": "https://x/hl",
                                         "expiration": soon()}
        out = server.link_bank()
        self.assertEqual(out["open_this_page"], "https://x/hl")
        self.assertTrue(out["several_banks_on_this_page"])
        sent = [b for p, b, _ in CALLS if p == "/link/token/create"][0]
        self.assertIn("hosted_link", sent)
        self.assertEqual((sent["enable_multi_item_link"], sent["user_id"]), (True, "usr_1"))
        self.assertNotIn("usr_1", json.dumps(server.status()))
        REPLIES["/link/token/get"] = {"link_sessions": [], "expiration": soon()}
        self.assertEqual(server.finish_link()["still_waiting"], 1)
        REPLIES["/link/token/get"] = {"link_sessions": [session(("P1", "Test Bank"))],
                                      "expiration": soon()}
        REPLIES["/item/public_token/exchange"] = {"item_id": "i1", "access_token": "access-i1"}
        out = server.finish_link()
        self.assertEqual((out["added"], out["still_waiting"], out["links_used"]),
                         (["Test Bank"], 0, "1 of 10"))
        self.assertEqual(server.finish_link()["added"], [])
        self.assertEqual(len(pc.load()["items"]), 1)

    def test_network_failure_keeps_the_pending_link(self):
        with pc.edit() as v:
            v["pending"].append({"link_token": "L1", "kind": "new"})
        REPLIES["/link/token/get"] = {"link_sessions": [session(("P1", "Test Bank"))],
                                      "expiration": soon()}
        REPLIES["/item/public_token/exchange"] = err("INTERNAL_SERVER_ERROR", "API_ERROR")
        self.assertEqual(server.finish_link()["still_waiting"], 1)
        REPLIES["/item/public_token/exchange"] = {"item_id": "i1", "access_token": "t"}
        self.assertEqual(server.finish_link()["added"], ["Test Bank"])

    def test_several_banks_saved_as_they_arrive(self):
        with pc.edit() as v:
            v["pending"].append({"link_token": "L1", "kind": "new", "multi": True})
        one = {"results": {"item_add_results": [
            {"public_token": "P1", "institution": {"name": "Bank A"}}]}}
        REPLIES["/link/token/get"] = {"link_sessions": [one], "expiration": soon()}
        REPLIES["/item/public_token/exchange"] = lambda b: {
            "item_id": b["public_token"], "access_token": "t-" + b["public_token"]}
        out = server.finish_link()
        self.assertEqual((out["added"], out["still_waiting"]), (["Bank A"], 1))
        REPLIES["/link/token/get"] = {"link_sessions": [session(
            ("P1", "Bank A"), ("P2", "Bank B"))], "expiration": soon()}
        out = server.finish_link()
        self.assertEqual((out["added"], out["still_waiting"], out["links_used"]),
                         (["Bank B"], 0, "2 of 10"))
        self.assertEqual(pc.load()["pending"], [])

    def test_one_bank_page_when_several_is_refused(self):
        REPLIES["/user/create"] = {"user_id": "usr_1", "request_id": "r"}
        ok = {"link_token": "L1", "hosted_link_url": "u", "expiration": soon()}
        REPLIES["/link/token/create"] = lambda b: (
            err("INVALID_FIELD", "INVALID_REQUEST") if b.get("enable_multi_item_link") else ok)
        out = server.link_bank()
        self.assertFalse(out["several_banks_on_this_page"])
        self.assertIn("INVALID_FIELD", out["why_one_bank_only"])
        self.assertFalse(pc.load()["pending"][0]["multi"])
        server.link_bank()
        self.assertEqual([p for p, _, _ in CALLS].count("/user/create"), 1)

    def test_link_retries_without_card_details(self):
        REPLIES["/user/create"] = {"user_id": "usr_1", "request_id": "r"}
        ok = {"link_token": "L1", "hosted_link_url": "u", "expiration": soon()}
        REPLIES["/link/token/create"] = lambda b: (
            {**err("INVALID_PRODUCT", "INVALID_INPUT"), "error_message": "liabilities not enabled"}
            if "optional_products" in b else ok)
        self.assertEqual(server.link_bank()["open_this_page"], "u")

    def test_fix_link_uses_no_slot(self):
        self.link()
        REPLIES["/link/token/create"] = {"link_token": "L2", "hosted_link_url": "u",
                                         "expiration": soon()}
        server.fix_link("test")
        self.assertEqual(CALLS[0][1]["access_token"], "access-i1")
        self.assertNotIn("products", CALLS[0][1])
        REPLIES["/link/token/get"] = {"link_sessions": [session()], "expiration": soon()}
        self.assertEqual(server.finish_link()["links_used"], "1 of 10")
        self.assertEqual(pc.load()["pending"], [])

    def test_live_balance_then_saved_fallback(self):
        self.link()
        REPLIES["/accounts/balance/get"] = {"accounts": [CHECKING, CARD]}
        rows = server.balances()["accounts"]
        self.assertEqual([r["source"] for r in rows], ["live", "live"])
        self.assertEqual(rows[1]["used_percent"], 25.0)
        REPLIES["/accounts/balance/get"] = err("INSTITUTION_DOWN")
        REPLIES["/accounts/get"] = {"accounts": [CHECKING]}
        out = server.balances()
        self.assertEqual(out["accounts"][0]["source"], "saved")
        self.assertIn("no live balance", out["problems"][0])

    def test_live_check_off_skips_the_live_call(self):
        self.link("Picky Card", "i1")
        self.link("Other Bank", "i2")
        self.assertEqual(server.live_check("Picky", False)["live_balance_checks"], False)
        REPLIES["/accounts/get"] = {"accounts": [CARD]}
        REPLIES["/accounts/balance/get"] = {"accounts": [CHECKING]}
        out = server.balances()
        called = [(p, b["access_token"]) for p, b, _ in CALLS if p.startswith("/accounts")]
        self.assertIn(("/accounts/get", "access-i1"), called)
        self.assertNotIn(("/accounts/balance/get", "access-i1"), called)
        self.assertIn(("/accounts/balance/get", "access-i2"), called)
        self.assertEqual(sorted(r["source"] for r in out["accounts"]), ["live", "saved"])
        self.assertEqual(out["problems"], [])
        server.live_check("Picky", True)
        CALLS.clear()
        server.balances("Picky")
        self.assertEqual([p for p, _, _ in CALLS], ["/accounts/balance/get"])
        with self.assertRaises(ValueError):
            server.live_check("", False)

    def test_one_broken_bank_does_not_hide_the_other(self):
        self.link("Broken", "i1")
        self.link("Working", "i2")
        bad = err("ITEM_LOGIN_REQUIRED")
        good = {"accounts": [CHECKING]}
        pick = lambda b: bad if b["access_token"] == "access-i1" else good  # noqa: E731
        REPLIES["/accounts/balance/get"] = REPLIES["/accounts/get"] = pick
        out = server.balances()
        self.assertEqual([a["bank"] for a in out["accounts"]], ["Working"])
        self.assertIn("sign in again", out["problems"][0])

    def test_transactions_pages_direction_filter_totals(self):
        self.link()
        tx = [{"date": f"2026-01-{i % 28 + 1:02d}", "name": f"STORE {i}", "merchant_name": None,
               "amount": 10.0, "pending": False, "account_id": "a1",
               "personal_finance_category": {"primary": "GENERAL_MERCHANDISE"}} for i in range(600)]
        tx.append({**tx[0], "name": "PAYROLL", "amount": -2000.0,
                   "personal_finance_category": {"primary": "INCOME"}})

        def reply(b):
            o = b["options"]["offset"]
            return {"accounts": [CHECKING], "transactions": tx[o:o + 500],
                    "total_transactions": len(tx)}
        REPLIES["/transactions/get"] = reply
        out = server.transactions("2026-01-01", "2026-01-31", limit=5)
        self.assertEqual((out["matches"], out["shown"], len(out["transactions"])), (601, 5, 5))
        self.assertEqual((out["total_out"], out["total_in"]), (6000.0, 2000.0))
        pay = server.transactions("2026-01-01", "2026-01-31", search="payroll")["transactions"]
        self.assertEqual((pay[0]["direction"], pay[0]["amount"]), ("in", 2000.0))

    def test_cards_mixes_linked_and_hand_entered(self):
        self.link()
        REPLIES["/liabilities/get"] = {"accounts": [CHECKING, CARD], "liabilities": {"credit": [{
            "account_id": "c1", "aprs": [{"apr_type": "purchase_apr", "apr_percentage": 29.9}],
            "minimum_payment_amount": 35, "next_payment_due_date": "2026-02-01",
            "is_overdue": False, "last_statement_issue_date": "2026-01-05",
            "last_statement_balance": 240}]}}
        server.set_card("Store Card", 300, 500, as_of="2026-01-02")
        out = server.cards()
        self.assertEqual([c["account"] for c in out["cards"]], ["Store Card", "Rewards Card"])
        self.assertEqual((out["total_owed"], out["total_used_percent"]), (550.0, 36.7))
        self.assertEqual(out["cards"][0]["source"], "by hand")
        self.assertEqual(out["cards"][1]["minimum_payment"], 35)

    def test_cards_without_statement_details(self):
        self.link()
        REPLIES["/liabilities/get"] = err("PRODUCTS_NOT_SUPPORTED")
        REPLIES["/accounts/get"] = {"accounts": [CARD]}
        out = server.cards()
        self.assertIsNone(out["cards"][0]["minimum_payment"])
        self.assertEqual(out["problems"], [])

    def test_hand_card_update_keeps_limit_and_rejects_numbers(self):
        server.set_card("Store Card", 300, 500, 25, "2026-02-01")
        saved = server.set_card("store card", 0)["saved"]
        self.assertEqual((saved["balance"], saved["limit"], saved["minimum"]), (0, 500, 25))
        self.assertEqual(len(pc.load()["hand_cards"]), 1)
        with self.assertRaises(ValueError):
            server.set_card("4111 1111 1111 1111", 5)
        server.remove_card("Store Card")
        self.assertEqual(server.cards()["cards"], [])

    def test_unlink_revokes_before_forgetting(self):
        self.link()
        item = pc.load()["items"][0]
        REPLIES["/item/remove"] = err("INTERNAL_SERVER_ERROR", "API_ERROR")
        self.assertFalse(manage.remove(item))
        self.assertEqual(len(pc.load()["items"]), 1)
        REPLIES["/item/remove"] = {"request_id": "r"}
        self.assertTrue(manage.remove(item))
        self.assertEqual((pc.load()["items"], pc.load()["slots_used"]), ([], 1))


    def test_claude_sees_the_reason_for_an_error(self):
        pc.VAULT.unlink()
        with self.assertRaises(server.ToolError) as caught:
            asyncio.run(server.mcp.call_tool("link_bank", {}))
        self.assertIn("setup_keys.py", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
