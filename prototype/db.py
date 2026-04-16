"""数据库层：Schema 初始化、种子数据、业务查询函数。"""
import sqlite3
import os
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash


def _is_hashed(password: str) -> bool:
    """判断密码字符串是否已经是哈希值（werkzeug 格式）。"""
    return password.startswith(("pbkdf2:", "scrypt:", "bcrypt:"))

DB_PATH = os.path.join(os.path.dirname(__file__), "spm.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ─────────────────────────────────────────────
# 初始化
# ─────────────────────────────────────────────

def upgrade_db():
    """对已存在的数据库进行结构升级（幂等）。"""
    conn = get_conn()
    # 追加 is_active 列
    try:
        conn.execute("ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1")
        conn.execute("UPDATE users SET is_active=1 WHERE is_active IS NULL")
        conn.commit()
    except Exception:
        pass
    # 将明文密码迁移为哈希（一次性，幂等）
    rows = conn.execute("SELECT id, password FROM users").fetchall()
    for row in rows:
        if not _is_hashed(row["password"]):
            conn.execute("UPDATE users SET password=? WHERE id=?",
                         (generate_password_hash(row["password"]), row["id"]))
    conn.commit()
    conn.close()


def init_db():
    """建表 + 注入种子数据（幂等）。"""
    if os.path.exists(DB_PATH):
        upgrade_db()
        return

    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS survey_periods (
        id          INTEGER PRIMARY KEY,
        name        TEXT    NOT NULL,
        period_type TEXT    NOT NULL,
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
        role          TEXT    NOT NULL,
        city          TEXT,
        enterprise_id INTEGER REFERENCES enterprises(id),
        is_active     INTEGER DEFAULT 1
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
        city_comment         TEXT,
        submitted_at         TEXT,
        reviewed_at          TEXT
    );

    CREATE TABLE IF NOT EXISTS notifications (
        id             INTEGER PRIMARY KEY,
        title          TEXT NOT NULL,
        content        TEXT NOT NULL,
        publisher_role TEXT NOT NULL,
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

    # 调查期
    c.executemany(
        "INSERT INTO survey_periods (name, period_type, start_date, end_date, is_open) VALUES (?,?,?,?,?)",
        [
            ("2026年1月上半月调查期", "bimonthly_first",  "2026-01-01", "2026-01-15", 0),
            ("2026年1月下半月调查期", "bimonthly_second", "2026-01-16", "2026-01-31", 0),
            ("2026年3月调查期",       "monthly",          "2026-03-01", "2026-03-25", 1),
        ]
    )

    # 企业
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

    # 用户（密码统一哈希存储）
    _h = generate_password_hash("123456")
    c.executemany(
        "INSERT INTO users (username, password, role, city, enterprise_id) VALUES (?,?,?,?,?)",
        [
            ("ybyao",       _h, "enterprise", None,   1),
            ("yntongye",    _h, "enterprise", None,   2),
            ("kmsteel",     _h, "enterprise", None,   3),
            ("yninvest",    _h, "enterprise", None,   4),
            ("qjagro",      _h, "enterprise", None,   5),
            ("yxtobacco",   _h, "enterprise", None,   6),
            ("yxuni",       _h, "enterprise", None,   7),
            ("km_admin",    _h, "city",       "昆明", None),
            ("qj_admin",    _h, "city",       "曲靖", None),
            ("yx_admin",    _h, "city",       "玉溪", None),
            ("yn_province", _h, "province",   None,   None),
        ]
    )

    # 报表种子数据（3月调查期 period_id=3）
    c.executemany(
        """INSERT INTO reports
           (enterprise_id, period_id, employees_on_record, employees_current,
            reason_type, reason, status, city_comment, submitted_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        [
            (1, 3, 1200, 1185, "自然减员",   "退休人员15名",        "submitted",     None,           "2026-03-10 09:30:00"),
            (2, 3, 3500, 3420, "经济性裁员", "订单减少导致裁员80人", "city_approved", "数据核实无误，予以通过", "2026-03-08 14:00:00"),
            (3, 3, 2800, 2800, None,         None,                  "draft",          None,           None),
            (6, 3, 5600, 5590, "自然减员",   "退休10名",            "submitted",     None,           "2026-03-12 10:00:00"),
        ]
    )

    # 通知
    c.executemany(
        "INSERT INTO notifications (title, content, publisher_role, publisher_city) VALUES (?,?,?,?)",
        [
            ("关于2026年3月调查期数据上报的通知",
             "请各企业于2026年3月25日前完成本月就业数据填报工作，逾期将无法提交。\n\n云南省人力资源和社会保障厅",
             "province", None),
            ("昆明市数据上报提醒",
             "请昆明市辖区内各企业尽快完成3月数据填报，截止日期3月25日，如有疑问请联系市局业务科室。",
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
        """SELECT u.*, e.name AS enterprise_name, e.city AS enterprise_city,
                  e.registered_employees
           FROM users u
           LEFT JOIN enterprises e ON u.enterprise_id = e.id
           WHERE u.username=? AND u.is_active=1""",
        (username,)
    ).fetchone()
    conn.close()
    if row and check_password_hash(row["password"], password):
        return dict(row)
    return None


def log_login(username: str, success: bool, ip: str = "") -> None:
    """记录登录事件到审计日志。"""
    conn = get_conn()
    conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
        ("users", None,
         "login_success" if success else "login_fail",
         f"IP:{ip}" if ip else "",
         username)
    )
    conn.commit()
    conn.close()


# ─────────────────────────────────────────────
# 调查期
# ─────────────────────────────────────────────

def get_survey_periods() -> list[dict]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM survey_periods ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_open_periods() -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM survey_periods WHERE is_open=1 ORDER BY id"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def toggle_period(period_id: int) -> tuple[bool, str]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM survey_periods WHERE id=?", (period_id,)).fetchone()
    if not row:
        conn.close()
        return False, "调查期不存在"
    new_open = 0 if row["is_open"] else 1
    conn.execute("UPDATE survey_periods SET is_open=? WHERE id=?", (new_open, period_id))
    conn.commit()
    conn.close()
    label = "已开放" if new_open else "已关闭"
    return True, f"调查期「{row['name']}」{label}"


def create_survey_period(name, period_type, start_date, end_date) -> dict:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO survey_periods (name, period_type, start_date, end_date, is_open) VALUES (?,?,?,?,1)",
        (name, period_type, start_date, end_date)
    )
    conn.commit()
    conn.close()
    return {"id": cur.lastrowid, "name": name}


# ─────────────────────────────────────────────
# 企业端
# ─────────────────────────────────────────────

def get_my_reports(enterprise_id: int) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        """SELECT r.*, sp.name AS period_name, sp.is_open
           FROM reports r
           JOIN survey_periods sp ON r.period_id = sp.id
           WHERE r.enterprise_id=?
           ORDER BY r.id DESC""",
        (enterprise_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def submit_report(enterprise_id, period_id, employees_current,
                  reason_type, reason, username,
                  save_as_draft: bool = False) -> tuple[bool, str]:
    conn = get_conn()

    period = conn.execute(
        "SELECT * FROM survey_periods WHERE id=?", (period_id,)
    ).fetchone()
    if not period:
        conn.close()
        return False, "调查期不存在"
    if not period["is_open"]:
        conn.close()
        return False, "该调查期已截止，不允许提交"

    enterprise = conn.execute(
        "SELECT * FROM enterprises WHERE id=?", (enterprise_id,)
    ).fetchone()
    employees_on_record = enterprise["registered_employees"]

    # 暂存时跳过原因校验；正式提交时才强制校验
    if not save_as_draft:
        if employees_current < employees_on_record:
            if not reason_type or not reason:
                conn.close()
                return False, (
                    f"调查期就业人数({employees_current})少于建档期({employees_on_record})，"
                    "就业减少类型和原因为必填项"
                )

    target_status = "draft" if save_as_draft else "submitted"
    submitted_at_val = None if save_as_draft else datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    existing = conn.execute(
        "SELECT id, status FROM reports WHERE enterprise_id=? AND period_id=?",
        (enterprise_id, period_id)
    ).fetchone()

    if existing:
        if existing["status"] not in ("draft", "rejected"):
            conn.close()
            return False, f"该报表当前状态为【{existing['status']}】，不可重复提交"
        conn.execute(
            """UPDATE reports SET employees_on_record=?, employees_current=?,
               reason_type=?, reason=?, status=?,
               submitted_at=?, city_comment=NULL
               WHERE id=?""",
            (employees_on_record, employees_current, reason_type, reason,
             target_status, submitted_at_val, existing["id"])
        )
        rid = existing["id"]
    else:
        cur = conn.execute(
            """INSERT INTO reports (enterprise_id, period_id, employees_on_record,
               employees_current, reason_type, reason, status, submitted_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (enterprise_id, period_id, employees_on_record,
             employees_current, reason_type, reason, target_status, submitted_at_val)
        )
        rid = cur.lastrowid

    if not save_as_draft:
        conn.execute(
            "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
            ("reports", rid, "submit",
             f"建档期:{employees_on_record} 调查期:{employees_current}", username)
        )
    conn.commit()
    conn.close()
    if save_as_draft:
        return True, f"草稿已保存（ID={rid}）"
    return True, f"报表已提交（ID={rid}），等待市局审核"


# ─────────────────────────────────────────────
# 市级端
# ─────────────────────────────────────────────

def get_reviewed_reports(city: str) -> list[dict]:
    """市级已处理的报表（通过或退回）。"""
    conn = get_conn()
    rows = conn.execute(
        """SELECT r.*, e.name AS enterprise_name, e.city, e.industry,
                  sp.name AS period_name
           FROM reports r
           JOIN enterprises e ON r.enterprise_id = e.id
           JOIN survey_periods sp ON r.period_id = sp.id
           WHERE e.city=? AND r.status IN ('city_approved','rejected')
           ORDER BY r.reviewed_at DESC LIMIT 30""",
        (city,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_pending_reports(city: str) -> list[dict]:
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
    return [dict(r) for r in rows]


def get_report_detail(report_id: int) -> dict | None:
    conn = get_conn()
    row = conn.execute(
        """SELECT r.*, e.name AS enterprise_name, e.city, e.industry,
                  e.org_code, sp.name AS period_name
           FROM reports r
           JOIN enterprises e ON r.enterprise_id = e.id
           JOIN survey_periods sp ON r.period_id = sp.id
           WHERE r.id=?""",
        (report_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def review_report(report_id, action, comment, reviewer, reviewer_city) -> tuple[bool, str]:
    conn = get_conn()
    report = conn.execute(
        """SELECT r.*, e.city FROM reports r
           JOIN enterprises e ON r.enterprise_id = e.id
           WHERE r.id=?""",
        (report_id,)
    ).fetchone()

    if not report:
        conn.close()
        return False, "报表不存在"
    if report["city"] != reviewer_city:
        conn.close()
        return False, "无权审核其他城市的报表"
    if report["status"] != "submitted":
        conn.close()
        return False, f"报表当前状态为【{report['status']}】，不处于待审核状态"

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
    label = "审核通过" if action == "approve" else "已退回"
    return True, f"报表 ID={report_id} {label}"


# ─────────────────────────────────────────────
# 省级端
# ─────────────────────────────────────────────

def province_review_report(report_id, action, comment, reviewer) -> tuple[bool, str]:
    conn = get_conn()
    report = conn.execute(
        "SELECT * FROM reports WHERE id=?", (report_id,)
    ).fetchone()

    if not report:
        conn.close()
        return False, "报表不存在"
    if report["status"] != "city_approved":
        conn.close()
        return False, f"报表当前状态为【{report['status']}】，须市局通过后才能省级审核"

    new_status = "province_approved" if action == "approve" else "rejected"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "UPDATE reports SET status=?, city_comment=?, reviewed_at=? WHERE id=?",
        (new_status, comment, now, report_id)
    )
    conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
        ("reports", report_id, f"province_{action}", comment, reviewer)
    )
    conn.commit()
    conn.close()
    label = "审核通过" if action == "approve" else "已退回"
    return True, f"报表 ID={report_id} 省级{label}"


def get_all_reports(status=None, city=None, period_id=None,
                    page=None, per_page=20) -> list[dict] | dict:
    """不传 page 时返回完整列表（兼容导出/测试）；传 page 时返回分页字典。"""
    conn = get_conn()
    select = """SELECT r.id, e.name AS enterprise_name, e.city, e.industry,
                  sp.name AS period_name, r.employees_on_record,
                  r.employees_current, r.reason_type, r.reason, r.status,
                  r.submitted_at, r.city_comment"""
    from_where = """
        FROM reports r
        JOIN enterprises e ON r.enterprise_id = e.id
        JOIN survey_periods sp ON r.period_id = sp.id
        WHERE 1=1"""
    params = []
    if status:
        from_where += " AND r.status=?";    params.append(status)
    if city:
        from_where += " AND e.city=?";      params.append(city)
    if period_id:
        from_where += " AND r.period_id=?"; params.append(period_id)
    order = " ORDER BY e.city, r.submitted_at DESC"

    if page is not None:
        total = conn.execute(f"SELECT COUNT(*) {from_where}", params).fetchone()[0]
        rows = conn.execute(
            f"{select} {from_where}{order} LIMIT ? OFFSET ?",
            params + [per_page, (page - 1) * per_page]
        ).fetchall()
        conn.close()
        return {
            "items":    [dict(r) for r in rows],
            "total":    total,
            "page":     page,
            "per_page": per_page,
            "pages":    max(1, (total + per_page - 1) // per_page),
        }

    rows = conn.execute(f"{select} {from_where}{order}", params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_statistics(period_id=None) -> dict:
    conn = get_conn()
    p = [period_id] if period_id else []
    pc = "AND r.period_id=?" if period_id else ""

    by_city = conn.execute(f"""
        SELECT e.city,
               COUNT(DISTINCT e.id) AS enterprise_count,
               SUM(CASE WHEN r.id IS NOT NULL AND r.status!='draft' THEN 1 ELSE 0 END) AS submitted,
               SUM(r.employees_on_record) AS on_record,
               SUM(r.employees_current)   AS current_emp
        FROM enterprises e
        LEFT JOIN reports r ON e.id=r.enterprise_id {pc}
        GROUP BY e.city ORDER BY e.city
    """, p).fetchall()

    ps = "AND period_id=?" if period_id else ""
    by_status = conn.execute(f"""
        SELECT status, COUNT(*) AS cnt
        FROM reports WHERE 1=1 {ps}
        GROUP BY status
    """, p).fetchall()

    conn.close()
    return {
        "by_city":   [dict(r) for r in by_city],
        "by_status": [dict(r) for r in by_status],
    }


def get_audit_log(limit=50) -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        """SELECT a.*, r.enterprise_id, e.name AS enterprise_name
           FROM audit_log a
           LEFT JOIN reports r ON a.entity='reports' AND a.entity_id=r.id
           LEFT JOIN enterprises e ON r.enterprise_id=e.id
           ORDER BY a.operated_at DESC LIMIT ?""",
        (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_enterprises(city=None) -> list[dict]:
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
    return [dict(r) for r in rows]


# ─────────────────────────────────────────────
# 通知
# ─────────────────────────────────────────────

def get_notifications(city=None) -> list[dict]:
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
    return [dict(r) for r in rows]


def change_password(username: str, old_password: str, new_password: str) -> tuple[bool, str]:
    conn = get_conn()
    row = conn.execute("SELECT id, password FROM users WHERE username=?", (username,)).fetchone()
    if not row or not check_password_hash(row["password"], old_password):
        conn.close()
        return False, "当前密码错误"
    conn.execute("UPDATE users SET password=? WHERE username=?",
                 (generate_password_hash(new_password), username))
    conn.commit()
    conn.close()
    return True, "密码修改成功"


def get_analytics_data() -> dict:
    """为省级数据大屏提供汇总数据。"""
    conn = get_conn()

    # 各市企业数量
    city_ent = conn.execute(
        "SELECT city, COUNT(*) AS cnt FROM enterprises GROUP BY city ORDER BY city"
    ).fetchall()

    # 各市就业人数（建档期 vs 调查期，仅取 province_approved 和 city_approved 报表）
    city_emp = conn.execute("""
        SELECT e.city,
               SUM(r.employees_on_record) AS on_record,
               SUM(r.employees_current)   AS current_emp
        FROM reports r
        JOIN enterprises e ON r.enterprise_id = e.id
        WHERE r.status IN ('city_approved','province_approved')
        GROUP BY e.city ORDER BY e.city
    """).fetchall()

    # 近6个调查期每期提交量（趋势）
    period_trend = conn.execute("""
        SELECT sp.name AS period_name,
               COUNT(r.id) AS total,
               SUM(CASE WHEN r.status != 'draft' THEN 1 ELSE 0 END) AS submitted
        FROM survey_periods sp
        LEFT JOIN reports r ON r.period_id = sp.id
        GROUP BY sp.id ORDER BY sp.id DESC LIMIT 6
    """).fetchall()

    # 报表状态分布
    status_dist = conn.execute(
        "SELECT status, COUNT(*) AS cnt FROM reports GROUP BY status"
    ).fetchall()

    conn.close()
    return {
        "city_ent":    [dict(r) for r in city_ent],
        "city_emp":    [dict(r) for r in city_emp],
        "period_trend": list(reversed([dict(r) for r in period_trend])),
        "status_dist": [dict(r) for r in status_dist],
    }


def delete_notification(notif_id: int, operator_role: str, operator_city=None) -> tuple[bool, str]:
    """逻辑删除通知；省级可删省级通知，市级只能删自己城市发布的通知。"""
    conn = get_conn()
    row = conn.execute("SELECT * FROM notifications WHERE id=? AND is_deleted=0", (notif_id,)).fetchone()
    if not row:
        conn.close()
        return False, "通知不存在或已删除"
    if operator_role == "city":
        if row["publisher_role"] != "city" or row["publisher_city"] != operator_city:
            conn.close()
            return False, "无权删除该通知"
    elif operator_role == "province":
        if row["publisher_role"] != "province":
            conn.close()
            return False, "无权删除其他机构发布的通知"
    conn.execute("UPDATE notifications SET is_deleted=1 WHERE id=?", (notif_id,))
    conn.commit()
    conn.close()
    return True, f"通知「{row['title']}」已删除"


def province_correct_report(report_id: int, new_current: int,
                             new_reason_type, new_reason, operator: str) -> tuple[bool, str]:
    """省级纠错：修改已终审报表数据，原始值强制写入 audit_log。"""
    conn = get_conn()
    report = conn.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not report:
        conn.close()
        return False, "报表不存在"
    if report["status"] != "province_approved":
        conn.close()
        return False, "仅允许对省级已通过的报表进行纠错"

    old_current      = report["employees_current"]
    old_reason_type  = report["reason_type"]
    old_reason       = report["reason"]

    conn.execute(
        "UPDATE reports SET employees_current=?, reason_type=?, reason=? WHERE id=?",
        (new_current, new_reason_type or None, new_reason or None, report_id)
    )
    detail = (
        f"纠错：调查期人数 {old_current}→{new_current}；"
        f"减少类型 {old_reason_type or '无'}→{new_reason_type or '无'}；"
        f"原因 {old_reason or '无'}→{new_reason or '无'}"
    )
    conn.execute(
        "INSERT INTO audit_log (entity, entity_id, action, detail, operator) VALUES (?,?,?,?,?)",
        ("reports", report_id, "province_correct", detail, operator)
    )
    conn.commit()
    conn.close()
    return True, f"报表 ID={report_id} 纠错已保存，操作已记录审计日志"


# ─────────────────────────────────────────────
# 用户管理（省级）
# ─────────────────────────────────────────────

def get_all_users() -> list[dict]:
    conn = get_conn()
    rows = conn.execute(
        """SELECT u.*, e.name AS enterprise_name, e.city AS enterprise_city
           FROM users u
           LEFT JOIN enterprises e ON u.enterprise_id = e.id
           ORDER BY u.role, u.id"""
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def create_enterprise_user(username: str, password: str,
                           enterprise_id: int) -> tuple[bool, str]:
    conn = get_conn()
    if conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone():
        conn.close()
        return False, f"用户名「{username}」已存在"
    if not conn.execute("SELECT id FROM enterprises WHERE id=?", (enterprise_id,)).fetchone():
        conn.close()
        return False, "所选企业不存在"
    conn.execute(
        "INSERT INTO users (username, password, role, enterprise_id, is_active) VALUES (?,?,?,?,1)",
        (username, generate_password_hash(password), "enterprise", enterprise_id)
    )
    conn.commit()
    conn.close()
    return True, f"账号「{username}」创建成功"


def toggle_user_active(user_id: int) -> tuple[bool, str]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        conn.close()
        return False, "用户不存在"
    if row["role"] in ("province",):
        conn.close()
        return False, "不可停用省级管理员账号"
    # 停用前校验：有未完结报表则不可停用
    if row["is_active"] == 1 and row["enterprise_id"]:
        active_reports = conn.execute(
            """SELECT COUNT(*) AS cnt FROM reports
               WHERE enterprise_id=? AND status IN ('submitted','city_approved')""",
            (row["enterprise_id"],)
        ).fetchone()["cnt"]
        if active_reports > 0:
            conn.close()
            return False, f"该企业有 {active_reports} 份报表正在审核流程中，不可停用账号"
    new_active = 0 if row["is_active"] else 1
    conn.execute("UPDATE users SET is_active=? WHERE id=?", (new_active, user_id))
    conn.commit()
    conn.close()
    label = "已启用" if new_active else "已停用"
    return True, f"账号「{row['username']}」{label}"


# ─────────────────────────────────────────────
# 企业备案新增
# ─────────────────────────────────────────────

def create_enterprise(name: str, org_code: str, city: str, industry: str,
                      contact: str, registered_employees: int) -> tuple[bool, str]:
    conn = get_conn()
    if conn.execute("SELECT id FROM enterprises WHERE org_code=?", (org_code,)).fetchone():
        conn.close()
        return False, f"组织机构代码「{org_code}」已存在"
    cur = conn.execute(
        "INSERT INTO enterprises (name, org_code, city, industry, contact, registered_employees) VALUES (?,?,?,?,?,?)",
        (name, org_code, city, industry, contact, registered_employees)
    )
    conn.commit()
    conn.close()
    return True, f"企业「{name}」备案成功（ID={cur.lastrowid}）"


# ─────────────────────────────────────────────
# 通知编辑
# ─────────────────────────────────────────────

def update_notification(notif_id: int, title: str, content: str,
                        operator_role: str, operator_city=None) -> tuple[bool, str]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM notifications WHERE id=? AND is_deleted=0", (notif_id,)).fetchone()
    if not row:
        conn.close()
        return False, "通知不存在或已删除"
    if operator_role == "city":
        if row["publisher_role"] != "city" or row["publisher_city"] != operator_city:
            conn.close()
            return False, "无权编辑该通知"
    elif operator_role == "province":
        if row["publisher_role"] != "province":
            conn.close()
            return False, "无权编辑其他机构发布的通知"
    conn.execute("UPDATE notifications SET title=?, content=? WHERE id=?",
                 (title, content, notif_id))
    conn.commit()
    conn.close()
    return True, "通知已更新"


def publish_notification(title, content, publisher, publisher_city=None) -> int:
    role = "city" if publisher_city else "province"
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO notifications (title, content, publisher_role, publisher_city) VALUES (?,?,?,?)",
        (title, content, role, publisher_city)
    )
    conn.commit()
    conn.close()
    return cur.lastrowid
