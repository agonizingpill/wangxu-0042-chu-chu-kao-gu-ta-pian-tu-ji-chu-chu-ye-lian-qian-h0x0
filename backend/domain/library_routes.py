"""Maintain measured excavation-specific mark reference trays."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import excavation_registry,mark_library

router=APIRouter(prefix="/descriptors",tags=["Graphic templates from this excavation"])


@router.post("",status_code=201)
def add(data: mark_library.KnownGlyph,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return mark_library.add(conn,data)


@router.get("/{site}")
def tray(site: excavation_registry.Code,_user=Depends(allow())):
    with transaction() as conn:
        return {"records":mark_library.samples(conn,site)}
