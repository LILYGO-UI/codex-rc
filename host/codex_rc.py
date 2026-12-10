#!/usr/bin/env python3
"""Manage pairing and the Codex RC host bridge."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='codex-rc', description=__doc__, usage='%(prog)s {pair,bridge} ...',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='  codex-rc pair            Get a pairing code\n'
               '  codex-rc pair --help     List pairing commands\n'
               '  codex-rc bridge --check  Check the shared App Server',
    )
    parser.add_argument('command', choices=('pair', 'bridge'),
                        help='pair manages the pairing service and devices. bridge runs the stdio bridge.')
    parser.add_argument('arguments', nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if args.command == 'pair':
        from lan_server import main as pair_main
        return pair_main(args.arguments)
    from bridge import main as bridge_main
    return bridge_main(args.arguments)


if __name__ == '__main__':
    raise SystemExit(main())
