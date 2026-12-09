"""Command-line entry point."""

import sys

from pkg.core import add


def main(argv=None):
    args = argv or sys.argv[1:]
    print(add(int(args[0]), int(args[1])))
    return 0
