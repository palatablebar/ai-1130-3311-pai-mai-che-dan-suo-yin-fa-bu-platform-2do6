from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
    model_validator,
)


from typing_extensions import NotRequired, TypedDict

from ..links import LegacyLinkInput


POLICY = "汇总差异与回退标识，发布候选代际的文本指纹与停发原因。"
STAGE = "alias_switch"


class AliasSwitch(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    lot_postings: dict[str, JsonValue]
    index_diff: dict[str, JsonValue]
    rollback_generation: StrictStr
    disputed_lots: list[StrictStr]
    deferred_lots: list[StrictStr]
    tombstones: list[StrictStr]
    public_lots: list[StrictStr]
    legacy_links: list[LegacyLinkInput]

    @field_validator("legacy_links")
    @classmethod
    def check_legacy_links(cls, links: list[LegacyLinkInput]) -> list[LegacyLinkInput]:
        if any(not row["term"].strip() or not row["lot"].strip() for row in links):
            raise ValueError("旧图录检索链接缺少词条或拍品")
        return links

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if any(not term.strip() for term in self.lot_postings):
            raise ValueError("禁止签发含空倒排词项的代际")
        if set(self.deferred_lots) & {""}:
            raise ValueError("迟到记录没有拍品标识")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> AliasSwitch:
    try:
        return AliasSwitch.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = AliasSwitch.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
