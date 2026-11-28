"""Manage API keys and see usage.

    python -m app.cli create "snapie"
    python -m app.cli list
    python -m app.cli revoke 3
    python -m app.cli usage --days 30
"""
import argparse
import time
from datetime import datetime

from . import db


def fmt_ts(ts):
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else "-"


def main():
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create").add_argument("name")
    sub.add_parser("list")
    sub.add_parser("revoke").add_argument("id", type=int)
    sub.add_parser("usage").add_argument("--days", type=int, default=30)
    args = p.parse_args()

    if args.cmd == "create":
        key_id, raw = db.create_key(args.name)
        print(f"Created key {key_id} for {args.name!r}. Save it now, it won't be shown again:\n\n  {raw}\n")
    elif args.cmd == "list":
        print(f"{'id':>4}  {'name':<20} {'prefix':<12} {'created':<11} revoked")
        for k in db.list_keys():
            print(f"{k['id']:>4}  {k['name']:<20} {k['prefix']:<12} {fmt_ts(k['created_at']):<11} {fmt_ts(k['revoked_at'])}")
    elif args.cmd == "revoke":
        print("Revoked." if db.revoke_key(args.id) else "No active key with that id.")
    elif args.cmd == "usage":
        since = int(time.time()) - args.days * 86400
        print(f"Usage, last {args.days} days")
        print(f"{'id':>4}  {'name':<20} {'requests':>9} {'audio min':>10} {'cpu min':>8} {'groq min':>9}")
        for r in db.usage_summary(since):
            print(f"{r['id']:>4}  {r['name']:<20} {r['requests']:>9} "
                  f"{r['audio_seconds'] / 60:>10.1f} {r['processing_seconds'] / 60:>8.1f} "
                  f"{r['groq_seconds'] / 60:>9.1f}")


if __name__ == "__main__":
    main()
