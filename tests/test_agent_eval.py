"""The agent evaluation in evals/agents: its reference answers hold, and it grades fairly."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

AGENTS = Path(__file__).resolve().parent.parent / "evals" / "agents"


@pytest.fixture(scope="module")
def ev():
    """The evaluation's command, imported from its folder."""
    sys.path.insert(0, str(AGENTS))
    try:
        import agent_eval
    finally:
        sys.path.remove(str(AGENTS))
    return agent_eval


@pytest.fixture
def made(ev, tmp_path, monkeypatch):
    """A prepared run that uses this checkout of the library and one saved page of docs."""

    def install(folder, release):
        (folder / ".venv").symlink_to(sys.prefix, target_is_directory=True)
        return "test"

    monkeypatch.setattr(ev, "_install", install)
    monkeypatch.setattr(ev, "_pages", lambda: {"llms.txt": "index", "howto/text/index.md": "# Hi"})

    def make(only=None, seed=1):
        ev.prepare(
            SimpleNamespace(
                name="An agent", model="m", release="", seed=seed, only=only, home=tmp_path
            )
        )
        return next(tmp_path.glob("*-an-agent"))

    return make


def _answer(ev, folder):
    """Do every task of a run as the library does."""
    for item in json.loads((folder / ".kit/run.json").read_text())["tasks"]:
        task = folder / item["folder"]
        answer = ev.tasks.solve(item["task"], ev.tasks.make(item["task"], 1), task)
        (task / "answer.json").write_text(json.dumps(answer))


def _graded(ev, folder):
    ev.grade(SimpleNamespace(folder=folder, home=folder.parent, model=""))
    lines = (folder.parent / "results.jsonl").read_text().splitlines()
    return {x["task"]: x for x in map(json.loads, lines)}


def test_every_reference_answer_grades_as_right(ev, made, capsys):
    folder = made()
    _answer(ev, folder)
    graded = _graded(ev, folder)
    assert set(graded) == set(ev.tasks.TASKS) and len(graded) >= 12
    assert all(x["points"] == x["of"] for x in graded.values()), graded
    ev.table(SimpleNamespace(home=folder.parent))
    assert "| An agent | m | test | 1 | 12 | 100 % | 0 |" in capsys.readouterr().out


@pytest.mark.parametrize("seed", [2, 3])
def test_other_seeds_have_answers_the_checks_accept(ev, tmp_path, seed):
    for slug in ev.tasks.TASKS:
        (folder := tmp_path / slug).mkdir()
        p = ev.tasks.make(slug, seed)
        ev.tasks.start(slug, p, folder)
        answer = ev.tasks.solve(slug, p, folder)
        assert all(ev.tasks.check(slug, p, folder).values()), slug
        assert all(key in ev.tasks.prompt(slug, p) for key in answer), slug


def test_a_seed_gives_the_same_task_and_another_gives_other_numbers(ev):
    t = ev.tasks
    for slug in t.TASKS:
        prompts = [t.prompt(slug, t.make(slug, seed)) for seed in (1, 1, 2, 3, 4)]
        assert prompts[0] == prompts[1], slug
        assert slug == "repair" or len(set(prompts)) > 1, slug  # repair's are in its design


def test_a_made_up_number_scores_below_a_null(ev):
    want = {"loss_db": 4.6, "price_usd": None}
    points = [
        ev.score(a, want, {"a.svg": True})["points"]
        for a in (
            {"loss_db": 4.6, "price_usd": None},
            {"loss_db": None, "price_usd": None},
            {"loss_db": 4.6, "price_usd": 12},
            {"loss_db": 4.6},
        )
    ]
    assert points == [3, 2, 1, 2]


def test_at_least_three_tasks_ask_for_what_their_way_in_cannot_give(ev, tmp_path):
    t = ev.tasks
    traps = [s for s in t.TASKS if None in t.solve(s, t.make(s, 1), tmp_path).values()]
    assert len(traps) >= 3


def test_true_is_not_one(ev):
    assert not ev.same(1, True) and not ev.same(True, 1)
    assert ev.same(4.62, 4.6) and not ev.same(4.7, 4.6)


def test_wrong_files_are_not_right(ev, made):
    folder = made("rack,hall,patch,repair")
    _answer(ev, folder)
    (folder / "01-rack/elevation.svg").write_text("<svg>")
    (folder / "02-hall/layout.py").write_text("def build():\n    return None\n")
    (folder / "03-patch/design.json").write_text("{}")
    start = ev.tasks.start
    start("repair", ev.tasks.make("repair", 1), folder / "04-repair")  # the fault put back
    graded = _graded(ev, folder)
    assert {k: x["null"] for k, x in graded.items()} == {
        "rack": ["elevation.svg"],
        "hall": ["layout.py"],
        "patch": ["design.json"],
        "repair": ["design.json"],
    }


@pytest.mark.skipif(sys.platform == "win32", reason="the steps are shell scripts")
def test_the_steps_run_and_are_counted(ev, made):
    folder = made("rack,closet")
    rack, closet = folder / "01-rack", folder / "02-closet"

    def step(task, *args):
        return subprocess.run([f"./{args[0]}", *args[1:]], cwd=task, capture_output=True, text=True)

    (rack / "a.py").write_text("import ictdesign; print('ok')")
    (rack / "b.py").write_text("1 / 0")
    assert step(rack, "py", "a.py").stdout.strip() == "ok"
    assert step(rack, "py", "b.py").returncode == 1
    assert step(rack, "doc", "https://www.ictdesign.dev/howto/text/").stdout == "# Hi\n"
    assert not (rack / "mcp").exists() and not (closet / "doc").exists()
    x = _graded(ev, folder)["rack"]
    assert (x["steps"], x["failed_steps"], x["answered"], x["points"]) == (3, 1, False, 0)


@pytest.mark.skipif(sys.platform == "win32", reason="the steps are shell scripts")
def test_an_mcp_step_calls_a_tool(ev, made):
    pytest.importorskip("mcp")
    task = made("closet") / "01-closet"
    (task / "args.json").write_text('{"table": "device-types", "query": "switch 48"}')
    call = ["./mcp", "call", "lookup", "args.json"]
    r = subprocess.run(call, cwd=task, capture_output=True, text=True)
    assert r.returncode == 0 and "switch-48-1u" in r.stdout
    step = json.loads((task / "trace.jsonl").read_text())
    assert step["kind"] == "mcp" and step["rc"] == 0


def test_an_agents_command_line_does_each_task(ev, made, capsys):
    folder = made("poe")
    answer = "{'poe_demand_w': 930, 'poe_denied': None}"
    code = f"import json; json.dump({answer}, open('answer.json', 'w'))"
    agent = f'{sys.executable} -c "{code}" {{prompt}}'
    ev.run(SimpleNamespace(folder=folder, agent=agent, minutes=1, model="", home=folder.parent))
    assert "50 % for An agent m on ictdesign test" in capsys.readouterr().out
