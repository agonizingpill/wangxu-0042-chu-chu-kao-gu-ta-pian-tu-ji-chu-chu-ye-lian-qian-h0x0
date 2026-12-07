"""Touring-exhibition loan slip interface.

主路径使用与既有资源一致的复数名词 ``/loan-orders``；同时挂载 ``/loans``
别名，便于不同调用方按“借单/借展”习惯访问。所有写操作要求 operator/admin，
查询对任意已登录角色开放（viewer 可核读借走件、等待拓片与选件理由）。
"""
from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain import loan_book, excavation_registry as reg

router = APIRouter(tags=["Touring exhibition loan orders"])


def _create(data: loan_book.LoanOrderInput, user):
    with transaction() as conn:
        return loan_book.create_order(conn, data, user["username"])


def _preview(data: loan_book.LoanOrderInput):
    with transaction() as conn:
        return loan_book.preview_plan(conn, data)


def _list(site: str | None, status: str | None):
    with transaction() as conn:
        return loan_book.list_orders(conn, site=site, status=status)


def _detail(code: str):
    with transaction() as conn:
        return loan_book.get_report(conn, code)


def _return(code: str, data: loan_book.LoanReturnInput | None, user):
    with transaction() as conn:
        return loan_book.return_order(
            conn, code, user["username"], note=data.note if data else None,
        )


def _rejudge_order(code: str):
    with transaction() as conn:
        return loan_book.rejudge_order_site(conn, code)


# --- 借单提交：写件数，系统圈选备选并标注展陈价值，借足才发 ---------------

@router.post("/loan-orders", status_code=201)
@router.post("/loans", status_code=201)
def create_loan_order(
    data: loan_book.LoanOrderInput,
    user=Depends(allow("operator", "admin")),
):
    return _create(data, user)


@router.post("/loan-orders/plan")
@router.post("/loans/plan")
def plan_loan_order(data: loan_book.LoanOrderInput, _user=Depends(allow("operator", "admin"))):
    """只圈选不发单：返回备选榜单、展陈价值与可行性。"""
    return _preview(data)


# --- 借单查询：列表与单件报告（借走哪几枚 / 哪些拓片得等 / 为何这么选） ----

@router.get("/loan-orders")
@router.get("/loans")
def list_loan_orders(
    site: reg.Code | None = Query(default=None),
    status: str | None = Query(default=None, pattern="^(issued|returned|cancelled)$"),
    _user=Depends(allow()),
):
    return _list(site, status)


@router.get("/loan-orders/{code}")
@router.get("/loans/{code}")
@router.get("/loan-orders/{code}/report")
@router.get("/loans/{code}/report")
def read_loan_order(code: reg.Code, _user=Depends(allow())):
    return _detail(code)


@router.get("/loan-orders/{code}/items")
@router.get("/loans/{code}/items")
def read_loan_items(code: reg.Code, _user=Depends(allow())):
    report = _detail(code)
    return {"code": code, "items": report["items"], "borrowed_refs": report["borrowed_refs"],
            "returned_refs": report["returned_refs"]}


@router.get("/loan-orders/{code}/waiting")
@router.get("/loans/{code}/waiting")
def read_loan_waiting(code: reg.Code, _user=Depends(allow())):
    report = _detail(code)
    return {"code": code, "waiting_rubbings": report["waiting_rubbings"],
            "suspended_rubbings": report["suspended_rubbings"]}


# --- 归还：按当时在馆图记再判，通过者解除停签 -----------------------------

@router.post("/loan-orders/{code}/return", status_code=201)
@router.post("/loans/{code}/return", status_code=201)
def return_loan_order(
    code: reg.Code,
    data: loan_book.LoanReturnInput | None = None,
    user=Depends(allow("operator", "admin")),
):
    return _return(code, data, user)


@router.post("/loan-orders/{code}/rejudge", status_code=201)
@router.post("/loans/{code}/rejudge", status_code=201)
def rejudge_loan_order(code: reg.Code, _user=Depends(allow("operator", "admin"))):
    """不改变借项，按当前在馆图记对站点待签拓片重新判别并 reconcile 停签。"""
    return _rejudge_order(code)


# --- 拓片级重判与停签台账查询 --------------------------------------------

@router.post("/rubbings/{code}/rejudge", status_code=201)
def rejudge_rubbing(code: reg.Code, _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return loan_book.rejudge_dossier_now(conn, code)


@router.get("/signing-holds")
def list_signing_holds(
    site: reg.Code | None = Query(default=None),
    active_only: bool = Query(default=True),
    _user=Depends(allow()),
):
    with transaction() as conn:
        return loan_book.list_holds(conn, site=site, active_only=active_only)


@router.get("/rubbings")
def list_rubbings(
    site: reg.Code | None = Query(default=None),
    waiting: bool | None = Query(default=None),
    _user=Depends(allow()),
):
    with transaction() as conn:
        return loan_book.list_rubbings(conn, site=site, waiting=waiting)


# --- 第三套路径别名 /tour-loans（巡展借单的语义化入口） ------------------
for _path, _endpoint, _methods, _status in (
    ("/tour-loans", create_loan_order, ["POST"], 201),
    ("/tour-loans/plan", plan_loan_order, ["POST"], 200),
    ("/tour-loans", list_loan_orders, ["GET"], 200),
    ("/tour-loans/{code}", read_loan_order, ["GET"], 200),
    ("/tour-loans/{code}/report", read_loan_order, ["GET"], 200),
    ("/tour-loans/{code}/items", read_loan_items, ["GET"], 200),
    ("/tour-loans/{code}/waiting", read_loan_waiting, ["GET"], 200),
    ("/tour-loans/{code}/return", return_loan_order, ["POST"], 201),
    ("/tour-loans/{code}/rejudge", rejudge_loan_order, ["POST"], 201),
):
    router.add_api_route(
        _path, _endpoint, methods=_methods, status_code=_status,
        tags=["Touring exhibition loan orders"],
    )
