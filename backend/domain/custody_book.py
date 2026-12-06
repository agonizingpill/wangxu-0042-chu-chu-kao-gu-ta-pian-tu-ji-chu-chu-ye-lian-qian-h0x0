"""A grid-level handover cannot be borrowed from another object or dig."""
from pydantic import BaseModel
from core.errors import DomainError
from domain import excavation_registry as registry


class CustodyEvidence(BaseModel):
    ref: registry.Code
    original: registry.Code
    site: registry.Code
    findspot: registry.Code
    source_seal: registry.Code
    custody_receipt: registry.Code


def record(conn,data,actor):
    origin=registry.source(conn,data.original)
    registry.ensure_origin(origin,data.site,data.findspot)
    if origin["source_seal"]!=data.source_seal:
        raise DomainError(409,"Handover seal does not match the sealed original")
    return conn.execute(
        "INSERT INTO excavation_handovers(ref,original,site,findspot,custody_receipt,checked_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.ref,data.original,data.site,data.findspot,data.custody_receipt,actor),
    ).fetchone()


def load(conn,ref):
    row=conn.execute("SELECT * FROM excavation_handovers WHERE ref=%s",(ref,)).fetchone()
    if row is None:
        raise DomainError(404,"Excavation handover reference not recorded")
    return row


def verify(conn,dossier,ref):
    evidence=load(conn,ref)
    cols=("original","site","findspot")
    if any(evidence[col]!=dossier[col] for col in cols):
        raise DomainError(409,"Handover needs the same sealed original, excavation site and findspot")
    return evidence
