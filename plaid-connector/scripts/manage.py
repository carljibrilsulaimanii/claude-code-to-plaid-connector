"""Cut off bank access. Claude has no tool for this on purpose; run it yourself.

  manage.py list
  manage.py unlink "Bank name"
  manage.py unlink-all      (revokes every bank, then deletes the saved keys and hand-entered cards)
"""

import sys

import plaid_core as pc


def remove(item):
    try:
        pc.call(pc.REMOVE_ENDPOINT, {"access_token": item["access_token"]}, allow_remove=True)
    except pc.PlaidError as e:
        if e.code not in ("ITEM_NOT_FOUND", "INVALID_ACCESS_TOKEN"):
            print(f"  {item['institution']}: NOT removed ({e})")
            return False
    with pc.edit() as v:
        v["items"] = [i for i in v["items"] if i["item_id"] != item["item_id"]]
    print(f"  {item['institution']}: access revoked")
    return True


def confirm(items):
    print("This revokes Plaid's access to: " + ", ".join(i["institution"] for i in items))
    print("Linking a bank again later uses another of the 10 Trial links.")
    return input("Type YES to continue: ").strip() == "YES"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    items = pc.load()["items"]
    if cmd == "list":
        for i in items:
            print(f"  {i['institution']}  (linked {i['linked_at']})")
        print(f"{len(items)} linked, {pc.load()['slots_used']} of {pc.TRIAL_SLOTS} Trial links used")
    elif cmd == "unlink" and len(sys.argv) > 2:
        hit = pc.pick(items, sys.argv[2])
        if confirm(hit):
            for i in hit:
                remove(i)
    elif cmd == "unlink-all":
        if items:
            if not confirm(items):
                return
            if not all([remove(i) for i in items]):
                sys.exit("Some banks were not removed, so the keys were kept. Try again.")
        pc.VAULT.unlink(missing_ok=True)
        print("Saved keys and hand-entered cards deleted.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
