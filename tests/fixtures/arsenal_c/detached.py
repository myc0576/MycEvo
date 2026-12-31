"""Only used by test subprocesses when the A/B packages are absent."""

import runpy
import sys

import mycevo.arsenal

from . import doubles

if __name__ == "__main__":
    for name in doubles.MODULES:
        setattr(mycevo.arsenal, name, doubles)
    runpy.run_module(sys.argv.pop(1), run_name="__main__")
