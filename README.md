<!--
  README.md -- claude-code-to-plaid-connector
  Author:  Jibril Sulaiman (with Claude Code)
  Date:    2026-12-14 (updated 2026-12-16: one Plaid page links several banks)
  What:    Build guide for a local, read-only MCP server that lets Claude Code see your own
           bank and credit card balances, transactions and due dates through Plaid, plus the
           Claude Code skill that runs it.
  Why:     Plaid's official MCP server is for developers debugging an app. It doesn't show
           your own accounts, and free budgeting apps can be days behind.
-->

# Claude Code to Plaid connector

A small local MCP server, `plaid`, that lets Claude Code read your own **bank balances,
transactions and credit cards**: balance, limit, percent used, minimum payment, due date and
APR. It runs on your Windows computer on Plaid's free Trial plan. It can't move money, and you
sign in to each bank on Plaid's or the bank's own page. A Claude Code skill in this repo,
[`plaid-connector`](plaid-connector/SKILL.md), walks Claude through setup, linking, daily use
and cutting off access.

## Why it exists

You want to ask Claude "what's in checking, which card is closest to its limit, and what's
due this week?" Here's what's available without this repo:

1. **Plaid's own MCP server doesn't show your money.** The
   [Dashboard MCP server](https://plaid.com/docs/resources/mcp/) is for developers: it
   debugs bank connections and reports usage for an app they built.
2. **Free finance apps lag.** A linked account there can show a balance that's days old,
   and card balances taken from a credit report can be weeks old.
3. **Hosted finance connectors cost money** every month and keep your bank connection on
   someone else's server.
4. **Plaid's free Trial plan is enough for one person.** It gives 10 bank connections with
   live balances, transactions and card details, but it's an API: something has to call it.

This connector is that something. It asks the bank for a live balance when you ask, labels
any number that isn't live, and puts cards Plaid can't reach in the same list.

## How it works

```
You ──sign in──► Plaid's page ──► your bank
                     │ bank token
                     ▼
Claude Code ◄─stdio MCP─► server.py ──read-only calls──► production.plaid.com
                              │
                              └── ~/.plaid-bridge/vault.bin (keys and tokens, encrypted)
```

[`server.py`](plaid-connector/scripts/server.py) asks Plaid for a one-time
[Hosted Link](https://plaid.com/docs/link/hosted-link/) page. You sign in to your bank
there, and the server swaps the result for a bank token. That token is only ever used for
the calls listed in [`plaid_core.py`](plaid-connector/scripts/plaid_core.py), none of which
can move money. Transactions are fetched when you ask and aren't stored.

## What's in this repo

| Path | What it is | Where it goes |
|---|---|---|
| [`plaid-connector/`](plaid-connector/) | The Claude Code skill, with the whole server in its `scripts/` folder | Copied to `~/.claude/skills/plaid-connector/` in Step 3 |
| [`plaid-connector/scripts/`](plaid-connector/scripts/) | The MCP server, its Plaid client, key setup, register and unlink commands, tests and the skill's update check | Copied to your bridge folder in Step 1 |
| [`requirements.txt`](requirements.txt) | Python packages | Installed into the bridge's virtual environment |
| [`images/`](images/) | Screenshots for Steps 4 and 5, with personal details blacked out | — |
| [`.gitignore`](.gitignore) | Keeps the virtual environment and any vault file out of git | Repo root |

## Table of contents

- [Prerequisites and dependencies](#prerequisites-and-dependencies)
- [Step 1: Build the server](#step-1-build-the-server)
- [Step 2: Register it with Claude Code](#step-2-register-it-with-claude-code)
- [Step 3: Install the skill](#step-3-install-the-skill)
- [Step 4: Get a free Plaid Trial account](#step-4-get-a-free-plaid-trial-account)
- [Step 5: Save your keys](#step-5-save-your-keys)
- [Step 6: Link your banks and cards](#step-6-link-your-banks-and-cards)
- [Step 7: Add the cards Plaid can't reach](#step-7-add-the-cards-plaid-cant-reach)
- [Using it](#using-it)
- [Tools](#tools)
- [Cutting off access](#cutting-off-access)
- [Troubleshooting](#troubleshooting)
- [Limits](#limits)
- [Security](#security)

## Prerequisites and dependencies

**Accounts and plans**

| What | Version or plan | Why | Check it's ready |
|---|---|---|---|
| Plaid | **Trial plan**, free. For new US or Canada Plaid teams created on or after April 15, 2026. 10 bank connections in total | The connection to your banks | The dashboard home page shows **Free trial** after Step 4 |
| Your banks and cards | Online banking turned on | You sign in to each on Plaid's page | You can sign in on the bank's own website |
| A website, LinkedIn or GitHub address | Any public page about you | Plaid's Trial form requires it for American Express, Capital One, PNC and Truist | You can open it in a browser |
| Claude Code | Desktop app or CLI | Runs the MCP server and the skill | The Code tab in the desktop app, or `claude --version` |

**Tools**

| What | Version | Why | Check it's ready |
|---|---|---|---|
| Windows | 10 or 11 | Keys are encrypted with Windows' own data protection (DPAPI), so this build is Windows only | — |
| Python | 3.10+ (tested on 3.13) | Runs the server | `python --version` |
| `mcp` package | 2.3.0 (pinned) | MCP server library | Installed in Step 1 |
| `pywin32` package | 312 or later | Calls Windows encryption | Installed in Step 1 |
| Git | Any | Clones this repo | `git --version` |
| A browser | Current | Plaid's sign-up, dashboard and bank sign-in pages | — |

**Permissions and secrets**

| What | Why | Notes |
|---|---|---|
| Plaid **Client ID** | Identifies your Plaid account | Pasted into a hidden prompt in Step 5 |
| Plaid **Production Secret** | Signs every call. The Trial plan uses Production, not Sandbox | Pasted into the same hidden prompt. Never paste it into a chat |
| Plaid products `transactions` and `liabilities` | Transactions, and card minimums, due dates and APRs | Both are in the Trial plan. `liabilities` is optional per bank |
| Write access to `~/.claude.json` | Registers the server | [`register.py`](plaid-connector/scripts/register.py) backs it up first |

**Claude Code integrations**

| What | Used for | Can't do | Check |
|---|---|---|---|
| The `plaid` MCP server (this repo) | Balances, transactions, cards, starting a bank link | Move money, show full account numbers, sign in to a bank for you, or unlink a bank | In a new session, ask Claude to run the plaid `status` tool |
| The `plaid-connector` skill (this repo) | Tells Claude the rules: 10-link budget, 30-minute window, read-only, how to report | Anything without the server | Ask Claude "what does the plaid-connector skill do?" |
| Claude in Chrome, **optional** | Opening Plaid and card issuer pages for you, and reading card balances after you sign in | Type passwords or codes, accept agreements for you | Claude in Chrome shows as connected in Claude Code |

Without Claude in Chrome you open the pages yourself; everything else is the same.

## Step 1: Build the server

About 5 minutes. Run these in PowerShell. Pick a folder **outside** OneDrive, Google Drive and
Dropbox; the guide uses `$HOME\plaid-bridge`.

**1a.** Clone this repo:

```powershell
git clone https://github.com/carljibrilsulaimanii/claude-code-to-plaid-connector
```

**1b.** Make the bridge folder and copy the server and package list into it:

```powershell
New-Item -ItemType Directory -Force $HOME\plaid-bridge
```

```powershell
Copy-Item claude-code-to-plaid-connector\plaid-connector\scripts\*, claude-code-to-plaid-connector\requirements.txt $HOME\plaid-bridge\
```

Copies everything in [`plaid-connector/scripts/`](plaid-connector/scripts/), plus
[`requirements.txt`](requirements.txt).

**1c.** Create the virtual environment:

```powershell
python -m venv $HOME\plaid-bridge\.venv
```

**1d.** Install the packages:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe -m pip install -r $HOME\plaid-bridge\requirements.txt
```

**1e.** Run the offline tests. They use a pretend Plaid on your own computer and a throwaway
vault, so no account is touched:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\test_bridge.py
```

Runs [`test_bridge.py`](plaid-connector/scripts/test_bridge.py). Two lines about a
"Test Bank" are part of the tests.

✅ **Check:** the output ends with `Ran 18 tests` and `OK`.

## Step 2: Register it with Claude Code

About 1 minute.

**2a.** Run [`register.py`](plaid-connector/scripts/register.py):

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\register.py
```

It backs up `~/.claude.json` to `~/.claude.json.bak-plaid-bridge`, then adds a `plaid` entry.
Success looks like:

```
Registered plaid -> C:\Users\you\plaid-bridge\.venv\Scripts\python.exe C:\Users\you\plaid-bridge\server.py
User MCP servers: [..., 'plaid']
```

**2b.** Open a **new** Claude Code session, or quit and reopen the desktop app. A session that
was already open won't see the new tools.

✅ **Check:** ask *"Run the plaid status tool."* It says `keys_saved: false`, no banks, and
`links_used: 0`.

## Step 3: Install the skill

About 1 minute. The skill holds the rules Claude follows: the 10-link budget, the 30-minute
window, never typing your passwords, and how to report balances.

**3a.** Copy the skill folder into your Claude Code skills folder:

```powershell
Copy-Item -Recurse claude-code-to-plaid-connector\plaid-connector $HOME\.claude\skills\
```

Copies [`plaid-connector/`](plaid-connector/), with [`SKILL.md`](plaid-connector/SKILL.md).

**3b.** Check it's current. The skill compares itself with this repo once a day; this runs the
same check by hand:

```powershell
& python $HOME\.claude\skills\plaid-connector\scripts\check_updates.py
```

Runs [`check_updates.py`](plaid-connector/scripts/check_updates.py). Success looks like
`UP TO DATE with github.com/carljibrilsulaimanii/claude-code-to-plaid-connector`.

✅ **Check:** in a new session, ask *"What does the plaid-connector skill do?"*

## Step 4: Get a free Plaid Trial account

About 10 minutes. **You** do this step. Claude can open the pages and fill in plain
details you give it, but the sign-up, date of birth, agreements and **Submit** are yours.

**4a. Sign up.** Open https://dashboard.plaid.com/signup. Under *"How will you use Plaid?"*
pick **Personal use** (*"I want to use Plaid's APIs to build something for fun"*), then click
**Next**.

![Plaid sign-up asking "How will you use Plaid?" with Business, Personal use and App user](images/01-signup-personal-use.png)

> ⚠️ **Don't pick App user.** That's for people connecting a bank to someone else's app.

**4b. Create the account.** Click **Sign up with Google**, or type an email and click
**Continue**. Use a personal email you'll keep, not a work account.

![Plaid "Create your account" with Sign up with Google and an email box](images/02-create-account.png)

> ⚠️ **Use a new Plaid account.** The Trial plan is only for new teams. A team that already
> has Production access, or has applied for it, doesn't qualify.

**4c. Create the team.** On **Create new team**, set **Use case** to **Personal finances**,
then click **Create team**. A team is Plaid's name for your account; you're its only member.

![Plaid "Create new team" with the Use case list open and Personal finances highlighted](images/03-create-team-use-case.png)

**4d. Start the free plan.** Open https://dashboard.plaid.com/trial-plan. The page is titled
**Try for free**: *"We need to ask you a few questions. Most accounts go live instantly."*

![Plaid "Try for free" page asking "Where are you located?"](images/04-try-for-free.png)

**4e. Your info.** Pick your country, then fill in:

| Field | Notes |
|---|---|
| Street address, City, **State**, Zip code | **State** takes the two-letter code, e.g. `GA` |
| Legal first name, Legal last name | As on your ID |
| Phone number | |
| Date of birth | |
| Country of Citizenship | |
| **Website** | Required for some banks, see below. LinkedIn, GitHub or a project page works |

Click **Save**.

![Try for free form with name, phone, date of birth, Country of Citizenship and Website, personal details blacked out](images/05-trial-form-website.png)

> ⚠️ **Don't skip Website.** The form says it's *"required to access some banks (American
> Express, Capital One, PNC, Truist)"*.

**4f. Agreements.** Open **Agreements** (*"Agree to protecting data and Plaid's MSA"*). Read
and, if you agree, tick each box, then click **Save**:

| Box |
|---|
| *I'll only access data for people I personally know* |
| *I'll keep my accounts, API keys, and the apps I build secure.* |
| *I'll protect data and keep my code secure.* |
| *I agree to the latest Plaid Master Services Agreement.* (open the link and read it first) |

**4g.** Click **Submit** at the top right.

✅ **Check:** the dashboard home page shows **Free trial**, *"You've got trial access for up
to 10 connections"*, and **0/10 connections used**. Opening the trial page again says
*"Team already has access"*.

![Plaid dashboard home showing Free trial, 0/10 connections used](images/06-dashboard-trial-approved.png)

## Step 5: Save your keys

About 2 minutes.

**5a.** On the same dashboard home page, the **Keys** panel on the right, under
**Production**, has **Client ID** and **Secret**, each with a copy button. (The full keys
page is https://dashboard.plaid.com/developers/keys.) Don't screenshot this panel or paste
it into a chat.

**5b.** Run [`setup_keys.py`](plaid-connector/scripts/setup_keys.py) in your own terminal:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\setup_keys.py
```

It prints:

```
Plaid keys (production), from dashboard.plaid.com > Developers > Keys
Nothing shows while you paste. Right-click or Ctrl+V to paste, then press Enter.

client_id:
```

**5c.** Copy **Client ID**, paste it, press **Enter**. Then copy **Secret** (the copy button
copies it without showing it), paste, press **Enter**. Nothing shows while you paste. That's
on purpose.

The script makes one harmless call to Plaid to check the keys before it keeps them.

| You got | Cause | Fix |
|---|---|---|
| `Plaid rejected those keys, so they were not saved` | A Sandbox secret, or a value cut off | Copy the **Production** secret again and rerun |
| `Both values are needed` | One paste was empty | Rerun; right-click pastes in most terminals |
| `Banks are already linked under different Plaid keys` | You're switching Plaid accounts | `manage.py unlink-all` first, see [Cutting off access](#cutting-off-access) |

✅ **Check:** it prints `Keys work and are saved, encrypted for your Windows login only.`

## Step 6: Link your banks and cards

About 3 minutes per bank. One Plaid page takes all of them in a row, so you go through
Plaid's own screens once instead of once per bank.

> ⚠️ **You get 10 links in total, and unlinking doesn't give one back.** One sign-in covers
> every account at that bank. Link your main checking account first, then the cards with the
> biggest balances, and keep one or two links spare for repairs and new banks. Small cards
> can go in by hand ([Step 7](#step-7-add-the-cards-plaid-cant-reach)).

**6a.** Ask Claude: *"Link my checking bank and my two biggest cards with Plaid"*. Claude checks
`status`, then runs `link_bank` once. It returns one page at `secure.plaid.com` for all the
banks (Plaid calls this [Multi-Item Link](https://plaid.com/docs/link/multi-item-link/)), and
Claude opens it if it has Claude in Chrome. Claude also tells you how many links you have
left: don't add more banks than that.

**6b.** On the first screen, *"… uses Plaid to connect your account"*, click **Continue
without phone number**. Typing a number makes Plaid text you a code, now and on later visits.
Each bank may still send its own code when you sign in to it; Plaid can't skip that.

![Plaid link first screen with a phone number box and Continue without phone number](images/07-plaid-link-start.png)

**6c.** Pick your bank and sign in. Many banks send you to their own site and back.

| If you can't find it | Try |
|---|---|
| A card from a fintech app | The card's own name, or the bank that issues it. For example, the Venmo credit card shows up as **Venmo - Personal**, though Synchrony issues it |
| A store card | **Synchrony** or **Comenity** (Bread Financial) |
| Still not listed | Close the tab. An unfinished link uses nothing. Add it by hand in Step 7 |

**6d.** On **Your accounts**, check the accounts you want to share, then click
**Continue**. Wait for **Success**.

![Plaid "Your accounts" screen with one card ticked and the Continue button, account details blacked out](images/08-plaid-link-your-accounts.png)

> ⚠️ **People stop on this screen.** The sign-in feels finished, but nothing is saved until
> you click **Continue** and see **Success**. If Claude says `still_waiting`, this is why.

**6e.** To add the next bank, take Plaid's option to add another account after
**Success**, and repeat 6c and 6d. When the last bank is in, finish the page.

**6f.** Come straight back and say *"Done."* Claude runs `finish_link`, which reports
`added` and `links used`. Banks you added are saved even if the page is still open; it
shows `still_waiting` until you finish the page.

If Plaid ever refuses the all-banks page, `link_bank` says so (`why_one_bank_only`) and
gives a page for one bank. Claude then runs it once per bank, each in its own tab.

> ⚠️ **Do it within 30 minutes.** After that Plaid discards the sign-in, nothing is saved,
> and the link may still count toward your 10.

**6g.** Ask *"What are my balances?"* and compare them with the bank's app.

| You got | Cause | Fix |
|---|---|---|
| `still_waiting: 1` | Not finished on Plaid's page | Click **Continue** on **Your accounts**, then *"Done"* again |
| `still pulling this bank's history` | Plaid is loading up to 2 years of transactions | Wait a few minutes |
| A bank the form warned about won't link | **Website** was empty in Step 4e | Add it in the dashboard, then try again |

✅ **Check:** `status` lists the bank, and `balances` marks its accounts `live`.

## Step 7: Add the cards Plaid can't reach

About 1 minute per card. Smaller and subprime card issuers often aren't on Plaid, and spending
a link on a $15 balance is a waste.

**7a. The easy way, with Claude in Chrome.** Ask Claude: *"Open the login pages for my other
cards."* Claude finds each issuer's site in that issuer's own emails, opens one tab per site,
and waits. You sign in. Claude reads balance, limit, minimum, due date and whether autopay is
on, and saves each card with `set_card`. It only reads: no payments, no settings.

**7b. By hand.** Tell Claude the numbers from the card's app, for example: *"Add my Store
Card: balance $107, limit $300, minimum $40, due December 18."*

| Field | Required | Notes |
|---|---|---|
| `name` | Yes | A card name. Anything that looks like a card number is refused |
| `balance` | Yes | What you owe |
| `limit` | No | Needed for percent used. Remembered next time |
| `minimum` | No | Remembered next time |
| `due_date` | No | `YYYY-MM-DD` |
| `as_of` | No | The date of the balance. Defaults to today |

**7c.** To update a card later: *"Store Card is $80 now."*

✅ **Check:** ask *"Show all my cards."* Linked and hand-entered cards appear in one list,
most-used first, with totals; hand-entered cards show their `as_of` date.

## Using it

Things to ask:

| Ask | Claude uses |
|---|---|
| *"What's in checking?"* | `balances("checking bank name")` |
| *"Which card is closest to its limit?"* | `cards` |
| *"What's due this week, and is it paid?"* | `cards`, then `transactions` to look for the payment |
| *"What did I spend at Sam's Club last month?"* | `transactions(search="sam's")` |
| *"How much to pay to get every card under 10%?"* | `cards` |
| *"My bank says sign in again"* | `fix_link("bank name")` |

A payment can show as pending at the lender a few days before it leaves your bank. Check
both sides before calling it missed.

## Tools

| Tool | Does |
|---|---|
| `status` | Keys saved or not, linked banks, links used out of 10, hand-entered cards |
| `link_bank` | Returns one Plaid page where you add several banks in a row |
| `finish_link` | Saves the banks you added so far. Safe to repeat |
| `fix_link(bank)` | Sign in again when a bank asks. Doesn't use one of the 10 links |
| `balances(bank)` | Live balances. Falls back to Plaid's last saved number, marked `saved` |
| `transactions(start, end, bank, search, min_amount, limit)` | Transactions with totals by category. Last 30 days unless you say otherwise |
| `cards` | Every card: balance, limit, percent used, minimum, due date, APR, statement |
| `set_card(...)`, `remove_card(name)` | Add, update or delete a hand-entered card |
| `live_check(bank, allowed)` | Stop live balance checks for one bank that asks for a code each time (see Troubleshooting) |

## Cutting off access

Claude has no tool for this, on purpose. Run [`manage.py`](plaid-connector/scripts/manage.py)
yourself.

See what's linked:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\manage.py list
```

Revoke one bank:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\manage.py unlink "Bank name"
```

Revoke every bank, then delete the saved keys and hand-entered cards:

```powershell
& $HOME\plaid-bridge\.venv\Scripts\python.exe $HOME\plaid-bridge\manage.py unlink-all
```

Each asks you to type `YES`.

> ⚠️ **Do this before you sell, return or wipe the computer.** A wipe destroys the saved keys,
> but Plaid's access to your banks stays on until it's revoked. If the computer is already
> gone, remove the connection at https://my.plaid.com or from the bank's own list of
> connected apps.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| No `plaid` tools in Claude | The session started before Step 2 | [Step 2b](#step-2-register-it-with-claude-code) |
| `Plaid keys are not saved yet` | Step 5 isn't done, or a different Windows login | [Step 5](#step-5-save-your-keys) |
| `The bank wants you to sign in again` | The bank ended the connection | Ask Claude to use `fix_link`; don't link it again |
| A bank asks you to sign in again minutes after `fix_link` worked | Some banks (Prosper, for one) want a new one-time code every time Plaid asks for a live balance | Ask Claude to run `live_check("bank name", false)`, then `fix_link` once more. That bank then shows Plaid's saved balance, which Plaid refreshes in the background |
| `still_waiting` after you said done | You stopped on **Your accounts**, or haven't finished the page after your last bank | [6d and 6e](#step-6-link-your-banks-and-cards) |
| A Plaid text code for every bank | You typed a phone number on the first screen, or Plaid gave one page per bank | Click **Continue without phone number**; see [6b](#step-6-link-your-banks-and-cards) |
| Balance marked `saved` | The bank didn't answer the live request | Try later, or check the bank's app |
| A card shows no minimum or due date | That issuer doesn't share statement details | Check the card's app, or [7a](#step-7-add-the-cards-plaid-cant-reach) |
| `Error executing tool` with no reason | With `mcp` 2.x only a `ToolError` message reaches Claude | Expected problems are passed on by `tool()` in [`server.py`](plaid-connector/scripts/server.py); run the tests from [Step 1e](#step-1-build-the-server) for the rest |

## Limits

- **Windows only**, because of the key encryption.
- **10 bank links in total** on the Trial plan, including ones you remove. The count in
  `status` is this computer's own; Plaid's dashboard home page has the official one.
- **Not every bank shares everything.** Some cards come without minimum, due date or APR.
- **Totals from `transactions` include transfers and card payments**, so they aren't spending.
- **A new computer means linking again**, which uses new links. The vault can't be copied.

## Security

- **It can't move money.** [`plaid_core.py`](plaid-connector/scripts/plaid_core.py) lists every
  Plaid call the program can make, and a test confirms everything else is refused. Full account
  and routing numbers are left out too.
- **Your bank password never reaches this program.** You type it on Plaid's or the bank's page.
- **Keys and bank tokens are encrypted** in `~/.plaid-bridge/vault.bin` and open only for your
  Windows login on that computer. They're kept apart from the code, so backing up the code
  folder never copies them. Any program running as you could still open them, so don't use this
  on a computer other people control.
- **Claude sees what it reads.** Balances and transactions you ask about become part of that chat.
- **If a Plaid secret leaks**, rotate it on the dashboard's Keys page and redo Step 5.

Built by [Jibril Sulaiman](https://github.com/carljibrilsulaimanii).
