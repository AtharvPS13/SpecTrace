from pathlib import Path
from copy import deepcopy
import pytest
from harness.task_audit import operate, format_check
from harness.pricing import Ledger, BudgetEnd
from harness.telemetry import Trace, LoopGuard
from evaluation.experiments.verification import cases, CONTRACT, CHECKER


def setup_case(root, script=CHECKER):
    (root / "work").mkdir()
    (root / "audit.py").write_text(script)
    path = root / "schedule.csv"
    path.write_text("tag,quantity,unit\nP,4,ea\nV,1,ea\n")
    return path, dict(
        files={str(path): deepcopy(CONTRACT)},
        action="promote",
        timeout=10,
        mutate=True,
        required=["R"],
        requirements={"R": {"threshold": 2}},
    )


def test_independent_table_failures_without_checker(tmp_path):
    path = tmp_path / "table.csv"
    rejected = []
    for name, label, text, _ in cases():
        if name in ("row-only checker", "constant checker") or label == "UNKNOWN":
            continue
        path.write_text(text)
        if label == "FAIL":
            with pytest.raises((ValueError, KeyError)):
                format_check(path, ["P", "V"], "tag", CONTRACT)
            rejected.append(name)
        else:
            assert format_check(path, ["P", "V"], "tag", CONTRACT)["bytes"]
    assert {"units", "fraction", "over", "missing column", "nan", "duplicate"} <= set(
        rejected
    )


def test_checker_that_counts_rows_cannot_pass(tmp_path):
    script = next(s for n, _, _, s in cases() if n == "row-only checker")
    _, args = setup_case(tmp_path, script)
    report = operate(tmp_path, args)
    assert report["verdict"] == "FAIL"
    assert report["mutations"] == [
        dict(fault="missing row", verdict="FAIL"),
        dict(fault="negative count", verdict="PASS"),
    ]
    assert not (tmp_path / "incumbent/current.json").exists()


def test_unknown_mutant_is_not_rejection(tmp_path):
    script = next(s for n, _, _, s in cases() if n == "mutant inconclusive")
    _, args = setup_case(tmp_path, script)
    assert operate(tmp_path, args)["verdict"] == "UNKNOWN"


def test_double_reporting_and_audit_exception_abstain(tmp_path):
    _, args = setup_case(tmp_path)
    for name, label, _, script in cases():
        if name in ("duplicate evidence", "checker exception", "unresolved"):
            (tmp_path / "audit.py").write_text(script)
            assert operate(tmp_path, args)["verdict"] == label
    assert not (tmp_path / "incumbent/current.json").exists()


def objective_script():
    return CHECKER.replace(
        "return {'checks':",
        "return {'objective':dict(name='count',direction='min',unit='ea',value=sum(int(r['quantity']) for r in rows)),'checks':",
    )


def test_freeze_contract_and_comparable_objective(tmp_path):
    path, args = setup_case(tmp_path, objective_script())
    args["files"][str(path)]["sum_column"] = "quantity"
    old = operate(tmp_path, args)["manifest"]
    assert old["objective"]["value"] == 5
    assert operate(tmp_path, args)["verdict"] == "FAIL"
    args["mapping"] = operate(tmp_path, dict(action="stage", files={}))
    candidate = Path(args["mapping"][str(path)])
    candidate.write_text(path.read_text().replace("P,4", "P,3"))
    for patch in (
        dict(required=[]),
        dict(requirements={"R": {"threshold": 1}}),
        dict(files={str(path): {}}),
    ):
        assert operate(tmp_path, {**args, **patch})["verdict"] == "FAIL"
    (tmp_path / "audit.py").write_text(
        objective_script().replace("unit='ea'", "unit='kg'")
    )
    assert "verifier" in operate(tmp_path, args)["reason"]
    assert "P,4" in path.read_text()
    (tmp_path / "audit.py").write_text(objective_script())
    assert operate(tmp_path, args)["manifest"]["objective"]["value"] == 4
    assert candidate.read_bytes() == path.read_bytes()


def test_lie_about_cost_cannot_pass(tmp_path):
    script = objective_script().replace("value=sum", "value=1+sum")
    path, args = setup_case(tmp_path, script)
    args["files"][str(path)]["sum_column"] = "quantity"
    assert "serialized total" in operate(tmp_path, args)["reason"]


def test_corrupt_vault_refuses_restore(tmp_path):
    path, args = setup_case(tmp_path)
    manifest = operate(tmp_path, args)["manifest"]
    (Path(manifest["folder"]) / manifest["files"][str(path)]["slot"]).write_text(
        "corrupt"
    )
    expected = path.read_bytes()
    with pytest.raises(ValueError, match="checksum"):
        operate(tmp_path, dict(action="restore", files={}))
    assert path.read_bytes() == expected


def test_reservation_and_cache_math(monkeypatch):
    monkeypatch.setenv("TASK_BUDGET_USD", "0.01")
    monkeypatch.setenv(
        "PRICE_TABLE_JSON",
        '{"local":{"input":2,"cached":0.5,"output":4,"cache_write":3}}',
    )
    ledger = Ledger("local")
    assert ledger.admit(1000, 99999) == 1750
    ledger.charge("solve", 1000, 100, 300, 200)
    assert ledger.spent == pytest.approx(0.00215)
    with pytest.raises(BudgetEnd):
        ledger.admit(3000, 200)
    monkeypatch.setenv("TASK_BUDGET_USD", "nan")
    with pytest.raises(ValueError):
        Ledger("local")


def test_guard_canonicalizes_effects_but_allows_reads():
    g = LoopGuard()
    g.before("mcp_call", {"a": 1, "b": 2})
    with pytest.raises(ValueError):
        g.before("mcp_call", {"b": 2, "a": 1})
    g.before("evidence_read", {"id": 1})
    g.before("evidence_read", {"id": 1})
    assert [g.observe([{"id": i, "function": {"name": "read"}}]) for i in range(4)] == [
        False
    ] * 3 + [True]


def test_trace_filters_fields_and_batches_frames():
    t = Trace("private input", "gemini-4-neon")
    for _ in range(110):
        t.record(
            "audit",
            "tool",
            tool="private tool",
            docs=("personal note", "D0001"),
            usage={"input": 4, "reasoning": "private reasoning"},
        )
    frames = list(t.frames())
    assert len(frames) > 1 and max(map(len, frames)) < 20000
    assert all("private" not in line and "personal" not in line for line in frames)
    assert t.events[-1]["docs"] == ["D0001"]


def test_review_scope_conflict_blocks_promotion_before_remote():
    import asyncio
    from types import SimpleNamespace
    from harness.acceptance_runner import Acceptance

    base = dict(
        source="instruction",
        scope="all",
        property="pressure",
        operator="eq",
        unit="kPa",
    )
    rows = dict(
        sources={},
        entities={},
        deliverables={},
        requirements={
            "A": dict(base, id="A", threshold=45),
            "B": dict(base, id="B", threshold=50),
        },
    )
    gate = Acceptance(None, SimpleNamespace(rows=rows), True)
    report = asyncio.run(gate.run("promote"))
    assert report["verdict"] == "UNKNOWN" and "conflicting" in report["reason"]
    rows["requirements"]["B"]["threshold"] = 45
    rows["requirements"]["A"]["conflict"] = True
    assert asyncio.run(gate.run())["verdict"] == "UNKNOWN" and gate.incumbent is None


def test_fault_suite_labels_and_whole_schedule_pairs():
    from evaluation.experiments.verification import schedule_cases

    inputs = list(schedule_cases())
    assert len(inputs) == 36
    assert sum(case[1] == "PASS" for case in inputs) == 8
    for name, expected, body, _, contract in inputs:
        if name.endswith("-absent"):
            assert (
                sum(1 for _ in body.splitlines()) == len(contract["expected_ids"])
                and expected == "FAIL"
            )


def test_objective_direction_must_order_candidates(tmp_path):
    _, args = setup_case(tmp_path, objective_script().replace("'min'", "'integer'"))
    result = operate(tmp_path, args)
    assert result["verdict"] == "UNKNOWN" and "direction" in result["reason"]
    assert not (tmp_path / "incumbent/current.json").exists()


def test_missing_file_exception_does_not_prove_detection(tmp_path):
    script = """def check(files):
    with open(next(iter(files.values()))) as stream:
        content = stream.read()
    return {'checks': [dict(id='R',status='PASS', evidence=content)]}
"""
    _, args = setup_case(tmp_path, script)
    output = tmp_path / "report.txt"
    output.write_text("Valve V is required")
    args["files"] = {str(output): {}}
    report = operate(tmp_path, args)
    assert report["verdict"] == "UNKNOWN"
    assert report["mutations"] == [dict(fault="missing file", verdict="UNKNOWN")]
    assert not (tmp_path / "incumbent/current.json").exists()
    (tmp_path / "audit.py").write_text(
        script.replace(
            "    with open",
            """    import os
    if not os.path.isfile(next(iter(files.values()))):
        return {'checks': [dict(id='R',status='FAIL',evidence='absent report')]}
    with open""",
        )
    )
    assert operate(tmp_path, args)["verdict"] == "PASS"
