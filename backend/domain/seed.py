"""Two mock excavations with different original seals and graphics."""
GROUPS=(("wedge",7,.26,3.0,4),("ring",13,.84,6.3,1),("meander",22,.49,10.0,6))
# 展陈价值基准：环形类与本馆 STAMP-N7 专题最贴合，整体估值略高
VALUE_BASE={"wedge":78.0,"ring":92.0,"meander":85.0}


def seed(conn):
    conn.execute(
        "INSERT INTO excavation_sites(code,site_label,sending_museum,receiving_museum) "
        "VALUES ('SITE-N12','North bank opening','North Bank Depot','Shale Museum'),"
        "('SITE-S22','South ridge trench','South Field Store','Shale Museum') ON CONFLICT DO NOTHING"
    )
    for site,grid,original,seal,label in (("SITE-N12","GRID-C7","STAMP-N7","SEAL-N7","ring"),
                                           ("SITE-S22","GRID-H9","STAMP-S9","SEAL-S9","wedge")):
        conn.execute("INSERT INTO findspots(site,code,grid_label) VALUES (%s,%s,'Square and layer reference') "
                     "ON CONFLICT DO NOTHING",(site,grid))
        conn.execute(
            "INSERT INTO source_imprints(code,site,findspot,source_seal,mark_group) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",(original,site,grid,seal,label),
        )
    for group,strokes,roundness,spacing,forks in GROUPS:
        for i in range(8):
            # 同类内按序拉开展陈价值，保证借单价值排序确定且可核
            value=round(VALUE_BASE[group]+(i-3.5)*2.0+(i % 3)*0.8,2)
            conn.execute(
                "INSERT INTO known_mark_descriptors(ref,site,mark_group,strokes,roundness,spacing_mm,forks,exhibition_value) "
                "VALUES (%s,'SITE-N12',%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (f"REG-{group.upper()}-{i+1}",group,strokes+(i%3-1),roundness+(i%5-2)*.017,
                 spacing+(i*3%7-3)*.11,max(0,forks+(i*5%4-1)),value),
            )
