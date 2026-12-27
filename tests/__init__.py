import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from truerepo import github  # noqa: E402

_open = github._open


def _local_only(url, headers):
    """No test may ask GitHub: a forgotten replacement fails here instead."""
    if not url.startswith("http://127.0.0.1:"):
        raise SystemExit(f"a test asked the network for {url}")  # "except Exception" lets it pass
    return _open(url, headers)


github._open = _local_only
