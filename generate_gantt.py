import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch

matplotlib.rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'DejaVu Sans']
matplotlib.rcParams['axes.unicode_minus'] = False

fig, ax = plt.subplots(figsize=(28, 12))

people = [
    'A  组长',
    'B  后端·企业模块',
    'C  后端·审核流转',
    'D  后端·数据/接口',
    'E  前端·企业端',
    'F  前端·市级端',
    'G  前端·省级/大屏',
    'H  数据库·性能',
    'I   测试',
    'J  移动端·运维',
]
n_people = len(people)
n_weeks = 15

# Phase background bands: (start_week, end_week, label, bg_color)
phase_bands = [
    (1,  1,  '阶段0\n准备',     '#EBF5FB'),
    (2,  3,  '阶段1\n基础框架', '#EAFAF1'),
    (4,  6,  '阶段2\n企业端',   '#FEF9E7'),
    (7,  7,  '阶段3\n市级',     '#FEF5E7'),
    (8,  10, '阶段4\n省级',     '#F4ECF7'),
    (11, 11, '阶段5\n接口',     '#FDEDEC'),
    (12, 12, '缓冲',            '#F2F3F4'),
    (13, 14, '阶段6\n移动端',   '#E8F4F8'),
    (15, 15, '阶段7\n上线',     '#E9F7EF'),
]

# Bar colors indexed by phase key
C = {
    0: '#5DADE2',
    1: '#27AE60',
    2: '#D4AC0D',
    3: '#E67E22',
    4: '#8E44AD',
    5: '#E74C3C',
    'buf': '#7F8C8D',
    6: '#2E86C1',
    7: '#1E8449',
}

# Tasks: (person_idx, label, start_week, duration_weeks, phase_key)
tasks = [
    # A 组长
    (0, '架构设计&环境搭建',   1,  1, 0),
    (0, 'JWT认证&Security配置', 2,  2, 1),
    (0, '系统监控',             9,  1, 4),
    (0, '集成联调统筹',        12,  1, 'buf'),
    (0, '上线统筹&UAT',        15,  1, 7),

    # B 后端·企业模块
    (1, 'E-R建模辅助',          1,  1, 0),
    (1, '用户&角色管理API',     2,  2, 1),
    (1, '企业备案&填报API',     4,  3, 2),
    (1, '数据查询&密码修改',    7,  1, 3),

    # C 后端·审核流转
    (2, 'RBAC权限模型',         2,  2, 1),
    (2, '市级审核API',          7,  1, 3),
    (2, '省级报表管理API',      8,  3, 4),
    (2, '接口联调',            11,  1, 5),

    # D 后端·数据&接口
    (3, '调查期管理API',        2,  1, 1),
    (3, '条件联动校验',         5,  2, 2),
    (3, '数据汇总&查询&导出',   8,  3, 4),
    (3, '国家接口对接',        11,  1, 5),

    # E 前端·企业端
    (4, '登录&路由权限',        2,  2, 1),
    (4, '企业填报UI',           4,  3, 2),
    (4, '查询&通知UI',          7,  1, 3),

    # F 前端·市级端
    (5, '公共组件库',           3,  1, 1),
    (5, '市级审核UI',           7,  1, 3),
    (5, '通知&调查期管理UI',    8,  3, 4),

    # G 前端·省级&大屏
    (6, '省级管理界面',         8,  2, 4),
    (6, 'ECharts数据大屏',     10,  1, 4),
    (6, '前端集成联调',        11,  2, 5),

    # H 数据库&性能
    (7, 'E-R建模&初始Schema',   1,  1, 0),
    (7, '查询优化&索引',        8,  2, 4),
    (7, 'Excel导出',           10,  1, 4),
    (7, '数据库集群&备份',     15,  1, 7),

    # I 测试
    (8, '测试方案制定',          1,  1, 0),
    (8, '单元测试·企业模块',    3,  4, 2),
    (8, '集成&回归测试',        7,  5, 3),
    (8, '综合联调测试',        12,  1, 'buf'),
    (8, '性能&安全&UAT',       15,  1, 7),

    # J 移动端&运维
    (9, 'CI/CD&Docker环境',     1,  1, 0),
    (9, '移动端响应式适配',    13,  2, 6),
    (9, 'Nginx部署&上线',      15,  1, 7),
]

milestones = [
    (3,  'M1\n账户体系'),
    (6,  'M2\n企业端'),
    (7,  'M3\n市级'),
    (10, 'M4\n省级'),
    (11, 'M5\n接口'),
    (14, 'M6\n移动端'),
    (15, 'M7\n上线'),
]

# Draw phase backgrounds + top labels
for sw, ew, label, bg in phase_bands:
    ax.axvspan(sw - 0.5, ew + 0.5, color=bg, alpha=0.6, zorder=0)
    ax.text((sw + ew) / 2, n_people + 0.05, label,
            ha='center', va='bottom', fontsize=8, color='#444444')

# Draw task bars
bar_h = 0.55
for pidx, label, sw, dur, phase in tasks:
    y = n_people - 1 - pidx
    x0 = sw - 0.5
    color = C.get(phase, '#AAAAAA')
    patch = FancyBboxPatch(
        (x0, y - bar_h / 2), dur, bar_h,
        boxstyle='round,pad=0.04',
        facecolor=color, edgecolor='white', linewidth=0.8,
        alpha=0.92, zorder=2
    )
    ax.add_patch(patch)
    fs = 6.8 if dur >= 2 else 5.8
    ax.text(x0 + dur / 2, y, label,
            ha='center', va='center', fontsize=fs,
            color='white', fontweight='bold', zorder=3)

# Draw milestone diamonds
for week, label in milestones:
    ax.plot(week, -0.75, 'D', color='#C0392B', markersize=9, zorder=5)
    ax.text(week, -1.05, label,
            ha='center', va='top', fontsize=7.2,
            color='#C0392B', fontweight='bold')

# Grid lines
for w in range(1, n_weeks + 2):
    ax.axvline(w - 0.5, color='#DDDDDD', linewidth=0.5, zorder=1)

# Axes
ax.set_xlim(0.5, n_weeks + 0.5)
ax.set_ylim(-1.8, n_people + 1)
ax.set_xticks(range(1, n_weeks + 1))
ax.set_xticklabels([f'第{i}周' for i in range(1, n_weeks + 1)], fontsize=9)
ax.set_yticks(range(n_people))
ax.set_yticklabels(people[::-1], fontsize=10)
ax.xaxis.set_ticks_position('top')
ax.xaxis.set_label_position('top')
ax.tick_params(axis='x', which='both', length=0)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['bottom'].set_visible(False)

ax.set_title(
    '云南省企业就业失业数据采集系统 — 项目甘特图（15周 · 10人团队）',
    fontsize=13, fontweight='bold', pad=22
)

legend_handles = [
    mpatches.Patch(color=C[0],     label='阶段0 准备'),
    mpatches.Patch(color=C[1],     label='阶段1 基础框架'),
    mpatches.Patch(color=C[2],     label='阶段2 企业端'),
    mpatches.Patch(color=C[3],     label='阶段3 市级'),
    mpatches.Patch(color=C[4],     label='阶段4 省级'),
    mpatches.Patch(color=C[5],     label='阶段5 接口'),
    mpatches.Patch(color=C['buf'], label='缓冲周'),
    mpatches.Patch(color=C[6],     label='阶段6 移动端'),
    mpatches.Patch(color=C[7],     label='阶段7 上线'),
    mpatches.Patch(color='#C0392B',label='里程碑'),
]
ax.legend(handles=legend_handles, loc='lower right',
          fontsize=8.5, ncol=5, framealpha=0.9, edgecolor='#CCCCCC')

plt.tight_layout()
plt.savefig('E:/code/SPM/项目甘特图.png', dpi=150,
            bbox_inches='tight', facecolor='white')
plt.close()
print('甘特图已生成')
