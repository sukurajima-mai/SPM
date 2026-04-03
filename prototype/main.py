"""
云南省企业就业失业数据采集系统 — Agent 原型演示
基于 Claude API + Tool Use 实现三种角色的自然语言交互
"""
import os
import sys
import json
import anthropic
import db

# ─────────────────────────────────────────────
# 工具定义（JSON Schema）
# ─────────────────────────────────────────────

TOOLS_ENTERPRISE = [
    {
        "name": "view_survey_periods",
        "description": "查看所有调查期列表及其开放状态",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "view_my_reports",
        "description": "查看本企业所有调查期的报表及审核状态",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "submit_report",
        "description": "向指定调查期提交就业数据报表。若本期就业人数少于建档期，必须填写 reason_type 和 reason。",
        "input_schema": {
            "type": "object",
            "properties": {
                "period_id": {
                    "type": "integer",
                    "description": "调查期 ID（从 view_survey_periods 获取）"
                },
                "employees_current": {
                    "type": "integer",
                    "description": "本调查期当前就业人数"
                },
                "reason_type": {
                    "type": "string",
                    "description": "就业减少类型，如：自然减员、经济性裁员、关闭破产等"
                },
                "reason": {
                    "type": "string",
                    "description": "就业减少具体原因说明"
                },
            },
            "required": ["period_id", "employees_current"],
        },
    },
    {
        "name": "view_notifications",
        "description": "查看省级和本市发布的通知公告",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]

TOOLS_CITY = [
    {
        "name": "list_pending_reports",
        "description": "列出本市所有待市级审核的企业报表",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "review_report",
        "description": "审核（通过或退回）一份企业报表",
        "input_schema": {
            "type": "object",
            "properties": {
                "report_id": {
                    "type": "integer",
                    "description": "报表 ID"
                },
                "action": {
                    "type": "string",
                    "enum": ["approve", "reject"],
                    "description": "approve=审核通过，reject=退回修改"
                },
                "comment": {
                    "type": "string",
                    "description": "审核意见（退回时必填）"
                },
            },
            "required": ["report_id", "action", "comment"],
        },
    },
    {
        "name": "view_notifications",
        "description": "查看省级和本市发布的通知公告",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]

TOOLS_PROVINCE = [
    {
        "name": "list_all_reports",
        "description": "查询全省报表，可按状态、城市、调查期筛选",
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "报表状态筛选：draft | submitted | city_approved | province_approved | rejected"
                },
                "city": {
                    "type": "string",
                    "description": "城市筛选，如：昆明、曲靖、玉溪"
                },
                "period_id": {
                    "type": "integer",
                    "description": "调查期 ID 筛选"
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_statistics",
        "description": "获取全省就业数据汇总统计（按城市、按报表状态）",
        "input_schema": {
            "type": "object",
            "properties": {
                "period_id": {
                    "type": "integer",
                    "description": "调查期 ID（可选，不填则汇总所有期）"
                }
            },
            "required": [],
        },
    },
    {
        "name": "view_survey_periods",
        "description": "查看所有调查期列表",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "create_survey_period",
        "description": "新增一个调查期",
        "input_schema": {
            "type": "object",
            "properties": {
                "name":        {"type": "string", "description": "调查期名称，如：2026年4月调查期"},
                "period_type": {"type": "string",
                                "enum": ["monthly", "bimonthly_first", "bimonthly_second"],
                                "description": "monthly=月度；bimonthly_first=上半月；bimonthly_second=下半月"},
                "start_date":  {"type": "string", "description": "开始日期 YYYY-MM-DD"},
                "end_date":    {"type": "string", "description": "截止日期 YYYY-MM-DD"},
            },
            "required": ["name", "period_type", "start_date", "end_date"],
        },
    },
    {
        "name": "list_enterprises",
        "description": "查看全省（或某城市）的企业列表",
        "input_schema": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市筛选（可选）"}
            },
            "required": [],
        },
    },
    {
        "name": "publish_notification",
        "description": "发布一条通知公告",
        "input_schema": {
            "type": "object",
            "properties": {
                "title":   {"type": "string", "description": "通知标题（50字以内）"},
                "content": {"type": "string", "description": "通知正文（2000字以内）"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "view_notifications",
        "description": "查看所有通知公告",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
]


# ─────────────────────────────────────────────
# 工具执行分发
# ─────────────────────────────────────────────

def execute_tool(tool_name: str, tool_input: dict, user: dict) -> str:
    role = user["role"]
    username = user["username"]

    if tool_name == "view_survey_periods":
        return db.tool_view_survey_periods()

    if tool_name == "view_notifications":
        city = user.get("city") or user.get("enterprise_city")
        return db.tool_view_notifications(city)

    # ── 企业 ────────────────────────────────────
    if tool_name == "view_my_reports":
        return db.tool_view_my_reports(user["enterprise_id"])

    if tool_name == "submit_report":
        return db.tool_submit_report(
            enterprise_id=user["enterprise_id"],
            period_id=tool_input["period_id"],
            employees_current=tool_input["employees_current"],
            reason_type=tool_input.get("reason_type"),
            reason=tool_input.get("reason"),
            username=username,
        )

    # ── 市级 ────────────────────────────────────
    if tool_name == "list_pending_reports":
        return db.tool_list_pending_reports(user["city"])

    if tool_name == "review_report":
        return db.tool_review_report(
            report_id=tool_input["report_id"],
            action=tool_input["action"],
            comment=tool_input.get("comment", ""),
            reviewer=username,
            reviewer_city=user["city"],
        )

    # ── 省级 ────────────────────────────────────
    if tool_name == "list_all_reports":
        return db.tool_list_all_reports(
            status=tool_input.get("status"),
            city=tool_input.get("city"),
            period_id=tool_input.get("period_id"),
        )

    if tool_name == "get_statistics":
        return db.tool_get_statistics(tool_input.get("period_id"))

    if tool_name == "create_survey_period":
        return db.tool_create_survey_period(
            name=tool_input["name"],
            period_type=tool_input["period_type"],
            start_date=tool_input["start_date"],
            end_date=tool_input["end_date"],
        )

    if tool_name == "list_enterprises":
        return db.tool_list_enterprises(tool_input.get("city"))

    if tool_name == "publish_notification":
        return db.tool_publish_notification(
            title=tool_input["title"],
            content=tool_input["content"],
            publisher=username,
            publisher_city=user.get("city"),
        )

    return json.dumps({"error": f"未知工具: {tool_name}"}, ensure_ascii=False)


# ─────────────────────────────────────────────
# 系统提示词
# ─────────────────────────────────────────────

def build_system_prompt(user: dict) -> str:
    role = user["role"]
    username = user["username"]

    base = (
        "你是《云南省企业就业失业数据采集系统》的智能助手。"
        "请用中文简洁友好地与用户交流。"
        "通过调用工具来完成用户请求，并将结果以易读的中文格式呈现给用户。"
        "不要把原始 JSON 直接输出给用户，请整理成清晰的表格或列表形式。"
    )

    if role == "enterprise":
        ent_name = user.get("enterprise_name", "")
        ent_city = user.get("enterprise_city", "")
        return (
            f"{base}\n\n"
            f"当前登录用户：{username}（企业用户）\n"
            f"所属企业：{ent_name}（{ent_city}）\n\n"
            "你可以帮助该企业用户：\n"
            "1. 查看当前开放的调查期\n"
            "2. 提交月度就业数据报表\n"
            "3. 查看历史报表及审核状态\n"
            "4. 查看省市发布的通知公告\n\n"
            "注意：若本期就业人数少于建档期，必须提供减少原因。"
        )

    if role == "city":
        return (
            f"{base}\n\n"
            f"当前登录用户：{username}（市级审核员，{user['city']}）\n\n"
            "你可以帮助该用户：\n"
            "1. 查看本市待审核的企业报表\n"
            "2. 审核通过或退回企业报表\n"
            "3. 查看通知公告\n\n"
            "退回报表时必须填写审核意见，说明退回原因。"
        )

    # province
    return (
        f"{base}\n\n"
        f"当前登录用户：{username}（省级管理员）\n\n"
        "你可以帮助该用户：\n"
        "1. 查看全省报表，支持按城市/状态/调查期筛选\n"
        "2. 查看全省就业数据汇总统计\n"
        "3. 新增调查期（月度或半月度）\n"
        "4. 查看企业列表\n"
        "5. 发布通知公告\n"
        "6. 查看所有通知"
    )


def get_tools_for_role(role: str) -> list:
    if role == "enterprise":
        return TOOLS_ENTERPRISE
    if role == "city":
        return TOOLS_CITY
    return TOOLS_PROVINCE


# ─────────────────────────────────────────────
# Agent 主循环
# ─────────────────────────────────────────────

def run_agent(user: dict):
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    tools = get_tools_for_role(user["role"])
    system = build_system_prompt(user)
    messages = []

    role_label = {"enterprise": "企业", "city": "市级", "province": "省级"}[user["role"]]
    print(f"\n  已登录为【{role_label}用户】{user['username']}", end="")
    if user.get("enterprise_name"):
        print(f"  —  {user['enterprise_name']}", end="")
    print("\n  输入 'exit' 或 'quit' 退出\n")

    while True:
        try:
            user_input = input("你: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出。")
            break

        if user_input.lower() in ("exit", "quit", "退出"):
            print("再见！")
            break
        if not user_input:
            continue

        messages.append({"role": "user", "content": user_input})

        # ── agentic loop ────────────────────────
        while True:
            response = client.messages.create(
                model="claude-opus-4-6",
                max_tokens=4096,
                system=system,
                tools=tools,
                messages=messages,
            )

            # 收集本轮 assistant 内容
            assistant_content = response.content
            messages.append({"role": "assistant", "content": assistant_content})

            # 输出文本块
            for block in assistant_content:
                if block.type == "text" and block.text:
                    print(f"\nAssistant: {block.text}\n")

            # 无工具调用 → 对话结束
            if response.stop_reason != "tool_use":
                break

            # 执行工具
            tool_results = []
            for block in assistant_content:
                if block.type != "tool_use":
                    continue
                print(f"  [调用工具] {block.name}({json.dumps(block.input, ensure_ascii=False)})")
                result = execute_tool(block.name, block.input, user)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            messages.append({"role": "user", "content": tool_results})


# ─────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────

DEMO_ACCOUNTS = """
┌──────────────┬───────────┬──────────────────────────────┬──────┐
│ 角色         │ 用户名    │ 说明                         │ 密码 │
├──────────────┼───────────┼──────────────────────────────┼──────┤
│ 企业用户     │ ybyao     │ 云南白药集团                 │123456│
│              │ yntongye  │ 云南铜业                     │123456│
│              │ kmsteel   │ 昆明钢铁                     │123456│
│              │ yxtobacco │ 玉溪红塔烟草                 │123456│
├──────────────┼───────────┼──────────────────────────────┼──────┤
│ 市级审核员   │ km_admin  │ 昆明市                       │123456│
│              │ yx_admin  │ 玉溪市                       │123456│
├──────────────┼───────────┼──────────────────────────────┼──────┤
│ 省级管理员   │ yn_province│ 云南省人社厅                │123456│
└──────────────┴───────────┴──────────────────────────────┴──────┘
"""

def main():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("错误：请先设置环境变量 ANTHROPIC_API_KEY")
        sys.exit(1)

    db.init_db()

    print("=" * 60)
    print("  云南省企业就业失业数据采集系统  —  Agent 原型演示")
    print("=" * 60)
    print(DEMO_ACCOUNTS)

    for _ in range(3):
        username = input("请输入用户名: ").strip()
        password = input("请输入密码: ").strip()
        user = db.login(username, password)
        if user:
            run_agent(dict(user))
            return
        print("用户名或密码错误，请重试。\n")

    print("登录失败次数过多，已退出。")


if __name__ == "__main__":
    main()
