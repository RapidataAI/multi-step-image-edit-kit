# Multi-step Image Edit kit

Test your image-editing model on [Rapidata's Multi-step Image Edit benchmark](https://www.benchmark.ai/multi-step-image-edit) through your own API, and compare configurations of it by human votes.

The benchmark asks how well a model keeps a person's face when it edits the same photo five times in a row. Each of 199 photos gets five everyday edits (clothing, objects, text in the scene), each made on the model's own previous output; none of them touch the face. People see the original face and two models' faces after the fifth edit and pick the one that looks more like the original.

You work in your own copy (fork) of the benchmark, with every public model and its votes already in it. Each configuration you submit is ranked against them and against your other configurations.

```
msie fork        copy the benchmark into your Rapidata organization (once)
msie photos      download its photos and edits (once)
msie generate    run your model on every photo, five edits in a row
msie status      how far a configuration got, and whether it is submitted
msie cost        what a run of N responses would cost your organization
msie submit      upload the result and start the votes
```

Then change a setting, generate and submit again under a new name, and compare.

## Install

Python 3.10 or newer.

```bash
pip install "multi-step-image-edit-kit[fal,openai] @ git+https://github.com/RapidataAI/multi-step-image-edit-kit.git"
```

Log in to Rapidata by setting `RAPIDATA_CLIENT_ID` and `RAPIDATA_CLIENT_SECRET` (in the [Rapidata dashboard](https://app.rapidata.ai): Settings → Access tokens → Generate new token), or let the first command open a browser login. When an AI coding agent runs the kit, the `rapidata` package prints a note asking it to read the SDK guide; the kit does not need it.

## Fork and download (once)

```bash
mkdir my-benchmark && cd my-benchmark
msie fork
msie photos
```

The fork can take a few minutes; its id is saved in `.msie.json` and every later command in this folder uses it. `photos.json` then holds the 199 photos, each with its face box and five edits.

## Generate

Describe the configuration in a small TOML file: its name, your model, and the settings (the parameters) sent to your model with every request.

```toml
# guidance-5.toml
name = "Acme Edit, guidance 5"        # one name per configuration you try
model = "acme.py:AcmeModel"           # or fal:<endpoint>, openai:<model>, https://your-api/edit
edit_check = false                    # optional, see below

[settings]                            # sent with every request
guidance = 5
aspect_ratio = "$aspect_ratio"        # $aspect_ratio, $width, $height are filled in per request
```

```bash
msie generate --config guidance-5.toml
```

**Keep the photo's shape.** The photos are 3:2, 2:3 or 1:1, and your model's output must keep that shape: the face crop is cut on the photo's own shape, so a square answer to a 3:2 photo comes out stretched. Pass the shape with a setting your model understands (`$aspect_ratio`, or `$width` and `$height`); generate warns when an output's shape is off.

The same can go on the command line instead (`--name`, `--model`, `--setting key=value`, `--edit-check`); flags given there win over the file.

`model` can be:

- **`fal:<endpoint>`**, any image-edit endpoint on fal.ai (`FAL_KEY`); the settings become the request's fields.
- **`openai:<model>`**, OpenAI's image edit API or any API that speaks it (`OPENAI_API_KEY`; a `base_url` setting for another host); the settings become `images.edit` parameters (`quality`, `size`, `output_format`, …).
- **`https://your-api/edit`**, your own endpoint: a form with `image`, `instruction`, `seed` and each setting; the edited image back as the response body.
- **`file.py:Class`**, your own code: a class with one method ([`examples/my_model.py`](examples/my_model.py) is a template).

```python
from msie_kit.model import EditRequest, Refused

class AcmeModel:
    def edit(self, request: EditRequest) -> bytes:
        # request.image: the step's input, exactly as the previous step returned it
        # request.instruction: e.g. "Change the woman's coat to red."
        # request.settings: your [settings], placeholders filled in
        # also request.aspect_ratio ("3:2", "2:3", "1:1"), request.input_size, request.seed
        return edited_image_bytes  # PNG, JPEG or WebP
```

Raise `Refused` when your API refuses or rejects a request; that uses one of the step's three tries. Any other error is retried.

Each configuration goes to its own folder, `runs/` plus the name in lower case with dashes (`Acme Edit, guidance 5` → `runs/acme-edit-guidance-5`); generate prints it. The same command continues an interrupted run. `--photos wc62403000,wc53784969,wc74785277` runs three photos (one of each shape) for a quick look first.

**Optional edit check.** `--edit-check` has OpenAI's `gpt-6.1-sol` look at each step (needs `OPENAI_API_KEY`, the same key as an `openai:` model; one to two cents per check). When it says the edit was not done, the step is tried again, up to three times; after that the chain stops and the photo is left out. Without it, each step's first image is kept, and the configuration's name on the benchmark ends in "(no edit check)": every public model went through the check, and a model that skips edits keeps the face untouched, which wins identity votes.

### What a run leaves on disk

```
runs/acme-edit-guidance-5/
├── run.json             name, model, settings, edit check on or off
├── participant.json     after submit: your fork and the model's id on it
└── wc62403000/          one folder per photo
    ├── step1_try1.png   every image your model returned, rejected tries included
    ├── …
    ├── step5_try3.png   (.png, .jpg or .webp, as returned)
    ├── chain.json       status (finished, stopped, editing), and per step its instruction, the kept
    │                    try, and each try's seed, time, error and edit check verdict
    └── crop.png         the face crop people vote on; only for a finished chain
```

`photos.json` and `photos/` next to `runs/` hold the benchmark's photos, face boxes and edits; `.msie.json` holds your fork's id.

## Submit

```bash
msie submit --out "runs/your-model-high-quality"
```

Uploads the face crops of every finished chain (a photo whose chain stopped is left out; the command says how many of the 199 made it) and starts the votes: by default as many responses as each public model got (30,000), billed to your organization per response. A response is one person's vote between your model's face crop and another model's on the same photo; opponents are picked from the field automatically. The score covers only the photos you uploaded, so submit after a full run; for a quick look at a few photos, use `--no-run` and compare the crops yourself. Watch the standings on your fork's page, `https://app.rapidata.ai/mri/benchmarks/<your fork id>` (submit and `msie status` print it).

**Cost.** `msie cost --responses 3000` estimates a run before you start it, at your organization's rate per response (read from your latest run on the fork; before your first run, Rapidata's standard rate). Submit, start and top-up print the same estimate. Quality-check answers are billed too, so a run bills about 17% more responses than it asks for, plus about 100 per run:

```
$ msie cost --responses 3000
3,000 responses: about $23.46 (about 3,610 billed responses with quality checks, at $0.0065 each, your organization's rate)
```

For a cheaper first look, start fewer and add more later if the configuration looks promising:

```bash
msie submit --out "runs/your-model-high-quality" --responses 3000
msie top-up --out "runs/your-model-high-quality" --responses 10000
```

Fewer responses give a wider confidence interval on the score.

**Configurations as candidates.** By default every configuration you submit is also matched against the ones you submitted before, which spends votes comparing your configurations with each other. To rank each one only against the public models, submit it as a candidate:

```bash
msie submit --out "runs/your-model-high-quality" --candidate
```

A candidate plays the whole field in its own votes, but configurations you submit later are not matched against it. When you have picked one, `msie promote --out …` adds it to the field, so later submissions play it too (promoting starts no new votes).

`--no-run` uploads without starting the votes (`msie start --out …` starts them later, and takes `--responses` too).

## License

Apache 2.0. The photos keep their own licences (Wikimedia Commons and Openverse; sources and attribution are in the [public dataset](https://huggingface.co/datasets/Rapidata/multi-step-image-edit-identity-drift-human-feedback-benchmark)).
