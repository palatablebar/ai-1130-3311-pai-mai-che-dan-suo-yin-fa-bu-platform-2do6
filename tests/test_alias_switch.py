from copy import deepcopy

import pytest
from rebuild_console.alias_switch.service import execute, inspect, schema
from rebuild_console.alias_switch.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "lot_postings": {
        "木雕": ["B-21"],
        "立像": ["B-21"],
        "细瓶": ["B-20"],
        "造像": ["B-21"],
        "长颈瓶": ["B-20"],
        "青瓷": ["B-20"],
    },
    "index_diff": {"missing": [], "added": ["B-21"], "loss": 0.0, "violations": []},
    "rollback_generation": "lots-g94",
    "disputed_lots": [],
    "deferred_lots": [],
    "tombstones": ["B-17"],
    "public_lots": ["B-20", "B-21"],
    "legacy_links": [],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_alias_switch_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "decision") == "SWITCH_INDEX_ALIAS"
    assert value_at(payload, "events.0.lot") == "B-17"
    assert value_at(payload, "rollback") == "lots-g94"


def test_alias_switch_requires_a_current_rollback_target(inputs):
    amendment = {"rollback_generation": ""}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"
    assert value_at(payload, "reasons") == ["ROLLBACK_NOT_READY"]


def test_protected_lot_stop_cannot_be_waived_by_lower_global_loss(inputs):
    amendment = {"index_diff": {"violations": ["PROTECTED_LOT_LOST"], "loss": 0}}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"
    assert value_at(payload, "new_generation") == None


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "alias_switch"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["lot_postings"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "lot_postings"
    assert "lot_postings" in schema()["required"]


def test_stage_observations_are_present_and_stable(inputs):
    stage_record = inspect(inputs)
    assert stage_record["observations"]
    assert stage_record["observations"] == inspect(inputs)["observations"]


def test_stage_never_mutates_the_request(inputs):
    pristine = deepcopy(inputs)
    first = execute(inputs)
    second = execute(inputs)
    assert inputs == pristine
    assert first == second
    assert first is not second


def test_handoff_carries_legacy_links_for_the_next_generation(inputs):
    inputs["legacy_links"] = [
        {"term": "长颈瓶", "lot": "B-20", "generation": "lots-g93"},
        {"term": "茶壶", "lot": "B-17", "generation": "lots-g93"},
    ]
    payload = execute(inputs)
    links = value_at(payload, "handoff.legacy_links")
    assert value_at(links[0], "status") == "resolved"
    assert value_at(links[0], "target") == "B-20"
    assert value_at(links[1], "status") == "retired"
    # 旧代际签发的交接结果在索引更新后失效。
    assert all(entry["stale"] for entry in links)


def test_legacy_link_survives_term_reassignment(inputs):
    inputs["legacy_links"] = [{"term": "造像", "lot": "B-20", "generation": "lots-g94"}]
    payload = execute(inputs)
    entry = value_at(payload, "handoff.legacy_links.0")
    assert entry["status"] == "resolved"
    assert entry["target"] == "B-20"
    assert entry["term_reassigned"] is True
    assert entry["stale"] is False


def test_missing_retained_lot_pauses_the_signing(inputs):
    inputs["legacy_links"] = [{"term": "长颈瓶", "lot": "B-99", "generation": "lots-g94"}]
    inputs["index_diff"] = {"missing": ["B-99"], "added": [], "loss": 0.5, "violations": []}
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"
    assert value_at(payload, "new_generation") == None
    assert "RETAINED_LOT_NOT_INDEXED" in value_at(payload, "reasons")
    assert value_at(payload, "missing_retained_lots") == ["B-99"]


def test_a_loose_loss_threshold_cannot_sign_off_missing_retained_lots(inputs):
    inputs["legacy_links"] = [{"term": "长颈瓶", "lot": "B-99", "generation": "lots-g94"}]
    inputs["index_diff"] = {"missing": ["B-99"], "added": [], "loss": 0.1, "violations": []}
    inputs["max_loss"] = 1.0
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"


def test_revoked_term_still_lets_the_link_find_its_public_lot(inputs):
    # “长颈瓶”被收回，但 B-20 仍可经“细瓶”公开：链接按拍品找回。
    postings = dict(inputs["lot_postings"])
    postings.pop("长颈瓶")
    inputs["lot_postings"] = postings
    inputs["legacy_links"] = [{"term": "长颈瓶", "lot": "B-20", "generation": "lots-g94"}]
    payload = execute(inputs)
    entry = value_at(payload, "handoff.legacy_links.0")
    assert entry["status"] == "resolved"
    assert entry["target"] == "B-20"
    assert entry["term_searchable"] is False
    assert entry["term_now_hits"] == []


def test_revoked_term_never_resolves_to_another_lot(inputs):
    # “造像”现在命中 B-21，旧链接指向 B-20 时不得改道到 B-21。
    inputs["legacy_links"] = [{"term": "造像", "lot": "B-20", "generation": "lots-g94"}]
    payload = execute(inputs)
    entry = value_at(payload, "handoff.legacy_links.0")
    assert entry["target"] == "B-20"
    assert entry["term_reassigned"] is True
    assert entry["term_now_hits"] == ["B-21"]
