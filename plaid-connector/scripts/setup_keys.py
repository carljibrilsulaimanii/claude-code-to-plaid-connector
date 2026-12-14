"""Save your Plaid keys, encrypted. Run this yourself in a terminal; what you paste is hidden."""

import getpass
import sys

import plaid_core as pc


def main():
    env = "sandbox" if "--sandbox" in sys.argv else "production"
    print(f"Plaid keys ({env}), from dashboard.plaid.com > Developers > Keys")
    print("Nothing shows while you paste. Right-click or Ctrl+V to paste, then press Enter.\n")
    client_id = getpass.getpass("client_id: ").strip()
    secret = getpass.getpass(f"{env} secret: ").strip()
    if not client_id or not secret:
        sys.exit("Both values are needed. Nothing was saved.")

    old = pc.load()
    if old["items"] and (old["env"] != env or old["client_id"] != client_id):
        sys.exit("Banks are already linked under different Plaid keys. Run "
                 "'manage.py unlink-all' first. Nothing was changed.")
    with pc.edit() as v:
        v.update(client_id=client_id, secret=secret, env=env)
    try:
        # A harmless lookup that works only if the keys are right.
        pc.call("/institutions/get_by_id",
                {"institution_id": "ins_127989", "country_codes": ["US"]})
    except pc.PlaidError as e:
        if e.code == "INVALID_API_KEYS":
            with pc.edit() as v:
                v.update(client_id=old["client_id"], secret=old["secret"], env=old["env"])
            sys.exit("Plaid rejected those keys, so they were not saved. "
                     f"Check that you copied the {env} secret.")
        print(f"Saved, but the test call said: {e}")
        return
    print("\nKeys work and are saved, encrypted for your Windows login only.")


if __name__ == "__main__":
    main()
