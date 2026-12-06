"""Read the existing private archives and create aggregate research diagnostics."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from scripts.run_shadow_research import fetch, listing
from src.retrospective_observations import read_extended_obs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    obs, historical = args.work / "obs", args.work / "historical"
    obs.mkdir(parents=True)
    historical.mkdir()
    for name in listing("wawp:awos-inbox"):
        if re.fullmatch(r"000HLY\.\d{6}\.dat", name):
            fetch("wawp:awos-inbox", name, obs)
    checkpoint = fetch("wawp:checkpoints", "wawp_forecasts-45206519366-1.db.zst", args.work)
    rows, _ = read_extended_obs(obs, checkpoint)
    if not rows:
        raise ValueError("Original hourly AWOS archive is empty")
    first = (min(rows) - timedelta(hours=96)).date()
    last = max(rows).date()
    for name in listing("wawp:historical-single-runs"):
        match = re.fullmatch(r"single-runs-(\d{8})-(\d{8})-.+\.zip", name)
        if not match:
            continue
        start, end = (datetime.strptime(x, "%Y%m%d").date() for x in match.groups())
        if end >= first and start <= last:
            fetch("wawp:historical-single-runs", name, historical)
    subprocess.run([sys.executable, "-m", "src.retrospective_verification",
                    "--historical", str(historical), "--obs", str(obs),
                    "--checkpoint", str(checkpoint),
                    "--out", str(args.out / "retrospective_verification.json")], check=True)
    subprocess.run([sys.executable, "-m", "src.retrospective_calibration",
                    "--historical", str(historical), "--obs", str(obs),
                    "--checkpoint", str(checkpoint),
                    "--out", str(args.out / "calibration-results.json")], check=True)


if __name__ == "__main__":
    main()
