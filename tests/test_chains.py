import io
import json

from PIL import Image

from msie_kit import chains
from msie_kit.chains import make_chain
from msie_kit.model import Refused
from msie_kit.photos import Photo

PHOTO = Photo("p1", "https://example.com/p1.png", (0.3, 0.2, 0.6, 0.5), tuple(f"edit {n}" for n in range(1, 6)))


def png(colour, size=(120, 80)):
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, "PNG")
    return buffer.getvalue()


SOURCE = (png((0, 0, 0)), "image/png")


class Model:
    """Answers from a script: bytes, Refused or another exception, in order."""

    def __init__(self, script=None):
        self.script = list(script or [])
        self.requests = []

    def edit(self, request):
        self.requests.append(request)
        answer = self.script.pop(0) if self.script else png((request.step * 40, 0, 0))
        if isinstance(answer, Exception):
            raise answer
        return answer


def verdicts(*answers):
    queue = list(answers)
    return lambda *_: {"verdict": queue.pop(0) if queue else "done"}


def test_each_step_edits_the_previous_output(tmp_path):
    model = Model()
    chain = make_chain(PHOTO, SOURCE, model, "m", None, tmp_path, log=lambda _: None)
    assert chain.status == "finished"
    assert [r.step for r in model.requests] == [1, 2, 3, 4, 5]
    assert model.requests[0].image == SOURCE[0]
    assert model.requests[1].image == png((40, 0, 0))
    assert model.requests[0].aspect_ratio == "3:2"
    assert (tmp_path / "crop.png").exists()


def test_check_rejections_use_tries_and_three_stop_the_chain(tmp_path):
    model = Model()
    chain = make_chain(PHOTO, SOURCE, model, "m", verdicts("done", "not_done", "partial", "not_done", "not_done", "not_done"), tmp_path, log=lambda _: None)
    assert chain.status == "stopped" and chain.record["stoppedAtStep"] == 3
    steps = chain.record["steps"]
    assert steps[1]["acceptedTry"] == 2
    assert [t["try"] for t in steps[2]["tries"]] == [1, 2, 3]
    assert len({r.seed for r in model.requests}) == len(model.requests)
    again = make_chain(PHOTO, SOURCE, Model(), "m", verdicts(), tmp_path, log=lambda _: None)
    assert again.status == "stopped"


def test_refusals_use_a_try_and_errors_are_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(chains.time, "sleep", lambda _: None)
    model = Model([Refused("content filter"), RuntimeError("timeout"), b"not an image"])
    chain = make_chain(PHOTO, SOURCE, model, "m", None, tmp_path, log=lambda _: None)
    assert chain.status == "finished"
    tries = chain.record["steps"][0]["tries"]
    assert tries[0]["error"].startswith("refused")
    assert tries[1]["error"] == "no readable image in the answer"
    assert chain.record["steps"][0]["acceptedTry"] == 3


def test_a_run_continues_where_it_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(chains.time, "sleep", lambda _: None)
    broken = Model([png((1, 1, 1)), png((2, 2, 2))] + [RuntimeError("down")] * 6)
    try:
        make_chain(PHOTO, SOURCE, broken, "m", None, tmp_path, log=lambda _: None)
    except RuntimeError:
        pass
    record = json.loads((tmp_path / "chain.json").read_text())
    assert [s["acceptedTry"] for s in record["steps"]] == [1, 1, None]
    model = Model()
    chain = make_chain(PHOTO, SOURCE, model, "m", None, tmp_path, log=lambda _: None)
    assert chain.status == "finished"
    assert [r.step for r in model.requests] == [3, 4, 5]
    assert model.requests[0].image == png((2, 2, 2))



def test_a_config_file_fills_the_flags_and_flags_win(tmp_path):
    from types import SimpleNamespace

    from msie_kit import cli

    config = tmp_path / "c.toml"
    config.write_text('name = "A"\nmodel = "x.py:M"\nedit_check = true\n[settings]\nguidance = 5\nfast = true\nsize = "$width"\n')
    args = SimpleNamespace(config=str(config), name=None, model=None, edit_check=False, setting=["guidance=7"])
    cli._from_config(args)
    assert (args.name, args.model, args.edit_check) == ("A", "x.py:M", True)
    assert sorted(args.setting) == ["fast=true", "guidance=7", "size=$width"]


def test_settings_reach_the_model_filled_in(tmp_path):
    model = Model()
    make_chain(PHOTO, SOURCE, model, "m", None, tmp_path, log=lambda _: None, settings={"ar": "$aspect_ratio", "w": "$width", "g": "5"})
    assert model.requests[0].settings == {"ar": "3:2", "w": "120", "g": "5"}


def test_a_run_without_the_check_says_so_in_its_name():
    from msie_kit.cli import shown_name

    assert shown_name({"name": "Acme", "editCheck": True}) == "Acme"
    assert shown_name({"name": "Acme", "editCheck": False}) == "Acme (no edit check)"


def test_an_output_off_the_photos_shape_is_flagged(tmp_path):
    notes = []
    model = Model([png((9, 9, 9), size=(100, 100))])
    make_chain(PHOTO, SOURCE, model, "m", None, tmp_path, log=notes.append)
    assert [n for n in notes if "stretched" in n] == [notes[0]]
    assert "step 1" in notes[0] and "3:2" in notes[0]
