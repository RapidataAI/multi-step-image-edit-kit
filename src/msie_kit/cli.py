"""`msie`: fork the benchmark, generate your model's chains, submit them, top them up."""

from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from msie_kit import cost, platform
from msie_kit.adapters import load_model
from msie_kit.chains import make_chain
from msie_kit.photos import load as load_photos
from msie_kit.photos import save as save_photos
from msie_kit.photos import source_image

CONFIG = Path(".msie.json")
PHOTOS = Path("photos.json")
CACHE = Path("photos")
STARTING_RESPONSES = 30000
TOP_UP_RESPONSES = 10000


def _config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def _benchmark(args) -> str:
    benchmark = args.benchmark or _config().get("benchmark")
    if not benchmark:
        raise SystemExit("no benchmark: run `msie fork` first, or pass --benchmark")
    return benchmark


def dashboard(benchmark: str) -> str:
    return f"https://app.rapidata.ai/mri/benchmarks/{benchmark}"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _settings(pairs: list[str]) -> dict[str, str]:
    settings = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep:
            raise SystemExit(f"--setting {pair!r}: write key=value")
        settings[key] = value
    return settings


def cmd_fork(args) -> None:
    rapidata = platform.client()
    print(f"forking {args.source}; the copy can take a few minutes")
    benchmark = platform.fork(rapidata, args.source)
    CONFIG.write_text(json.dumps(_config() | {"benchmark": benchmark}, indent=1))
    print(f"your fork: {benchmark} (saved in {CONFIG}); next: msie photos")


def cmd_photos(args) -> None:
    benchmark = _benchmark(args)
    photos = platform.photos(platform.client(), benchmark)
    save_photos(photos, PHOTOS)
    print(f"{len(photos)} photos of {benchmark} in {PHOTOS}")


def _from_config(args) -> None:
    """A `--config` TOML file fills `name`, `model`, `edit_check` and `[settings]`; flags given on the
    command line win."""
    if not args.config:
        return
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib
    config = tomllib.loads(Path(args.config).read_text())
    args.name = args.name or config.get("name")
    args.model = args.model or config.get("model")
    args.edit_check = args.edit_check or bool(config.get("edit_check", False))
    from_file = [f"{key}={_text(value)}" for key, value in (config.get("settings") or {}).items()]
    given = {pair.partition("=")[0] for pair in args.setting}
    args.setting = [pair for pair in from_file if pair.partition("=")[0] not in given] + args.setting


def _text(value) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value)


def cmd_generate(args) -> None:
    _from_config(args)
    if not args.model or not args.name:
        raise SystemExit("give --model and --name, on the command line or in --config")
    photos = load_photos(PHOTOS)
    if args.photos:
        wanted = set(args.photos.split(","))
        photos = [p for p in photos if p.photo_id in wanted]
    if args.limit:
        photos = photos[: args.limit]
    settings = _settings(args.setting)
    model = load_model(args.model, settings)
    check = None
    if args.edit_check:
        from msie_kit.check import EditCheck

        check = EditCheck()
    out = Path(args.out or f"runs/{_slug(args.name)}")
    out.mkdir(parents=True, exist_ok=True)
    run_file = out / "run.json"
    run = {"name": args.name, "model": args.model, "settings": settings, "editCheck": check is not None}
    if run_file.exists():
        earlier = json.loads(run_file.read_text())
        if {k: earlier.get(k) for k in run} != run:
            raise SystemExit(f"{out} was made with other settings ({earlier}); use a new --out")
    run_file.write_text(json.dumps(run, indent=1))
    print(f"{len(photos)} photos, edit check {'on' if check else 'off'}, into {out}")
    failed = 0
    with ThreadPoolExecutor(args.workers) as pool:
        futures = {
            pool.submit(make_chain, p, source_image(p, CACHE), model, args.name, check, out / p.photo_id, print, settings): p
            for p in photos
        }
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:
                failed += 1
                print(f"{futures[future].photo_id}: error, run again to continue\n{traceback.format_exc(limit=3)}", file=sys.stderr)
    _print_status(out)
    if failed:
        raise SystemExit(f"{failed} photos hit an error; run the same command again to continue them")


def _chains(out: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(out.glob("*/chain.json"))]


def _print_status(out: Path) -> None:
    chains = _chains(out)
    counts = Counter(c["status"] for c in chains)
    stops = Counter(c["stoppedAtStep"] for c in chains if c["status"] == "stopped")
    print(f"{out}: {counts.get('finished', 0)} finished, {counts.get('stopped', 0)} stopped "
          f"{dict(sorted(stops.items())) if stops else ''}, {counts.get('editing', 0)} unfinished")


def cmd_status(args) -> None:
    out = Path(args.out)
    _print_status(out)
    submitted = out / "participant.json"
    if submitted.exists():
        saved = json.loads(submitted.read_text())
        print(f"submitted to {saved['benchmark']} as {saved['participant']}; votes and score at {dashboard(saved['benchmark'])}")
    else:
        print(f"not submitted yet: msie submit --out {out}")


def shown_name(run: dict) -> str:
    """The name on the benchmark; a run without the edit check says so, since every public model
    went through it."""
    return run["name"] if run["editCheck"] else f"{run['name']} (no edit check)"


def cmd_submit(args) -> None:
    out = Path(args.out)
    run = json.loads((out / "run.json").read_text())
    benchmark = _benchmark(args)
    total = len(load_photos(PHOTOS))
    chains = _chains(out)
    finished = [c for c in chains if c["status"] == "finished" and (out / c["photoId"] / "crop.png").exists()]
    unfinished = sum(c["status"] == "editing" for c in chains)
    if not finished:
        raise SystemExit(f"no finished chains in {out}: run `msie generate` first")
    if unfinished:
        print(f"note: {unfinished} chains are unfinished and left out; `msie generate` again would finish them")
    rapidata = platform.client()
    crops = [(c["photoId"], out / c["photoId"] / "crop.png") for c in finished]
    name = shown_name(run)
    participant = platform.add_model(rapidata, benchmark, name, crops, args.candidate)
    (out / "participant.json").write_text(json.dumps({"benchmark": benchmark, "participant": participant}, indent=1))
    print(f"{name}: {len(crops)} of {total} photos uploaded to {benchmark} as {participant}")
    if len(crops) < total:
        print(f"note: its score covers only these {len(crops)} photos")
    if args.no_run:
        print(f"votes not started (--no-run); start them with: msie start --out {out}")
        return
    _start(rapidata, benchmark, participant, args.responses)


def _estimate(rapidata, benchmark: str, responses: int) -> str:
    rate = platform.response_rate(rapidata, benchmark)
    return cost.describe(responses, rate or cost.STANDARD_RATE, rate is not None)


def _start(rapidata, benchmark: str, participant: str, responses: int) -> None:
    print(_estimate(rapidata, benchmark, responses))
    platform.set_starting_responses(rapidata, benchmark, responses)
    platform.submit(rapidata, participant)
    print(f"votes started: {responses} responses; standings at {dashboard(benchmark)}")


def cmd_start(args) -> None:
    saved = json.loads((Path(args.out) / "participant.json").read_text())
    _start(platform.client(), saved["benchmark"], saved["participant"], args.responses)


def cmd_promote(args) -> None:
    saved = json.loads((Path(args.out) / "participant.json").read_text())
    platform.promote(platform.client(), saved["participant"])
    print("promoted: configurations submitted from now on are matched against this one too")


def cmd_cost(args) -> None:
    print(_estimate(platform.client(), _benchmark(args), args.responses))


def cmd_top_up(args) -> None:
    saved = json.loads((Path(args.out) / "participant.json").read_text())
    rapidata = platform.client()
    print(_estimate(rapidata, saved["benchmark"], args.responses))
    runs = platform.top_up(rapidata, saved["benchmark"], saved["participant"], args.responses)
    print(f"top-up of {args.responses} responses started: {runs}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="msie", description=__doc__)
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("fork", help="copy the public benchmark into your organization")
    p.add_argument("--source", default=platform.PUBLIC_BENCHMARK)
    p.set_defaults(func=cmd_fork)

    p = sub.add_parser("photos", help="download the photos, face boxes and edits of your fork")
    p.add_argument("--benchmark")
    p.set_defaults(func=cmd_photos)

    p = sub.add_parser("generate", help="make your model's five-step chains and face crops")
    p.add_argument("--config", help="a TOML file with name, model, edit_check and a [settings] table")
    p.add_argument("--model", help="fal:<endpoint>, openai:<model>, https://<your endpoint>, or file.py:object")
    p.add_argument("--name", help="the model's name on your fork; one name per configuration you try")
    p.add_argument("--setting", action="append", default=[], help="key=value sent to your model with every request; $aspect_ratio, $width, $height are filled in")
    p.add_argument("--edit-check", action="store_true", help="check each step with gpt-6.1-sol and retry a step it says was not done (needs OPENAI_API_KEY)")
    p.add_argument("--photos", help="only these photo ids, comma-separated")
    p.add_argument("--limit", type=int, help="only the first N photos")
    p.add_argument("--workers", type=int, default=8, help="photos made at once")
    p.add_argument("--out", help="output folder (default runs/<name>)")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("status", help="how many chains are finished, stopped or unfinished")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("submit", help="add the model with its face crops to your fork and start its votes")
    p.add_argument("--out", required=True)
    p.add_argument("--benchmark")
    p.add_argument("--candidate", action="store_true", help="matched only against the models already in the field, never against configurations you submit later")
    p.add_argument("--no-run", action="store_true", help="upload without starting the votes")
    p.add_argument("--responses", type=int, default=STARTING_RESPONSES, help=f"responses in the starting run (default {STARTING_RESPONSES:,}, what each public model got)")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("start", help="start the votes of a model uploaded with --no-run")
    p.add_argument("--out", required=True)
    p.add_argument("--responses", type=int, default=STARTING_RESPONSES, help=f"responses in the starting run (default {STARTING_RESPONSES:,})")
    p.set_defaults(func=cmd_start)

    p = sub.add_parser("promote", help="let configurations submitted later be matched against this candidate")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_promote)

    p = sub.add_parser("cost", help="what a run of N responses costs your organization, before you start it")
    p.add_argument("--responses", type=int, default=STARTING_RESPONSES)
    p.add_argument("--benchmark")
    p.set_defaults(func=cmd_cost)

    p = sub.add_parser("top-up", help="more votes for a submitted model, beyond its starting run")
    p.add_argument("--out", required=True)
    p.add_argument("--responses", type=int, default=TOP_UP_RESPONSES, help=f"responses to add (default {TOP_UP_RESPONSES:,})")
    p.set_defaults(func=cmd_top_up)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
