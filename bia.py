#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bia.py — 从体重 + 生物电阻抗估算身体成分（体脂/肌肉/水分/骨量/骨骼肌/皮下脂肪）

只做数学，不碰蓝牙、不碰网络、不依赖第三方库。

公式来源（均为公开发表的回归方程，系数按原文实现）：
  - Segal K.R. et al. (1988) "Lean body mass estimation by bioelectrical impedance
    analysis: a four-site cross-validation study". Am J Clin Nutr 47(1):7-14.
    男/女各两式，按体脂率阈值二次判定（<20% 男 / <30% 女 用第一式）。
  - Deurenberg P. et al. (1991) "Body mass index as a measure of body fatness:
    age- and sex-specific prediction formulas". Br J Nutr 65(2):105-114.
    无阻抗时的兜底估算，误差明显更大，只能当粗估。

已知局限（务必读）：
  1. 这些方程是群体回归，个体误差通常在 ±3~5 个百分点，不能当医学结论。
  2. 阻抗测量对状态极度敏感：喝水、进食、运动、洗澡、女性生理周期都会让结果漂 1~3%。
     固定条件（晨起、空腹、排空、未运动）才有可比性。
  3. 体脂率被 clamp 在合理区间内，极端体型（健美/重度肥胖）会失真。
  4. 骨量/肌肉/水分是按固定比例从 FFM 推的，不是独立测量值。

用法：
    python bia.py --weight 72.85 --height 174 --age 22 --sex male --imp 543 486
    python bia.py --weight 60 --height 165 --age 30 --sex female --json
    python bia.py --records records.jsonl --height 174 --age 22 --sex male
"""
from __future__ import annotations

import argparse
import json
import sys

__version__ = "1.0.0"

# 合理阻抗范围（欧姆）。低于 100 通常是电极没接触好，高于 1500 基本是开路。
RESISTANCE_MIN = 100.0
RESISTANCE_MAX = 1500.0


# ---------------------------------------------------------------------------
# 基础
# ---------------------------------------------------------------------------
def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def is_male(sex) -> bool:
    """兼容 male/m/man/男/1 这几种写法。"""
    return str(sex).strip().lower() in {"male", "m", "man", "男", "1", "true"}


def first_valid_resistance(impedances) -> float | None:
    """多路电极取第一路落在合理区间的值。

    秤一般给 2 路（左右脚），两路都是同一个人的躯干+下肢回路，
    取第一路即可；两路差异过大说明接触不良，调用方可自行判断。
    """
    for v in impedances or []:
        try:
            r = float(v)
        except (TypeError, ValueError):
            continue
        if RESISTANCE_MIN <= r <= RESISTANCE_MAX:
            return r
    return None


def _pct_mass(weight_kg: float, percent: float) -> float:
    return weight_kg * percent / 100.0


# ---------------------------------------------------------------------------
# 两个模型
# ---------------------------------------------------------------------------
def deurenberg_body_fat_percent(weight_kg: float, height_cm: float, age: int, sex) -> float:
    """纯 BMI 经验式（无阻抗时的兜底）。"""
    bmi = weight_kg / ((height_cm / 100.0) ** 2)
    return (1.20 * bmi) + (0.23 * age) - (10.8 * (1 if is_male(sex) else 0)) - 5.4


def segal_ffm(weight_kg: float, height_cm: float, age: int, sex, resistance_ohm: float):
    """Segal 四式：先按性别算去脂体重，再按体脂阈值决定用哪一条。

    返回 (去脂体重 kg, 模型名)。
    """
    h2 = height_cm * height_cm

    if is_male(sex):
        # 3a：体脂 < 20%
        ffm = (9.33285 + 0.00066360 * h2 - 0.02117 * resistance_ohm
               + 0.62854 * weight_kg - 0.12380 * age)
        bf = 100.0 * (weight_kg - ffm) / weight_kg
        if bf < 20.0:
            return ffm, "segal_3a_male_lt20"
        # 3b：体脂 >= 20%
        ffm = (14.52435 + 0.00088580 * h2 - 0.02999 * resistance_ohm
               + 0.42688 * weight_kg - 0.07002 * age)
        return ffm, "segal_3b_male_ge20"

    # 3c：体脂 < 30%
    ffm = (10.43485 + 0.00064602 * h2 - 0.01397 * resistance_ohm
           + 0.42087 * weight_kg)
    bf = 100.0 * (weight_kg - ffm) / weight_kg
    if bf < 30.0:
        return ffm, "segal_3c_female_lt30"
    # 3d：体脂 >= 30%
    ffm = (9.37938 + 0.00091186 * h2 - 0.01466 * resistance_ohm
           + 0.29990 * weight_kg - 0.07012 * age)
    return ffm, "segal_3d_female_ge30"


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def estimate_body_composition(weight_kg, height_cm, age, sex, impedances=None) -> dict | None:
    """返回该次测量的全部身体成分；参数不合法或缺失返回 None。

    :param weight_kg:   体重（kg）
    :param height_cm:   身高（cm）
    :param age:         年龄（岁）
    :param sex:         male/female（也接受 男/女/1/0/M/F）
    :param impedances:  阻抗数组（欧姆），可为空；为空则退化成 BMI 经验式
    """
    try:
        weight = float(weight_kg)
        height = float(height_cm)
        age_i = int(age)
    except (TypeError, ValueError):
        return None
    if weight <= 0 or height <= 0 or age_i <= 0:
        return None

    resistance = first_valid_resistance(impedances)

    if resistance is not None:
        ffm, model = segal_ffm(weight, height, age_i, sex, resistance)
        # 防公式跑飞：去脂体重不该小于 35% 体重，也不该超过 97%
        ffm = _clamp(ffm, weight * 0.35, weight * 0.97)
        body_fat = 100.0 * (weight - ffm) / weight
    else:
        body_fat = deurenberg_body_fat_percent(weight, height, age_i, sex)
        ffm = weight * (1.0 - body_fat / 100.0)
        model = "deurenberg_bmi_fallback"

    body_fat = _clamp(body_fat, 3.0 if is_male(sex) else 8.0, 60.0)
    fat_mass = _pct_mass(weight, body_fat)
    ffm = weight - fat_mass

    # 以下是按固定比例从去脂体重推导的估算值，不是独立测量
    bone_percent = 4.5 if is_male(sex) else 4.0
    muscle_percent = _clamp(100.0 - body_fat - bone_percent, 20.0, 95.0)

    lean = 100.0 - body_fat
    water_percent = _clamp(lean * 0.70, 25.0, 80.0)
    protein_percent = _clamp(lean * 0.238, 5.0, 35.0)
    skeletal_percent = _clamp(muscle_percent * 0.527, 10.0, 70.0)
    subcut_percent = _clamp(body_fat * 0.72, 1.0, body_fat)

    return {
        "model": model,
        "resistance_ohm": round(resistance, 2) if resistance is not None else None,
        "weight_kg": round(weight, 2),
        "bmi": round(weight / ((height / 100.0) ** 2), 1),
        "body_fat_percent": round(body_fat, 1),
        "fat_mass_kg": round(fat_mass, 1),
        "fat_free_mass_kg": round(ffm, 1),
        "muscle_percent": round(muscle_percent, 1),
        "muscle_mass_kg": round(_pct_mass(weight, muscle_percent), 1),
        "water_percent": round(water_percent, 1),
        "water_mass_kg": round(_pct_mass(weight, water_percent), 1),
        "protein_percent": round(protein_percent, 1),
        "bone_percent": round(bone_percent, 1),
        "bone_mass_kg": round(_pct_mass(weight, bone_percent), 1),
        "skeletal_muscle_percent": round(skeletal_percent, 1),
        "skeletal_muscle_mass_kg": round(_pct_mass(weight, skeletal_percent), 1),
        "subcutaneous_fat_percent": round(subcut_percent, 1),
        "subcutaneous_fat_mass_kg": round(_pct_mass(weight, subcut_percent), 1),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _fmt(result: dict) -> str:
    rows = [
        ("模型", result["model"]),
        ("阻抗", f'{result["resistance_ohm"]} Ω' if result["resistance_ohm"] else "（无，已退化为 BMI 估算）"),
        ("体重", f'{result["weight_kg"]} kg'),
        ("BMI", result["bmi"]),
        ("体脂率", f'{result["body_fat_percent"]} %  ({result["fat_mass_kg"]} kg)'),
        ("肌肉率", f'{result["muscle_percent"]} %  ({result["muscle_mass_kg"]} kg)'),
        ("骨骼肌", f'{result["skeletal_muscle_percent"]} %  ({result["skeletal_muscle_mass_kg"]} kg)'),
        ("水分", f'{result["water_percent"]} %  ({result["water_mass_kg"]} kg)'),
        ("蛋白质", f'{result["protein_percent"]} %'),
        ("骨量", f'{result["bone_percent"]} %  ({result["bone_mass_kg"]} kg)'),
        ("皮下脂肪", f'{result["subcutaneous_fat_percent"]} %  ({result["subcutaneous_fat_mass_kg"]} kg)'),
    ]
    width = max(len(k) for k, _ in rows)
    return "\n".join(f"{k.ljust(width)}  {v}" for k, v in rows)


def _records_mode(path: str, height: float, age: int, sex: str) -> int:
    """从 jsonl 批量算：每行至少要有 weight_kg，阻抗字段名兼容 imp_1/imp_2 与 adc。"""
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                print(f"[skip] 不是合法 JSON: {line[:60]}", file=sys.stderr)
                continue
            imps = [rec.get("imp_1"), rec.get("imp_2")]
            if not any(imps):
                imps = rec.get("adc") or []
            out = estimate_body_composition(rec.get("weight_kg"), height, age, sex, imps)
            if out is None:
                continue
            out["ts"] = rec.get("ts")
            out["user_id"] = rec.get("user_id")
            print(json.dumps(out, ensure_ascii=False))
            n += 1
    return n


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="从体重+阻抗估算身体成分（Segal / Deurenberg）")
    p.add_argument("--weight", type=float, help="体重 kg")
    p.add_argument("--height", type=float, help="身高 cm")
    p.add_argument("--age", type=int, help="年龄")
    p.add_argument("--sex", default="male", help="male / female（也接受 男/女/1/0）")
    p.add_argument("--imp", type=float, nargs="*", help="阻抗（欧姆），可给多路，如 --imp 543 486")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.add_argument("--records", help="批量模式：jsonl 文件路径（每行一条记录）")
    p.add_argument("--version", action="version", version=f"bia {__version__}")
    args = p.parse_args(argv)

    if args.records:
        if args.height is None or args.age is None:
            p.error("--records 模式需要同时给 --height 和 --age")
        n = _records_mode(args.records, args.height, args.age, args.sex)
        print(f"[ok] 共计算 {n} 条", file=sys.stderr)
        return 0

    if args.weight is None or args.height is None or args.age is None:
        p.error("需要 --weight / --height / --age（或用 --records 批量模式）")

    out = estimate_body_composition(args.weight, args.height, args.age, args.sex, args.imp)
    if out is None:
        print("参数不合法：体重/身高/年龄必须为正数", file=sys.stderr)
        return 2

    print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else _fmt(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
