import json
import csv
import pytest
from evaluation import official
from evaluation.datasets.generate import write, ROOT
from evaluation.report import load, export
from evaluation.metrics import grade, rank_metrics, summarize, wilson
from evaluation.offline import scripted
from evaluation.retrieval import index, search
from evaluation.live import parse, prompt
from harness.graph import EvidenceGraph


def test_frozen_data_regeneration_and_split(tmp_path):
    write(tmp_path)
    for path in ROOT.glob("*.jsonl"):
        assert path.read_bytes() == (tmp_path / path.name).read_bytes()
    dev, held = load("dev", "inputs"), load("heldout", "inputs")
    assert len(dev) == 20 and len(held) == 40
    for key in ("query", "id"):
        assert not {t[key] for t in dev} & {t[key] for t in held}
    for split in (dev, held):
        assert len({t["category"] for t in split}) == 10
        assert {t["difficulty"] for t in split} == {"easy", "medium", "difficult"}
        for t in split:
            assert not {"relevant", "answer", "value"} & set(t)
            assert t["id"] not in prompt(t, t["docs"])


def test_dev_candidate_uses_only_visible_documents():
    for task, key in zip(load("dev", "inputs"), load("dev", "labels"), strict=True):
        with index(task) as store:
            answer, hits, _ = scripted(task, store, "graph")
            assert grade(answer, key)["success"]
            assert set(hits) == set(key["relevant"])
    with index(task) as store:
        answer, _, events = scripted(task, store, "lexical")
        assert answer["value"] == "UNKNOWN"
        assert events[0] == dict(tool="evidence_read", valid=True, success=False)


def test_rank_metrics_penalize_padding_and_duplicates():
    assert rank_metrics(["x", "x", "a", "y", "b"], ["a", "b"]) == dict(
        precision=1 / 3, recall=0.5, rr=0.5
    )
    assert rank_metrics([], ["a"]) == dict(precision=0, recall=0, rr=0)
    with pytest.raises(ValueError):
        rank_metrics([], [])


def test_grade_is_strict_on_type_unit_and_evidence():
    key = dict(value={"count": 1}, unit="ea", relevant=["D1"])
    good = dict(value={"count": 1}, unit="ea", citations=["D1"])
    assert grade(good, key)["success"]
    for patch in [
        dict(value={"count": True}),
        dict(unit="kg"),
        dict(citations=["D1", "D2"]),
        dict(citations=[{}]),
    ]:
        row = grade({**good, **patch}, key)
        assert row["unsupported"] == 1 and not row["success"]
    assert not parse("invalid") and not parse("[]")
    assert parse('{"value":123}')["value"] == 123


def test_missing_measurements_and_denominators(tmp_path):
    rows = [
        dict(config="A", latency_ms=i, success=i < 6, estimated_usd=1)
        for i in range(1, 21)
    ]
    s = summarize(rows)
    assert s["p95_ms"] == 19 and s["median_ms"] == 10.5 and s["cost_per_success"] == 4
    assert s["argument_validity"] is s["false_acceptance"] is s["answer_rate"] is None
    assert wilson(1, 1)[0] == pytest.approx(0.20655, abs=0.0001)
    assert wilson(0, 0) is None
    export(tmp_path, rows, dict(mode="test", description="fixture"))
    assert (
        json.loads((tmp_path / "run.json").read_text())["results"][0]["repair_rate"]
        is None
    )
    with (tmp_path / "summary.csv").open() as f:
        assert next(csv.DictReader(f))["repair_rate"] == ""
    assert len((tmp_path / "trials.jsonl").read_text().splitlines()) == 20


def test_kit_adapter_requires_model_consent(tmp_path, monkeypatch):
    (tmp_path / "kit").mkdir()
    (tmp_path / "kit/__main__.py").touch()
    calls = []
    monkeypatch.setattr(
        official.subprocess, "run", lambda cmd, **kwargs: calls.append(cmd)
    )
    for op in ("dev", "check"):
        with pytest.raises(ValueError):
            official.run(tmp_path, op, False)
    assert not calls
    official.run(tmp_path, "validate", False)
    assert calls[0][3:6] == ["-m", "kit", "validate"]


def test_two_hops_scope_and_cycle_termination():
    rows = dict(
        sources={
            "old": {"status": "superseded"},
            "A": {
                "edges": [
                    dict(target="old", relation="supersedes", scope="P-1"),
                    dict(target="B", relation="requires", scope="all"),
                ]
            },
            "B": {"edges": [dict(target="C", relation="requires", scope="P-1")]},
            "C": {"edges": [dict(target="A", relation="requires", scope="all")]},
        }
    )
    g = EvidenceGraph(rows)
    assert list(g.expand(["old"], "P-1")) == ["A", "B"]
    assert g.expand(["old"], "P-2") == {}
    assert g.expand(["old"], "P-10") == {}
    assert g.expand(["A"], "P-1", depth=10)["C"] == [
        "A",
        "requires",
        "B",
        "requires",
        "C",
    ]


def test_component_impact_and_exact_conflicts():
    base = dict(
        component="PP", scope="all", unit="kW", operator="eq", property="rating"
    )
    rows = {
        "sources": {"A": {}, "B": {}},
        "entities": {"PP": dict(id="PP", deliverable="report.csv")},
        "requirements": {
            "r": dict(base, id="r", threshold=3, source="A"),
            "s": dict(base, id="s", threshold=4, source="B"),
        },
    }
    g = EvidenceGraph(rows)
    assert g.impact("PP") == dict(
        requirements=["r", "s"], deliverables=["report.csv"], sources=["A", "B"]
    )
    assert g.conflicts() == [["r", "s"]]
    rows["sources"]["B"]["status"] = "superseded"
    assert g.conflicts() == []


def test_graph_retains_fallback_and_provenance():
    task = next(t for t in load("dev", "inputs") if t["category"] == "join")
    for bm in [True, False]:
        with index(task, bm) as store:
            lexical = search(store, task["query"], "lexical")
            assert len(lexical) == 3
            hits = store.search(task["query"])["hits"]
            assert len(hits[-1]["via"]) == 5 and hits[-1]["locator"] == "section 1"
            store.authority = False
            assert search(store, task["query"], "graph") == lexical


def test_paired_comparison_rejects_unmatched_ids(tmp_path):
    from evaluation.compare import paired

    rows = [
        dict(
            task_id=str(i),
            config=c,
            run_id="fixed",
            success=int(c == "b" or i == 2),
            latency_ms=i + 4,
        )
        for i in range(3)
        for c in ("a", "b")
    ]
    path = tmp_path / "trials.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    result = paired(tmp_path, "a", "b")
    assert result["wins"] == 2 and result["delta"] == 2 / 3
    path.write_text("".join(json.dumps(row) + "\n" for row in rows[:-1]))
    with pytest.raises(ValueError):
        paired(tmp_path, "a", "b")


def test_real_runner_interface_separates_usage_from_billing(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from evaluation import live

    calls = []

    class Client:
        def __init__(self, **options):
            assert options["seed"] == 7319

        def reset(self):
            pass

        def create_completion(self, query, **options):
            calls.append((query, options))
            return dict(
                choices=[dict(text="not JSON", finish_reason="stop")],
                usage=dict(prompt_tokens=7, completion_tokens=3),
            )

    monkeypatch.setitem(
        sys.modules, "llama_cpp", SimpleNamespace(Llama=Client, __version__="fixture")
    )
    weights = tmp_path / "empty.gguf"
    weights.touch()
    live.run(weights, "dev", tmp_path, 1)
    assert len(calls) == 3 and len({prompt for prompt, _ in calls}) == 3
    for line in (tmp_path / "trials.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert row["input_tokens"] == 7 and row["estimated_usd"] is None
        assert not row["parsed"] and not row["success"]
    assert not (tmp_path / "partial.jsonl").exists()


def test_end_to_end_offline_reports(tmp_path):
    from evaluation import offline, retrieval

    offline.run("dev", tmp_path / "answers")
    retrieval.run("dev", tmp_path / "retrieved")

    def results(name):
        return {
            r["config"]: r
            for r in json.loads((tmp_path / name / "run.json").read_text())["results"]
        }

    answers = results("answers")
    hits = results("retrieved")
    assert hits["graph"]["recall_at_3"] > hits["drop_link"]["recall_at_3"]
    assert hits["current"]["mrr"] > hits["lexical"]["mrr"]
    assert answers["graph"]["argument_validity"] < 1
    assert answers["graph"]["avg_input"] is None


def test_snapshot_replay_matches_recorded_states(tmp_path):
    from demo.build import build

    path = ROOT.parents[1] / "results" / "workflow" / "trials.jsonl"
    target = tmp_path / "index.html"
    build(path, target)
    assert target.read_bytes() == (ROOT.parents[2] / "demo" / "index.html").read_bytes()
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    examples = [r for r in rows if r["config"] == "proposed"]
    assert len(examples) == 5
    for r in examples:
        assert (
            r["final"] == r["corrected"]
            and r["proposal"] != r["final"]
            and r["restored"]
        )
        assert r["checks"][-1]["verdict"] == "FAIL" and not r["checks"][-1]["accepted"]
