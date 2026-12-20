"""Command line: python -m pocket list | read <handle> | serve."""

import argparse
import json
import sys

from .reader import ReaderError, list_windows, read_window


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m pocket")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    read = sub.add_parser("read")
    read.add_argument("handle", type=lambda text: int(text, 0))
    read.add_argument("--limit", type=int, default=400)
    read.add_argument("--budget", type=float, default=2.0)
    serve = sub.add_parser("serve")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--lan", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            result = list_windows()
        elif args.command == "serve":
            from .server import serve as serve_pocket

            serve_pocket(port=args.port, lan=args.lan)
            return 0
        else:
            result = read_window(args.handle, limit=args.limit, budget_s=args.budget)
    except ReaderError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
