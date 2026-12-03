"""Aggregate the order-grain SQL model and establish independent DAX test expectations."""
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DELAY = [(0, "Đúng hạn / sớm"), (1, "Trễ 1–3 ngày"), (2, "Trễ 4–7 ngày"), (3, "Trễ từ 8 ngày")]
MIN_RATE = 30
MIN_ROUTE = 100
RANK_LIMIT = 10
CASES = [
    (1, "Toàn danh mục", 0, 0, "", "", -1),
    (2, "Năm 2017", 2017, 0, "", "", -1),
    (3, "Năm 2018", 2018, 0, "", "", -1),
    (4, "Tháng 03/2018", 0, 201803, "", "", -1),
    (5, "Vùng Nordeste", 0, 0, "Nordeste", "", -1),
    (6, "Tuyến SP → RJ", 0, 0, "", "SP → RJ", -1),
    (7, "2018 · tuyến SP → RJ", 2018, 0, "", "SP → RJ", -1),
    (8, "Đúng hạn / sớm", 0, 0, "", "", 0),
    (9, "Trễ từ 8 ngày", 0, 0, "", "", 3),
    (10, "2018 · Nordeste · trễ 1–3 ngày", 2018, 0, "Nordeste", "", 1),
    (11, "Năm 2016 · trễ từ 8 ngày", 2016, 0, "", "", 3),
    (12, "2017 và tháng 03/2018", 2017, 201803, "", "", -1),
]

METRICS = """
    count(*) as orders,
    count(*) filter (where is_late) as late,
    count(review_score) as reviewed,
    count(*) filter (where review_score between 1 and 2) as low,
    coalesce(sum(review_score), 0)::bigint as review_sum
"""


def model(db, source_root):
    db.execute("SET file_search_path = ?", [str(source_root)])
    for name in ("00_model.sql", "10_powerbi_export.sql"):
        db.execute((ROOT / "sql" / name).read_text(encoding="utf-8"))
    db.execute("""
        create table DashboardOrders as
        select order_id, p.purchase_month, year(p.purchase_month) as year,
               year(p.purchase_month) * 100 + month(p.purchase_month) as month_key,
               p.seller_state || ' → ' || p.customer_state as route,
               p.seller_state, p.customer_state, s.region,
               case when p.days_late <= 0 then 0 when p.days_late <= 3 then 1
                    when p.days_late <= 7 then 2 else 3 end as delay_key,
               p.is_late, p.review_score
        from pbi_fact_orders p join pbi_dim_state s on p.customer_state = s.state
    """)
    assert db.execute("select count(*), count(distinct order_id) from DashboardOrders").fetchone() == (96470, 96470)
    bad = db.execute("""
        select count(*) from DashboardOrders
        where route is null or region is null or is_late is null
           or is_late <> (delay_key > 0) or review_score not between 1 and 5
    """).fetchone()[0]
    assert not bad, bad


def read_cases(db):
    db.execute("""
        create table Cases (id int, scenario varchar, check_year int, check_month int,
                            check_region varchar, check_route varchar, check_delay int)
    """)
    db.executemany("insert into Cases values (?, ?, ?, ?, ?, ?, ?)", CASES)
    same_time_and_delay = """
        (c.check_year = 0 or d.year = c.check_year)
        and (c.check_month = 0 or d.month_key = c.check_month)
        and (c.check_delay = -1 or d.delay_key = c.check_delay)
    """
    result = db.sql(f"""
        select c.*, q.orders, q.late, q.reviewed, q.low, q.review_sum,
               q.late::double / nullif(q.orders, 0) as late_rate,
               q.review_sum::double / nullif(q.reviewed, 0) as average_review,
               case when q.reviewed >= {MIN_RATE} then q.low::double / q.reviewed end as low_rate,
               b.late_rate as baseline,
               case when q.orders > 0 then q.late - q.orders * b.late_rate end as excess
        from Cases c
        cross join lateral (
            select {METRICS} from DashboardOrders d
            where {same_time_and_delay}
              and (c.check_region = '' or d.region = c.check_region)
              and (c.check_route = '' or d.route = c.check_route)
        ) q
        cross join lateral (
            select avg(d.is_late::int) as late_rate from DashboardOrders d where {same_time_and_delay}
        ) b
        order by c.id
    """)
    keys = result.columns
    return [dict(zip(keys, row, strict=True)) for row in result.fetchall()]


def route_top(db, year=0, region=""):
    result = db.execute(f"""
        with scope as (select * from DashboardOrders where ? = 0 or year = ?),
        baseline as (select avg(is_late::int) as rate from scope),
        routes as (
            select route, count(*) as orders, count(*) filter (where is_late) as late
            from scope
            where ? = '' or region = ?
            group by route having count(*) >= {MIN_ROUTE}
        )
        select route, orders, late, late::double / orders as late_rate, rate as baseline,
               late - orders * rate as excess from routes cross join baseline
        where excess > 0 order by excess desc, route limit {RANK_LIMIT}
    """, [year, year, region, region])
    columns = [item[0] for item in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]


def snapshot(source_root):
    with duckdb.connect() as db:
        model(db, source_root)
        checks = read_cases(db)
        assert (checks[0]["orders"], checks[0]["late"], checks[0]["reviewed"]) == (96470, 6534, 95824)
        assert checks[-2]["reviewed"] < MIN_RATE
        assert checks[-1]["orders"] == 0 and checks[-1]["low_rate"] is None
        months = db.sql("""
            select month_key, strftime(purchase_month, '%Y-%m') as label, year
            from DashboardOrders group by all order by month_key
        """).fetchall()
        routes = db.sql("select distinct route, seller_state, customer_state, region from DashboardOrders order by route").fetchall()
        fact = db.sql(f"""
            select month_key, route, delay_key, {METRICS}
            from DashboardOrders group by month_key, route, delay_key order by month_key, route, delay_key
        """).fetchall()
        assert tuple(sum(row[idx] for row in fact) for idx in range(3, 8)) == tuple(
            checks[0][key] for key in ("orders", "late", "reviewed", "low", "review_sum")
        )
        top = {"overall": route_top(db), "2018_nordeste": route_top(db, 2018, "Nordeste")}
        season = db.execute("""
            select count(*) as orders, count(*) filter (where is_late) as late
            from DashboardOrders where month_key in (201711, 201802, 201803)
        """).fetchone()
    return ({"qa_cases": checks, "top_routes": top, "peak_months": {"orders": season[0], "late": season[1]},
             "aggregated_rows": len(fact)}, fact, months, routes)
