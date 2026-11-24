import argparse


def main() -> int:
    parser = argparse.ArgumentParser(prog="getai")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("register", help="Register an AI agent")

    args = parser.parse_args()

    if args.command == "register":
        print("agent registration")

    return 0
