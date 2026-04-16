"""
云南省企业就业失业数据采集系统 — 自动化测试套件

覆盖范围：
  - 数据库层（db.py）业务函数
  - 认证与权限控制
  - 企业端所有路由
  - 市级端所有路由
  - 省级端所有路由（含曾经的 bug 复现验证）
  - 完整审核流程（企业提交 → 市审 → 省审 → 纠错）

运行方式：
  cd prototype
  pip install pytest
  pytest tests.py -v
"""

import os
import tempfile
import pytest
import sqlite3

# ── 重定向数据库到临时文件 ───────────────────────────────────
import db as _db

@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    """每个测试用独立临时数据库，互不干扰。"""
    tmp_db = str(tmp_path / "test_spm.db")
    monkeypatch.setattr(_db, "DB_PATH", tmp_db)
    _db.init_db()
    yield tmp_db


# ── 应用客户端 ───────────────────────────────────────────────
import app as _app_module

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(_db, "DB_PATH", str(tmp_path / "test_spm.db"))
    _db.init_db()
    _app_module.app.config["TESTING"] = True
    _app_module.app.config["SECRET_KEY"] = "test-secret"
    _app_module.app.config["WTF_CSRF_ENABLED"] = False
    with _app_module.app.test_client() as c:
        yield c


def login(client, username, password="123456"):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=True)


def logout(client):
    return client.get("/logout", follow_redirects=True)


# ════════════════════════════════════════════════════════════
# 1. 数据库层 — 认证
# ════════════════════════════════════════════════════════════

class TestDbAuth:
    def test_login_success_enterprise(self):
        u = _db.login("ybyao", "123456")
        assert u is not None
        assert u["role"] == "enterprise"
        assert u["enterprise_id"] == 1

    def test_login_success_city(self):
        u = _db.login("km_admin", "123456")
        assert u is not None
        assert u["role"] == "city"
        assert u["city"] == "昆明"

    def test_login_success_province(self):
        u = _db.login("yn_province", "123456")
        assert u is not None
        assert u["role"] == "province"

    def test_login_wrong_password(self):
        assert _db.login("ybyao", "wrong") is None

    def test_login_nonexistent_user(self):
        assert _db.login("nobody", "123456") is None

    def test_login_inactive_user(self):
        # 停用企业用户后无法登录（选 yxuni，无活跃报表）
        users = _db.get_all_users()
        ent_user = next(u for u in users if u["username"] == "yxuni")
        ok, _ = _db.toggle_user_active(ent_user["id"])
        assert ok, "停用失败，检查是否有活跃报表"
        assert _db.login(ent_user["username"], "123456") is None

    def test_change_password(self):
        ok, _ = _db.change_password("ybyao", "123456", "newpass")
        assert ok
        assert _db.login("ybyao", "newpass") is not None
        assert _db.login("ybyao", "123456") is None

    def test_change_password_wrong_old(self):
        ok, msg = _db.change_password("ybyao", "wrong", "newpass")
        assert not ok
        assert "错误" in msg


# ════════════════════════════════════════════════════════════
# 2. 数据库层 — 调查期
# ════════════════════════════════════════════════════════════

class TestDbPeriods:
    def test_get_survey_periods(self):
        periods = _db.get_survey_periods()
        assert len(periods) == 3  # 种子数据 3 个调查期

    def test_get_open_periods(self):
        open_p = _db.get_open_periods()
        assert all(p["is_open"] == 1 for p in open_p)

    def test_toggle_period(self):
        periods = _db.get_survey_periods()
        p = next(x for x in periods if x["is_open"] == 1)
        ok, msg = _db.toggle_period(p["id"])
        assert ok
        assert "关闭" in msg
        # 再切换回来
        ok2, msg2 = _db.toggle_period(p["id"])
        assert ok2
        assert "开放" in msg2

    def test_toggle_period_not_found(self):
        ok, msg = _db.toggle_period(9999)
        assert not ok

    def test_create_period(self):
        result = _db.create_survey_period("2026年5月", "monthly", "2026-05-01", "2026-05-31")
        assert result["id"] is not None
        periods = _db.get_survey_periods()
        names = [p["name"] for p in periods]
        assert "2026年5月" in names


# ════════════════════════════════════════════════════════════
# 3. 数据库层 — 报表提交与审核流程
# ════════════════════════════════════════════════════════════

class TestDbReportFlow:
    def _open_period_id(self):
        return _db.get_open_periods()[0]["id"]

    def test_submit_report_basic(self):
        ok, msg = _db.submit_report(
            enterprise_id=3, period_id=self._open_period_id(),
            employees_current=2800,
            reason_type=None, reason=None, username="kmsteel"
        )
        assert ok
        assert "已提交" in msg

    def test_submit_report_with_decrease_requires_reason(self):
        ok, msg = _db.submit_report(
            enterprise_id=3, period_id=self._open_period_id(),
            employees_current=2700,  # 少于建档期 2800
            reason_type=None, reason=None, username="kmsteel"
        )
        assert not ok
        assert "原因" in msg

    def test_submit_report_with_decrease_and_reason(self):
        ok, msg = _db.submit_report(
            enterprise_id=3, period_id=self._open_period_id(),
            employees_current=2700,
            reason_type="经济性裁员", reason="订单减少", username="kmsteel"
        )
        assert ok

    def test_submit_to_closed_period(self):
        # 关闭调查期后不可提交
        pid = self._open_period_id()
        _db.toggle_period(pid)
        ok, msg = _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        assert not ok
        assert "截止" in msg

    def test_resubmit_after_rejection(self):
        """退回的报表可以重新提交。"""
        pid = self._open_period_id()
        # 提交
        ok, _ = _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        assert ok
        # 市审退回
        reports = _db.get_pending_reports("昆明")
        r = next(x for x in reports if x["enterprise_id"] == 3)
        _db.review_report(r["id"], "reject", "数据有误", "km_admin", "昆明")
        # 重新提交
        ok2, msg2 = _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        assert ok2

    def test_cannot_resubmit_under_review(self):
        """审核中（submitted）的报表不可重复提交。"""
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        ok, msg = _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        assert not ok
        assert "submitted" in msg

    def test_city_review_approve(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        reports = _db.get_pending_reports("昆明")
        r = next(x for x in reports if x["enterprise_id"] == 3)
        ok, msg = _db.review_report(r["id"], "approve", "无误", "km_admin", "昆明")
        assert ok
        assert "通过" in msg

    def test_city_review_reject(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        reports = _db.get_pending_reports("昆明")
        r = next(x for x in reports if x["enterprise_id"] == 3)
        ok, msg = _db.review_report(r["id"], "reject", "数据不符", "km_admin", "昆明")
        assert ok
        assert "退回" in msg

    def test_city_cannot_review_other_city(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        reports = _db.get_pending_reports("昆明")
        r = reports[0]
        ok, msg = _db.review_report(r["id"], "approve", "", "qj_admin", "曲靖")
        assert not ok
        assert "无权" in msg

    def test_province_review_approve(self):
        # 走完整流程到省审
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        _db.review_report(r["id"], "approve", "OK", "km_admin", "昆明")
        ok, msg = _db.province_review_report(r["id"], "approve", "省级通过", "yn_province")
        assert ok
        assert "通过" in msg

    def test_province_cannot_review_not_city_approved(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        # 未经市审，直接省审
        ok, msg = _db.province_review_report(r["id"], "approve", "", "yn_province")
        assert not ok

    def test_province_correct(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        _db.review_report(r["id"], "approve", "", "km_admin", "昆明")
        _db.province_review_report(r["id"], "approve", "", "yn_province")
        ok, msg = _db.province_correct_report(r["id"], 2750, "自然减员", "退休50名", "yn_province")
        assert ok
        detail = _db.get_report_detail(r["id"])
        assert detail["employees_current"] == 2750

    def test_province_correct_not_approved(self):
        pid = self._open_period_id()
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        ok, msg = _db.province_correct_report(r["id"], 2750, None, None, "yn_province")
        assert not ok


# ════════════════════════════════════════════════════════════
# 4. 数据库层 — 统计（曾报错的 Bug #1 复现验证）
# ════════════════════════════════════════════════════════════

class TestDbStatistics:
    def test_get_statistics_no_filter(self):
        stats = _db.get_statistics()
        assert "by_city" in stats
        assert "by_status" in stats
        assert len(stats["by_city"]) > 0

    def test_get_statistics_with_period_filter(self):
        """Bug #1 修复验证：按调查期筛选不再报 'no such column: r.period_id'。"""
        periods = _db.get_survey_periods()
        pid = periods[0]["id"]
        stats = _db.get_statistics(period_id=pid)
        assert "by_city" in stats
        assert "by_status" in stats

    def test_get_statistics_period_filter_values(self):
        """筛选后的 by_status 只含该期报表。"""
        periods = _db.get_survey_periods()
        # 找有报表的调查期（种子数据 period_id=3）
        p3 = next(p for p in periods if p["id"] == 3)
        stats = _db.get_statistics(period_id=p3["id"])
        total = sum(s["cnt"] for s in stats["by_status"])
        # 种子数据在 period_id=3 有 4 条报表
        assert total == 4

    def test_statistics_empty_period(self):
        """筛选一个没有任何报表的调查期，不会报错且返回空 by_status。"""
        p = _db.create_survey_period("空调查期", "monthly", "2030-01-01", "2030-01-31")
        stats = _db.get_statistics(period_id=p["id"])
        assert stats["by_status"] == []


# ════════════════════════════════════════════════════════════
# 5. 数据库层 — get_all_reports（Bug #2 字段完整性验证）
# ════════════════════════════════════════════════════════════

class TestDbGetAllReports:
    def test_reports_contain_reason_field(self):
        """Bug #2 修复验证：get_all_reports 返回的 dict 包含 reason 字段。"""
        reports = _db.get_all_reports()
        assert len(reports) > 0
        assert "reason" in reports[0], "缺少 reason 字段，CSV 导出会 KeyError"

    def test_filter_by_status(self):
        reports = _db.get_all_reports(status="submitted")
        assert all(r["status"] == "submitted" for r in reports)

    def test_filter_by_city(self):
        reports = _db.get_all_reports(city="昆明")
        assert all(r["city"] == "昆明" for r in reports)

    def test_filter_by_period(self):
        reports = _db.get_all_reports(period_id=3)
        assert len(reports) == 4  # 种子数据

    def test_combined_filter(self):
        reports = _db.get_all_reports(status="submitted", city="昆明")
        assert all(r["status"] == "submitted" and r["city"] == "昆明" for r in reports)


# ════════════════════════════════════════════════════════════
# 6. 数据库层 — 通知
# ════════════════════════════════════════════════════════════

class TestDbNotifications:
    def test_get_notifications_province(self):
        notices = _db.get_notifications()
        assert len(notices) >= 2

    def test_get_notifications_for_city(self):
        notices = _db.get_notifications("昆明")
        # 省级通知（publisher_city=None）+ 昆明市通知 都能看到
        assert len(notices) >= 2

    def test_get_notifications_for_other_city(self):
        notices = _db.get_notifications("曲靖")
        # 曲靖只能看到省级通知，看不到昆明市通知
        for n in notices:
            assert n["publisher_city"] in (None, "曲靖")

    def test_publish_and_delete_notification(self):
        nid = _db.publish_notification("测试标题", "测试内容", "yn_province")
        notices = _db.get_notifications()
        ids = [n["id"] for n in notices]
        assert nid in ids
        ok, msg = _db.delete_notification(nid, "province")
        assert ok
        notices2 = _db.get_notifications()
        assert nid not in [n["id"] for n in notices2]

    def test_city_cannot_delete_province_notification(self):
        nid = _db.publish_notification("省级通知", "内容", "yn_province")
        ok, msg = _db.delete_notification(nid, "city", "昆明")
        assert not ok

    def test_update_notification(self):
        nid = _db.publish_notification("旧标题", "旧内容", "yn_province")
        ok, msg = _db.update_notification(nid, "新标题", "新内容", "province")
        assert ok
        notices = _db.get_notifications()
        n = next(x for x in notices if x["id"] == nid)
        assert n["title"] == "新标题"


# ════════════════════════════════════════════════════════════
# 7. 数据库层 — 企业与用户管理
# ════════════════════════════════════════════════════════════

class TestDbEnterpriseUser:
    def test_create_enterprise(self):
        ok, msg = _db.create_enterprise("新企业", "YN999", "昆明", "制造业", "张三", 100)
        assert ok
        ents = _db.get_enterprises("昆明")
        names = [e["name"] for e in ents]
        assert "新企业" in names

    def test_create_enterprise_duplicate_code(self):
        _db.create_enterprise("A", "DUP001", "昆明", "制造", "x", 10)
        ok, msg = _db.create_enterprise("B", "DUP001", "曲靖", "农业", "y", 20)
        assert not ok

    def test_create_enterprise_user(self):
        ents = _db.get_enterprises()
        eid = ents[0]["id"]
        ok, msg = _db.create_enterprise_user("newuser", "pass123", eid)
        assert ok
        u = _db.login("newuser", "pass123")
        assert u is not None

    def test_create_enterprise_user_duplicate_username(self):
        eid = _db.get_enterprises()[0]["id"]
        _db.create_enterprise_user("dupuser", "pass123", eid)
        ok, msg = _db.create_enterprise_user("dupuser", "pass456", eid)
        assert not ok

    def test_toggle_user_active(self):
        # yxuni（enterprise_id=7）无活跃报表，可以停用
        users = _db.get_all_users()
        u = next(x for x in users if x["username"] == "yxuni")
        ok, _ = _db.toggle_user_active(u["id"])
        assert ok
        assert _db.login(u["username"], "123456") is None

    def test_cannot_disable_province_admin(self):
        users = _db.get_all_users()
        prov = next(x for x in users if x["role"] == "province")
        ok, msg = _db.toggle_user_active(prov["id"])
        assert not ok
        assert "省级" in msg

    def test_cannot_disable_user_with_active_reports(self):
        """有待审报表的企业账号不可停用。"""
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(1, pid, 1200, None, None, "ybyao")
        users = _db.get_all_users()
        u = next(x for x in users if x["enterprise_id"] == 1)
        ok, msg = _db.toggle_user_active(u["id"])
        assert not ok
        assert "报表" in msg


# ════════════════════════════════════════════════════════════
# 8. 路由层 — 认证
# ════════════════════════════════════════════════════════════

class TestAuthRoutes:
    def test_unauthenticated_redirects_to_login(self, client):
        rv = client.get("/", follow_redirects=False)
        assert rv.status_code == 302
        assert "/login" in rv.headers["Location"]

    def test_login_page_accessible(self, client):
        rv = client.get("/login")
        assert rv.status_code == 200
        assert "登录" in rv.data.decode()

    def test_login_success_redirects(self, client):
        rv = login(client, "yn_province")
        assert rv.status_code == 200
        assert "省级" in rv.data.decode() or "数据汇总" in rv.data.decode()

    def test_login_failure_shows_error(self, client):
        rv = login(client, "ybyao", "wrongpass")
        assert "错误" in rv.data.decode()

    def test_logout(self, client):
        login(client, "ybyao")
        rv = logout(client)
        assert rv.status_code == 200
        # 再访问首页应跳回登录
        rv2 = client.get("/", follow_redirects=False)
        assert rv2.status_code == 302

    def test_change_password_requires_login(self, client):
        rv = client.get("/change_password", follow_redirects=False)
        assert rv.status_code == 302

    def test_change_password_post(self, client):
        login(client, "ybyao")
        rv = client.post("/change_password", data={
            "old_password": "123456",
            "new_password": "newpass1",
            "confirm_password": "newpass1",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()


# ════════════════════════════════════════════════════════════
# 9. 路由层 — 权限隔离
# ════════════════════════════════════════════════════════════

class TestAccessControl:
    def test_enterprise_cannot_access_city(self, client):
        login(client, "ybyao")
        rv = client.get("/city/", follow_redirects=True)
        assert "权限不足" in rv.data.decode()

    def test_enterprise_cannot_access_province(self, client):
        login(client, "ybyao")
        rv = client.get("/province/", follow_redirects=True)
        assert "权限不足" in rv.data.decode()

    def test_city_cannot_access_province(self, client):
        login(client, "km_admin")
        rv = client.get("/province/", follow_redirects=True)
        assert "权限不足" in rv.data.decode()

    def test_city_cannot_access_enterprise(self, client):
        login(client, "km_admin")
        rv = client.get("/enterprise/", follow_redirects=True)
        assert "权限不足" in rv.data.decode()

    def test_province_cannot_access_enterprise(self, client):
        login(client, "yn_province")
        rv = client.get("/enterprise/", follow_redirects=True)
        assert "权限不足" in rv.data.decode()


# ════════════════════════════════════════════════════════════
# 10. 路由层 — 企业端
# ════════════════════════════════════════════════════════════

class TestEnterpriseRoutes:
    def test_dashboard(self, client):
        login(client, "ybyao")
        rv = client.get("/enterprise/")
        assert rv.status_code == 200
        assert "工作台" in rv.data.decode()

    def test_submit_page(self, client):
        login(client, "kmsteel")  # 昆明钢铁，调查期开放
        rv = client.get("/enterprise/submit")
        assert rv.status_code == 200

    def test_submit_report(self, client):
        login(client, "kmsteel")
        pid = _db.get_open_periods()[0]["id"]
        rv = client.post("/enterprise/submit", data={
            "period_id": pid,
            "employees_current": 2800,
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "提交" in rv.data.decode() or "报表" in rv.data.decode()

    def test_submit_report_decrease_no_reason(self, client):
        login(client, "kmsteel")
        pid = _db.get_open_periods()[0]["id"]
        rv = client.post("/enterprise/submit", data={
            "period_id": pid,
            "employees_current": 100,
        }, follow_redirects=True)
        assert "原因" in rv.data.decode() or "必填" in rv.data.decode()

    def test_reports_page(self, client):
        login(client, "ybyao")
        rv = client.get("/enterprise/reports")
        assert rv.status_code == 200
        assert "报表" in rv.data.decode()

    def test_notifications_page(self, client):
        login(client, "ybyao")
        rv = client.get("/enterprise/notifications")
        assert rv.status_code == 200


# ════════════════════════════════════════════════════════════
# 11. 路由层 — 市级端
# ════════════════════════════════════════════════════════════

class TestCityRoutes:
    def _submit_for_km(self):
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")

    def test_dashboard(self, client):
        login(client, "km_admin")
        rv = client.get("/city/")
        assert rv.status_code == 200
        assert "待审核" in rv.data.decode()

    def test_report_detail(self, client):
        self._submit_for_km()
        r = _db.get_pending_reports("昆明")[0]
        login(client, "km_admin")
        rv = client.get(f"/city/report/{r['id']}")
        assert rv.status_code == 200
        assert "审核" in rv.data.decode()

    def test_review_approve(self, client):
        self._submit_for_km()
        r = _db.get_pending_reports("昆明")[0]
        login(client, "km_admin")
        rv = client.post(f"/city/review/{r['id']}",
                         data={"action": "approve", "comment": "无误"},
                         follow_redirects=True)
        assert rv.status_code == 200
        assert "通过" in rv.data.decode()

    def test_review_reject(self, client):
        self._submit_for_km()
        r = _db.get_pending_reports("昆明")[0]
        login(client, "km_admin")
        rv = client.post(f"/city/review/{r['id']}",
                         data={"action": "reject", "comment": "数据有误"},
                         follow_redirects=True)
        assert rv.status_code == 200
        assert "退回" in rv.data.decode()

    def test_history_page(self, client):
        login(client, "km_admin")
        rv = client.get("/city/history")
        assert rv.status_code == 200

    def test_notify_page(self, client):
        login(client, "km_admin")
        rv = client.get("/city/notify")
        assert rv.status_code == 200

    def test_publish_notification(self, client):
        login(client, "km_admin")
        rv = client.post("/city/notify", data={
            "title": "昆明通知", "content": "测试内容",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()

    def test_delete_own_notification(self, client):
        login(client, "km_admin")
        client.post("/city/notify", data={"title": "待删通知", "content": "内容"})
        notices = _db.get_notifications("昆明")
        own = next(n for n in notices if n["publisher_city"] == "昆明")
        rv = client.post(f"/city/notify/{own['id']}/delete", follow_redirects=True)
        assert rv.status_code == 200

    def test_edit_notification(self, client):
        login(client, "km_admin")
        client.post("/city/notify", data={"title": "原标题", "content": "原内容"})
        notices = _db.get_notifications("昆明")
        own = next(n for n in notices if n["publisher_city"] == "昆明")
        rv = client.post(f"/city/notify/{own['id']}/edit",
                         data={"title": "新标题", "content": "新内容"},
                         follow_redirects=True)
        assert rv.status_code == 200


# ════════════════════════════════════════════════════════════
# 12. 路由层 — 省级端
# ════════════════════════════════════════════════════════════

class TestProvinceRoutes:
    def test_dashboard(self, client):
        login(client, "yn_province")
        rv = client.get("/province/")
        assert rv.status_code == 200
        assert "数据汇总" in rv.data.decode()

    def test_dashboard_filter_by_period(self, client):
        """Bug #1 路由层验证：筛选调查期不报 500。"""
        login(client, "yn_province")
        rv = client.get("/province/?period_id=3")
        assert rv.status_code == 200

    def test_dashboard_filter_period_no_reports(self, client):
        """筛选无报表的调查期返回 200，不崩溃。"""
        p = _db.create_survey_period("空期", "monthly", "2030-01-01", "2030-01-31")
        login(client, "yn_province")
        rv = client.get(f"/province/?period_id={p['id']}")
        assert rv.status_code == 200

    def test_reports_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/reports")
        assert rv.status_code == 200

    def test_reports_filter(self, client):
        login(client, "yn_province")
        rv = client.get("/province/reports?status=submitted&city=昆明")
        assert rv.status_code == 200

    def test_export_csv(self, client):
        """Bug #2 路由层验证：导出 CSV 不报 500。"""
        login(client, "yn_province")
        rv = client.get("/province/export")
        assert rv.status_code == 200
        assert "text/csv" in rv.content_type

    def test_export_csv_contains_reason_column(self, client):
        """导出的 CSV 包含减少原因列。"""
        login(client, "yn_province")
        rv = client.get("/province/export")
        content = rv.data.decode("utf-8-sig")
        assert "减少原因" in content

    def test_export_csv_with_filters(self, client):
        login(client, "yn_province")
        rv = client.get("/province/export?status=submitted&city=昆明&period_id=3")
        assert rv.status_code == 200
        assert "text/csv" in rv.content_type

    def test_analytics_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/analytics")
        assert rv.status_code == 200
        assert "大屏" in rv.data.decode()

    def test_analytics_loading_spinner(self, client):
        """数据大屏应含加载占位符元素。"""
        login(client, "yn_province")
        rv = client.get("/province/analytics")
        html = rv.data.decode()
        assert "chartLoading" in html
        assert "chartContainer" in html

    def test_periods_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/periods")
        assert rv.status_code == 200

    def test_create_period(self, client):
        login(client, "yn_province")
        rv = client.post("/province/periods", data={
            "name": "2026年6月", "period_type": "monthly",
            "start_date": "2026-06-01", "end_date": "2026-06-30",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()

    def test_toggle_period(self, client):
        login(client, "yn_province")
        pid = _db.get_open_periods()[0]["id"]
        rv = client.post(f"/province/period/{pid}/toggle", follow_redirects=True)
        assert rv.status_code == 200

    def test_enterprises_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/enterprises")
        assert rv.status_code == 200

    def test_enterprises_filter(self, client):
        login(client, "yn_province")
        rv = client.get("/province/enterprises?city=昆明")
        assert rv.status_code == 200
        assert "昆明" in rv.data.decode()

    def test_new_enterprise_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/enterprises/new")
        assert rv.status_code == 200

    def test_create_enterprise(self, client):
        login(client, "yn_province")
        rv = client.post("/province/enterprises/new", data={
            "name": "测试企业", "org_code": "TEST001",
            "city": "昆明", "industry": "制造业",
            "contact": "测试联系人", "registered_employees": 50,
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()

    def test_users_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/users")
        assert rv.status_code == 200

    def test_create_user(self, client):
        login(client, "yn_province")
        eid = _db.get_enterprises()[0]["id"]
        rv = client.post("/province/users/new", data={
            "username": "testuser99", "password": "pass99",
            "enterprise_id": eid,
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()

    def test_toggle_user(self, client):
        login(client, "yn_province")
        users = _db.get_all_users()
        u = next(x for x in users if x["role"] == "enterprise")
        rv = client.post(f"/province/users/{u['id']}/toggle", follow_redirects=True)
        assert rv.status_code == 200

    def test_audit_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/audit")
        assert rv.status_code == 200

    def test_notify_page(self, client):
        login(client, "yn_province")
        rv = client.get("/province/notify")
        assert rv.status_code == 200

    def test_publish_notification(self, client):
        login(client, "yn_province")
        rv = client.post("/province/notify", data={
            "title": "省级公告", "content": "重要通知内容",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "成功" in rv.data.decode()

    def test_delete_notification(self, client):
        login(client, "yn_province")
        client.post("/province/notify", data={"title": "待删", "content": "内容"})
        notices = _db.get_notifications()
        own = next(n for n in notices if n["publisher_role"] == "province")
        rv = client.post(f"/province/notify/{own['id']}/delete", follow_redirects=True)
        assert rv.status_code == 200

    def test_province_review_report(self, client):
        # 先走完企业→市审流程
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        _db.review_report(r["id"], "approve", "OK", "km_admin", "昆明")

        login(client, "yn_province")
        rv = client.get(f"/province/report/{r['id']}")
        assert rv.status_code == 200

        rv2 = client.post(f"/province/review/{r['id']}",
                          data={"action": "approve", "comment": "省级通过"},
                          follow_redirects=True)
        assert rv2.status_code == 200

    def test_correct_report(self, client):
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]
        _db.review_report(r["id"], "approve", "", "km_admin", "昆明")
        _db.province_review_report(r["id"], "approve", "", "yn_province")

        login(client, "yn_province")
        rv = client.get(f"/province/correct/{r['id']}")
        assert rv.status_code == 200

        rv2 = client.post(f"/province/correct/{r['id']}",
                          data={"employees_current": 2750,
                                "reason_type": "自然减员",
                                "reason": "退休50名"},
                          follow_redirects=True)
        assert rv2.status_code == 200
        assert "纠错" in rv2.data.decode() or "成功" in rv2.data.decode()

    def test_correct_non_approved_report_redirects(self, client):
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel")
        r = _db.get_pending_reports("昆明")[0]

        login(client, "yn_province")
        rv = client.get(f"/province/correct/{r['id']}", follow_redirects=True)
        assert rv.status_code == 200
        assert "仅允许" in rv.data.decode()


# ════════════════════════════════════════════════════════════
# 13. 完整端到端流程
# ════════════════════════════════════════════════════════════

class TestEndToEndFlow:
    def test_full_approval_flow(self, client):
        """企业提交 → 市局通过 → 省级通过 → 省级纠错 完整流程。"""
        pid = _db.get_open_periods()[0]["id"]

        # Step 1: 企业提交
        login(client, "kmsteel")
        rv = client.post("/enterprise/submit", data={
            "period_id": pid,
            "employees_current": 2800,
        }, follow_redirects=True)
        assert rv.status_code == 200
        logout(client)

        # Step 2: 市局审核通过
        login(client, "km_admin")
        reports = _db.get_pending_reports("昆明")
        r = next(x for x in reports if x["enterprise_id"] == 3)
        rv = client.post(f"/city/review/{r['id']}",
                         data={"action": "approve", "comment": "数据核实无误"},
                         follow_redirects=True)
        assert "通过" in rv.data.decode()
        logout(client)

        # Step 3: 省级审核通过
        login(client, "yn_province")
        rv = client.post(f"/province/review/{r['id']}",
                         data={"action": "approve", "comment": "省级确认"},
                         follow_redirects=True)
        assert rv.status_code == 200

        # Step 4: 省级纠错
        rv = client.post(f"/province/correct/{r['id']}",
                         data={"employees_current": 2780,
                               "reason_type": "自然减员",
                               "reason": "退休20名"},
                         follow_redirects=True)
        assert rv.status_code == 200

        # 验证最终数据
        detail = _db.get_report_detail(r["id"])
        assert detail["employees_current"] == 2780

        # 审计日志包含纠错记录
        logs = _db.get_audit_log(50)
        actions = [l["action"] for l in logs]
        assert "province_correct" in actions
        logout(client)

    def test_full_rejection_resubmit_flow(self, client):
        """企业提交 → 市局退回 → 企业重填 → 市局通过。"""
        pid = _db.get_open_periods()[0]["id"]

        # 企业提交
        login(client, "kmsteel")
        client.post("/enterprise/submit", data={
            "period_id": pid, "employees_current": 2800,
        }, follow_redirects=True)
        logout(client)

        # 市局退回
        login(client, "km_admin")
        r = _db.get_pending_reports("昆明")
        r = next(x for x in r if x["enterprise_id"] == 3)
        client.post(f"/city/review/{r['id']}",
                    data={"action": "reject", "comment": "请核实数据"},
                    follow_redirects=True)
        logout(client)

        # 企业重填
        login(client, "kmsteel")
        rv = client.post("/enterprise/submit", data={
            "period_id": pid, "employees_current": 2800,
        }, follow_redirects=True)
        assert rv.status_code == 200
        logout(client)

        # 市局再次通过
        login(client, "km_admin")
        pending = _db.get_pending_reports("昆明")
        r2 = next(x for x in pending if x["enterprise_id"] == 3)
        rv = client.post(f"/city/review/{r2['id']}",
                         data={"action": "approve", "comment": "重新确认通过"},
                         follow_redirects=True)
        assert "通过" in rv.data.decode()


# ════════════════════════════════════════════════════════════
# 14. 安全功能测试
# ════════════════════════════════════════════════════════════

class TestSecurity:
    def test_password_stored_as_hash(self):
        """密码必须以哈希形式存储，不得明文。"""
        conn = _db.get_conn()
        rows = conn.execute("SELECT password FROM users").fetchall()
        conn.close()
        for row in rows:
            assert _db._is_hashed(row["password"]), f"发现明文密码：{row['password'][:20]}"

    def test_login_with_correct_password(self):
        assert _db.login("ybyao", "123456") is not None

    def test_login_with_wrong_password(self):
        assert _db.login("ybyao", "WRONG") is None

    def test_change_password_hashes_new(self):
        _db.change_password("ybyao", "123456", "newpass99")
        conn = _db.get_conn()
        row = conn.execute("SELECT password FROM users WHERE username='ybyao'").fetchone()
        conn.close()
        assert _db._is_hashed(row["password"])
        assert _db.login("ybyao", "newpass99") is not None

    def test_new_user_password_hashed(self):
        eid = _db.get_enterprises()[0]["id"]
        _db.create_enterprise_user("hashtest", "mypassword", eid)
        conn = _db.get_conn()
        row = conn.execute("SELECT password FROM users WHERE username='hashtest'").fetchone()
        conn.close()
        assert _db._is_hashed(row["password"])

    def test_login_audit_logged(self):
        """成功登录应写入 audit_log。"""
        _db.login("ybyao", "123456")  # login() 本身不记录，由 log_login 手动调用
        _db.log_login("ybyao", True, "127.0.0.1")
        logs = _db.get_audit_log(50)
        assert any(l["action"] == "login_success" and l["operator"] == "ybyao" for l in logs)

    def test_failed_login_audit_logged(self):
        _db.log_login("ybyao", False, "127.0.0.1")
        logs = _db.get_audit_log(50)
        assert any(l["action"] == "login_fail" and l["operator"] == "ybyao" for l in logs)


# ════════════════════════════════════════════════════════════
# 15. 新功能测试
# ════════════════════════════════════════════════════════════

class TestNewFeatures:
    def test_save_as_draft(self):
        """暂存草稿不进入审核流程，状态为 draft。"""
        pid = _db.get_open_periods()[0]["id"]
        ok, msg = _db.submit_report(3, pid, 2800, None, None, "kmsteel", save_as_draft=True)
        assert ok
        assert "草稿" in msg
        reports = _db.get_my_reports(3)
        draft = next((r for r in reports if r["period_id"] == pid), None)
        assert draft is not None
        assert draft["status"] == "draft"

    def test_draft_not_visible_to_city(self):
        """草稿状态报表不出现在市级待审列表。"""
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel", save_as_draft=True)
        pending = _db.get_pending_reports("昆明")
        assert all(r["enterprise_id"] != 3 for r in pending)

    def test_draft_can_be_submitted(self):
        """草稿可以正式提交。"""
        pid = _db.get_open_periods()[0]["id"]
        _db.submit_report(3, pid, 2800, None, None, "kmsteel", save_as_draft=True)
        ok, msg = _db.submit_report(3, pid, 2800, None, None, "kmsteel", save_as_draft=False)
        assert ok
        reports = _db.get_my_reports(3)
        r = next(x for x in reports if x["period_id"] == pid)
        assert r["status"] == "submitted"

    def test_draft_skip_reason_validation(self):
        """暂存时人数减少不强制填原因。"""
        pid = _db.get_open_periods()[0]["id"]
        ok, msg = _db.submit_report(3, pid, 100, None, None, "kmsteel", save_as_draft=True)
        assert ok

    def test_get_all_reports_paginated(self):
        """分页查询返回正确格式。"""
        result = _db.get_all_reports(page=1, per_page=2)
        assert isinstance(result, dict)
        assert "items" in result
        assert "total" in result
        assert "pages" in result
        assert len(result["items"]) <= 2

    def test_pagination_page2(self):
        """第2页结果与第1页不重叠。"""
        r1 = _db.get_all_reports(page=1, per_page=2)
        r2 = _db.get_all_reports(page=2, per_page=2)
        ids1 = {r["id"] for r in r1["items"]}
        ids2 = {r["id"] for r in r2["items"]}
        assert ids1.isdisjoint(ids2)

    def test_export_xlsx_route(self, client):
        login(client, "yn_province")
        rv = client.get("/province/export_xlsx")
        assert rv.status_code == 200
        assert "spreadsheetml" in rv.content_type

    def test_monitor_route(self, client):
        login(client, "yn_province")
        rv = client.get("/province/monitor")
        assert rv.status_code == 200
        assert "监控" in rv.data.decode()

    def test_404_page(self, client):
        login(client, "yn_province")
        rv = client.get("/nonexistent_page_xyz")
        assert rv.status_code == 404
        assert "404" in rv.data.decode()

    def test_submit_draft_via_route(self, client):
        """通过路由提交草稿。"""
        login(client, "kmsteel")
        pid = _db.get_open_periods()[0]["id"]
        rv = client.post("/enterprise/submit", data={
            "period_id": pid,
            "employees_current": 2800,
            "action": "draft",
        }, follow_redirects=True)
        assert rv.status_code == 200
        assert "草稿" in rv.data.decode()

    def test_reports_page_pagination(self, client):
        """省级报表页带 page 参数不报错。"""
        login(client, "yn_province")
        rv = client.get("/province/reports?page=1")
        assert rv.status_code == 200
        rv2 = client.get("/province/reports?page=99")
        assert rv2.status_code == 200
