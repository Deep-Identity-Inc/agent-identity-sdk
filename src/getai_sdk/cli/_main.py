from .commands import build_parser


def main() -> int:
    args = build_parser().parse_args()

    return args.handler(args)
