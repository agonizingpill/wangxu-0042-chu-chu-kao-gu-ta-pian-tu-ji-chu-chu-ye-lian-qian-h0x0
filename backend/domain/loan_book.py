"""Touring-exhibition loan slips for the excavation's reference mark records.

规则落点（对应巡展借单的业务约束）：

1. 借单只写件数 ``requested_count``；系统在本发掘的参考图记中圈选备选，
   每枚都带展陈价值 ``exhibition_value``。
2. 展方优先借走价值高的图记：在“每个印记类别借出后留馆不少于五枚”的
   硬约束下，按展陈价值降序做带分类上限的贪心圈选（等价值按图记编号），
   等价于该约束下的最大价值选件。
3. 借足才发：约束内凑不齐件数时整单拒绝（409），不写借单、不占图记。
4. 借出发账后，用**当时留馆**的图记重新拟合 LDA 判定待签链路中的拓片
   （state 为 review 或 classifying）；凡过不了原联签门槛（类别与原件登记
   相容且置信度 >= 0.65）者写入 ``signing_holds``，联签接口据此暂停。
5. 两馆借单在同一站点上用事务级咨询锁串行落账，``loan_items`` 上的部分
   唯一索引保证同一枚图记同一时刻只借给一家。
6. 借前的判分记录（``provenance_predictions``）只是历史证据，不能解除停签；
   只有按当时在馆图记完成的重判通过才会 lifted 停签。
7. 整单归还后，按归还后当时在馆的图记（其他未还借单仍剔除）重判仍在停签
   的拓片，通过者恢复联签，仍不过者继续等待。
"""
from typing import Any

from pydantic import BaseModel, Field, AliasChoices, model_validator
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import excavation_registry as reg, lda_projection

MIN_RETAINED_PER_GROUP = 5
SIGN_CONFIDENCE_THRESHOLD = 0.65
GROUP_ORDER = ("wedge", "ring", "meander")

_COUNT_ALIASES = (
    "requested_count", "count", "quantity", "item_count", "pieces",
    "piece_count", "number", "件数",
)
_BORROWER_ALIASES = (
    "borrower", "institution", "museum", "borrowing_museum",
    "borrower_name", "exhibition", "touring_exhibition", "lender", "借展馆",
)
_CODE_ALIASES = ("code", "loan_code", "order_code", "loan_ref", "slip_ref", "借单号")
_SITE_ALIASES = ("site", "site_code", "excavation_site", "发掘站点")
_GROUP_QUOTA_ALIASES = ("group_counts", "per_group", "quotas", "category_counts", "by_group", "分类件数")


class LoanOrderInput(BaseModel):
    code: reg.Code = Field(validation_alias=AliasChoices(*_CODE_ALIASES))
    site: reg.Code = Field(validation_alias=AliasChoices(*_SITE_ALIASES))
    borrower: str = Field(
        default="巡展借展方", min_length=2, max_length=120,
        validation_alias=AliasChoices(*_BORROWER_ALIASES),
    )
    requested_count: int = Field(
        ge=1, le=500, validation_alias=AliasChoices(*_COUNT_ALIASES),
    )
    group_counts: dict[str, int] | None = Field(
        default=None, validation_alias=AliasChoices(*_GROUP_QUOTA_ALIASES),
    )
    # 借单上若已圈定具体备选（编号或 {ref} 对象），则按圈定名单发单；
    # 缺省时由系统按展陈价值在留馆下限内自动圈选。
    selected_refs: list[Any] | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "selected_refs", "refs", "candidate_refs", "chosen_refs",
            "circled_refs", "candidates", "items", "圈选图记",
        ),
    )
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _validate_quotas(self) -> "LoanOrderInput":
        if self.group_counts is not None:
            unknown = set(self.group_counts) - set(GROUP_ORDER)
            if unknown:
                raise ValueError(f"Unknown mark group in group_counts: {sorted(unknown)}")
            if any(not isinstance(v, int) or v < 0 for v in self.group_counts.values()):
                raise ValueError("group_counts values must be non-negative integers")
            if sum(self.group_counts.values()) != self.requested_count:
                raise ValueError("group_counts total must equal requested_count")
        return self


def normalize_refs(raw: list[Any] | None) -> list[str] | None:
    """Accept ["REF-1"] or [{"ref": "REF-1"}] style circled lists."""
    if raw is None:
        return None
    refs: list[str] = []
    for item in raw:
        if isinstance(item, str):
            refs.append(item.strip())
        elif isinstance(item, dict):
            code = item.get("ref") or item.get("code") or item.get("id")
            if code:
                refs.append(str(code).strip())
    return refs


class LoanReturnInput(BaseModel):
    note: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# 纯选件逻辑（不依赖数据库，可直接单测）
# ---------------------------------------------------------------------------

def rank_pool(records: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """按 (展陈价值降序, 编号升序) 排序，返回分类榜单与全局榜单。"""
    by_group: dict[str, list[dict[str, Any]]] = {g: [] for g in GROUP_ORDER}
    for record in records:
        group = record["mark_group"]
        if group not in by_group:
            raise DomainError(409, f"参考图记 {record['ref']} 的印记类别 {group} 无法识别")
        by_group[group].append(dict(record))
    for group in GROUP_ORDER:
        by_group[group].sort(key=lambda r: (-float(r["exhibition_value"]), str(r["ref"])))
    global_ranked = sorted(
        (r for group in GROUP_ORDER for r in by_group[group]),
        key=lambda r: (-float(r["exhibition_value"]), str(r["ref"])),
    )
    return by_group, global_ranked


def plan_selection(
    records: list[dict[str, Any]],
    requested_count: int,
    min_retained: int = MIN_RETAINED_PER_GROUP,
    group_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """在留馆下限约束下圈选件数。返回可序列化的选件计划（含可行性与理由数据）。"""
    by_group, global_ranked = rank_pool(records)
    current = {g: len(by_group[g]) for g in GROUP_ORDER}
    # 该类当前在馆 n 枚，最多只能借走 n-min_retained 枚
    caps = {g: max(0, current[g] - min_retained) for g in GROUP_ORDER}

    chosen: list[dict[str, Any]] = []
    picked_by_group = {g: 0 for g in GROUP_ORDER}

    if group_counts is not None:
        quotas = {g: int(group_counts.get(g, 0)) for g in GROUP_ORDER}
        infeasible_groups = {
            g: {"quota": quotas[g], "available": current[g], "cap": caps[g]}
            for g in GROUP_ORDER if quotas[g] > caps[g]
        }
        if infeasible_groups:
            return _plan_payload(requested_count, min_retained, current, caps, [],
                                 picked_by_group, global_ranked, feasible=False,
                                 reason=f"分类配额超过每类留馆 {min_retained} 枚的可借上限",
                                 infeasible_groups=infeasible_groups)
        for group in GROUP_ORDER:
            for record in by_group[group][: quotas[group]]:
                chosen.append(record)
                picked_by_group[group] += 1
    else:
        for record in global_ranked:
            group = record["mark_group"]
            if picked_by_group[group] >= caps[group]:
                continue  # 该类已触及留馆五枚下限，后续高价值也不能再借
            chosen.append(record)
            picked_by_group[group] += 1
            if len(chosen) == requested_count:
                break

    feasible = len(chosen) == requested_count
    payload = _plan_payload(
        requested_count, min_retained, current, caps, chosen, picked_by_group,
        global_ranked, feasible=feasible,
        reason="" if feasible else "约束内可借件数不足，借单不能足额发出",
    )
    if not feasible:
        payload["shortage"] = requested_count - len(chosen)
        payload["selectable_total"] = sum(caps.values())
    return payload


def _plan_payload(requested_count, min_retained, current, caps, chosen,
                  picked_by_group, global_ranked, *, feasible, reason,
                  infeasible_groups=None, explicit=False) -> dict[str, Any]:
    selected_refs = {r["ref"] for r in chosen}
    selected = []
    group_rank_seen = {g: 0 for g in GROUP_ORDER}
    for rank, record in enumerate(chosen, start=1):
        group = record["mark_group"]
        group_rank_seen[group] += 1
        value = float(record["exhibition_value"])
        if explicit:
            why = (f"{group} 类展陈价值 {value:g}，借单圈选第 {rank} 枚"
                   f"（该类在榜第 {group_rank_seen[group]} 位）")
        else:
            why = (f"{group} 类展陈价值 {value:g}，按价值降序为该类第 "
                   f"{group_rank_seen[group]} 枚、总圈选第 {rank} 枚")
        selected.append({
            "ref": record["ref"],
            "mark_group": group,
            "exhibition_value": value,
            "value": value,
            "rank": rank,
            "group_rank": group_rank_seen[group],
            "selection_reason": why,
        })
    retained_after = {g: current[g] - picked_by_group[g] for g in GROUP_ORDER}
    return {
        "requested_count": requested_count,
        "min_retained_per_group": min_retained,
        "feasible": feasible,
        "selection_mode": "explicit" if explicit else "value_ranking",
        "reason": reason,
        "current_in_museum": current,
        "lending_caps": caps,
        "picked_by_group": picked_by_group,
        "retained_after": retained_after,
        "selected": selected,
        "candidates": [
            {
                "ref": r["ref"],
                "mark_group": r["mark_group"],
                "exhibition_value": float(r["exhibition_value"]),
                "value": float(r["exhibition_value"]),
                "selected": r["ref"] in selected_refs,
            }
            for r in global_ranked
        ],
        "infeasible_groups": infeasible_groups or {},
    }


def plan_explicit(
    records: list[dict[str, Any]],
    refs: list[str],
    requested_count: int,
    min_retained: int = MIN_RETAINED_PER_GROUP,
) -> dict[str, Any]:
    """按借单上已圈定的备选名单发单，仍校验在馆、唯一与每类留馆下限。"""
    _by_group, global_ranked = rank_pool(records)
    current = {g: len(_by_group[g]) for g in GROUP_ORDER}
    caps = {g: max(0, current[g] - min_retained) for g in GROUP_ORDER}
    pool_by_ref = {r["ref"]: r for r in records}

    if len(refs) != len(set(refs)):
        raise DomainError(409, "借单圈选的备选图记存在重复编号")
    missing = [r for r in refs if r not in pool_by_ref]
    if missing:
        raise DomainError(
            409, "圈选图记不在本发掘当前在馆参考图记中（可能未登记或已借给其他馆）："
            + "、".join(missing),
        )
    if len(refs) != requested_count:
        raise DomainError(
            409, f"借单写件数 {requested_count} 与圈选备选 {len(refs)} 枚不一致；借足才发",
        )

    chosen = [pool_by_ref[r] for r in refs]
    picked_by_group = {g: 0 for g in GROUP_ORDER}
    for record in chosen:
        picked_by_group[record["mark_group"]] += 1
    over = {
        g: {"picked": picked_by_group[g], "current": current[g], "cap": caps[g]}
        for g in GROUP_ORDER if picked_by_group[g] > caps[g]
    }
    if over:
        bits = [
            f"{g} 类圈选 {info['picked']} 枚，但在馆 {info['current']} 枚、"
            f"留馆五枚后最多可借 {info['cap']} 枚"
            for g, info in over.items()
        ]
        raise DomainError(409, "圈选名单违反每类至少留馆五枚：" + "；".join(bits))

    return _plan_payload(
        requested_count, min_retained, current, caps, chosen, picked_by_group,
        global_ranked, feasible=True, reason="", explicit=True,
    )


def build_rationale(data: LoanOrderInput, plan: dict[str, Any], site: dict[str, Any]) -> str:
    if not plan["feasible"]:
        return plan["reason"]
    parts = [
        f"借单 {data.code} 由「{data.borrower}」就发掘站点 {data.site}"
        f"（{site['site_label']}）提交，请求借图记 {data.requested_count} 件。",
        "圈选规则：在每类印记借出后留馆不少于 "
        f"{plan['min_retained_per_group']} 枚的前提下，按展陈价值从高到低圈选，"
        "同值按图记编号稳定排序，因此选出的是约束内展陈价值最高的一组。",
    ]
    for item in plan["selected"]:
        parts.append(
            f"圈定 {item['ref']}（{item['mark_group']} 类，展陈价值 "
            f"{item['exhibition_value']:g}）：{item['selection_reason']}。"
        )
    retained = "、".join(
        f"{g} 类留馆 {plan['retained_after'][g]} 枚" for g in GROUP_ORDER
    )
    parts.append(f"发单后留馆核算：{retained}，均满足每类至少五枚。")
    return "".join(parts)


def shortage_detail(data: LoanOrderInput, plan: dict[str, Any]) -> str:
    if plan.get("infeasible_groups"):
        bits = []
        for group, info in plan["infeasible_groups"].items():
            bits.append(
                f"{group} 类申请 {info['quota']} 件，但在馆 {info['available']} 枚、"
                f"扣除留馆五枚后最多可借 {info['cap']} 枚"
            )
        return "借单件数无法在每类留馆五枚的约束内借足：" + "；".join(bits)
    caps = plan["lending_caps"]
    current = plan["current_in_museum"]
    return (
        f"借单请求 {data.requested_count} 件，但受每类留馆 {MIN_RETAINED_PER_GROUP} 枚约束，"
        f"当前在馆 " + "、".join(f"{g} {current[g]} 枚" for g in GROUP_ORDER)
        + f"，合计最多可借 {sum(caps.values())} 件（各类上限 "
        + "、".join(f"{g} {caps[g]}" for g in GROUP_ORDER)
        + "）。借足才发，本单不予发出。"
    )


# ---------------------------------------------------------------------------
# 数据库访问与重判
# ---------------------------------------------------------------------------

def _lock_site(conn, site: str) -> None:
    # 同一发掘站点的借单串行规划与落账；不同站点互不阻塞
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"tour-loan:{site}",))


def _site(conn, site: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT code,site_label,sending_museum,receiving_museum "
        "FROM excavation_sites WHERE code=%s", (site,),
    ).fetchone()
    if row is None:
        raise DomainError(404, f"发掘站点 {site} 未登记，无法受理借单")
    return dict(row)


def in_museum_records(conn, site: str) -> list[dict[str, Any]]:
    """当前实际在馆的参考图记：剔除所有未归还借项占用的图记。"""
    rows = conn.execute(
        "SELECT d.ref,d.site,d.mark_group,d.strokes,d.roundness,d.spacing_mm,d.forks,"
        "d.exhibition_value FROM known_mark_descriptors d WHERE d.site=%s AND NOT EXISTS ("
        "  SELECT 1 FROM loan_items li WHERE li.ref=d.ref AND li.returned_at IS NULL) "
        "ORDER BY d.ref", (site,),
    ).fetchall()
    return [dict(r) for r in rows]


def _lda_tray(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "ref": r["ref"], "mark_group": r["mark_group"], "strokes": r["strokes"],
            "roundness": r["roundness"], "spacing_mm": r["spacing_mm"], "forks": r["forks"],
        }
        for r in records
    ]


def judge_dossier(
    conn, dossier: dict[str, Any], records: list[dict[str, Any]],
    phase: str, loan_code: str | None,
) -> dict[str, Any]:
    """用给定在馆图记重判一枚拓片，并留痕 loan_rejudgements。"""
    original = reg.source(conn, dossier["original"])
    required_group = original["mark_group"]
    tray = _lda_tray(records)
    if len({r["mark_group"] for r in tray}) < 3 or len(tray) < MIN_RETAINED_PER_GROUP * 3:
        # 留馆样本不足以支撑三类 LDA 时，按过不了原门槛处理（保守停签）
        category, confidence, digest = required_group, 0.0, ""
        axes: list[float] = []
        passed = False
        reason = f"留馆图记仅 {len(tray)} 枚，不足以完成三类判别，视为未过原门槛"
    else:
        category, confidence, axes, digest = lda_projection.project(tray, dossier)
        passed = category == required_group and confidence >= SIGN_CONFIDENCE_THRESHOLD
        reasons = []
        if category != required_group:
            reasons.append(f"留馆图记重判归入 {category} 类，与原件登记 {required_group} 类不相容")
        if confidence < SIGN_CONFIDENCE_THRESHOLD:
            reasons.append(f"重判置信度 {confidence:.3f} 低于原门槛 {SIGN_CONFIDENCE_THRESHOLD:.2f}")
        reason = "；".join(reasons) if reasons else (
            f"留馆 {len(tray)} 枚图记重判通过：{category} 类，置信度 {confidence:.3f}"
        )
    conn.execute(
        "INSERT INTO loan_rejudgements("
        "loan_code,dossier,phase,passed,required_group,predicted_group,confidence,"
        "threshold,tray_size,tray_digest,reason) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (loan_code, dossier["code"], phase, passed, required_group, category,
         float(confidence), SIGN_CONFIDENCE_THRESHOLD, len(tray),
         digest or "0" * 64, reason),
    )
    return {
        "dossier": dossier["code"], "passed": passed,
        "required_group": required_group, "predicted_group": category,
        "confidence": float(confidence), "threshold": SIGN_CONFIDENCE_THRESHOLD,
        "tray_size": len(tray), "tray_digest": digest or "0" * 64, "reason": reason,
    }


def upsert_hold(conn, verdict: dict[str, Any], loan_code: str | None) -> dict[str, Any]:
    conn.execute(
        "INSERT INTO signing_holds(dossier,loan_code,reason,required_group,predicted_group,"
        "confidence,threshold,tray_size,tray_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (dossier) DO UPDATE SET loan_code=EXCLUDED.loan_code,"
        " reason=EXCLUDED.reason, required_group=EXCLUDED.required_group,"
        " predicted_group=EXCLUDED.predicted_group, confidence=EXCLUDED.confidence,"
        " threshold=EXCLUDED.threshold, tray_size=EXCLUDED.tray_size,"
        " tray_digest=EXCLUDED.tray_digest, lifted_at=NULL, lift_reason=NULL",
        (verdict["dossier"], loan_code, verdict["reason"], verdict["required_group"],
         verdict["predicted_group"], verdict["confidence"], verdict["threshold"],
         verdict["tray_size"], verdict["tray_digest"]),
    )
    return dict(conn.execute(
        "SELECT * FROM signing_holds WHERE dossier=%s", (verdict["dossier"],),
    ).fetchone())


def lift_hold(conn, dossier_code: str, lift_reason: str) -> dict[str, Any] | None:
    row = conn.execute(
        "UPDATE signing_holds SET lifted_at=now(), lift_reason=%s "
        "WHERE dossier=%s AND lifted_at IS NULL RETURNING *",
        (lift_reason, dossier_code),
    ).fetchone()
    return dict(row) if row else None


def _pending_dossiers(conn, site: str) -> list[dict[str, Any]]:
    # 待签链路中的拓片都参与留馆重判：review 已有借前判分；classifying 的
    # 判分记录可能晚于借单到达，其停签状态先由本次重判台账兜住。
    return [dict(r) for r in conn.execute(
        "SELECT * FROM rubbing_dossiers WHERE site=%s AND state IN ('review','classifying') "
        "ORDER BY code FOR UPDATE",
        (site,),
    ).fetchall()]


def reconcile_site(
    conn, site: str, records: list[dict[str, Any]], phase: str, loan_code: str | None,
    *, lift_passes: bool,
) -> dict[str, Any]:
    """用给定在馆图记重判站点全部待签拓片并同步停签台账。"""
    verdicts, waiting, passed = [], [], []
    for dossier in _pending_dossiers(conn, site):
        verdict = judge_dossier(conn, dossier, records, phase, loan_code)
        verdicts.append(verdict)
        if verdict["passed"]:
            passed.append(verdict)
            if lift_passes:
                lift_hold(conn, dossier["code"],
                          f"按当时在馆 {len(records)} 枚图记重判通过（{phase}）")
        else:
            hold = upsert_hold(conn, verdict, loan_code)
            waiting.append(_hold_view(hold))
    return {"verdicts": verdicts, "waiting": waiting, "passed": passed}


# ---------------------------------------------------------------------------
# 借单生命周期
# ---------------------------------------------------------------------------

def preview_plan(conn, data: LoanOrderInput) -> dict[str, Any]:
    """圈选预览：只算不发，返回备选榜单与展陈价值标注。"""
    _site(conn, data.site)
    records = in_museum_records(conn, data.site)
    refs = normalize_refs(data.selected_refs)
    plan = (
        plan_explicit(records, refs, data.requested_count)
        if refs is not None
        else plan_selection(records, data.requested_count, group_counts=data.group_counts)
    )
    site = _site(conn, data.site)
    return {
        "feasible": plan["feasible"],
        "site": data.site,
        "borrower": data.borrower,
        "requested_count": data.requested_count,
        "plan": plan,
        "candidates": plan["candidates"],
        "selected": plan["selected"],
        "rationale": build_rationale(data, plan, site) if plan["feasible"] else shortage_detail(data, plan),
    }


def create_order(conn, data: LoanOrderInput, actor: str) -> dict[str, Any]:
    _lock_site(conn, data.site)
    site = _site(conn, data.site)
    if conn.execute("SELECT 1 FROM loan_orders WHERE code=%s", (data.code,)).fetchone():
        raise DomainError(409, f"借单号 {data.code} 已存在")

    records = in_museum_records(conn, data.site)
    refs = normalize_refs(data.selected_refs)
    plan = (
        plan_explicit(records, refs, data.requested_count)
        if refs is not None
        else plan_selection(records, data.requested_count, group_counts=data.group_counts)
    )
    if not plan["feasible"]:
        # 借足才发：整单拒绝，不落借单、不占任何图记
        raise DomainError(409, shortage_detail(data, plan))

    rationale = build_rationale(data, plan, site)
    conn.execute(
        "INSERT INTO loan_orders(code,site,borrower,requested_count,status,rationale,"
        "selection,note,created_by) VALUES (%s,%s,%s,%s,'issued',%s,%s,%s,%s) RETURNING *",
        (data.code, data.site, data.borrower, data.requested_count, rationale,
         Jsonb(plan), data.note, actor),
    ).fetchone()

    for item in plan["selected"]:
        conn.execute(
            "INSERT INTO loan_items(loan_code,ref,mark_group,exhibition_value,rank) "
            "VALUES (%s,%s,%s,%s,%s)",
            (data.code, item["ref"], item["mark_group"], item["exhibition_value"], item["rank"]),
        )

    selected_refs = {item["ref"] for item in plan["selected"]}
    retained_records = [r for r in records if r["ref"] not in selected_refs]
    reconcile = reconcile_site(
        conn, data.site, retained_records, "issue", data.code, lift_passes=False,
    )
    report = get_report(conn, data.code)
    report["issue_rejudgement"] = {
        "phase": "issue",
        "tray_size": len(retained_records),
        "rejudged": len(reconcile["verdicts"]),
        "passed": [v["dossier"] for v in reconcile["passed"]],
        "waiting": reconcile["waiting"],
    }
    return report


def return_order(conn, code: str, actor: str, note: str | None = None) -> dict[str, Any]:
    order_row = conn.execute("SELECT * FROM loan_orders WHERE code=%s FOR UPDATE", (code,)).fetchone()
    if order_row is None:
        raise DomainError(404, f"借单 {code} 不存在")
    order = dict(order_row)
    if order["status"] == "returned":
        raise DomainError(409, f"借单 {code} 已归还，不能重复归还")

    _lock_site(conn, order["site"])
    conn.execute(
        "UPDATE loan_orders SET status='returned', returned_at=now(), returned_by=%s "
        "WHERE code=%s", (actor, code),
    )
    returned_rows = conn.execute(
        "UPDATE loan_items SET returned_at=now() WHERE loan_code=%s AND returned_at IS NULL "
        "RETURNING ref, rank", (code,),
    ).fetchall()
    returned_refs = [r["ref"] for r in sorted(returned_rows, key=lambda r: r["rank"])]
    if note:
        conn.execute("UPDATE loan_orders SET note=COALESCE(note,'')||%s WHERE code=%s",
                     (f"｜归还备注：{note}", code))

    # 归还后按当时在馆的图记再判（其他仍在借出的借单继续剔除）
    records = in_museum_records(conn, order["site"])
    active_holds = conn.execute(
        "SELECT h.* FROM signing_holds h JOIN rubbing_dossiers d ON d.code=h.dossier "
        "WHERE d.site=%s AND h.lifted_at IS NULL ORDER BY h.dossier FOR UPDATE",
        (order["site"],),
    ).fetchall()
    lifted, still_waiting, verdicts = [], [], []
    for hold in active_holds:
        dossier = dict(conn.execute(
            "SELECT * FROM rubbing_dossiers WHERE code=%s", (hold["dossier"],),
        ).fetchone())
        verdict = judge_dossier(conn, dossier, records, "return", code)
        verdicts.append(verdict)
        if verdict["passed"]:
            lift_hold(conn, dossier["code"],
                      f"借单 {code} 归还；按当时在馆 {len(records)} 枚图记重判通过，恢复联签")
            lifted.append(dossier["code"])
        else:
            upsert_hold(conn, verdict, code)
            still_waiting.append(dossier["code"])

    report = get_report(conn, code)
    report["return_summary"] = {
        "returned_refs": returned_refs,
        "tray_size_now": len(records),
        "rejudged_holds": len(active_holds),
        "lifted_rubbings": lifted,
        "still_waiting_rubbings": still_waiting,
    }
    return report


def rejudge_dossier_now(conn, code: str) -> dict[str, Any]:
    dossier_row = conn.execute("SELECT * FROM rubbing_dossiers WHERE code=%s FOR UPDATE", (code,)).fetchone()
    if dossier_row is None:
        raise DomainError(404, f"拓片档案 {code} 未登记")
    dossier = dict(dossier_row)
    if dossier["state"] != "review":
        raise DomainError(409, "只有已完成图记判别、待联签的拓片可以用在馆图记重判")
    records = in_museum_records(conn, dossier["site"])
    verdict = judge_dossier(conn, dossier, records, "manual", None)
    if verdict["passed"]:
        hold = lift_hold(conn, code, f"按当时在馆 {len(records)} 枚图记重判通过，恢复联签")
    else:
        hold = upsert_hold(conn, verdict, None)
    return {"verdict": verdict, "signing_hold": hold, "rubbing": dossier}


def rejudge_order_site(conn, code: str) -> dict[str, Any]:
    order = get_order(conn, code)
    _lock_site(conn, order["site"])
    records = in_museum_records(conn, order["site"])
    reconcile = reconcile_site(
        conn, order["site"], records, "manual", code, lift_passes=True,
    )
    report = get_report(conn, code)
    report["manual_rejudgement"] = {
        "tray_size": len(records),
        "rejudged": len(reconcile["verdicts"]),
        "passed": [v["dossier"] for v in reconcile["passed"]],
        "waiting": reconcile["waiting"],
    }
    return report


# ---------------------------------------------------------------------------
# 查询报告（借单接口：借走哪几枚、哪些拓片得等、为何这么选）
# ---------------------------------------------------------------------------

def get_order(conn, code: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM loan_orders WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, f"借单 {code} 不存在")
    return dict(row)


def _hold_view(h: dict[str, Any]) -> dict[str, Any]:
    return {
        "dossier": h["dossier"],
        "code": h["dossier"],
        "loan_code": h["loan_code"],
        "reason": h["reason"],
        "required_group": h["required_group"],
        "predicted_group": h["predicted_group"],
        "confidence": float(h["confidence"]),
        "threshold": float(h["threshold"]),
        "tray_size": h["tray_size"],
        "tray_digest": h["tray_digest"],
        "created_at": h["created_at"],
        "lifted_at": h["lifted_at"],
        "lift_reason": h["lift_reason"],
        "signing_suspended": h["lifted_at"] is None,
    }


def get_report(conn, code: str) -> dict[str, Any]:
    order = get_order(conn, code)
    items = []
    for r in conn.execute(
        "SELECT * FROM loan_items WHERE loan_code=%s ORDER BY rank, ref", (code,),
    ).fetchall():
        item = dict(r)
        item["value"] = float(item["exhibition_value"])
        items.append(item)
    holds = [dict(r) for r in conn.execute(
        "SELECT h.*, d.original AS original, d.state AS dossier_state "
        "FROM signing_holds h JOIN rubbing_dossiers d ON d.code=h.dossier "
        "WHERE d.site=%s ORDER BY h.created_at, h.dossier", (order["site"],),
    ).fetchall()]
    rejudgements = [dict(r) for r in conn.execute(
        "SELECT * FROM loan_rejudgements WHERE loan_code=%s ORDER BY id", (code,),
    ).fetchall()]
    records = in_museum_records(conn, order["site"])
    retained_counts = {g: 0 for g in GROUP_ORDER}
    for r in records:
        retained_counts[r["mark_group"]] += 1

    active_holds = [_hold_view(h) for h in holds if h["lifted_at"] is None]
    borrowed = [i["ref"] for i in items if i["returned_at"] is None]
    returned = [i["ref"] for i in items if i["returned_at"] is not None]
    selection = order.get("selection") or {}
    explanation = [order["rationale"]] if order.get("rationale") else []
    for item in selection.get("selected", []):
        explanation.append(f"{item['ref']}：{item.get('selection_reason', '')}")
    for hold in active_holds:
        explanation.append(
            f"拓片 {hold['dossier']} 暂等联签：{hold['reason']}"
            + (f"（触发借单 {hold['loan_code']}）" if hold["loan_code"] else "")
        )

    report = {
        "code": order["code"],
        "loan_code": order["code"],
        "order": order,
        "loan": order,
        "loan_order": order,
        "site": order["site"],
        "borrower": order["borrower"],
        "requested_count": order["requested_count"],
        "status": order["status"],
        "rationale": order["rationale"],
        "why": order["rationale"],
        "selection": selection,
        "explanation": explanation,
        "items": items,
        "candidates": selection.get("candidates", [
            {"ref": i["ref"], "mark_group": i["mark_group"],
             "exhibition_value": float(i["exhibition_value"]), "selected": True}
            for i in items]),
        "selected": selection.get("selected", [
            {"ref": i["ref"], "mark_group": i["mark_group"],
             "exhibition_value": float(i["exhibition_value"]), "rank": i["rank"]}
            for i in items]),
        "borrowed_refs": borrowed,
        "borrowed": borrowed,
        "lent_refs": borrowed,
        "returned_refs": returned,
        "retained_counts": retained_counts,
        "retained": retained_counts,
        "min_retained_per_group": MIN_RETAINED_PER_GROUP,
        "waiting_rubbings": active_holds,
        "suspended_rubbings": active_holds,
        "holds": [_hold_view(h) for h in holds],
        "rejudgements": rejudgements,
    }
    return report


def list_orders(conn, site: str | None = None, status: str | None = None) -> dict[str, Any]:
    clauses, params = [], []
    if site:
        clauses.append("site=%s")
        params.append(site)
    if status:
        clauses.append("status=%s")
        params.append(status)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = [dict(r) for r in conn.execute(
        f"SELECT * FROM loan_orders{where} ORDER BY created_at DESC, code", params,
    ).fetchall()]
    for row in rows:
        counts = conn.execute(
            "SELECT count(*) AS total, count(*) FILTER (WHERE returned_at IS NULL) AS active "
            "FROM loan_items WHERE loan_code=%s", (row["code"],),
        ).fetchone()
        row["item_count"] = counts["total"]
        row["active_count"] = counts["active"]
        row["borrowed_refs"] = [
            r["ref"] for r in conn.execute(
                "SELECT ref FROM loan_items WHERE loan_code=%s AND returned_at IS NULL ORDER BY rank",
                (row["code"],),
            ).fetchall()
        ]
    return {"orders": rows, "loan_orders": rows, "items": rows}


def list_holds(conn, site: str | None = None, active_only: bool = True) -> dict[str, Any]:
    clauses, params = [], []
    if site:
        clauses.append("d.site=%s")
        params.append(site)
    if active_only:
        clauses.append("h.lifted_at IS NULL")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        "SELECT h.*, d.original AS original, d.site AS site, d.state AS dossier_state "
        f"FROM signing_holds h JOIN rubbing_dossiers d ON d.code=h.dossier{where} "
        "ORDER BY h.created_at DESC, h.dossier", params,
    ).fetchall()
    holds = [_hold_view(dict(r)) for r in rows]
    for h, raw in zip(holds, rows):
        h["original"] = raw["original"]
        h["site"] = raw["site"]
        h["dossier_state"] = raw["dossier_state"]
    return {"holds": holds, "signing_holds": holds, "waiting_rubbings": holds}


def list_rubbings(conn, site: str | None = None, waiting: bool | None = None) -> dict[str, Any]:
    clauses, params = [], []
    if site:
        clauses.append("d.site=%s")
        params.append(site)
    if waiting is True:
        clauses.append("h.dossier IS NOT NULL")
    elif waiting is False:
        clauses.append("h.dossier IS NULL")
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = conn.execute(
        "SELECT d.*, h.reason AS hold_reason, h.loan_code AS hold_loan_code, "
        "h.confidence AS hold_confidence, h.predicted_group AS hold_predicted_group, "
        "h.lifted_at AS hold_lifted_at "
        "FROM rubbing_dossiers d LEFT JOIN signing_holds h "
        "ON h.dossier=d.code AND h.lifted_at IS NULL"
        f"{where} ORDER BY d.code", params,
    ).fetchall()
    rubbings = []
    for r in rows:
        item = dict(r)
        item["signing_suspended"] = item.get("hold_reason") is not None
        rubbings.append(item)
    return {"rubbings": rubbings, "dossiers": rubbings}
