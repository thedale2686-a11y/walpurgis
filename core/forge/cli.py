# Forge command-line interface: request / approve / deny / show / list / trust.
import sys
import json
import argparse

from . import config, store, discovery, executor


def cmd_request(args):
    config.ensure_dirs()
    req = store.new_request(args.text, channel=args.channel)
    req["intent"] = discovery.parse_intent(args.text)
    req["discovery"] = discovery.discover(req["intent"]["candidates"])
    req["proposal"] = discovery.build_proposal(req["intent"], req["discovery"], args.text)
    req["status"] = "proposed"
    store.add_history(req, "proposed", req["proposal"]["action"])
    store.save(req)
    print(req["id"])
    print(req["proposal"]["text"])
    if config.get_trust_mode() == "full_auto":
        req["status"] = "approved"
        store.add_history(req, "approved", "auto-approved: trust mode full_auto")
        store.save(req)
        req = executor.execute(req)
        print(req["result"]["report"])
        return 0 if req["result"]["ok"] else 1
    return 0


def cmd_approve(args):
    req = store.load(args.id)
    if req["status"] != "proposed":
        print(f"cannot approve request in status '{req['status']}'")
        return 1
    req["status"] = "approved"
    store.add_history(req, "approved", "manual")
    store.save(req)
    req = executor.execute(req)
    print(req["result"]["report"])
    return 0 if req["result"]["ok"] else 1


def cmd_deny(args):
    req = store.load(args.id)
    req["status"] = "denied"
    store.add_history(req, "denied", args.reason or "")
    store.save(req)
    print(f"{req['id']} denied")
    return 1


def cmd_show(args):
    req = store.load(args.id)
    print(json.dumps(req, indent=2))
    return 0


def cmd_list(args):
    for r in store.list_requests(limit=args.n, status=args.status):
        print(f"{r['id']}  {r['status']:<10}  {r['request_text'][:60]}")
    return 0


def cmd_trust(args):
    print(f"trust mode: {config.get_trust_mode()}")
    print("FORGE_TRUST_MODE=ask|full_auto in /home/dale/.agy/core/.env (default ask)")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="forge")
    sub = p.add_subparsers(dest="cmd")

    pr = sub.add_parser("request")
    pr.add_argument("text")
    pr.add_argument("--channel", default="cli", choices=["cli", "termly", "gdrive"])
    pr.set_defaults(func=cmd_request)

    pa = sub.add_parser("approve")
    pa.add_argument("id")
    pa.set_defaults(func=cmd_approve)

    pd = sub.add_parser("deny")
    pd.add_argument("id")
    pd.add_argument("reason", nargs="?", default="")
    pd.set_defaults(func=cmd_deny)

    ps = sub.add_parser("show")
    ps.add_argument("id")
    ps.set_defaults(func=cmd_show)

    pl = sub.add_parser("list")
    pl.add_argument("--status", default=None)
    pl.add_argument("-n", type=int, default=20)
    pl.set_defaults(func=cmd_list)

    pt = sub.add_parser("trust")
    pt.set_defaults(func=cmd_trust)

    return p


def main():
    config.load_env()
    config.ensure_dirs()
    parser = build_parser()
    args = parser.parse_args()
    if not getattr(args, "cmd", None):
        parser.print_help()
        sys.exit(2)
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
