from .contracts import AliasSwitch
from hashlib import sha256
import json

from ..links import RESOLVED, resolve_links


def calculate(request: AliasSwitch) -> dict:
    lot_postings = request.lot_postings
    index_diff = request.index_diff
    rollback_generation = request.rollback_generation
    disputed_lots = request.disputed_lots
    deferred_lots = request.deferred_lots
    tombstones = request.tombstones
    reasons = list(index_diff["violations"])
    if disputed_lots:
        reasons.append("UNRESOLVED_LOT_EDITION")
    if not rollback_generation.strip():
        reasons.append("ROLLBACK_NOT_READY")
    links = resolve_links(
        request.legacy_links,
        postings=lot_postings,
        public=set(request.public_lots),
        missing=set(index_diff.get("missing", [])),
        tombstones=set(tombstones),
        deferred=set(deferred_lots),
        # 旧链接按当前安装代际判断交接结果是否已被索引更新作废。
        generation=rollback_generation,
    )
    # 应保留却找不回来的旧链接：当前索引找不齐拍品，暂停签发。
    missing_lots = sorted({entry["lot"] for entry in links if entry["status"] == "missing"})
    if missing_lots and "RETAINED_LOT_NOT_INDEXED" not in reasons:
        reasons.append("RETAINED_LOT_NOT_INDEXED")
    content = json.dumps(
        lot_postings, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    fingerprint = sha256(content).hexdigest()
    events = [{"lot": entry, "event": "撤拍生效"} for entry in tombstones]
    events.extend({"lot": entry, "event": "待水位"} for entry in deferred_lots)
    outcome = {
        "decision": "HOLD_INDEX_ALIAS" if reasons else "SWITCH_INDEX_ALIAS",
        "new_generation": None if reasons else fingerprint[:12],
        "rollback": rollback_generation,
        "fingerprint": fingerprint,
        "comparison": index_diff,
        "events": events,
        "reasons": reasons,
        "missing_retained_lots": missing_lots,
    }
    outcome["handoff"] = handoff(request, outcome, links)
    return outcome


def review(request: AliasSwitch, output: dict) -> dict:
    if not (bool(output["new_generation"]) != bool(output["reasons"])):
        raise ValueError("alias_switch" + " 结果无法与业务输入对账")
    links = output["handoff"]["legacy_links"]
    if output["new_generation"] and any(entry["status"] == "missing" for entry in links):
        raise ValueError("alias_switch" + " 找不齐应保留拍品时不得签发")
    if len(links) != len(request.legacy_links):
        raise ValueError("alias_switch" + " 旧链接交接数量不符")
    result = {
        "withdrawal_log_count": len(output["events"]),
        "can_roll_back": bool(output["rollback"]),
        "legacy_link_count": len(links),
        "unresolved_legacy_links": len([entry for entry in links if entry["status"] != RESOLVED]),
        "stale_legacy_links": len([entry for entry in links if entry["stale"]]),
        "missing_retained_lots": len(output["missing_retained_lots"]),
        "promotable_candidate": output["new_generation"] is not None,
    }
    return result


def handoff(request: AliasSwitch, outcome: dict, links: list) -> dict:
    """发布交班时拆分索引切换与回退说明，并交接旧图录发出的检索链接。"""
    withdrawn = sorted({row["lot"] for row in outcome["events"] if row["event"] == "撤拍生效"})
    targets = {
        entry["term"]: entry["target"]
        for entry in links
        if entry["status"] == "resolved"
    }
    missing = sorted({entry["lot"] for entry in links if entry["status"] == "missing"})
    deferred = sorted({entry["lot"] for entry in links if entry["status"] == "deferred"})
    retired = sorted({entry["lot"] for entry in links if entry["status"] == "retired"})
    stale = sorted({entry["lot"] for entry in links if entry["stale"]})
    if not outcome["new_generation"]:
        return {
            "change_set": None,
            "retired_lots": withdrawn,
            "keep_alias": outcome["rollback"] or None,
            "legacy_links": links,
            "legacy_link_redirects": targets,
            "missing_legacy_lots": missing,
            "deferred_legacy_lots": deferred,
            "retired_legacy_lots": retired,
            "stale_legacy_lots": stale,
            "traffic_action": "保持当前拍卖索引",
        }
    return {
        "change_set": {
            "alias": "auction-catalog",
            "target": outcome["new_generation"],
            "expected_sha": outcome["fingerprint"],
            "rollback_to": outcome["rollback"],
        },
        "candidate_terms": len(request.lot_postings),
        "new_lots_to_probe": outcome["comparison"].get("added", []),
        "retired_lots": withdrawn,
        "legacy_links": links,
        "legacy_link_redirects": targets,
        "missing_legacy_lots": missing,
        "deferred_legacy_lots": deferred,
        "retired_legacy_lots": retired,
        "stale_legacy_lots": stale,
        "traffic_action": "切换时保留撤拍标记",
    }
