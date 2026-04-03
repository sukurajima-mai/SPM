"""
数据库层：Schema 初始化、种子数据、所有工具函数的底层实现。
"""
import sqlite3
import json
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "spm.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ─────────────────────────────────────────────
# 初始化
# ─────────────────────────────────────────────

def init_db():
    """建表 + 注入种子数据（幂等）。"""
    if os.path.exists(DB_PATH):
        return

    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS survey_periods (
        id          INTEGER PRIMARY KEY,
        name        TEXT    NOT NULL,
        period_type TEXT    NOT NULL,   -- monthly | bimonthly_first | bimonthly_second
        start_date  TEXT    NOT NULL,
        end_date    TEXT    NOT NULL,
        is_open     INTEGER DEFAULT 1,
        created_at  TEXT    DEFAULT (datetime('now','localtime'))
    );

    CREATE TABLE IF NOT EXISTS enterprises (
        id                   INTEGER PRIMARY KEY,
        name                 TEXT    NOT NULL,
        org_code             TEXT    UNIQUE NOT NULL,
        city                 TEXT    NOT NULL,
        industry             TEXT    NOT NULL,
        contact              TEXT    NOT NULL,
        registered_employees INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS users (
        id            INTEGER PRIMARY KEY,
        username      TEXT    UNIQUE NOT NULL,
        password      TEXT    NOT NULL,
        role          TEXT    NOT NULL,   -- enterprise | city | province
        city          TEXT,
        enterprise_id INTEGER REFERENCES enterprises(id)
    );

    CREATE TABLE IF NOT EXISTS reports (
        id                   INTEGER PRIMARY KEY,
        enterprise_id        INTEGER NOT NULL REFERENCES enterprises(id),
        period_id            INTEGER NOT NULL REFERENCES survey_periods(id),
        employees_on_record  INTEGER NOT NULL,
        employees_current    INTEGER NOT NULL,
        reason_type          TEXT,
        reason               TEXT,
        status               TEXT DEFAULT 'draft',
            -- draft | submitted | city_approved | province_approved | rejected
        city_comment         TEXT,
        province_comment     TEXT,
        submitted_at         TEXT,
        reviewed_at          TEXT
    );

    CREATE TABLE IF NOT EXISTS notifications (
        id             INTEGER PRIMARY KEY,
        title          TEXT NOT NULL,
        content        TEXT NOT NULL,
        publisher_role TEXT NOT NULL,  -- province | city
        publisher_city TEXT,
        published_at   TEXT DEFAULT (datetime('now','localtime')),
        is_deleted     INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        id          INTEGER PRIMARY KEY,
        entity      TEXT,
        entity_id   INTEGER,
        action      TEXT,
        detail      TEXT,
        operator    TEXT,
        operated_at TEXT DEFAULT (datetime('now','localtime'))
    );
    """)

    # ── 调查期 ──────────────────────────────────
    c.executemany(
        "INSERT INTO survey_periods (name, period_type, start_date, end_date, is_open) VALUES (?,?,?,?,?)",
        [
            ("2026年1月上半月调查期", "bimonthly_first",  "2026-01-01", "2026-01-15", 0),
            ("2026年1月下半月调查期", "bimonthly_second", "2026-01-16", "2026-01-31", 0),
            ("2026年3月调查期",       "monthly",          "2026-03-01", "2026-03-25", 1),
        ]
    )

    # ── 企业 ────────────────────────────────────
    c.executemany(
        "INSERT INTO enterprises (name, org_code, city, industry, contact, registered_employees) VALUES (?,?,?,?,?,?)",
        [
            ("云南白药集团股份有限公司",     "YN001000001", "昆明", "医药制造",     "张三", 1200),
            ("云南铜业股份有限公司",         "YN001000002", "昆明", "有色金属冶炼", "李四", 3500),
            ("昆明钢铁控股有限公司",         "YN001000003", "昆明", "黑色金属冶炼", "王五", 2800),
            ("云南省投资控股集团有限公司",   "YN002000001", "曲靖", "综合投资",     "赵六",  450),
            ("曲靖麒麟区农产品开发有限公司", "YN002000002", "曲靖", "农业",         "孙七",  120),
            ("玉溪红塔烟草有限责任公司",     "YN003000001", "玉溪", "烟草制品",     "周八", 5600),
            ("玉溪师范学院",               "YN003000002", "玉溪", "教育",         "吴九",  680),
        ]
    )

    # ── 用户 ────────────────────────────────────
    c.executemany(
        "INSERT INTO users (username, password, role, city, enterprise_id) VALUES (?,?,?,?,?)",
        [
            # 企业账号
            ("ybyao",      "123456", "enterprise", None,   1),
            ("yntongye",   "123456", "enterprise", None,   2),
            ("kmsteel",    "123456", "enterprise", None,   3),
            ("yninvest",   "123456", "enterprise", None,   4),
            ("qjagro",     "123456", "enterprise", None,   5),
            ("yxtobacco",  "123456", "enterprise", None,   6),
            ("yxuni",      "123456", "enterprise", None,   7),
            # 市级账号
            ("km_admin",   "123456", "city",     "昆明", None),
            ("qj_admin",   "123456", "city",     "曲靖", None),
            ("yx_admin",   "123456", "city",     "玉溪", None),
            # 省级账号
            ("yn_province","123456", "province", None,   None),
        ]
    )

    # ── 报表（3月调查期，period_id=3）──────────
    c.executemany(
        """INSERT INTO reports
           (enterprise_id, period_id, employees_on_record, employees_current,
            reason_type, reason, status, city_comment, submitted_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        [
            # 云南白药：已提交，等待市审
            (1, 3, 1200, 1185, "自然减员", "退休人员15名", "submitted",
             None, "2026-03-10 09:30:00"),
            # 云南铜业：已通过市审
            (2, 3, 3500, 3420, "经济性裁员", "订单减少导致裁员80人",
             "city_approved", "数据核实无误，予以通过", "2026-03-08 14:00:00"),
            # 昆明钢铁：草稿（未提交）
            (3, 3, 2800, 2800, None, None, "draft", None, None),
            # 玉溪红塔：已提交，等待市审
            (6, 3, 5600, 5590, "自然减员", "退休10名",
             "submitted", None, "2026-03-12 10:00:00"),
        ]
    )

    # ── 通知 ────────────────────────────────────
    c.executemany(
        "INSERT INTO notifications (title, content, publisher_role, publisher_city) VALUES (?,?,?,?)",
        [
            ("关于2026年3月调查期数据上报的通知",
             "请各企业于2026年3月25日前完成本月就业数据填报，逾期将无法提交。省人社厅",
             "province", None),
            ("昆明市数据上报提醒",
             "请昆明市辖区内企业尽快完成数据填报，截止日期3月25日，如有疑问请联系市局。",
             "city", "昆明"),
        ]
    )

    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 认证
# ─────────────────────────────────────────────

def login(username: str, password: str) -> dict | None:
    conn = get_conn()
    row = conn.execute(
        "SELECT u.*, e.name AS enterprise_name, e.city AS enterprise_city "
        "FROM users u LEFT JOIN enterprises e ON u.enterprise_id = e.id "
        "WHERE u.username=? AND u.password=?",
        (username, password)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# ─────────────────────────────────────────────
# 企业端工具
# ─────────────────────────────────────────────

def tool_view_survey_periods() -> str:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM survey_periods ORDER BY id"
    ).fetchall()
    conn.close()
    result = [dict(r) for r in rows]
    for r in result:
        r["is_open"] = bool(r["is_open"])
    return json.dumps(result, ensure_ascii=False)


def tool_view_my_reports(enterprise_id: int) -> str:
    conn = get_conn()
    rows = conn.execute(
        """SELECT r.*, sp.name AS period_name, e.name AS enterprise_name
           FROM reports r
           JOIN survey_periods sp ON r.period_id = sp.id
           JOIN enterprises e ON r.enterprise_id = e.id
           WHERE r.enterprise_id = ?
           ORDER BY r.id DESC""",
        (enterprise_id,)
    ).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False)


def tool_submit_report(
    enterprise_id: int,
    period_id: int,
    employees_current: int,
    reason_type: str | None,
    reason: str | None,
    username: str,
) -> str:
    conn = get_conn()

    # 检查调查期是否开放
    period = conn.execute(
        "SELECT * FROM survey_periods WHERE id=?", (period_id,)
    ).fetchone()
    if not period:
        conn.close()
        return json.dumps({"success": False, "message": "调查期不存在"}, ensure_ascii=False)
    if not period["is_open"]:
        conn.close()
        return json.dumps({"success": False, "message": "该调查期已截止，不允许提交"}, ensure_ascii=False)

    # 获取建档期就业人数
    enterprise = conn.execute(
        "SELECT * FROM enterprises WHERE id=?", (enterprise_id,)
    ).fetchone()
    employees_on_record = enterprise["registered_employees"]

    # 条件校验：调查期 < 建档期时，reason_type 和 reason 必填
    if employees_current < employees_on_record:
        if not reason_type or not reason:
            conn.close()
            return json.dumps({
                "success": False,
                "message": f"调查期就业人数({employees_current})少于建档期({employees_on_record})，"
                           "就业减少类型和原因为必填项"
            }, ensure_ascii=False)

    existing = conn.execute(
        "SELECT id, status FROM reports WHERE enterprise_id=? AND period_id=?",
        (enterprise_id, period_id)
    ).fetchone()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if existing:
        if existing["status"] not in ("draft", "rejected"):
            conn.close()
            return json.dumps({
                "success": False,
                "message": f"该报表当前状态为【{existing['status']}】，不可重复提交"
            }, ensure_ascii=False)
        conn.execute(
            """UPDATE reports SET employees_on_record=?, employees_current=?,
               reason_type=?, reason=?, status='submitted',
               submitted_at=?, city_comment=NULL, province_comment=NULL
               WHERE id=?""",
            (employees_on_record, employees_current, reason_type, reason,
             now, existing["id"])
        )
        report_id = existing["id"]
    else:
        cur = conn.execute(
            """INSERT INTO reports (enterprise_id, period_id, employees_on_record,
               employees_current, reason_type, reason, status, submitted_at)
               VALUES (?,?,?,?,?,?,'submitted',?)""",
            (enterprise_id, period_id, employees_on_record,
             employees_current, reason_type, reason, now)
        )
        report_id = cur.lastrowid

    conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
        ("reports", report_id, "submit",
         f"就业人数: {employees_on_record} -> {employees_current}", username)
    )
    conn.commit()
    conn.close()
    return json.dumps({
        "success": True,
        "message": f"报表已成功提交（ID={report_id}），等待市局审核",
        "report_id": report_id
    }, ensure_ascii=False)


def tool_view_notifications(city: str | None = None) -> str:
    conn = get_conn()
    if city:
        rows = conn.execute(
            """SELECT * FROM notifications
               WHERE is_deleted=0
                 AND (publisher_city IS NULL OR publisher_city=?)
               ORDER BY published_at DESC""",
            (city,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE is_deleted=0 ORDER BY published_at DESC"
        ).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False)


# ─────────────────────────────────────────────
# 市级工具
# ─────────────────────────────────────────────

def tool_list_pending_reports(city: str) -> str:
    conn = get_conn()
    rows = conn.execute(
        """SELECT r.*, e.name AS enterprise_name, e.city, e.industry,
                  sp.name AS period_name
           FROM reports r
           JOIN enterprises e ON r.enterprise_id = e.id
           JOIN survey_periods sp ON r.period_id = sp.id
           WHERE e.city=? AND r.status='submitted'
           ORDER BY r.submitted_at""",
        (city,)
    ).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False)


def tool_review_report(
    report_id: int,
    action: str,
    comment: str,
    reviewer: str,
    reviewer_city: str,
) -> str:
    if action not in ("approve", "reject"):
        return json.dumps({"success": False, "message": "action 必须为 approve 或 reject"},
                          ensure_ascii=False)

    conn = get_conn()
    report = conn.execute(
        """SELECT r.*, e.city FROM reports r
           JOIN enterprises e ON r.enterprise_id = e.id
           WHERE r.id=?""",
        (report_id,)
    ).fetchone()

    if not report:
        conn.close()
        return json.dumps({"success": False, "message": "报表不存在"}, ensure_ascii=False)
    if report["city"] != reviewer_city:
        conn.close()
        return json.dumps({"success": False, "message": "无权审核其他城市的报表"},
                          ensure_ascii=False)
    if report["status"] != "submitted":
        conn.close()
        return json.dumps({
            "success": False,
            "message": f"报表状态为【{report['status']}】，不处于待审核状态"
        }, ensure_ascii=False)

    new_status = "city_approved" if action == "approve" else "rejected"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE reports SET status=?, city_comment=?, reviewed_at=? WHERE id=?",
        (new_status, comment, now, report_id)
    )
    conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
        ("reports", report_id, action, comment, reviewer)
    )
    conn.commit()
    conn.close()
    action_label = "审核通过" if action == "approve" else "已退回"
    return json.dumps({
        "success": True,
        "message": f"报表 ID={report_id} {action_label}",
        "new_status": new_status
    }, ensure_ascii=False)


# ─────────────────────────────────────────────
# 省级工具
# ─────────────────────────────────────────────

def tool_list_all_reports(
    status: str | None = None,
    city: str | None = None,
    period_id: int | None = None,
) -> str:
    conn = get_conn()
    query = """
        SELECT r.id, e.name AS enterprise_name, e.city, e.industry,
               sp.name AS period_name, r.employees_on_record,
               r.employees_current, r.reason_type, r.status,
               r.submitted_at, r.city_comment
        FROM reports r
        JOIN enterprises e ON r.enterprise_id = e.id
        JOIN survey_periods sp ON r.period_id = sp.id
        WHERE 1=1
    """
    params = []
    if status:
        query += " AND r.status=?"
        params.append(status)
    if city:
        query += " AND e.city=?"
        params.append(city)
    if period_id:
        query += " AND r.period_id=?"
        params.append(period_id)
    query += " ORDER BY e.city, r.submitted_at"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False)


def tool_get_statistics(period_id: int | None = None) -> str:
    conn = get_conn()
    period_cond = "AND r.period_id=?" if period_id else ""
    params = [period_id] if period_id else []

    by_city = conn.execute(f"""
        SELECT e.city,
               COUNT(DISTINCT e.id) AS enterprise_count,
               SUM(CASE WHEN r.status IS NOT NULL AND r.status != 'draft' THEN 1 ELSE 0 END) AS submitted_count,
               SUM(r.employees_on_record) AS total_on_record,
               SUM(r.employees_current)   AS total_current
        FROM enterprises e
        LEFT JOIN reports r ON e.id = r.enterprise_id {period_cond}
        GROUP BY e.city
    """, params).fetchall()

    by_status = conn.execute(f"""
        SELECT r.status, COUNT(*) AS cnt
        FROM reports r
        WHERE 1=1 {period_cond}
        GROUP BY r.status
    """, params).fetchall()

    conn.close()
    return json.dumps({
        "by_city":   [dict(r) for r in by_city],
        "by_status": [dict(r) for r in by_status],
    }, ensure_ascii=False)


def tool_create_survey_period(
    name: str, period_type: str, start_date: str, end_date: str
) -> str:
    if period_type not in ("monthly", "bimonthly_first", "bimonthly_second"):
        return json.dumps({"success": False,
                           "message": "period_type 须为 monthly / bimonthly_first / bimonthly_second"},
                          ensure_ascii=False)
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO survey_periods (name, period_type, start_date, end_date, is_open) VALUES (?,?,?,?,1)",
        (name, period_type, start_date, end_date)
    )
    conn.commit()
    conn.close()
    return json.dumps({"success": True, "message": f"调查期【{name}】已创建",
                       "id": cur.lastrowid}, ensure_ascii=False)


def tool_list_enterprises(city: str | None = None) -> str:
    conn = get_conn()
    if city:
        rows = conn.execute(
            "SELECT * FROM enterprises WHERE city=? ORDER BY name", (city,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM enterprises ORDER BY city, name"
        ).fetchall()
    conn.close()
    return json.dumps([dict(r) for r in rows], ensure_ascii=False)


def tool_publish_notification(
    title: str, content: str, publisher: str, publisher_city: str | None = None
) -> str:
    conn = get_conn()
    publisher_role = "city" if publisher_city else "province"
    cur = conn.execute(
        "INSERT INTO notifications (title, content, publisher_role, publisher_city) VALUES (?,?,?,?)",
        (title, content, publisher_role, publisher_city)
    )
    conn.commit()
    conn.close()
    return json.dumps({"success": True, "message": "通知已发布",
                       "id": cur.lastrowid}, ensure_ascii=False)
