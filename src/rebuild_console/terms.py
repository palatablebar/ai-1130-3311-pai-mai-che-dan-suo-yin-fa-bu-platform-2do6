"""拍品词条的规范化：索引与旧链接按同一规则比较。"""

import unicodedata as ud


def normalize_term(value: str) -> str:
    """NFKC、去首尾空白并折叠大小写，供倒排与链接解析共用。"""
    return ud.normalize("NFKC", value).strip().casefold()
