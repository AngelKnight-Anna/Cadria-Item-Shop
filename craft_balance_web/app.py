from flask import Flask, render_template, request, jsonify
import pulp as pl
import json

app = Flask(__name__)

# ============================================================
# 1. 基础数据（与你确认的需求书完全一致）
# ============================================================

CRAFTS = ["锻造", "护甲", "武器", "木工", "制皮", "裁缝", "镶嵌", "珠宝", "炼金", "附魔", "符文"]

# 工艺目标值分配顺序（余数按此顺序分配）
BALANCE_ORDER = ["符文", "附魔", "炼金", "珠宝", "镶嵌", "裁缝", "制皮", "木工", "武器", "护甲", "锻造"]

# 工匠类型定义
TYPE_CONFIG = {
    "氪金大师": {
        "label": "氪金大师",
        "skill_count": 3,
        "min_point": 18,
        "per_level": 9,
        "default_level": 32,
        "formula": lambda lv: 18 * 3 + 9 * (lv - 1)
    },
    "免费大师": {
        "label": "免费大师",
        "skill_count": 3,
        "min_point": 9,
        "per_level": 9,
        "default_level": 25,
        "formula": lambda lv: 9 * 3 + 9 * (lv - 1)
    },
    "免费巧手": {
        "label": "免费巧手",
        "skill_count": 2,
        "min_point": 7,
        "per_level": 7,
        "default_level": 25,
        "formula": lambda lv: 7 * 2 + 7 * (lv - 1)
    },
    "免费普通": {
        "label": "免费普通",
        "skill_count": 2,
        "min_point": 5,
        "per_level": 5,
        "default_level": 25,
        "formula": lambda lv: 5 * 2 + 5 * (lv - 1)
    }
}

# 所有工匠列表（按顺序：氪金大师 → 免费大师 → 免费巧手 → 免费普通）
WORKERS = [
    # 氪金大师（7人）
    {"id": "卡洛琳", "type": "氪金大师", "skills": ["裁缝", "珠宝", "附魔"]},
    {"id": "玛格丽特", "type": "氪金大师", "skills": ["木工", "制皮", "镶嵌"]},
    {"id": "乌玛", "type": "氪金大师", "skills": ["珠宝", "炼金", "符文"]},
    {"id": "哈维尔", "type": "氪金大师", "skills": ["制皮", "裁缝", "镶嵌"]},
    {"id": "瑞菲克", "type": "氪金大师", "skills": ["护甲", "木工", "附魔"]},
    {"id": "巴比特", "type": "氪金大师", "skills": ["锻造", "武器", "符文"]},
    {"id": "莫顿", "type": "氪金大师", "skills": ["武器", "镶嵌", "炼金"]},
    # 免费大师（6人）
    {"id": "玛德琳", "type": "免费大师", "skills": ["制皮", "炼金", "符文"]},
    {"id": "朱利安", "type": "免费大师", "skills": ["锻造", "裁缝", "珠宝"]},
    {"id": "古斯塔夫", "type": "免费大师", "skills": ["锻造", "护甲", "武器"]},
    {"id": "马卡斯", "type": "免费大师", "skills": ["护甲", "制皮", "裁缝"]},
    {"id": "妮可", "type": "免费大师", "skills": ["木工", "镶嵌", "珠宝"]},
    {"id": "艾萨克", "type": "免费大师", "skills": ["炼金", "附魔", "符文"]},
    # 免费巧手（4人）
    {"id": "丽卡", "type": "免费巧手", "skills": ["武器", "镶嵌"]},
    {"id": "艾琳娜", "type": "免费巧手", "skills": ["木工", "制皮"]},
    {"id": "克莱尔", "type": "免费巧手", "skills": ["镶嵌", "珠宝"]},
    {"id": "维吉尼亚", "type": "免费巧手", "skills": ["炼金", "附魔"]},
    # 免费普通（6人）
    {"id": "铁匠", "type": "免费普通", "skills": ["锻造", "武器"]},
    {"id": "护甲匠", "type": "免费普通", "skills": ["锻造", "护甲"]},
    {"id": "木匠", "type": "免费普通", "skills": ["武器", "木工"]},
    {"id": "皮匠", "type": "免费普通", "skills": ["护甲", "制皮"]},
    {"id": "裁缝", "type": "免费普通", "skills": ["裁缝", "镶嵌"]},
    {"id": "依妮德", "type": "免费普通", "skills": ["木工", "炼金"]},
]


# ============================================================
# 2. 配平计算核心函数
# ============================================================

def calculate_targets(total_points):
    """根据总点数计算各工艺目标值，按平衡顺序分配余数"""
    base = total_points // len(CRAFTS)
    remainder = total_points % len(CRAFTS)
    targets = {}
    for idx, craft in enumerate(CRAFTS):
        # 按平衡顺序，前 remainder 个工艺 +1
        if BALANCE_ORDER.index(craft) < remainder:
            targets[craft] = base + 1
        else:
            targets[craft] = base
    return targets


def solve_balance(selected_workers):
    """
    求解配平方案
    selected_workers: [{"id": "卡洛琳", "type": "氪金大师", "level": 32, "skills": [...]}, ...]
    返回: {"success": True, "result": {...}, "targets": {...}, "total_points": ..., "avg": ...}
    """
    # 计算总点数
    total_points = 0
    for w in selected_workers:
        config = TYPE_CONFIG[w["type"]]
        points = config["formula"](w["level"])
        w["total_points"] = points
        total_points += points

    # 计算各工艺目标值
    targets = calculate_targets(total_points)

    # 创建 PuLP 问题
    prob = pl.LpProblem("CraftBalance", pl.LpMinimize)

    # 决策变量 x[工匠id][工艺]
    x = {}
    for w in selected_workers:
        for craft in CRAFTS:
            x[(w["id"], craft)] = pl.LpVariable(
                f"{w['id']}_{craft}",
                lowBound=0,
                cat="Integer"
            )

    # 约束1：每个工匠只能在可学工艺上加点的总点数固定
    for w in selected_workers:
        prob += pl.lpSum(x[(w["id"], craft)] for craft in w["skills"]) == w["total_points"]

    # 约束2：不可学的工艺必须为0
    for w in selected_workers:
        for craft in CRAFTS:
            if craft not in w["skills"]:
                prob += x[(w["id"], craft)] == 0

    # 约束3：每个工匠每个可学工艺的最低点数
    for w in selected_workers:
        min_val = TYPE_CONFIG[w["type"]]["min_point"]
        for craft in w["skills"]:
            prob += x[(w["id"], craft)] >= min_val

    # 目标：各工艺总和与目标值的偏差最小化
    deviations = []
    for craft in CRAFTS:
        total = pl.lpSum(x[(w["id"], craft)] for w in selected_workers)
        pos = pl.LpVariable(f"pos_{craft}", lowBound=0)
        neg = pl.LpVariable(f"neg_{craft}", lowBound=0)
        prob += total - targets[craft] == pos - neg
        deviations.append(pos + neg)
    prob += pl.lpSum(deviations)

    # 求解
    prob.solve(pl.PULP_CBC_CMD(msg=False))

    if prob.status != 1:
        return {
            "success": False,
            "error": "求解失败，请检查工匠数据和约束条件"
        }

    # 提取结果
    result = {}
    for w in selected_workers:
        result[w["id"]] = {}
        for craft in CRAFTS:
            val = x[(w["id"], craft)].varValue
            result[w["id"]][craft] = int(val) if val is not None else 0

    # 计算各工艺实际总和
    actual_sums = {}
    for craft in CRAFTS:
        actual_sums[craft] = sum(result[w["id"]][craft] for w in selected_workers)

    return {
        "success": True,
        "result": result,
        "targets": targets,
        "actual_sums": actual_sums,
        "total_points": total_points,
        "avg": total_points / len(CRAFTS),
        "workers_detail": selected_workers
    }


# ============================================================
# 3. Flask 路由
# ============================================================

@app.route('/')
def index():
    """渲染主页面"""
    return render_template('index.html', crafts=CRAFTS, workers=WORKERS, types=TYPE_CONFIG)


@app.route('/api/workers', methods=['GET'])
def get_workers():
    """获取所有工匠数据（供前端渲染）"""
    return jsonify({
        "workers": WORKERS,
        "crafts": CRAFTS,
        "types": {k: {"label": v["label"], "default_level": v["default_level"]} for k, v in TYPE_CONFIG.items()}
    })


@app.route('/api/solve', methods=['POST'])
def solve():
    """接收勾选的工匠和等级，返回配平结果"""
    data = request.get_json()
    selections = data.get('selections', [])

    # 构建选中工匠列表
    selected = []
    for sel in selections:
        wid = sel.get('id')
        level = sel.get('level', 25)
        # 从 WORKERS 中查找
        worker_info = next((w for w in WORKERS if w["id"] == wid), None)
        if worker_info:
            selected.append({
                "id": wid,
                "type": worker_info["type"],
                "skills": worker_info["skills"],
                "level": level
            })

    if not selected:
        return jsonify({"success": False, "error": "至少选择一个工匠"})

    # 验证等级合法性
    for w in selected:
        if w["level"] < 1:
            return jsonify({"success": False, "error": f"{w['id']} 的等级必须 ≥ 1"})

    # 调用求解
    result = solve_balance(selected)
    return jsonify(result)


# ============================================================
# 4. 启动
# ============================================================

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)