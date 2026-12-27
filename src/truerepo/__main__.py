import os
import sys

if sys.path[0] in ("", os.getcwd()):  # with -m, Python would load modules from the current folder
    del sys.path[0]

from .cli import main  # noqa: E402

raise SystemExit(main())
