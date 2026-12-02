"""
    Entry point for the standalone objection-gui.exe.

    Opening the program without arguments starts the web GUI, which is what
    most people want from a double-click. Any arguments are passed on to the
    normal objection command line, so `objection-gui.exe start -n com.app`
    and similar still work.
"""

import sys

from objection.console.cli import cli

if __name__ == '__main__':
    if len(sys.argv) == 1:
        sys.argv.append('gui')
    cli()
