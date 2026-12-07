"""Complete ordered signatures at two institutions only after confirmed custody."""
from pydantic import BaseModel
from core.errors import DomainError
from domain import custody_book,excavation_registry as reg,projection_service


class SenderSign(BaseModel):
    note_ref:reg.Code


class ReceiverSign(SenderSign):
    page_ref:reg.Code


def requirements(conn,row):
    if row["state"]!="review":
        raise DomainError(409,"Graphic evidence must be ready and the provenance page unsealed")
    hold=conn.execute(
        "SELECT reason,loan_code FROM signing_holds WHERE dossier=%s AND lifted_at IS NULL",
        (row["code"],),
    ).fetchone()
    if hold is not None:
        trigger=f"（触发借单 {hold['loan_code']}）" if hold["loan_code"] else ""
        raise DomainError(
            409,
            "该拓片在巡展借图记后经留馆图记重判未过原门槛，联签暂停"
            f"{trigger}：{hold['reason']}；归还后按当时在馆图记重判通过方可恢复",
        )
    if row["transfer_ref"] is None:
        raise DomainError(409,"A findspot custody handover is required before desk signatures")
    transfer=custody_book.verify(conn,row,row["transfer_ref"])
    original=reg.source(conn,row["original"])
    classifier=projection_service.lookup(conn,row["code"])
    if classifier["predicted_group"]!=original["mark_group"] or classifier["confidence"]<.65:
        raise DomainError(409,"Compared graphical marks do not corroborate the recorded original")
    site=conn.execute("SELECT * FROM excavation_sites WHERE code=%s",(row["site"],)).fetchone()
    return transfer,original,classifier,site


def signature(conn,code,desk,institution,actor,note):
    return conn.execute(
        "INSERT INTO provenance_signatures(dossier,desk,institution,user_name,note_ref) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING *",(code,desk,institution,actor,note),
    ).fetchone()


def send(conn,row,body,actor):
    _,_,_,site=requirements(conn,row)
    return signature(conn,row["code"],"sender",site["sending_museum"],actor,body.note_ref)


def receive(conn,row,body,actor):
    handover,original,projection,site=requirements(conn,row)
    code=row["code"]
    author=conn.execute(
        "SELECT user_name FROM provenance_signatures WHERE dossier=%s AND desk='sender'",(code,),
    ).fetchone()
    if author is None or author["user_name"]==actor:
        raise DomainError(409,"Receiving desk needs an earlier independent source desk signature")
    signature(conn,code,"receiver",site["receiving_museum"],actor,body.note_ref)
    conn.execute(
        "INSERT INTO provenance_pages(dossier,page_ref,handover_ref,source_seal,descriptor_digest,finalized_by) "
        "VALUES (%s,%s,%s,%s,%s,%s)",(code,body.page_ref,handover["ref"],original["source_seal"],
                                      projection["training_digest"],actor),
    )
    conn.execute("UPDATE rubbing_dossiers SET state='signed' WHERE code=%s",(code,))
    return inspect(conn,code)


def inspect(conn,code):
    page=conn.execute("SELECT * FROM provenance_pages WHERE dossier=%s",(code,)).fetchone()
    if page is None:
        raise DomainError(404,"Joint provenance page has not been countersigned")
    signatures=conn.execute(
        "SELECT * FROM provenance_signatures WHERE dossier=%s ORDER BY CASE desk WHEN 'sender' THEN 0 ELSE 1 END",
        (code,),
    ).fetchall()
    return {"page":page,"signatures":signatures}
