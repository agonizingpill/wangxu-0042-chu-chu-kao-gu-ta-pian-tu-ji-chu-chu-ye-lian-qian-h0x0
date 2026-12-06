"""Measured graphic descriptors for comparative cataloguing."""
from pydantic import BaseModel,Field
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


def add(conn,data):
    return conn.execute(
        "INSERT INTO known_mark_descriptors(ref,site,mark_group,strokes,roundness,spacing_mm,forks) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.ref,data.site,data.mark_group.value,data.strokes,data.roundness,data.spacing_mm,data.forks),
    ).fetchone()


def samples(conn,site):
    return conn.execute(
        "SELECT ref,mark_group,strokes,roundness,spacing_mm,forks FROM known_mark_descriptors "
        "WHERE site=%s ORDER BY ref LIMIT 180",(site,),
    ).fetchall()


def require_classes(samples):
    counts={group.value:sum(r["mark_group"]==group for r in samples) for group in reg.MarkGroup}
    if min(counts.values())<5:
        raise DomainError(409,"Site reference tray needs five descriptors of each source mark group")
