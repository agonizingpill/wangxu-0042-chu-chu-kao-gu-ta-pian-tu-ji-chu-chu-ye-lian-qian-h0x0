"""Excavation sites and their grid-bound catalogue of original impressions."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import excavation_registry as registry

router=APIRouter(tags=["Source collections and findspots"])


@router.get("/sites")
def sites(_user=Depends(allow())):
    with transaction() as conn:
        return {"sites":conn.execute("SELECT * FROM excavation_sites ORDER BY code").fetchall(),
                "findspots":conn.execute("SELECT * FROM findspots ORDER BY site,code").fetchall()}


@router.post("/sites",status_code=201)
def add(data: registry.SiteInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return registry.add_site(conn,data)


@router.post("/sites/{code}/findspots",status_code=201)
def grid(code: registry.Code,data: registry.GridInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return registry.add_grid(conn,code,data)


@router.post("/originals",status_code=201)
def source(data: registry.OriginalInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return registry.add_original(conn,data)


@router.get("/originals/{code}")
def original(code: registry.Code,_user=Depends(allow())):
    with transaction() as conn:
        return registry.source(conn,code)
