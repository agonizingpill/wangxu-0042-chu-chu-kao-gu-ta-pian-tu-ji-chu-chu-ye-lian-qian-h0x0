"""Record physical custody and read the stamped grid handover."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import custody_book,excavation_registry

router=APIRouter(prefix="/handovers",tags=["Excavation custody"])


@router.post("",status_code=201)
def add(data: custody_book.CustodyEvidence,user=Depends(allow("admin","operator"))):
    with transaction() as conn:
        return custody_book.record(conn,data,user["username"])


@router.get("/{ref}")
def detail(ref: excavation_registry.Code,_user=Depends(allow())):
    with transaction() as conn:
        return custody_book.load(conn,ref)
