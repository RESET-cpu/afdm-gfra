"""Check paired inputs before pooling results across scenes."""

import math
from pathlib import Path

import numpy as np

from experiment import config
from experiment.records import freeze, write_record
from fileio import read_json, sha256


def db(errors, energies):
    return 10 * math.log10(math.fsum(errors) / math.fsum(energies))


def panel(kind, x, ids, digest, matched):
    methods = config.METHODS[kind]
    data = {}
    for m in methods:
        folder = config.record_path(kind, m, x, 0).parent
        assert {int(p.stem) for p in folder.glob("*.json")} == set(ids), (kind, m, x)
        rows = []
        for s in ids:
            r = read_json(config.record_path(kind, m, x, s))
            assert r["protocol_sha256"] == digest and r["status"] == "COMPLETE" and r["scene"] == s
            if kind == "denoise":
                z = r["input"]
                assert (
                    r["method"] == m
                    and z["seed"] == config.DENOISING["base_seed"] + s
                    and z["variance"] == config.DENOISING["variances"][x]
                    and len(z["users"]) == config.DENOISING["candidates"]
                )
                assert r["truth_used"] == (m == "genie_bound")
                signature = (z, r["energy"])
            else:
                assert r["parameters"] == (
                    config.parameters(x) if kind == "pilot" else config.parameters(snr_db=x)
                )
                assert math.isclose(
                    r["clean_power"] * 10 ** (-r["parameters"]["snr_db"] / 10),
                    r["supplied_noise_variance"],
                    rel_tol=1e-12,
                )
                met = r["metrics"]
                assert (
                    met["active"] + met["inactive"] == r["parameters"]["users"]
                    and 0 <= met["misses"] <= met["active"]
                    and 0 <= met["false_alarms"] <= met["inactive"]
                )
                signature = (r["input_hashes"], r["supplied_noise_variance"], met["signal_energy"])
                if kind == "pilot":
                    assert r["method"] == m
                    if m == "STMP":
                        assert r["stmp_sha256"] == sha256(config.OUTPUT / "STMP.json")
                else:
                    assert r["arm"] == m and r["cap"] == (
                        config.CONVERGENCE_ITERATIONS if kind == "conv" else config.SCAN_ITERATIONS
                    )
                    assert 0 < r["iterations"] <= r["cap"] and (
                        r["iterations"] == r["cap"] or r["stopping_reason"] == "CONVERGED"
                    )
                    if kind == "scan":
                        if x == config.REFERENCE_SNR and s in config.NMSE_SCENES:
                            assert r["short_checked"]
                    else:
                        assert len(r["trace"]) == r["iterations"]
            if m == methods[0]:
                matched[x, s] = signature
                if kind == "scan":
                    assert signature[0] == matched[config.REFERENCE_SNR, s][0] or all(
                        signature[0][k] == matched[config.REFERENCE_SNR, s][0][k]
                        for k in ("standard_noise", "channel", "activity", "pilot", "path_phase")
                    )
                    assert math.isclose(
                        signature[1],
                        matched[config.REFERENCE_SNR, s][1]
                        * 10 ** ((config.REFERENCE_SNR - x) / 10),
                        rel_tol=1e-12,
                    )
                if kind == "denoise":
                    assert all(
                        z[k] == matched[0, s][0][k]
                        for k in ("truth_sha256", "standard_noise_sha256", "users")
                    )
            else:
                assert signature == matched[x, s], (m, x, s)
            rows.append(r)
        data[m] = rows
    return data


def pooled(rows, iteration=None):
    # A stopped receiver keeps its last estimate at later plotted iterations.
    values = [
        r["metrics"] if iteration is None else r["trace"][min(iteration, len(r["trace"]) - 1)]
        for r in rows
    ]
    misses = sum(v["misses"] for v in values)
    false_alarms = sum(v["false_alarms"] for v in values)
    n = len(config.NMSE_SCENES)
    users = sum(row["parameters"]["users"] for row in rows)
    return dict(
        nmse_db=db(
            [v["full_error"] for v in values[:n]], [r["metrics"]["signal_energy"] for r in rows[:n]]
        ),
        misses=misses,
        false_alarms=false_alarms,
        aer_pct=100 * (misses + false_alarms) / users,
        capped=sum(r["stopping_reason"] == "MAX_ITERATIONS" for r in rows),
        mean_iterations=sum(r["iterations"] for r in rows) / len(rows),
    )


def denoising_summary(digest, matched):
    settings = config.DENOISING
    methods = settings["methods"]
    count = len(config.DENOISING_SCENES)
    indices = np.random.default_rng(settings["bootstrap_seed"]).integers(
        0, count, size=(settings["bootstrap_samples"], count)
    )
    rows = []
    for index, variance in enumerate(settings["variances"]):
        data = panel("denoise", index, config.DENOISING_SCENES, digest, matched)
        for method, records in data.items():
            error, signal = [np.array([r[k] for r in records]) for k in ("error", "energy")]
            ci = 10 * np.log10(error[indices].sum(1) / signal[indices].sum(1))
            rows.append(
                dict(
                    method=method,
                    snr_db=round(-10 * math.log10(variance)),
                    scenes=count,
                    nmse_db=db(error, signal),
                    error=float(error.sum()),
                    energy=float(signal.sum()),
                    ci95_db=np.percentile(ci, [2.5, 97.5]).tolist(),
                    truth_used=method == "genie_bound",
                )
            )
    rows.sort(key=lambda r: (methods.index(r["method"]), r["snr_db"]))
    return dict(
        methods=methods,
        rows=rows,
        snr_db=sorted({row["snr_db"] for row in rows}),
        scenes=count,
        channels_per_snr=count * settings["candidates"],
        records=len(rows) * count,
        calibration=config.CALIBRATION,
    )


def receiver_summary(kind, digest, matched):
    count = len(config.NMSE_SCENES)
    if kind == "conv":
        data = panel(kind, config.REFERENCE_SNR, config.NMSE_SCENES, digest, matched)
        arms = {}
        for variant, records in data.items():
            values = [pooled(records, t) for t in range(config.CONVERGENCE_ITERATIONS)]
            arms[variant] = {
                k: [r[k] for r in values] for k in ("nmse_db", "aer_pct", "misses", "false_alarms")
            }
            arms[variant]["capped"] = values[-1]["capped"]
        return dict(
            iterations=list(range(1, config.CONVERGENCE_ITERATIONS + 1)),
            arms=arms,
            nmse_scenes=count,
            aer_scenes=count,
        )
    pilot = kind == "pilot"
    rows = []
    for x in config.FRAMES if pilot else config.SNR_DB:
        data = panel(kind, x, config.NMSE_SCENES if pilot else config.AER_SCENES, digest, matched)
        for method, records in data.items():
            summary = pooled(records)
            if pilot:
                summary = {k: summary[k] for k in ("nmse_db", "capped", "mean_iterations")}
            params = records[0]["parameters"]
            rows.append(
                dict(
                    method=method,
                    frames=params["frames"],
                    snr_db=params["snr_db"],
                    completed=len(records),
                    **summary
                )
            )
    return dict(rows=rows, nmse_scenes=count, aer_scenes=None if pilot else len(config.AER_SCENES))


def summarize(kind):
    digest = freeze()
    matched = {}
    report = (
        denoising_summary(digest, matched)
        if kind == "denoise"
        else receiver_summary(kind, digest, matched)
    )
    report.update(status="COMPLETE", protocol_sha256=digest, paired=True, experiment=kind)
    out = config.OUTPUT / "final" / kind
    write_record(out / "SUMMARY.json", report)
    from plot import render

    render(kind, out, report)
    files = {p.name: sha256(p) for p in out.iterdir() if p.suffix in (".pdf", ".png", ".svg")}
    assert len(files) >= 3
    write_record(
        out / "COMPLETE.json",
        dict(
            figure_hashes=files,
            summary_sha256=sha256(out / "SUMMARY.json"),
            report_sha256=sha256(Path(__file__)),
        ),
    )
    print("PAIRED AND RENDERED", kind, len(matched))
