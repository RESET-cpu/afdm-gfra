"""Verify the compact published data and recompute aggregates; no inference."""
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

BASE = Path(__file__).resolve().parent


def close(a, b):
    assert math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-10), (a,b)


def main():
    manifest = json.loads((BASE/'MANIFEST.json').read_text(encoding='utf-8'))
    for name, item in manifest['files'].items():
        content = (BASE/name).read_bytes()
        assert len(content) == item['bytes'] and hashlib.sha256(content).hexdigest() == item['sha256'], name
    summary = json.loads((BASE/'SUMMARY.json').read_text(encoding='utf-8'))
    total = 0
    for key, result in summary['results'].items():
        with (BASE/'per_scene'/(key+'.csv')).open(encoding='utf-8', newline='') as f:
            rows = list(csv.DictReader(f))
        assert sorted(int(r['scene']) for r in rows) == list(range(100))
        assert all(r['status'] == 'COMPLETE' and int(r['seed']) == 202610219100001+int(r['scene']) for r in rows)
        total += len(rows)
        sums = {k:sum(float(r[k]) for r in rows) for k in result['sums']}
        for k,v in sums.items(): close(v,result['sums'][k])
        close(10*math.log10(sums['full_error']/sums['signal_energy']),result['nmse_db'])
        close(100*(sums['misses']+sums['false_alarms'])/(40*len(rows)),result['aer_pct'])
        close(statistics.mean(float(r['iterations']) for r in rows),result['mean_iterations'])
        if result['hit_cap_pct'] is not None:
            close(100*sum(r['hit_cap']=='True' for r in rows)/len(rows),result['hit_cap_pct'])
        for source, dest in [('seconds','time_ms'),('phase_seconds','phase_time_ms'),('mp_seconds','mp_time_ms')]:
            values = [float(r[source])*1000 for r in rows if r[source]]
            if values:
                for name, fn in [('mean',statistics.mean),('median',statistics.median),('std',statistics.stdev)]:
                    close(fn(values),result[dest][name])
    assert total == 1400
    print('PASSED: published file hashes and all 1400 scene rows; all report aggregates reproduced.')


if __name__ == '__main__':
    main()
