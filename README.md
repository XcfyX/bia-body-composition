# bia-body-composition

从「体重 + 生物电阻抗」估算身体成分的纯 Python 实现：体脂率、脂肪量、去脂体重、肌肉量、骨骼肌、水分、蛋白质、骨量、皮下脂肪。

**零依赖、单文件、可直接当库用**，也能当命令行工具跑。

> Body composition estimation from weight + bioelectrical impedance (BIA).
> Pure Python, no dependencies. Implements Segal (1988) 4-equation model
> with Deurenberg (1991) BMI fallback.

---

## 为什么单独一个仓库

体脂秤的蓝牙协议千差万别，但**阻抗 → 身体成分这一步是共通的**：只要拿到体重、身高、年龄、性别和两路阻抗（欧姆），任何秤的数据都能算。

所以这里只放数学，不碰蓝牙、不碰网络。配套的协议解析与多客户端实现见
[`afu-scale-toolkit`](https://github.com/XcfyX/afu-scale-toolkit)。

## 快速开始

```bash
# 有阻抗（正常路径，用 Segal）
python bia.py --weight 72.85 --height 174 --age 22 --sex male --imp 543 486

# 没有阻抗（退化成 BMI 经验式，误差更大）
python bia.py --weight 72.85 --height 174 --age 22 --sex male

# JSON 输出
python bia.py --weight 55 --height 162 --age 28 --sex female --imp 650 620 --json

# 批量：每行一条 JSON（字段 weight_kg + imp_1/imp_2 或 adc 数组）
python bia.py --records examples/records.sample.jsonl --height 174 --age 22 --sex male
```

输出：

```
模型      segal_3a_male_lt20
阻抗      543.0 Ω
体重      72.85 kg
BMI      24.1
体脂率    16.3 %  (11.9 kg)
肌肉率    79.2 %  (57.7 kg)
骨骼肌    41.8 %  (30.4 kg)
水分      58.6 %  (42.7 kg)
蛋白质    19.9 %
骨量      4.5 %  (3.3 kg)
皮下脂肪   11.7 %  (8.5 kg)
```

## 当库用

```python
from bia import estimate_body_composition

r = estimate_body_composition(
    weight_kg=72.85, height_cm=174, age=22, sex="male",
    impedances=[543, 486],          # 欧姆；给 0 或空数组会退化成 BMI 估算
)
print(r["body_fat_percent"], r["muscle_mass_kg"])
```

`sex` 接受 `male/female`，也接受 `男/女/1/0/M/F`。
返回值字段见 `bia.py` 里 `estimate_body_composition` 的 docstring。

## 用的是什么模型

| 情况 | 模型 | 说明 |
|---|---|---|
| 有有效阻抗 | **Segal 四式**（1988） | 男/女各两条，先算一条，体脂超阈值（男 20% / 女 30%）换第二条 |
| 无阻抗 / 阻抗无效 | **Deurenberg**（1991） | 纯 BMI 经验式，只能粗估，误差比 Segal 大得多 |

阻抗有效区间取 **100–1500 Ω**。低于 100 通常是电极没接触好（秤会报 0），高于 1500 基本是开路——两种情况都会自动退化成 BMI 估算，而不是把 0 当成"极瘦"。

系数表与判定逻辑见 [`docs/FORMULAS.md`](docs/FORMULAS.md)。

## 必须知道的局限

1. **这是群体回归方程**，个体误差通常 ±3~5 个百分点，不能当医学结论。
2. **阻抗对状态极度敏感**：喝水、进食、运动、洗澡、女性生理周期都能让结果漂 1~3%。
   只有固定条件（晨起、空腹、排空、未运动）的多次测量之间才有可比性。
3. 骨量 / 肌肉 / 水分 / 蛋白质是**按去脂体重的固定比例推导**的，不是独立测量值。
4. 体脂率做了合理区间裁剪（男 3–60%、女 8–60%），极端体型（健美、重度肥胖）会失真。
5. 方程原始样本是西方人群，亚洲人群可能有系统性偏差。

## 测试

```bash
python -m unittest discover -s tests -v
```

11 个用例，分两类：

- **性质测试**：阻抗↑ 体脂↑、同体型男性体脂 < 女性、脂肪+去脂=体重、非法输入退化、百分比不越界……这些无论公式怎么调都必须成立；
- **回归基准**：5 组固定输入的期望值快照，防止改动引入数值漂移。

另外做过一次交叉验证：与另一份独立实现（同一批公开方程）在
768 组网格（体重 45–100kg × 身高 150–185cm × 年龄 18–65 × 性别 × 4 种阻抗）上逐字段对比，**零差异**。

## 许可

MIT。系数本身来自公开发表的论文，代码为独立实现。
