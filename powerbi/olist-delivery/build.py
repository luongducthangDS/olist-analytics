"""Build the self-contained Olist PBIP from the repository's delivered-order SQL model."""
import argparse
import csv
import io
import json
import uuid
import zlib
from base64 import b64encode
from pathlib import Path

from snapshot import DELAY, MIN_RATE, MIN_ROUTE, RANK_LIMIT, ROOT, snapshot


HERE = Path(__file__).resolve().parent
NAME, FACT = "OlistDelivery", "Giao hàng"
TIME, ROUTE, DELAYS, QA = "Thời gian", "Tuyến vận tải", "Độ trễ", "Đối soát SQL"
REPORT = HERE / f"{NAME}.Report"
MODEL = HERE / f"{NAME}.SemanticModel"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
THEME = "Fluent2-CY26SU10"

CORE = {
    "Đơn đã giao": ("SUM ( 'Giao hàng'[Orders] ) + 0", "#,0"),
    "Đơn giao trễ": ("SUM ( 'Giao hàng'[Late] ) + 0", "#,0"),
    "Đơn có đánh giá": ("SUM ( 'Giao hàng'[Reviewed] ) + 0", "#,0"),
    "Đơn 1–2 sao": ("SUM ( 'Giao hàng'[Low] ) + 0", "#,0"),
    "Tỷ lệ giao trễ": ("DIVIDE ( [Đơn giao trễ], [Đơn đã giao] )", "0.0%"),
    "Điểm đánh giá TB": ("DIVIDE ( SUM ( 'Giao hàng'[ReviewSum] ), [Đơn có đánh giá] )", "0.00"),
    "Tỷ lệ 1–2 sao": (f"IF ( [Đơn có đánh giá] >= {MIN_RATE}, DIVIDE ( [Đơn 1–2 sao], [Đơn có đánh giá] ) )", "0.0%"),
    "Tỷ lệ trễ đủ mẫu": (f"IF ( [Đơn đã giao] >= {MIN_RATE}, [Tỷ lệ giao trễ] )", "0.0%"),
    "Tỷ lệ trễ toàn mạng": ("CALCULATE ( [Tỷ lệ giao trễ], REMOVEFILTERS ( 'Tuyến vận tải' ) )", "0.0%"),
    "Đơn trễ vượt nền": ("IF ( [Đơn đã giao] > 0, [Đơn giao trễ] - [Đơn đã giao] * [Tỷ lệ trễ toàn mạng] )", "#,0.0"),
    "Tuyến thuộc top": (
        f"""VAR ThisRoute = SELECTEDVALUE ( 'Tuyến vận tải'[Tuyến] )
VAR Candidates =
    FILTER ( ALLSELECTED ( 'Tuyến vận tải'[Tuyến] ),
        CALCULATE ( [Đơn đã giao] ) >= {MIN_ROUTE} && CALCULATE ( [Đơn trễ vượt nền] ) > 0 )
VAR Ranked = TOPN ( {RANK_LIMIT}, Candidates, [Đơn trễ vượt nền], DESC, 'Tuyến vận tải'[Tuyến], ASC )
RETURN IF ( NOT ISBLANK ( ThisRoute ) && CONTAINS ( Ranked, 'Tuyến vận tải'[Tuyến], ThisRoute ), 1 )""", "0"),
}
for caption, measure in {
    "Top · Số đơn": "Đơn đã giao", "Top · Đơn trễ": "Đơn giao trễ", "Top · Tỷ lệ trễ": "Tỷ lệ giao trễ",
    "Top · Đơn vượt nền": "Đơn trễ vượt nền",
}.items():
    CORE[caption] = (f"IF ( [Tuyến thuộc top] = 1, [{measure}] )", CORE[measure][1])

CHECK_FIELDS = [
    ("Đơn", "Đơn đã giao", "orders"), ("Trễ", "Đơn giao trễ", "late"),
    ("Có đánh giá", "Đơn có đánh giá", "reviewed"), ("1–2 sao", "Đơn 1–2 sao", "low"),
    ("Tỷ lệ trễ", "Tỷ lệ giao trễ", "late_rate"), ("Điểm TB", "Điểm đánh giá TB", "average_review"),
    ("Tỷ lệ thấp", "Tỷ lệ 1–2 sao", "low_rate"), ("Nền", "Tỷ lệ trễ toàn mạng", "baseline"),
    ("Vượt nền", "Đơn trễ vượt nền", "excess"),
]


def case_measure(measure):
    return f"""VAR Y = SELECTEDVALUE ( '{QA}'[CheckYear], 0 )
VAR M = SELECTEDVALUE ( '{QA}'[CheckMonth], 0 )
VAR R = SELECTEDVALUE ( '{QA}'[CheckRegion] )
VAR T = SELECTEDVALUE ( '{QA}'[CheckRoute] )
VAR D = SELECTEDVALUE ( '{QA}'[CheckDelay], -1 )
RETURN IF ( HASONEVALUE ( '{QA}'[Kịch bản] ),
    CALCULATE ( [{measure}],
        FILTER ( ALL ( '{TIME}' ), ( Y = 0 || '{TIME}'[Năm] = Y ) && ( M = 0 || '{TIME}'[MonthKey] = M ) ),
        FILTER ( ALL ( '{ROUTE}' ), ( ISBLANK ( R ) || '{ROUTE}'[Vùng nhận] = R ) && ( ISBLANK ( T ) || '{ROUTE}'[Tuyến] = T ) ),
        FILTER ( ALL ( '{DELAYS}' ), D = -1 || '{DELAYS}'[DelayKey] = D ) ) )"""


def qa_measures():
    measures = {f"{label} DAX": (case_measure(measure), CORE[measure][1])
                for label, measure, _ in CHECK_FIELDS}
    compares = [
        f"VAR Expected{i} = SELECTEDVALUE ( '{QA}'[{label} SQL] )\n"
        f"VAR Actual{i} = [{label} DAX]\n"
        f"VAR Match{i} = IF ( ISBLANK ( Expected{i} ), ISBLANK ( Actual{i} ),\n"
        f"    NOT ISBLANK ( Actual{i} ) && ABS ( Expected{i} - Actual{i} ) < 0.0000001 )"
        for i, (label, _, _) in enumerate(CHECK_FIELDS)
    ]
    conjunction = " && ".join(f"Match{i}" for i in range(len(compares)))
    measures["Kết quả QA"] = ("\n".join(compares) +
        f'\nRETURN IF ( HASONEVALUE ( \'{QA}\'[Kịch bản] ), IF ( {conjunction}, "Khớp", "Lệch" ) )', None)
    return measures


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8", newline="\n")


def write_json(path, value, schema=None):
    if schema:
        value = {"$schema": f"{SCHEMA}/{schema}/schema.json", **value}
    put(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def quoted(name):
    return "'" + name.replace("'", "''") + "'"


def tag(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "olist-delivery/" + "/".join(parts)))


def table_text(name, columns, rows, orders=None):
    orders = orders or {}
    raw = io.StringIO(newline="")
    csv.writer(raw, lineterminator="\n").writerows(rows)
    compress = zlib.compressobj(wbits=-15)
    blob = b64encode(compress.compress(raw.getvalue().encode()) + compress.flush()).decode()
    power_type = {"int64": "Int64.Type", "double": "type number", "string": "type text"}
    types = ", ".join(f'{{"{col}", {power_type[dtype]}}}' for col, dtype in columns)
    names = ", ".join(json.dumps(col, ensure_ascii=False) for col, _ in columns)
    text = [f"table {quoted(name)}", f"\tlineageTag: {tag(name)}", ""]
    if name == FACT:
        for measure, (formula, format_string) in {**CORE, **qa_measures()}.items():
            bits = formula.splitlines()
            decl = f"\tmeasure {quoted(measure)} ="
            text.extend([decl, *(f"\t\t\t{line}" for line in bits)] if len(bits) > 1 else [f"{decl} {formula}"])
            if format_string:
                text.append(f"\t\tformatString: {format_string}")
            text.extend([f"\t\tlineageTag: {tag('measure', measure)}", ""])
    for col, dtype in columns:
        text.extend([f"\tcolumn {quoted(col)}", f"\t\tdataType: {dtype}"])
        if name == FACT or col.endswith("Key") or col.startswith("Check"):
            text.append("\t\tisHidden")
        if col in orders:
            text.append(f"\t\tsortByColumn: {quoted(orders[col])}")
        if name == QA and col.endswith(" SQL"):
            label = col.removesuffix(" SQL")
            measure = next(m for k, m, _ in CHECK_FIELDS if k == label)
            text.append(f"\t\tformatString: {CORE[measure][1]}")
        text.extend(["\t\tsummarizeBy: none", f"\t\tsourceColumn: {col}", f"\t\tlineageTag: {tag(name, col)}", ""])
    text.extend([f"\tpartition {quoted(name)} = m", "\t\tmode: import", "\t\tsource =", "\t\t\t\tlet",
        f'\t\t\t\t    Blob = Binary.Decompress(Binary.FromText("{blob}", BinaryEncoding.Base64), Compression.Deflate),',
        f"\t\t\t\t    Columns = {{{names}}},",
        '\t\t\t\t    Rows = Csv.Document(Blob, [Delimiter=",", Columns=Columns, Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
        '\t\t\t\t    Nulls = Table.ReplaceValue(Rows, "", null, Replacer.ReplaceValue, Columns),',
        f'\t\t\t\t    Typed = Table.TransformColumnTypes(Nulls, {{{types}}}, "en-US")',
        "\t\t\t\tin Typed", "", "\tannotation PBI_ResultType = Table", ""])
    return "\n".join(text)


def emit_model(stats, fact, months, routes):
    checks = [(c["id"], c["scenario"], c["check_year"], c["check_month"], c["check_region"], c["check_route"],
               c["check_delay"], *(c[metric] for _, _, metric in CHECK_FIELDS)) for c in stats["qa_cases"]]
    ints, string = "int64", "string"
    attributes = [("CaseKey", ints), ("Kịch bản", string), ("CheckYear", ints), ("CheckMonth", ints),
                  ("CheckRegion", string), ("CheckRoute", string), ("CheckDelay", ints)]
    expected = [(f"{label} SQL", ints if i < 4 else "double") for i, (label, _, _) in enumerate(CHECK_FIELDS)]
    tables = {
        FACT: ([("MonthKey", ints), ("Route", string), ("DelayKey", ints),
                *((name, ints) for name in ("Orders", "Late", "Reviewed", "Low", "ReviewSum"))], fact, {}),
        TIME: ([("MonthKey", ints), ("Tháng mua", string), ("Năm", ints)], months, {"Tháng mua": "MonthKey"}),
        ROUTE: ([("Tuyến", string), ("Bang bán", string), ("Bang nhận", string), ("Vùng nhận", string)], routes, {}),
        DELAYS: ([("DelayKey", ints), ("Nhóm độ trễ", string)], DELAY, {"Nhóm độ trễ": "DelayKey"}),
        QA: (attributes + expected, checks, {"Kịch bản": "CaseKey"}),
    }
    write_json(MODEL / "definition.pbism", {"version": "4.0", "settings": {}}, "item/semanticModel/definitionProperties/1.0.0")
    d = MODEL / "definition"
    put(d / "database.tmdl", "database\n\tcompatibilityLevel: 1606\n")
    refs = "".join(f"ref table {quoted(table)}\n" for table in tables)
    put(d / "model.tmdl", "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
        "\tsourceQueryCulture: en-US\n\nannotation __PBI_TimeIntelligenceEnabled = 0\n\n" + refs)
    pairs = [("MonthKey", TIME, "MonthKey"), ("Route", ROUTE, "Tuyến"), ("DelayKey", DELAYS, "DelayKey")]
    put(d / "relationships.tmdl", "\n".join(f"relationship {tag('rel', key)}\n"
        f"\tfromColumn: {quoted(FACT)}.{quoted(key)}\n\ttoColumn: {quoted(dim)}.{quoted(target)}\n"
        for key, dim, target in pairs))
    for name, (columns, rows, order) in tables.items():
        put(d / "tables" / f"{name}.tmdl", table_text(name, columns, rows, order))


def literal(value):
    return {"expr": {"Literal": {"Value": value}}}


def string(value):
    return literal(quoted(value))


def field(table, column):
    return {"Measure" if table == FACT else "Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}}


def visual(name, kind, box, roles, title=None, sort=None, descending=False, objects=None):
    x, y, w, h = box
    query = {"queryState": {}}
    for role, fields in roles.items():
        projections = []
        for ref in fields:
            property = next(iter(ref.values()))
            entity, column = property["Expression"]["SourceRef"]["Entity"], property["Property"]
            projection = {"field": ref, "queryRef": f"{entity}.{column}", "nativeQueryRef": column}
            if role == "Category" or kind == "slicer":
                projection["active"] = True
            projections.append(projection)
        query["queryState"][role] = {"projections": projections}
    if sort:
        query["sortDefinition"] = {"sort": [{"field": sort, "direction": "Descending" if descending else "Ascending"}]}
    node = {"visualType": kind, "query": query, "drillFilterOtherVisuals": True}
    if title:
        node["visualContainerObjects"] = {
            "title": [{"properties": {"show": literal("true"), "text": string(title)}}],
            "subTitle": [{"properties": {"show": literal("false")}}],
        }
    if objects:
        node["objects"] = objects
    return {"name": name, "position": {"x": x, "y": y, "width": w, "height": h}, "visual": node}


def text_box(name, box, *paragraphs):
    x, y, w, h = box
    paragraphs = [{"textRuns": [{"value": text, "textStyle": {"fontSize": f"{size}pt", "fontWeight": weight,
                    "fontFamily": "Segoe UI", "color": "#18324B"}}]} for text, size, weight in paragraphs]
    return {"name": name, "position": {"x": x, "y": y, "width": w, "height": h},
            "visual": {"visualType": "textbox", "objects": {"general": [{"properties": {"paragraphs": paragraphs}}]}}}


def layout():
    def m(name):
        return field(FACT, name)

    year, month = field(TIME, "Năm"), field(TIME, "Tháng mua")
    region, route = field(ROUTE, "Vùng nhận"), field(ROUTE, "Tuyến")
    band = field(DELAYS, "Nhóm độ trễ")
    order, late, rate, avg, reviewed, low, low_rate = (m(name) for name in [
        "Đơn đã giao", "Đơn giao trễ", "Tỷ lệ giao trễ", "Điểm đánh giá TB", "Đơn có đánh giá", "Đơn 1–2 sao", "Tỷ lệ 1–2 sao"])
    top_excess = m("Top · Đơn vượt nền")
    dropdown = {"data": [{"properties": {"mode": string("Dropdown")}}]}
    unit = {"value": [{"properties": {"labelDisplayUnits": literal("1D")}, "selector": {"id": "default"}}]}
    straight = {"lineStyles": [{"properties": {"lineChartType": string("straight")}}]}
    compact = {"grid": [{"properties": {"rowPadding": literal("1D")}}]}

    def heading(title, subtitle):
        return text_box("heading", (24, 16, 1232, 76), (title, 24, "bold"), (subtitle, 11, "normal"))

    def notes(*lines):
        return text_box("notes", (24, 646, 1232, 90), *((line, 11, "bold" if i == 0 else "normal") for i, line in enumerate(lines)))

    def filters():
        return [visual(name, "slicer", (x, 105, 222, 64), {"Values": [column]}, objects=dropdown)
                for name, x, column in [("filter_year", 24, year), ("filter_month", 265, month), ("filter_region", 506, region)]]

    def cards(*measures, height=104):
        return visual("cards", "cardVisual", (24, 181, 1232, height), {"Data": measures}, objects=unit)

    overall = [
        heading("Tổng quan giao hàng", "Olist · Theo dõi khối lượng và tỷ lệ trễ theo tháng mua và vùng nhận hàng."),
        *filters(), cards(order, late, rate, avg),
        visual("monthly_volume", "clusteredColumnChart", (24, 301, 605, 329),
               {"Category": [month], "Y": [order, late]}, "Số đơn đã giao và số đơn trễ theo tháng", month),
        visual("monthly_late", "lineChart", (645, 301, 611, 329),
               {"Category": [month], "Y": [m("Tỷ lệ trễ đủ mẫu")], "Tooltips": [order, late]},
               "Tỷ lệ trễ theo tháng mua", month, objects=straight),
        notes("Dùng cả số đơn trễ và tỷ lệ để nhận diện tháng cần tăng năng lực.",
              "Mỗi đơn đã giao chỉ tính một lần. Trễ khi ngày giao thực tế sau ngày cam kết. Biểu đồ tỷ lệ ẩn nhóm dưới 30 đơn."),
    ]
    delivery_routes = [
        heading("Ưu tiên tuyến vận tải", "Xếp hạng nơi đóng góp nhiều đơn trễ vượt mức của mạng lưới trong cùng thời kỳ."),
        *filters(), cards(order, late, rate, m("Tỷ lệ trễ toàn mạng"), height=87),
        visual("route_rank", "clusteredBarChart", (24, 281, 535, 351), {"Category": [route], "Y": [top_excess]},
               "Top 10 tuyến theo số đơn trễ vượt nền", top_excess, descending=True),
        visual("route_detail", "tableEx", (575, 281, 681, 351),
               {"Values": [route, m("Top · Số đơn"), m("Top · Đơn trễ"), m("Top · Tỷ lệ trễ"), top_excess]},
               "Số đơn, tỷ lệ trễ và mức vượt nền", top_excess, descending=True, objects=compact),
        notes("Ưu tiên tuyến có ít nhất 100 đơn và mức vượt nền dương.",
              "Vượt nền = đơn trễ thực tế − số đơn × tỷ lệ trễ toàn mạng. Nền giữ thời gian, bỏ bộ lọc tuyến và vùng nhận.",
              "Tuyến là bang người bán của mặt hàng có giá cao nhất → bang nhận, dùng để ưu tiên điều tra vận hành."),
    ]
    reviews = [
        heading("Trải nghiệm khách hàng", "So sánh tỷ lệ đánh giá thấp giữa các nhóm độ trễ giao hàng."),
        *filters(), cards(reviewed, low, avg, low_rate),
        visual("negative_by_delay", "clusteredBarChart", (24, 301, 535, 329),
               {"Category": [band], "Y": [low_rate], "Tooltips": [reviewed, low]}, "Tỷ lệ 1–2 sao theo số ngày trễ", band),
        visual("review_detail", "tableEx", (575, 301, 681, 329),
               {"Values": [band, reviewed, low, low_rate, avg]}, "Số đánh giá và tỷ lệ phản hồi thấp", band),
        notes("Mẫu số là số đơn đã có đánh giá. Dùng đánh giá mới nhất của mỗi đơn.",
              "Ẩn tỷ lệ 1–2 sao nếu nhóm dưới 30 đánh giá. Chênh lệch phản ánh liên hệ quan sát trong dữ liệu."),
    ]
    scenario = field(QA, "Kịch bản")
    columns = [scenario, field(QA, "Đơn SQL"), m("Đơn DAX"), field(QA, "Trễ SQL"), m("Trễ DAX"),
               field(QA, "Tỷ lệ thấp SQL"), m("Tỷ lệ thấp DAX"), m("Kết quả QA")]
    audit = [
        heading("Đối soát SQL và DAX", "12 kịch bản từ dữ liệu cấp đơn đến thước đo mô hình Power BI."),
        text_box("audit_scope", (24, 108, 1232, 66), ("Kiểm tra bộ lọc và mẫu số", 15, "bold"),
                 ("SQL tính ở cấp đơn. DAX tính lại từ fact tổng hợp, gồm các case năm, tuyến, nhóm trễ, mẫu nhỏ và nhóm rỗng.", 11, "normal")),
        visual("check_table", "tableEx", (24, 177, 1232, 458), {"Values": columns},
               "Số đơn, số đơn trễ, tỷ lệ 1–2 sao và kết quả kiểm tra", scenario),
        notes("Kết quả QA tổng hợp chín chỉ số cho mỗi kịch bản.",
              "Bao gồm điểm trung bình, tỷ lệ trễ toàn mạng và đơn trễ vượt nền. Dùng truy vấn kiểm tra để xem đủ từng cột."),
    ]
    return [("delivery_overview", "Tổng quan giao hàng", overall), ("route_priority", "Ưu tiên tuyến vận tải", delivery_routes),
            ("customer_reviews", "Trải nghiệm khách hàng", reviews), ("data_validation", "Đối soát SQL và DAX", audit)]


def emit_report():
    theme = "OlistDelivery.json"
    put(REPORT / "StaticResources" / "RegisteredResources" / theme,
        json.dumps({"name": "Olist delivery", "dataColors": ["#275D9F", "#BA5637", "#267C78", "#78639D"],
                    "background": "#FFFFFF", "foreground": "#18324B", "tableAccent": "#275D9F"}, indent=2) + "\n")
    write_json(REPORT / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}},
               "item/report/definitionProperties/2.0.0")
    root = REPORT / "definition"
    write_json(root / "version.json", {"version": "2.0.0"}, "item/report/definition/versionMetadata/1.0.0")
    versions = {"visual": "2.14.0", "report": "3.4.0", "page": "2.3.1"}
    shared, registered = "SharedResources", "RegisteredResources"
    write_json(root / "report.json", {
        "themeCollection": {"baseTheme": {"name": THEME, "reportVersionAtImport": versions, "type": shared},
                            "customTheme": {"name": theme, "reportVersionAtImport": versions, "type": registered}},
        "resourcePackages": [
            {"name": shared, "type": shared, "items": [{"name": THEME, "path": f"BaseThemes/{THEME}.json", "type": "BaseTheme"}]},
            {"name": registered, "type": registered, "items": [{"name": theme, "path": theme, "type": "CustomTheme"}]}],
        "settings": {"useEnhancedTooltips": True, "exportDataMode": "AllowSummarized"},
    }, "item/report/definition/report/3.3.0")
    pages = layout()
    write_json(root / "pages" / "pages.json", {"pageOrder": [row[0] for row in pages], "activePageName": pages[0][0]},
               "item/report/definition/pagesMetadata/1.1.0")
    for key, name, visuals in pages:
        path = root / "pages" / key
        write_json(path / "page.json", {"name": key, "displayName": name, "displayOption": "FitToPage", "height": 760, "width": 1280,
            "objects": {"background": [{"properties": {"color": {"solid": {"color": string("#EEF3F8")}}}}]}},
            "item/report/definition/page/2.1.0")
        for i, node in enumerate(visuals):
            node["position"].update({"z": i, "tabOrder": i})
            write_json(path / "visuals" / node["name"] / "visual.json", node, "item/report/definition/visualContainer/2.13.0")
    write_json(HERE / f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
               "settings": {"enableAutoRecovery": True}}, "pbip/pbipProperties/1.0.0")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT, help="Repository containing data/raw with the Olist CSVs")
    args = parser.parse_args()
    stats, fact, months, routes = snapshot(args.source_root.resolve())
    emit_model(stats, fact, months, routes)
    emit_report()
    write_json(HERE / "validation.json", stats)
    print(f"{stats['qa_cases'][0]['orders']:,} delivered orders, {len(fact):,} aggregate rows, {len(stats['qa_cases'])} QA scenarios")


if __name__ == "__main__":
    main()
