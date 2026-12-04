"""Executable entry point: without arguments it opens the application; with `run case.yaml`, the command line."""
import sys

from simtool.__main__ import main

if __name__ == "__main__":
    main(sys.argv[1:])
