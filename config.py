# -*- coding: utf-8 -*-
"""全部数值 / 帧数据集中于此（唯一可调参数文件，禁止把数值散写进逻辑）。

60 FPS 固定步长（accumulator 模式），帧率换算：1 帧 ≈ 16.7ms。
发现规格冲突时的裁决优先级：物理正确 > 手感 > 数值平衡。
"""

# ---------------- 时序 / 屏幕 ----------------
FPS = 60
STEP_MS = 1000.0 / FPS            # 逻辑固定步长（accumulator 模式）
SCREEN_W = 1280
SCREEN_H = 720
GROUND_Y = 620                    # 地面线（脚底基准，屏幕 y，向下为正）

# ---------------- 角色几何（相对脚底，向上为正）----------------
FIG_HEIGHT = 180                  # 火柴人高约 180px
HEAD_R = 22                       # 头半径（hurtbox）
BODY_TOP = 138                    # 躯干 capsule 上端（肩）高度
BODY_BOT = 78                     # 躯干 capsule 下端（髋）高度
BODY_R = 26                       # 躯干 capsule 半径
LIMB_PAD = 10                     # 四肢线段 hurtbox 膨胀 10px
GLOVE_R = 13                      # 拳套实心圆半径（直径 26px，表现用）
GLOVE_HIT_R = 20                  # 拳套判定半径：判定帧内画半径 20px 的圆
HEAD_CENTER_Y = 158               # 头中心高度（= BODY_TOP + HEAD_R + 颈）

# ---------------- 基础 ----------------
MAX_HP = 100
MAX_STAMINA = 100
STAMINA_REGEN = 18.0                # 每秒体力恢复（站立/移动/抱架均恢复；出拳/下潜/挡拳消耗）
WALK_SPEED = 4.2                  # px/帧 ≈ 250 px/s（60fps）
MOVE_GUARD_FACTOR = 0.7           # 移动中视同抱架：移动速度 -30%
DASH_INERTIA_MUL = 0.4            # 移动冲拳：距离 + 位移惯性 ×0.4

# ---------------- 跳跃 / 重力（屏幕坐标：y 向下为正）----------------
GRAVITY = 2400.0                  # 重力加速度 px/s²（向下为正：每帧 vy += 40）
JUMP_V0 = -620.0                  # 起跳初速 px/s（向上为负；滞空 ≈31 帧，峰高 ≈80px）

# ---------------- 版本 ----------------
VERSION = "第三版"

# ---------------- 招式帧数据 ----------------
# startup/active/recovery 均为帧数；damage 基础伤害；reach 拳心水平距离(px)；
# glove_y 拳套判定圆中心高度(相对脚底)；glove_y2 判定帧内拳套上升终点高度
# （上勾拳自下而上撩向头部，缺省则判定帧高度不变）；tier 轻/中/重；
# telegraph 是否有可见抬手。
# stamina 为出拳耗体力（体力不足则出不了拳）。
MOVE_FRAMES = {
    "jab":     dict(startup=4,  active=3,  recovery=7,  damage=4,  reach=90,  glove_y=150, tier="light",  telegraph=False, stamina=5),
    "straight":dict(startup=6,  active=4,  recovery=11, damage=7,  reach=100, glove_y=150, tier="light",  telegraph=True,  stamina=8),
    "hook":    dict(startup=9,  active=4,  recovery=14, damage=10, reach=95,  glove_y=120, tier="medium", telegraph=True,  stamina=12),
    "upper":   dict(startup=11, active=5,  recovery=15, damage=12, reach=80,  glove_y=70, glove_y2=HEAD_CENTER_Y, tier="heavy", telegraph=True, stamina=15),
}

# 移动冲拳：前摇+2 / 后摇-2 / 伤害×1.2 / 距离+位移惯性×0.4（判定帧不变）
DASH_PUNCH_MOD = dict(startup_add=2, recovery_sub=2, dmg_mul=1.2)
DASH_INERTIA_FRAMES = 13          # 移动冲拳：出拳后 13 帧内保留移动惯性
DASH_LUNGE_FRAMES = 6             # 突进：出招前 6 帧高速窜步，形成明显前冲
DASH_LUNGE_SPEED = 12.0           # 突进速度 px/帧（≈720 px/s，远超走速 250 px/s）

# 下潜反击上勾拳（下潜中出 L）：前摇 6 帧，其余同常规上勾（同样自下而上撩向头部）
DUCK_UPPER = dict(startup=6, active=5, recovery=15, damage=12, reach=80,
                  glove_y=64, glove_y2=HEAD_CENTER_Y, tier="heavy", stamina=15)

# ---------------- 受击 / 硬直 ----------------
HITSTUN = {"light": 12, "medium": 18, "heavy": 24}   # 轻/中/重 受击硬直（帧）
KNOCK_MIN = 8.0                     # 击退下限 px
KNOCK_MAX = 20.0                    # 击退上限 px
KNOCK_COEF = 1.5                    # 击退 = clamp(dmg×coef, 8, 20)
HITSTOP_ATK = 3                     # 攻击方定帧（顿帧感）3 帧
HITSTOP_VIC = 4                     # 受击方定帧（实现细节：不改判定帧窗）
COUNTER_STUN_EXTRA = 6              # 迎击：额外 6 帧 full stun + 后仰
PARRY_STUN_EXTRA = 20               # 抓迎击（识破）后对手迎击作废的僵直惩罚

# ---------------- 抱架（guard）----------------
GUARD_REDUCE = 0.10                 # 站立格挡：受到伤害 ×10%（向上取整，保底 1 点）
# 抱架本身不耗体力（站立即恢复）；但每挡下一拳按拳重耗体力，耗光 → 破防
GUARD_HIT_STAMINA = {"light": 5, "medium": 9, "heavy": 14}   # 挡拳耗体力（轻/中/重）
GUARD_BREAK_FRAMES = 30             # 体力耗尽强制张开抱架 30 帧（破防硬直）

# ---------------- 下潜躲闪（duck）----------------
DUCK_INVULN = 10                    # 动作开始 10 帧内上半身判定消失（无敌帧）
DUCK_RECOVER = 12                   # 起身 12 帧内判定恢复
DUCK_TOTAL = 22                     # 总动作 22 帧
DUCK_COST = 35                      # 每次下潜耗 35 体力
DUCK_WHIFF_LOCK = 60                # 躲空：1 秒（60 帧）内不能再次下潜

# ---------------- 连段（combo）伤害衰减 ----------------
# (lo, hi, scale)：命中序号（1 起）落在 [lo,hi] 的系数
COMBO_SCALE = [
    (1, 3, 0.95),                  # 第 1~3 拳 ×0.95
    (4, 4, 0.75),                  # 第 4 拳 ×0.75
    (5, 5, 0.60),                  # 第 5 拳 ×0.6
    (6, 99, 0.50),                 # 第 6 拳及以后 ×0.5
]

# ---------------- 输入 ----------------
INPUT_BUFFER = 8                   # 输入缓冲 8 帧（后摇期间缓存，可瞬间自动接续）

# ---------------- 敌方 AI ----------------
AI_DECIDE_MIN = 20                 # 每 20~30 帧一次决策（内部计时器+随机抖动）
AI_DECIDE_MAX = 30
AI_TELL_MIN = 18                   # 三连重击：每拳出手前 18~24 帧可见预备（tell）
AI_TELL_MAX = 24
AI_GUARD_RATE = 0.70               # 格挡率
AI_REACT_DELAY = 20                # 反应延迟（难度默认）
AI_COMBO_DESIRE = (2, 3)           # 连段欲望 2~3 连
AI_WHIFF_COUNTER_P = 0.35          # 玩家拳落空/后摇期 -> 触发迎击串概率
AI_GUARD_BREAK_P = 0.60            # 玩家连续抱架 3 秒 -> 冲拳/上勾破防概率
AI_GUARD_BREAK_TIME = 180          # 3 秒 = 180 帧
AI_WANDER_MIN = 260                # 游走保持距离区间（相对对手）
AI_WANDER_MAX = 430
AI_APPROACH_DIST = 110             # 接近到该距离即可出拳
AI_PUNCH_RANGE = 92                # 出拳命中判定距离（先迈步到该距离内再出招，避免白拳）
AI_SHIELD_BLOCK_P = 0.55           # 识别到起手/蓄力时举盾格挡概率
# 出拳串预设组合（加权随机）：(招式列表, 权重, 标签)
AI_COMBOS = [
    (["jab", "jab", "straight"], 3.0, "harass"),   # 骚扰型（前二为无预警刺拳）
    (["jab", "hook", "upper"],   2.0, "heavy"),    # 三连重击（每拳前 18~24 帧 tell）
    (["straight"],               2.0, "safe"),     # 直拳 -> 后撤回游走
]

# ---------------- 表现 / 反馈 ----------------
SPARK_FRAMES = (3, 5)              # 受击火花 3~5 帧随机短线
SHAKE_AMP = 4                      # 重拳命中：屏幕微震 4px
SHAKE_FRAMES = 6                   # × 6 帧
HEAVY_DMG_THRESHOLD = 10           # 判定"重拳"表现阈值（震屏）
POPUP_LIFE = 40                    # 伤害飘字存活帧数

COLORS = {
    "red":    (235, 64, 52),
    "blue":   (64, 128, 235),
    "green":  (72, 200, 96),
    "purple": (172, 92, 224),
}
COLOR_ORDER = ["red", "blue", "green", "purple"]
