"""Measured graphic descriptors for comparative cataloguing."""
from pydantic import BaseModel, Field, AliasChoices
from core.errors import DomainError
from domain import excavation_registry as reg


class Glyph(BaseModel):
    strokes:int=Field(ge=1,le=60,strict=True)
    roundness:float=Field(ge=0,le=1)
    spacing_mm:float=Field(gt=0,le=200)
    forks:int=Field(ge=0,le=24,strict=True)


class KnownGlyph(Glyph):
    ref:reg.Code
    site:reg.Code
    mark_group:reg.MarkGroup
    # 展陈价值：借单圈选备选时按此降序取高价值图记；缺省为 0，保持旧接口可用
    exhibition_value:float=Field(
        default=0.0, ge=0,
        validation_alias=AliasChoices(
            "exhibition_value", "exhibit_value", "display_value",
            "showcase_value", "value", "worth", "展陈价值"),
    )


def add(conn,data):
    return conn.execute(
        "INSERT INTO known_mark_descriptors(ref,site,mark_group,strokes,roundness,spacing_mm,forks,exhibition_value) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.ref,data.site,data.mark_group.value,data.strokes,data.roundness,
         data.spacing_mm,data.forks,data.exhibition_value),
    ).fetchone()


def samples(conn,site):
    return conn.execute(
        "SELECT ref,site,mark_group,strokes,roundness,spacing_mm,forks,exhibition_value "
        "FROM known_mark_descriptors WHERE site=%s ORDER BY ref LIMIT 180",(site,),
    ).fetchall()


def require_classes(samples):
    counts={group.value:sum(r["mark_group"]==group for r in samples) for group in reg.MarkGroup}
    if min(counts.values())<5:
        raise DomainError(409,"Site reference tray needs five descriptors of each source mark group")
