"""Persist LDA evidence tied to the original excavation."""
from core.errors import DomainError
from domain import lda_projection,mark_library,rubbing_catalog


def score(conn,code):
    dossier=rubbing_catalog.fetch(conn,code,write=True)
    if dossier["state"]!="classifying":
        raise DomainError(409,"Rubbing is no longer awaiting a graphic comparison")
    rows=mark_library.samples(conn,dossier["site"])
    mark_library.require_classes(rows)
    category,confidence,axes,digest=lda_projection.project(rows,dossier)
    value=conn.execute(
        "INSERT INTO provenance_predictions(dossier,predicted_group,confidence,axes,reference_count,training_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",(code,category,confidence,axes,len(rows),digest),
    ).fetchone()
    conn.execute("UPDATE rubbing_dossiers SET state='review' WHERE code=%s",(code,))
    return value


def lookup(conn,code):
    return conn.execute("SELECT * FROM provenance_predictions WHERE dossier=%s",(code,)).fetchone()
