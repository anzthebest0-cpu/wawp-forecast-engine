"""Recompute descriptive statistics from Table 1 of doi:10.58524/ijhes.v4i1.557."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from scipy.stats import friedmanchisquare, kruskal


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("article_pdf", type=Path)
    args = p.parse_args()
    layout = subprocess.run(["pdftotext", "-layout", str(args.article_pdf), "-"],
                            check=True, capture_output=True, text=True).stdout
    table = layout.split("Table 1. Rainfall data", 1)[1].split("Total Maximum Rainfall", 1)[0]
    rows = {}
    for line in table.splitlines():
        if re.match(r"^\s*20(?:0[89]|1[0-7])\s+\d", line):
            tokens = line.split()
            year = int(tokens[0])
            if len(tokens) != 16 or year in rows:
                raise ValueError("Unexpected Table 1 layout or repeated year")
            values = [float(t.replace(",", ".")) for t in tokens[1:13]]
            if max(values) != float(tokens[-1]):
                raise ValueError("Monthly values disagree with printed annual maximum")
            rows[year] = values
    if sorted(rows) != list(range(2008, 2018)):
        raise ValueError("Incomplete Table 1")
    a = np.array([rows[y] for y in sorted(rows)])
    seasons = {"DJF": [11, 0, 1], "MAM": [2, 3, 4], "JJA": [5, 6, 7], "SON": [8, 9, 10]}
    monthly_mean = a.mean(axis=0)
    theta = 2 * np.pi * np.arange(12) / 12
    r2 = []
    for n in (1, 2):
        design = np.column_stack([np.ones(12)] + [f(k * theta) for k in range(1, n + 1) for f in (np.cos, np.sin)])
        residual = monthly_mean - design @ np.linalg.lstsq(design, monthly_mean, rcond=None)[0]
        r2.append(1 - residual.var() / monthly_mean.var())
    anomaly = (a - monthly_mean).ravel()
    print(json.dumps({
        "pdf_sha256": hashlib.sha256(args.article_pdf.read_bytes()).hexdigest(),
        "source_definition": "Monthly table entries in mm; daily source logs needed to certify Rx1day.",
        "annual_max_mean": a.max(axis=1).mean(), "annual_max_sample_sd": a.max(axis=1).std(ddof=1),
        "season_means": {s: a[:, cols].mean() for s, cols in seasons.items()},
        "calendar_month_means": monthly_mean.tolist(), "monthly_mean_harmonic_r_squared": r2,
        "season_kw_independence_assumption": list(kruskal(*(a[:, cols].ravel() for cols in seasons.values()))),
        "month_kw_independence_assumption": list(kruskal(*a.T)),
        "calendar_month_friedman_blocked_by_year": list(friedmanchisquare(*a.T)),
        "monthly_anomaly_lag1_corr": np.corrcoef(anomaly[:-1], anomaly[1:])[0, 1],
        "jaso_2009_2015_mean": a[[1, 7], 6:10].mean(), "jaso_2010_2011_mean": a[[2, 3], 6:10].mean()
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
