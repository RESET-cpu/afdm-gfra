"""Locate and verify adopted experiments without loading models or running inference."""
import argparse
import hashlib
import json
from pathlib import Path

from workspace import ROOT, CONFIGS

CATALOG = CONFIGS/'paper_experiments.json'


def read_catalog():
    return json.loads(CATALOG.read_text(encoding='utf-8'))


def check(entries):
    rows = []
    for name, entry in entries.items():
        for relative, expected in entry['assets'].items():
            path = ROOT / relative
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            rows.append(dict(experiment=name, path=relative, exists=actual is not None,
                             sha256=actual, expected_sha256=expected, passed=actual == expected))
    return dict(status='PASS' if all(row['passed'] for row in rows) else 'FAIL',
                checks=rows, inference_started=False, training_started=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list', help='List adopted numerical experiments')
    show = sub.add_parser('show', help='Show protocol, provenance, and retained execution code')
    show.add_argument('name')
    verify = sub.add_parser('check', help='Verify saved inputs and retained entry-point bytes')
    verify.add_argument('--names', nargs='+')
    render = sub.add_parser('render', help='Plot saved aggregates only; never execute a receiver')
    render.add_argument('--names', nargs='+', required=True)
    render.add_argument('--output', type=Path, required=True, help='New, empty output directory')
    args = parser.parse_args(argv)
    catalog = read_catalog()
    entries = catalog['experiments']
    names = [args.name] if args.command == 'show' else getattr(args, 'names', None) or list(entries)
    if len(set(names)) != len(names) or any(name not in entries for name in names):
        parser.error('Select unique names from paper list')
    selected = {name: entries[name] for name in names}
    if args.command == 'list':
        print('GitHub manuscript: ' + catalog['manuscript']['commit'])
        for name, entry in selected.items():
            print(f'{name:24} {entry["paper_location"]:18} {entry["protocol"]}')
        return 0
    if args.command == 'show':
        print(json.dumps(selected[args.name], ensure_ascii=False, indent=2))
        return 0
    report = check(selected)
    if args.command == 'render':
        if report['status'] != 'PASS':
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 1
        if any('renderer' not in entry for entry in selected.values()):
            parser.error('Runtime and probe-count tables have no curve renderer; use paper show')
        from plotting.paper import render_saved
        try:
            report['rendered'] = render_saved(selected, args.output)
        except FileExistsError as error:
            parser.error(str(error))
        (args.output/'RENDER.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] == 'PASS' else 1
