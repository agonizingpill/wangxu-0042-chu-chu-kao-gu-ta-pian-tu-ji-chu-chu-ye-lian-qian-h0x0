"""Dispatch excavation specific LDA comparison."""
from core.errors import DomainError
from domain.projection_service import score


def run(conn,kind,payload):
    if kind=="project_rubbing_glyph":
        return score(conn,payload["code"])
    raise DomainError(422,"Unknown source rubbing task")
