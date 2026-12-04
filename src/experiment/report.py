"""Pool saved receiver metrics and verify the published model assets."""

import numpy as np

from fileio import read_json, sha256
from workspace import ROOT


def aggregate(records):
    complete = [r for r in records if r["status"] == "COMPLETE"]
    failures = [
        {"scene": r["scene"], "error": r["error"]} for r in records if r["status"] != "COMPLETE"
    ]
    result = dict(
        attempted=len(records),
        successful=len(complete),
        failures=failures,
        failure_pct=100 * len(failures) / len(records) if records else None,
        metric_scope="successful returns; failures reported separately",
    )
    if complete:
        error = sum(r["metrics"]["full_error"] for r in complete)
        energy = sum(r["metrics"]["signal_energy"] for r in complete)
        misses = sum(r["metrics"]["misses"] for r in complete)
        false = sum(r["metrics"]["false_alarms"] for r in complete)
        elapsed = np.array([r["seconds"] * 1000 for r in complete])
        users = sum(r["metrics"]["active"] + r["metrics"]["inactive"] for r in complete)
        result.update(
            nmse_db=float(10 * np.log10(error / energy)),
            aer_pct=100 * (misses + false) / users,
            misses=misses,
            false_alarms=false,
            mean_iterations=float(np.mean([r["iterations"] for r in complete])),
            mean_ms=float(elapsed.mean()),
            std_ms=float(elapsed.std(ddof=1)) if len(elapsed) > 1 else 0.0,
            median_ms=float(np.median(elapsed)),
        )
    return result


def summarize(records, method, parameters, index):
    result = aggregate(records)
    complete = result['successful'] == result['attempted']
    return dict(
        method=method,
        parameters=parameters,
        **parameters,
        condition=index,
        scenes=len(records),
        completed=result['successful'],
        nmse_db=result.get('nmse_db') if complete else None,
        aer=result.get('aer_pct', 0.0) / 100 if complete else None,
        successful_returns=result
    )


def assets(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    ok = True
    for row in read_json(ROOT / 'models/MANIFEST.json')['files']:
        path = ROOT / row['path']
        valid = path.is_file() and sha256(path) == row['sha256']
        print(('VERIFIED ' if valid else 'MISSING_OR_CHANGED ') + row['path'])
        ok &= valid
    return 0 if ok else 1
