"""Author revision: Q16 only, no extra minimum-iteration floor, frozen weights.

Only in-memory controls are changed. Original configuration files and all
previous experiment outputs are preserved. CPU baseline results are reused.
"""
import sys
sys.dont_write_bytecode = True
from dataclasses import replace
from pathlib import Path
import run

BASE = Path(__file__).resolve().parent
run.OUT = BASE/'normal_stopping'
run.OUT.mkdir(exist_ok=True)
run.GP['ep']['min_iterations'] = 1
run.ST['ep']['min_iterations'] = 1
run.TASKS = [(m,q) for m,q in run.TASKS if q == 16 and m in run.GPU_METHODS]
original_build = run.build

def build(method):
    model = original_build(method)
    # PhaseReceiver verifies the original phase/receiver binding before this
    # explicitly authorized stopping-only override. Network identity is intact.
    if method == 'GP_MP_PE':
        model.controls = replace(model.controls, min_iterations=1)
        model.configuration['ep']['min_iterations'] = 1
    return model

run.build = build

if __name__ == '__main__':
    run.main()
