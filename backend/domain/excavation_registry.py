"""Register the permanent excavation site, grid and sealed original mark."""
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, StringConstraints
from core.errors import DomainError

Code = Annotated[str,StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{2,35}$")]
Label = Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=120)]


class MarkGroup(StrEnum):
    ring = "ring"
    wedge = "wedge"
    meander = "meander"


class SiteInput(BaseModel):
    code: Code
    site_label: Label
    sending_museum: Label
    receiving_museum: Label


class GridInput(BaseModel):
    code: Code
    grid_label: Label


class OriginalInput(BaseModel):
    code: Code
    site: Code
    findspot: Code
    source_seal: Code
    mark_group: MarkGroup


def source(conn,code):
    row = conn.execute("SELECT * FROM source_imprints WHERE code=%s",(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Original source imprint not catalogued")
    return row


def ensure_origin(original,site,findspot):
    if (original["site"],original["findspot"]) != (site,findspot):
        raise DomainError(409,"Original imprint must match the excavation site and grid of the record")


def add_site(conn,data):
    if data.sending_museum==data.receiving_museum:
        raise DomainError(409,"Source and receiving desks must belong to separate collections")
    return conn.execute(
        "INSERT INTO excavation_sites(code,site_label,sending_museum,receiving_museum) "
        "VALUES (%s,%s,%s,%s) RETURNING *",(data.code,data.site_label,data.sending_museum,data.receiving_museum),
    ).fetchone()


def add_grid(conn,site,data):
    return conn.execute("INSERT INTO findspots(site,code,grid_label) VALUES (%s,%s,%s) RETURNING *",
                        (site,data.code,data.grid_label)).fetchone()


def add_original(conn,data):
    return conn.execute(
        "INSERT INTO source_imprints(code,site,findspot,source_seal,mark_group) VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (data.code,data.site,data.findspot,data.source_seal,data.mark_group.value),
    ).fetchone()
