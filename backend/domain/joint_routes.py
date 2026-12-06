"""Respect first-source and second-receiving desk responsibilities."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import excavation_registry as reg,joint_page,rubbing_catalog

router=APIRouter(prefix="/rubbings/{code}",tags=["Museum-to-museum provenance signatures"])


@router.post("/source-signature",status_code=201)
def send(code:reg.Code,data:joint_page.SenderSign,user=Depends(allow("operator"))):
    with transaction() as conn:
        return joint_page.send(conn,rubbing_catalog.fetch(conn,code,write=True),data,user["username"])


@router.post("/provenance",status_code=201)
def receive(code:reg.Code,data:joint_page.ReceiverSign,user=Depends(allow("admin"))):
    with transaction() as conn:
        return joint_page.receive(conn,rubbing_catalog.fetch(conn,code,write=True),data,user["username"])


@router.get("/provenance")
def page(code:reg.Code,_user=Depends(allow())):
    with transaction() as conn:
        rubbing_catalog.fetch(conn,code)
        return joint_page.inspect(conn,code)
