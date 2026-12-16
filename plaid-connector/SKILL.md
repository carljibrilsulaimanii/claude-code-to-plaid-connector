---
name: plaid-connector
description: Set up, use and repair the Claude Code to Plaid connector, a local read-only MCP server ("plaid") that shows the user's own bank balances, transactions and credit cards (balance, limit, percent used, minimum, due date, APR) through Plaid's free Trial plan. Use whenever the user wants Claude to see their bank or card balances, asks "what's in checking", "which card is closest to its limit", "what's due this week", wants to link a bank or card, says a bank needs signing in again, wants cards Plaid can't reach added, sets the connector up on a new computer, or is about to return, sell or wipe a computer that has it. Windows only. Not for Plaid's developer Dashboard MCP, and never for moving money.
---

# Claude Code to Plaid connector

A local MCP server, `plaid`, that reads the user's own accounts through Plaid. It
**can't move money**: its Plaid client refuses every call outside a fixed read-only
list. Keys and bank tokens are encrypted with Windows DPAPI in
`~/.plaid-bridge/vault.bin`, apart from the code.

Install location: any folder outside synced and backed-up folders, called BRIDGE below
(the guide uses `$HOME\plaid-bridge`). This skill's `scripts/` holds the whole server.

## Check for updates first

Before the first use of this skill each day, run its update check from this skill's folder
(`py` or `python3` if `python` isn't found):

```
python scripts/check_updates.py
```

It compares this folder with its GitHub copy, [`carljibrilsulaimanii/claude-code-to-plaid-connector`, folder `plaid-connector`](https://github.com/carljibrilsulaimanii/claude-code-to-plaid-connector/tree/main/plaid-connector), at most once a day
(later runs repeat that day's result), and prints one line. Act on its first words:

| It says | Do |
|---|---|
| `UP TO DATE`, `CHECKED TODAY` | Carry on. |
| `UPDATE AVAILABLE` | Tell the person what changed. With their yes, run `python scripts/check_updates.py --update`: it backs the folder up to `~/.claude/skill-backups`, copies in GitHub's changed and new files, and keeps personal files. If they keep a customised copy of this skill, merge the changes by hand instead. |
| `LOCAL CHANGES`, `DIFFERENT` | This copy has changes GitHub doesn't. Say so; if the person maintains the repo, offer to push them. |
| `CANNOT CHECK` | Say the skill may not be current, then carry on. |

No Python: compare the folder with the GitHub link above by hand.

## Hard rules

1. **The user signs in, everywhere.** Bank passwords, one-time codes, the Plaid
   dashboard login and the Plaid keys are theirs. Never type them, never ask for them in
   chat, never read the Keys panel aloud or screenshot it. Keys go in through
   `setup_keys.py`, which the user runs and pastes into a hidden prompt.
2. **Read only.** No payments, transfers, autopay changes, card settings or offers, even
   on an issuer's site you opened for the user. If a payment looks due, say so and leave
   it to them.
3. **Ten links, ever.** The Trial plan allows 10 bank links in total, and removing one
   doesn't give it back. Run `status` before every `link_bank`. Never relink a bank that's
   already linked: use `fix_link`. Recommend saving the last one or two links for repairs
   and new banks, and adding small cards by hand instead.
4. **Save a link within 30 minutes.** Run `finish_link` as soon as the user says they're
   done. After 30 minutes Plaid drops the sign-in, and the link may still count.
5. **Say how fresh each number is.** `live` came from the bank just now. `saved` is
   Plaid's last update and can be hours old. Cards entered by hand carry an `as_of`
   date: always say it.

## Tools

| Tool | Use |
|---|---|
| `status` | Keys saved, banks linked, links used of 10, cards entered by hand |
| `link_bank` | Returns one Plaid page where the user adds several banks or cards in a row |
| `finish_link` | Saves banks added so far. Safe to repeat |
| `fix_link(bank)` | Repair sign-in for a linked bank. Uses no link |
| `balances(bank)` | Live balances, falling back to saved ones |
| `transactions(start, end, bank, search, min_amount, limit)` | Transactions with totals. Totals include transfers and card payments |
| `cards` | Every card, highest use first |
| `set_card(name, balance, limit, minimum, due_date, as_of)`, `remove_card(name)` | Cards Plaid can't reach |
| `live_check(bank, allowed)` | Off for a bank that asks for a code on every live balance; `balances` then uses the saved number |

**Tools missing in this session** (it started before the server was registered): don't
stop. Call the same functions from the BRIDGE Python, for example:

```powershell
& BRIDGE\.venv\Scripts\python.exe -c "import json, server; print(json.dumps(server.status()))"
```

Run it with BRIDGE as the working folder. Open a new session later to get the tools.

## Setup

Follow the README's Steps 1 to 3. In short:

1. **Build** (README Step 1): copy `scripts/` to BRIDGE, make `.venv`, install
   `requirements.txt`, run `test_bridge.py`. Expect `Ran 18 tests` and `OK`.
2. **Register** (Step 2): `register.py`. New sessions see the tools.
3. **Plaid account** (Step 3). The user does each click; Claude may open the pages:
   - https://dashboard.plaid.com/signup → **Personal use** → **Next** → sign up (Google
     works). Use a personal email, not a work one they could lose.
   - **Create new team** → Use case **Personal finances** → **Create team**.
   - https://dashboard.plaid.com/trial-plan (**Try for free**): Claude may fill in
     address, name, phone and website from what the user gives; the user enters date of
     birth and citizenship, reads and ticks the four **Agreements** (one is Plaid's
     Master Services Agreement), and clicks **Submit**. **Website is required** for
     Amex, Capital One, PNC and Truist; LinkedIn or GitHub works.
   - Approval is usually instant: the home page shows **Free trial** and
     **0/10 connections used**. The **Keys** panel on that page holds the Client ID and
     the Production Secret.
   - Start `setup_keys.py` in the user's terminal, or give them the command. They paste
     the Client ID, then the **Production** secret. Success line:
     `Keys work and are saved, encrypted for your Windows login only.`

## Linking a bank or card

1. `status`. Check the banks aren't already linked and enough links are free.
2. `link_bank` once, for all the banks. Open `open_this_page` in the user's browser.
   When `several_banks_on_this_page` is true, the user adds every bank on that one page,
   so Plaid's phone code comes at most once. Tell them `links_free`: each bank added uses
   one. When it's false, Plaid refused the several-bank page (`why_one_bank_only`): call
   `link_bank` again for each further bank, one tab each.
3. Tell the user:
   - On the first screen, **Continue without phone number** skips Plaid's text code.
     Each bank may still send its own code; that can't be skipped.
   - Pick the bank and sign in on its own page. To add the next bank, choose the
     option to add another account when Plaid offers it, then finish.
   - Plaid may list a card under its own brand or its issuer. Venmo's card can appear
     as "Venmo - Personal" (Synchrony issues it), and store cards under Synchrony or
     Comenity. If it isn't listed, close the tab:
     an unfinished link uses nothing.
   - On **Your accounts**, click **Continue**, and wait for **Success**. Users often
     stop on Your accounts. If `finish_link` keeps saying `still_waiting`, look at the
     tab and point at the button.
4. `finish_link` the moment they say done. Banks added so far are saved even if the
   page is still open; it stays `still_waiting` until the user finishes it. Then
   `balances(bank)` for each new bank, and ask the user to compare with the bank's app.
5. Read out anything due in the next few days, with its minimum.

## Cards Plaid can't reach

Small and subprime issuers often aren't on Plaid. Don't spend links on them:

1. Find each issuer's login site in the user's own mail from that issuer (statement,
   due-date or autopay emails), not from search results.
2. Open each site in its own browser tab. The user signs in.
3. Read the balance, limit, minimum, due date and whether autopay is on. Autopay is
   usually under the account's payments page. Read only.
4. Save each with `set_card`, using the issuer's card name and the date as `as_of`.
5. Close the tabs.

Credit reports are a fallback for limits only: they lag by weeks.

## Reporting

- Lead with what needs action: payments due in the next 3 days that don't show as paid,
  and failed links (`problems`).
- Card tables: owed, limit, percent used, minimum, due date, source. Sort by percent used.
- A pending debit can be missing from the paying bank for a few days. Before calling a
  payment missed, check the lender's side.
- Never add up `transactions` totals as spending without removing transfers and card
  payments.

## Before the computer leaves

Returning, selling or wiping the computer doesn't revoke Plaid's access to the banks.
Have the user run `manage.py unlink-all` first. It revokes each bank, then deletes the
vault. Claude has no tool for this on purpose. On a new computer the vault can't be
copied, so linking again uses new links: plan the order.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Plaid keys are not saved yet` | Run `setup_keys.py`. A different Windows login can't read the vault |
| `Plaid rejected those keys` | Copy the **Production** secret, not Sandbox |
| `The bank wants you to sign in again` | `fix_link(bank)`, open the page, user signs in |
| Breaks again a minute after a working `fix_link` | The bank wants a code on every live balance (Prosper does). `live_check(bank, False)`, then `fix_link` once more |
| `still_waiting` after the user says done | They stopped on **Your accounts**, or haven't finished the several-bank page; click **Continue** or **Done** |
| A Plaid text code for every bank | The page was opened one bank at a time (`several_banks_on_this_page` false), or they gave a phone number; choose **Continue without phone number** |
| A bank the form warned about won't link | The **Website** field on the Trial form was empty |
| Balance marked `saved` | The bank didn't answer live; try later or use the app |
| `Error executing tool` with no reason | Run `test_bridge.py`; only `ToolError` text reaches Claude with `mcp` 2.x |

The full build guide, with screenshots, is the README of this skill's repo.
