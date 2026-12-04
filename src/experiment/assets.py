"""Verify the distributed frozen model and normalization files."""
from workspace import ROOT
from fileio import read_json,sha256

def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    ok=True
    for row in read_json(ROOT/'models/MANIFEST.json')['files']:
        path=ROOT/row['path']
        valid=path.is_file() and sha256(path)==row['sha256']
        print(('VERIFIED ' if valid else 'MISSING_OR_CHANGED ')+row['path'])
        ok &= valid
    return 0 if ok else 1
