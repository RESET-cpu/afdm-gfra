"""Resolve experiment settings and freeze reproducible plans before execution."""

from datetime import datetime, timezone
from pathlib import Path
import json

from workspace import ROOT, CONFIGS, physical_source_files
from experiment.dependencies import local_dependencies
from scenario.catalog import REGISTRY
from experiment import definitions as experiments
from receiver import registry as algorithms
from fileio import read_json, write_json, sha256, json_digest

HERE = Path(__file__).resolve().parent
NAMES = experiments.NAMES
PANEL_HASH = "025b7732b7396d32318acfe1c5f9baea21210ec81328ba075a8dfa4da852af2f"
DEFAULT_OUTPUT = ROOT / "results/experiments"
SMOKE_SEED = 202610219900001


def assets(binding, definitions, config_path, device):
    files = {
        ROOT / "run_experiments.py",
        HERE / "commands.py",
        REGISTRY / "PLAN.json",
        REGISTRY / "SCENES.csv",
        REGISTRY / "SEED_SEPARATION.json",
        REGISTRY / "PAIRING_CHECK.json",
    }
    files.add(config_path)
    files.add(ROOT/binding['phase_configuration'])
    name = read_json(config_path)['experiment']
    roots = [HERE/'execution.py', Path(experiments.get(name).__file__)]
    for spec in definitions.values():
        selected = algorithms.source_files(spec, binding, device)
        files.update(selected)
        roots.extend(p for p in selected if p.suffix == '.py')
    files.update(local_dependencies(roots))
    return {str(p.resolve()): sha256(p) for p in sorted(files)}


def verify(plan):
    for name, expected in plan["assets"].items():
        if sha256(name) != expected:
            raise ValueError("Frozen evaluation asset changed: " + name)


def experiment_config(name, path=None):
    path = Path(path or CONFIGS / "experiments" / (name + ".json")).resolve()
    config = read_json(path)
    if config.get("schema") != "afdm-experiment-v1" or config.get("experiment") != name:
        raise ValueError("Wrong experiment configuration: " + str(path))
    if config["execution_status"] not in ("READY", "DEFERRED_BY_USER"):
        raise ValueError("Unknown experiment execution status")
    return path, config


def selections(name, args, config=None):
    if config is None:
        _, config = experiment_config(name, getattr(args, "config", None))
    return experiments.get(name).conditions(config, args)


def make_plan(name, args):
    if sha256(REGISTRY / "PLAN.json") != PANEL_HASH:
        raise ValueError("The user-confirmed 2000-scene policy changed")
    out = args.output or DEFAULT_OUTPUT / name
    out = out.resolve()
    if out.exists() and any(out.iterdir()):
        raise FileExistsError("A new plan needs an empty directory: " + str(out))
    binding = algorithms.load_models()
    config_path, config = experiment_config(name, args.config)
    entry = experiments.get(name)
    definitions = algorithms.load_catalog(args.catalog)
    methods = list(args.methods if args.methods is not None else config["methods"])
    include_stmp = args.include_stmp or config.get("include_stmp", False)
    if include_stmp and entry.KIND == "receiver" and "STMP" not in methods:
        methods = list(methods) + ["STMP"]
    phase_mode = args.phase_mode or config.get("phase_mode", "estimated")
    noise_mode = args.noise_mode or config.get("noise_mode", "estimated")
    if phase_mode not in ("known", "estimated") or noise_mode not in ("known", "estimated"):
        raise ValueError("Phase and noise modes must be known or estimated")
    if entry.KIND == "denoiser":
        if args.phase_mode is not None or args.noise_mode is not None:
            raise ValueError(
                "Phase/noise selection applies to receivers; AWGN denoising already uses known variance"
            )
        selected = algorithms.select(methods, definitions, entry.KIND)
        phase_mode, noise_mode = "not_applicable", "known"
    else:
        selected = algorithms.select(
            methods, definitions, entry.KIND, noise_mode=noise_mode, phase_mode=phase_mode
        )
    status = "READY" if include_stmp else config["execution_status"]
    if (
        status == "READY"
        and not include_stmp
        and any(s.get("requires_stmp_opt_in") for s in selected.values())
    ):
        raise ValueError(
            "STMP execution is deferred; opt in with include_stmp only when requested again"
        )
    # Evaluation uses the same fixed 1000-scene prefix for every experiment.
    # The remaining registry scenes are reserved for separately planned calibration.
    formal_count = 1000
    if type(config["scenes"]) is not int or not 1 <= config["scenes"] <= formal_count:
        raise ValueError("Configured scene count is outside the fixed registry subset")
    repeats = config["timing_repeats"]
    if not isinstance(repeats, int) or repeats < 1:
        raise ValueError("timing_repeats must be a positive integer")
    count = args.scenes if args.scenes is not None else (1 if args.smoke else config["scenes"])
    if not 1 <= count <= formal_count:
        raise ValueError("Scene count is outside the fixed registry subset")
    conditions = selections(name, args, config)
    if not conditions or len({json_digest(c) for c in conditions}) != len(conditions):
        raise ValueError("Distinct nonempty conditions required")
    for c in conditions:
        if entry.KIND == "denoiser":
            if not 0.001 <= c["variance"] <= 100:
                raise ValueError("AWGN variance outside declared support")
        else:
            if c["users"] != int(c["users"]) or c["frames"] != int(c["frames"]):
                raise ValueError("Integer user/pilot counts required")
            c.update(users=int(c["users"]), frames=int(c["frames"]))
            if (
                not 2 <= c["users"] <= 100
                or not 1 <= c["frames"] <= 48
                or not 0 < c["activity_probability"] < 1
            ):
                raise ValueError("Invalid experimental condition")
    panel = read_json(REGISTRY / "PLAN.json")
    runtime_assets = assets(binding, selected, config_path, args.device)
    cache = (args.cache or (out.parent / ("shared_smoke" if args.smoke else "shared"))).resolve()
    # Experiment selection is not part of input/cache identity. Two experiments
    # with the same physical condition can still reuse the very same input.
    runtime_assets_for_cache = {p: h for p, h in runtime_assets.items() if p != str(config_path)}
    input_paths = physical_source_files()
    input_paths += [HERE / p for p in ("cases.py", "observations.py", "storage.py")]
    input_paths += [ROOT / "src/fileio.py", ROOT / binding["phase_configuration"]]
    input_identity = json_digest(
        dict(
            sources={str(p): sha256(p) for p in input_paths},
            scale=binding["STMP"]["scale"],
            panel=PANEL_HASH,
            phase_mode=phase_mode,
            noise_mode=noise_mode,
        )
    )
    plan = dict(
        schema="afdm-configured-experiments-v1",
        experiment=name,
        experiment_kind=entry.KIND,
        experiment_config=config,
        configuration_file=str(config_path),
        algorithm_specs=selected,
        reference_method=(
            config["reference_method"] if config["reference_method"] in methods else methods[0]
        ),
        extra_comparisons=[
            pair for pair in config.get("extra_comparisons", []) if all(m in methods for m in pair)
        ],
        scene_count=count,
        base_seed=SMOKE_SEED if args.smoke else panel["base_seed"],
        formal_panel_sha256=PANEL_HASH,
        scene_registry=str(REGISTRY / "SCENES.csv"),
        mode=(
            "SMOKE_ONLY"
            if args.smoke
            else ("FORMAL_1000" if count == formal_count else "FORMAL_SUBSET")
        ),
        scene_selection="diagnostic_seeds" if args.smoke else "fixed_registry_prefix",
        execution_status=status,
        include_stmp=include_stmp,
        timing_repeats=repeats,
        conditions=conditions,
        methods=methods,
        model_binding=binding,
        assets=runtime_assets,
        source_scope="Selected factories and experiment module, local static import dependencies, declared assets; report/plot sources recorded when summarizing.",
        input_identity=input_identity,
        runtime_identity=json_digest(runtime_assets_for_cache),
        device=args.device,
        threads=4,
        tf32=False,
        cache=str(cache),
        phase_mode=phase_mode,
        noise_mode=noise_mode,
        bootstrap_replicates=10000,
        bootstrap_seed=2026102198,
        timing="One warmup per method/shape, CUDA synchronization. Internal phase initialization/updates are included in receiver time; external frontend time is added separately. Cached results keep original timing.",
        ablation_scope="Controlled learned-vs-Gaussian-site evidence on STMP.",
        denoising_scope="Configured first-network means on paired known-variance AWGN queries; colored-trained networks use C=vI. No receiver layer, second score or activity network is evaluated.",
        amendments=[
            "User requested 1000 MC scenes for all future experiments, including runtime comparison; registry IDs 0..999.",
            "User requested pretrained first-score denoising only.",
            "User deferred STMP three-network execution and its activity-evidence ablation.",
        ],
        material_passport=dict(
            origin_skill="academic-research-suite / experiment-agent",
            origin_mode="run",
            origin_date=datetime.now(timezone.utc).date().isoformat(),
            verification_status="PLANNED",
            version_label="configured_experiments_v1",
        ),
    )
    write_json(out / "PLAN.json", plan)
    write_json(out / "PLAN_HASH.json", dict(sha256=sha256(out / "PLAN.json")))
    print(
        json.dumps(
            dict(
                status="PLANNED",
                output=str(out),
                scenes=count,
                conditions=len(conditions),
                methods=methods,
                phase_mode=phase_mode,
                noise_mode=noise_mode,
            )
        ),
        flush=True,
    )
    return out, plan
