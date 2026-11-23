"""Wipe the presentation user and seed it again (docs/DEMO.md). Touches nobody else.

    python scripts/demo_reset.py

Run it the morning of the demo, after any redeploy (Render's disk loses the screenshot image), and after
running seed.py, e2e_live.py or smoke_voice.py, which write to whichever user the API serves.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo_seed

if __name__ == "__main__":
    sys.exit(demo_seed.main(force_reset=True))
