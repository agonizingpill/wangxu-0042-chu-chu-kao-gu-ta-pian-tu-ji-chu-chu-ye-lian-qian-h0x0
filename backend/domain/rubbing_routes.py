"""Submit a physical rubbing, see its classification and attach checked custody."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import excavation_registry as reg,projection_service,rubbing_catalog

router=APIRouter(prefix="/rubbings",tags=["Rubbing evidence dossier"])


@router.post("",status_code=202)
def submit(data: rubbing_catalog.RubbingInput,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return rubbing_catalog.submit(conn,data)


@router.get("/{code}")
def read(code: reg.Code,_user=Depends(allow())):
    with transaction() as conn:
        row=rubbing_catalog.fetch(conn,code)
        hold=conn.execute(
            "SELECT * FROM signing_holds WHERE dossier=%s AND lifted_at IS NULL",(code,),
        ).fetchone()
        return {"rubbing":row,"graphic_evidence":projection_service.lookup(conn,code),
                "signing_hold":hold}


@router.post("/{code}/handover")
def attach(code: reg.Code,data:rubbing_catalog.BindInput,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return rubbing_catalog.link(conn,rubbing_catalog.fetch(conn,code,write=True),data)
