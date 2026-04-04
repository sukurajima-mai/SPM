"""Flask 应用主入口 — 云南省企业就业失业数据采集系统（原型）"""
import csv
import io
from flask import (Flask, Blueprint, render_template, request, redirect,
                   url_for, session, flash, Response)
from functools import wraps
import db

app = Flask(__name__)
app.secret_key = "spm-dev-secret-2026"


# ─────────────────────────────────────────────
# 权限装饰器
# ─────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if "user" not in session:
                return redirect(url_for("login"))
            if session["user"]["role"] not in roles:
                flash("权限不足", "danger")
                return redirect(url_for("index"))
            return f(*args, **kwargs)
        return decorated
    return decorator


# ─────────────────────────────────────────────
# 公共路由
# ─────────────────────────────────────────────

@app.route("/")
def index():
    if "user" not in session:
        return redirect(url_for("login"))
    role = session["user"]["role"]
    return redirect(url_for(f"{role}.dashboard"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user" in session:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        user = db.login(username, password)
        if user:
            session["user"] = user
            return redirect(url_for("index"))
        flash("用户名或密码错误", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/change_password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old_pw  = request.form.get("old_password", "")
        new_pw  = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        if not new_pw or len(new_pw) < 6:
            flash("新密码长度至少为 6 位", "danger")
        elif new_pw != confirm:
            flash("两次输入的新密码不一致", "danger")
        else:
            ok, msg = db.change_password(session["user"]["username"], old_pw, new_pw)
            flash(msg, "success" if ok else "danger")
            if ok:
                return redirect(url_for("index"))
    return render_template("change_password.html", user=session["user"])


# ─────────────────────────────────────────────
# 企业端
# ─────────────────────────────────────────────

enterprise = Blueprint("enterprise", __name__, url_prefix="/enterprise")


@enterprise.before_request
def check_enterprise():
    if "user" not in session:
        return redirect(url_for("login"))
    if session["user"]["role"] != "enterprise":
        flash("权限不足：该页面仅限企业账号访问", "warning")
        return redirect(url_for("index"))


@enterprise.route("/")
def dashboard():
    user = session["user"]
    city = user.get("enterprise_city") or user.get("city")
    reports = db.get_my_reports(user["enterprise_id"])[:5]
    notices = db.get_notifications(city)[:5]
    return render_template("enterprise/dashboard.html",
                           user=user, reports=reports, notices=notices)


@enterprise.route("/submit", methods=["GET", "POST"])
def submit():
    user = session["user"]
    periods = db.get_open_periods()
    preselect_period = request.args.get("period_id", type=int)

    if request.method == "POST":
        period_id    = int(request.form.get("period_id", 0))
        emp_current  = int(request.form.get("employees_current", 0))
        reason_type  = request.form.get("reason_type", "").strip() or None
        reason       = request.form.get("reason", "").strip() or None

        ok, msg = db.submit_report(
            user["enterprise_id"], period_id, emp_current,
            reason_type, reason, user["username"]
        )
        flash(msg, "success" if ok else "danger")
        if ok:
            return redirect(url_for("enterprise.reports"))

    return render_template("enterprise/submit.html", user=user, periods=periods,
                           preselect_period=preselect_period)


@enterprise.route("/reports")
def reports():
    user = session["user"]
    reports = db.get_my_reports(user["enterprise_id"])
    return render_template("enterprise/reports.html", user=user, reports=reports)


@enterprise.route("/notifications")
def notifications():
    user = session["user"]
    city = user.get("enterprise_city") or user.get("city")
    notices = db.get_notifications(city)
    return render_template("enterprise/notifications.html", user=user, notices=notices)


app.register_blueprint(enterprise)


# ─────────────────────────────────────────────
# 市级端
# ─────────────────────────────────────────────

city_bp = Blueprint("city", __name__, url_prefix="/city")


@city_bp.before_request
def check_city():
    if "user" not in session:
        return redirect(url_for("login"))
    if session["user"]["role"] != "city":
        flash("权限不足：该页面仅限市级账号访问", "warning")
        return redirect(url_for("index"))


@city_bp.route("/")
def dashboard():
    user = session["user"]
    pending = db.get_pending_reports(user["city"])
    notices = db.get_notifications(user["city"])
    return render_template("city/dashboard.html",
                           user=user, pending=pending, notices=notices)


@city_bp.route("/report/<int:report_id>")
def report_detail(report_id):
    user = session["user"]
    report = db.get_report_detail(report_id)
    if not report or report["city"] != user["city"]:
        flash("报表不存在或无权查看", "danger")
        return redirect(url_for("city.dashboard"))
    return render_template("city/report_detail.html", user=user, report=report)


@city_bp.route("/review/<int:report_id>", methods=["POST"])
def review(report_id):
    user = session["user"]
    action  = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    ok, msg = db.review_report(report_id, action, comment,
                               user["username"], user["city"])
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("city.dashboard"))


@city_bp.route("/history")
def history():
    user = session["user"]
    reviewed = db.get_reviewed_reports(user["city"])
    return render_template("city/history.html", user=user, reviewed=reviewed)


@city_bp.route("/notify", methods=["GET", "POST"])
def notify():
    user = session["user"]
    if request.method == "POST":
        title   = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        if title and content:
            db.publish_notification(title, content, user["username"], user["city"])
            flash("通知发布成功", "success")
            return redirect(url_for("city.notify"))
        flash("标题和内容不能为空", "danger")
    notices = db.get_notifications(user["city"])
    return render_template("city/notify.html", user=user, notices=notices)


@city_bp.route("/notify/<int:notif_id>/delete", methods=["POST"])
def delete_notify(notif_id):
    user = session["user"]
    ok, msg = db.delete_notification(notif_id, "city", user["city"])
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("city.notify"))


@city_bp.route("/notify/<int:notif_id>/edit", methods=["GET", "POST"])
def edit_notify(notif_id):
    user = session["user"]
    conn = db.get_conn()
    n = conn.execute("SELECT * FROM notifications WHERE id=? AND is_deleted=0", (notif_id,)).fetchone()
    conn.close()
    if not n or n["publisher_role"] != "city" or n["publisher_city"] != user["city"]:
        flash("通知不存在或无权编辑", "danger")
        return redirect(url_for("city.notify"))
    if request.method == "POST":
        title   = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        if not title or not content:
            flash("标题和内容不能为空", "danger")
        else:
            ok, msg = db.update_notification(notif_id, title, content, "city", user["city"])
            flash(msg, "success" if ok else "danger")
            if ok:
                return redirect(url_for("city.notify"))
    return render_template("city/edit_notify.html", user=user, n=dict(n))


app.register_blueprint(city_bp)


# ─────────────────────────────────────────────
# 省级端
# ─────────────────────────────────────────────

province_bp = Blueprint("province", __name__, url_prefix="/province")


@province_bp.before_request
def check_province():
    if "user" not in session:
        return redirect(url_for("login"))
    if session["user"]["role"] != "province":
        flash("权限不足：该页面仅限省级账号访问", "warning")
        return redirect(url_for("index"))


@province_bp.route("/")
def dashboard():
    user = session["user"]
    periods = db.get_survey_periods()
    period_id = request.args.get("period_id", type=int)
    stats = db.get_statistics(period_id)
    return render_template("province/dashboard.html",
                           user=user, periods=periods,
                           stats=stats, selected_period=period_id)


@province_bp.route("/reports")
def reports():
    user = session["user"]
    status    = request.args.get("status") or None
    city      = request.args.get("city") or None
    period_id = request.args.get("period_id", type=int)
    reports   = db.get_all_reports(status, city, period_id)
    periods   = db.get_survey_periods()
    return render_template("province/reports.html",
                           user=user, reports=reports, periods=periods,
                           filter_status=status, filter_city=city,
                           filter_period=period_id)


@province_bp.route("/report/<int:report_id>")
def report_detail(report_id):
    user = session["user"]
    report = db.get_report_detail(report_id)
    if not report:
        flash("报表不存在", "danger")
        return redirect(url_for("province.reports"))
    return render_template("province/report_detail.html", user=user, report=report)


@province_bp.route("/review/<int:report_id>", methods=["POST"])
def review(report_id):
    user = session["user"]
    action  = request.form.get("action")
    comment = request.form.get("comment", "").strip()
    ok, msg = db.province_review_report(report_id, action, comment, user["username"])
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("province.reports", status="city_approved"))


@province_bp.route("/periods", methods=["GET", "POST"])
def periods():
    user = session["user"]
    if request.method == "POST":
        name        = request.form.get("name", "").strip()
        period_type = request.form.get("period_type", "monthly")
        start_date  = request.form.get("start_date", "")
        end_date    = request.form.get("end_date", "")
        if name and start_date and end_date:
            db.create_survey_period(name, period_type, start_date, end_date)
            flash("调查期创建成功", "success")
            return redirect(url_for("province.periods"))
        flash("请填写完整信息", "danger")
    all_periods = db.get_survey_periods()
    return render_template("province/periods.html", user=user, periods=all_periods)


@province_bp.route("/period/<int:period_id>/toggle", methods=["POST"])
def toggle_period(period_id):
    ok, msg = db.toggle_period(period_id)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("province.periods"))


@province_bp.route("/analytics")
def analytics():
    user = session["user"]
    data = db.get_analytics_data()
    return render_template("province/analytics.html", user=user, data=data)


@province_bp.route("/audit")
def audit():
    user = session["user"]
    logs = db.get_audit_log(100)
    return render_template("province/audit.html", user=user, logs=logs)


@province_bp.route("/enterprises")
def enterprises():
    user = session["user"]
    city = request.args.get("city") or None
    ents = db.get_enterprises(city)
    return render_template("province/enterprises.html",
                           user=user, enterprises=ents, filter_city=city)


@province_bp.route("/enterprises/new", methods=["GET", "POST"])
def enterprise_new():
    user = session["user"]
    if request.method == "POST":
        name     = request.form.get("name", "").strip()
        org_code = request.form.get("org_code", "").strip()
        city     = request.form.get("city", "").strip()
        industry = request.form.get("industry", "").strip()
        contact  = request.form.get("contact", "").strip()
        reg_emp  = request.form.get("registered_employees", type=int)

        if not all([name, org_code, city, industry, contact]) or reg_emp is None:
            flash("请填写所有必填字段", "danger")
        elif len(org_code) > 18:
            flash("组织机构代码不得超过 18 位", "danger")
        elif reg_emp < 0:
            flash("建档期在职人数不能为负数", "danger")
        else:
            ok, msg = db.create_enterprise(name, org_code, city, industry, contact, reg_emp)
            flash(msg, "success" if ok else "danger")
            if ok:
                return redirect(url_for("province.enterprises"))
    return render_template("province/enterprise_new.html", user=user)


@province_bp.route("/users")
def users():
    user = session["user"]
    all_users   = db.get_all_users()
    enterprises = db.get_enterprises()
    return render_template("province/users.html",
                           user=user, all_users=all_users, enterprises=enterprises)


@province_bp.route("/users/new", methods=["POST"])
def user_new():
    username      = request.form.get("username", "").strip()
    password      = request.form.get("password", "").strip()
    enterprise_id = request.form.get("enterprise_id", type=int)
    if not username or not password or not enterprise_id:
        flash("请填写用户名、密码并选择企业", "danger")
    elif len(password) < 6:
        flash("密码长度至少 6 位", "danger")
    else:
        ok, msg = db.create_enterprise_user(username, password, enterprise_id)
        flash(msg, "success" if ok else "danger")
    return redirect(url_for("province.users"))


@province_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
def toggle_user(user_id):
    ok, msg = db.toggle_user_active(user_id)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("province.users"))


@province_bp.route("/notify", methods=["GET", "POST"])
def notify():
    user = session["user"]
    if request.method == "POST":
        title   = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        if title and content:
            db.publish_notification(title, content, user["username"])
            flash("全省通知发布成功", "success")
            return redirect(url_for("province.notify"))
        flash("标题和内容不能为空", "danger")
    notices = db.get_notifications()
    return render_template("province/notify.html", user=user, notices=notices)


@province_bp.route("/notify/<int:notif_id>/delete", methods=["POST"])
def delete_notify(notif_id):
    user = session["user"]
    ok, msg = db.delete_notification(notif_id, "province")
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("province.notify"))


@province_bp.route("/notify/<int:notif_id>/edit", methods=["GET", "POST"])
def edit_notify(notif_id):
    user = session["user"]
    conn = db.get_conn()
    n = conn.execute("SELECT * FROM notifications WHERE id=? AND is_deleted=0", (notif_id,)).fetchone()
    conn.close()
    if not n or n["publisher_role"] != "province":
        flash("通知不存在或无权编辑", "danger")
        return redirect(url_for("province.notify"))
    if request.method == "POST":
        title   = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()
        if not title or not content:
            flash("标题和内容不能为空", "danger")
        else:
            ok, msg = db.update_notification(notif_id, title, content, "province")
            flash(msg, "success" if ok else "danger")
            if ok:
                return redirect(url_for("province.notify"))
    return render_template("province/edit_notify.html", user=user, n=dict(n))


@province_bp.route("/export")
def export_csv():
    user      = session["user"]
    status    = request.args.get("status") or None
    city      = request.args.get("city") or None
    period_id = request.args.get("period_id", type=int)
    reports   = db.get_all_reports(status, city, period_id)

    STATUS_ZH = {
        "draft": "草稿", "submitted": "待市审",
        "city_approved": "待省审", "rejected": "已退回",
        "province_approved": "已通过",
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["报表ID", "企业名称", "城市", "行业", "调查期",
                     "建档期人数", "调查期人数", "变动人数",
                     "减少类型", "减少原因", "状态", "提交时间", "审核意见"])
    for r in reports:
        diff = (r["employees_current"] or 0) - (r["employees_on_record"] or 0)
        writer.writerow([
            r["id"], r["enterprise_name"], r["city"], r["industry"],
            r["period_name"], r["employees_on_record"], r["employees_current"],
            diff, r["reason_type"] or "", r["reason"] or "",
            STATUS_ZH.get(r["status"], r["status"]),
            r["submitted_at"] or "", r["city_comment"] or "",
        ])

    output = buf.getvalue()
    # UTF-8 BOM 确保 Excel 正确识别中文
    response = Response(
        "\ufeff" + output,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=reports_export.csv"}
    )
    return response


@province_bp.route("/correct/<int:report_id>", methods=["GET", "POST"])
def correct(report_id):
    user = session["user"]
    report = db.get_report_detail(report_id)
    if not report:
        flash("报表不存在", "danger")
        return redirect(url_for("province.reports"))
    if report["status"] != "province_approved":
        flash("仅允许对省级已通过的报表进行纠错", "warning")
        return redirect(url_for("province.report_detail", report_id=report_id))

    if request.method == "POST":
        new_current     = request.form.get("employees_current", type=int)
        new_reason_type = request.form.get("reason_type", "").strip() or None
        new_reason      = request.form.get("reason", "").strip() or None

        if new_current is None or new_current < 0:
            flash("请输入有效的调查期人数", "danger")
        else:
            ok, msg = db.province_correct_report(
                report_id, new_current, new_reason_type, new_reason, user["username"]
            )
            flash(msg, "success" if ok else "danger")
            if ok:
                return redirect(url_for("province.report_detail", report_id=report_id))

    return render_template("province/correct.html", user=user, report=report)


app.register_blueprint(province_bp)


# ─────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────

if __name__ == "__main__":
    db.init_db()
    app.run(debug=True, port=5000)
