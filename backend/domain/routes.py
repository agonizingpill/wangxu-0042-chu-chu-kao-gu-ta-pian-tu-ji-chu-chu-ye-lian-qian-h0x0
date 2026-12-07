"""Mount findspot, custody, graphic evidence and provenance desks."""
from fastapi import APIRouter
from domain import (
    custody_routes,
    joint_routes,
    library_routes,
    loan_routes,
    rubbing_routes,
    site_routes,
)

router=APIRouter()
for module in (site_routes,library_routes,custody_routes,rubbing_routes,joint_routes,loan_routes):
    router.include_router(module.router)
