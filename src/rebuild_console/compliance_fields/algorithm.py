from .contracts import ComplianceFields
from collections import defaultdict
from ..terms import normalize_term


def calculate(request: ComplianceFields) -> dict:
    saleable_lots = request.saleable_lots
    disclosure = request.disclosure
    synonyms = request.synonyms
    revoked = {normalize_term(term) for term in request.revoked_terms}
    postings = defaultdict(set)
    filtered = []
    public = []
    for entry in saleable_lots:
        if entry["scope"] not in disclosure:
            filtered.append(entry["lot"])
            continue
        item = entry["lot"]
        text = normalize_term(entry["name"])
        if not text:
            raise ValueError("empty public listing title")
        for term in set(text.split()):
            expansion = [term]
            for alias in synonyms.get(term, []):
                normalized = normalize_term(alias)
                if normalized:
                    expansion.append(normalized)
            for word in expansion:
                # 收回披露权限的词条不再进入公开倒排，旧词无法再命中该拍品。
                if word in revoked:
                    continue
                postings[word].add(item)
        public.append(item)
    return {
        "lot_postings": {k: sorted(v) for k, v in sorted(postings.items())},
        "public_lots": sorted(set(public)),
        "private_lots": sorted(set(filtered)),
        "private_lot_count": len(filtered),
        "revoked_terms": sorted(revoked),
    }


def review(request: ComplianceFields, output: dict) -> dict:
    indexed = {lot for hits in output["lot_postings"].values() for lot in hits}
    if not indexed <= set(output["public_lots"]):
        raise ValueError("compliance_fields" + " 结果无法与业务输入对账")
    revoked = {normalize_term(term) for term in request.revoked_terms}
    if revoked & set(output["lot_postings"]):
        raise ValueError("compliance_fields" + " 收回词条仍能命中拍品")
    result = {
        "published_lot_count": len(output["public_lots"]),
        "removed_private_lots": output["private_lot_count"],
        "revoked_term_count": len(revoked),
        "unsearchable_public_lots": len(set(output["public_lots"]) - indexed),
        "auction_dictionary_entries": len(output["lot_postings"]),
    }
    return result
