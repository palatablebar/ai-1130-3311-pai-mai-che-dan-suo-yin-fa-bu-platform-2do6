"""旧图录检索链接：按拍品标识交接，不按词条重新检索。

旧图录发出的链接记录的是当时命中的拍品。索引换成新版后，原词可能已被
收回披露权限，也可能已指向别的拍品，因此交接时以 `lot` 为准确认拍品是否
仍可公开，`term` 只用于说明原词在新版中的去向。
"""

from typing import Optional

from pydantic import StrictBool, StrictStr
from typing_extensions import NotRequired, TypedDict

from .terms import normalize_term

RESOLVED = "resolved"
RETIRED = "retired"
DEFERRED = "deferred"
MISSING = "missing"
UNKNOWN = "unknown"


class LegacyLinkInput(TypedDict):
    term: StrictStr
    lot: StrictStr
    generation: NotRequired[StrictStr]


class ResolvedLink(TypedDict):
    term: StrictStr
    lot: StrictStr
    status: StrictStr
    target: Optional[StrictStr]
    term_searchable: StrictBool
    term_now_hits: list[StrictStr]
    term_reassigned: StrictBool
    stale: StrictBool
    generation: NotRequired[StrictStr]


def resolve_links(
    legacy_links: list,
    *,
    postings: dict,
    public: set[str],
    missing: set[str],
    tombstones: set[str],
    deferred: set[str],
    generation: Optional[str] = None,
) -> list[ResolvedLink]:
    """逐条解析旧链接；拍品仍可公开时给出应重定向到的拍品号。

    - `resolved`：链接拍品仍在新版公开索引中，可直接找回。
    - `retired`：拍品已撤拍，不再找回。
    - `deferred`：拍品尚未达到入代水位，留待后续代际。
    - `missing`：拍品本应保留却不在索引里，属于找不齐，需暂停签发。
    - `unknown`：拍品既不在公开索引也未撤拍或待水位，无法据本次单据找回。
    """
    resolved: list[ResolvedLink] = []
    for row in legacy_links:
        term = normalize_term(row["term"])
        lot = row["lot"]
        hits = sorted(set(postings.get(term, [])))
        if lot in public:
            status = RESOLVED
        elif lot in tombstones:
            status = RETIRED
        elif lot in deferred:
            status = DEFERRED
        elif lot in missing:
            status = MISSING
        else:
            status = UNKNOWN
        issued = row.get("generation")
        entry: ResolvedLink = {
            "term": row["term"],
            "lot": lot,
            "status": status,
            "target": lot if status == RESOLVED else None,
            "term_searchable": term in postings,
            "term_now_hits": hits,
            # 原词在新版命中了别的拍品，链接不能按词条改道。
            "term_reassigned": bool(hits) and lot not in hits,
            # 索引更新会让旧交接结果失效：非本次代际签发的链接需重新交接。
            "stale": bool(issued and generation) and issued != generation,
        }
        if "generation" in row:
            entry["generation"] = row["generation"]
        resolved.append(entry)
    return resolved
