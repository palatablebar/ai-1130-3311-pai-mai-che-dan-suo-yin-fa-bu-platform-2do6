from .contracts import GenerationCheck


def calculate(request: GenerationCheck) -> dict:
    lot_postings = request.lot_postings
    public_lots = request.public_lots
    live_ids = request.live_ids
    tombstones = request.tombstones
    max_loss = request.max_loss
    protected_lots = request.protected_lots
    if not 0 <= max_loss <= 1:
        raise ValueError("coverage threshold must be a ratio")
    expected = set(live_ids) - set(tombstones)
    present = set(public_lots)
    retired = set(tombstones)
    indexed = {item for items in lot_postings.values() for item in items}
    missing = sorted(expected - present)
    loss = len(missing) / len(expected) if expected else 0
    violations = []
    if retired & indexed:
        violations.append("WITHDRAWN_IN_INDEX")
    if indexed != present:
        violations.append("INDEX_CATALOG_DIVERGENCE")
    if set(protected_lots) - present:
        violations.append("PROTECTED_LOT_LOST")
    # 应保留的拍品一枚都不能少：找不齐就暂停签发，不受漏检比例阈值豁免。
    if missing:
        violations.append("RETAINED_LOT_NOT_INDEXED")
    if loss > max_loss:
        violations.append("COVERAGE_LOSS")
    return {
        "index_diff": {
            "missing": missing,
            "added": sorted(present - expected),
            "loss": round(loss, 8),
            "violations": violations,
        }
    }


def review(request: GenerationCheck, output: dict) -> dict:
    if not (0 <= output["index_diff"]["loss"] <= 1):
        raise ValueError("generation_check" + " 结果无法与业务输入对账")
    expected = set(request.live_ids) - set(request.tombstones)
    if set(output["index_diff"]["missing"]) != expected - set(request.public_lots):
        raise ValueError("generation_check" + " 漏检拍品与业务输入不符")
    if output["index_diff"]["missing"] and "RETAINED_LOT_NOT_INDEXED" not in (
        output["index_diff"]["violations"]
    ):
        raise ValueError("generation_check" + " 找不齐应保留拍品时未标记停发")
    result = {
        "newly_listed_lots": len(output["index_diff"]["added"]),
        "coverage_loss": output["index_diff"]["loss"],
        "missing_retained_lots": len(output["index_diff"]["missing"]),
        "failed_release_guards": len(output["index_diff"]["violations"]),
    }
    return result
