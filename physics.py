# -*- coding: utf-8 -*-
"""hitbox/hurtbox 判定、伤害 / 击退计算（纯函数，无副作用、无 pygame，可单测回放）。

坐标约定：几何参数直接传入（屏幕坐标，y 向下为正）；判定为纯几何相交测试。
所有函数无状态、无随机，方便对给定输入序列做确定性回归测试。
"""
import math

import config


# ---------------- 几何基元 ----------------
def circle_circle_hit(cx1, cy1, r1, cx2, cy2, r2):
    """两圆相交（含内切/外切：圆心距 <= 半径和）。"""
    dx, dy = cx1 - cx2, cy1 - cy2
    rr = r1 + r2
    return dx * dx + dy * dy <= rr * rr


def point_seg_dist2(px, py, ax, ay, bx, by):
    """点到线段距离平方（投影参数 t 夹在 [0,1]）。"""
    abx, aby = bx - ax, by - ay
    aa = abx * abx + aby * aby
    if aa <= 1e-9:
        dx, dy = px - ax, py - ay
        return dx * dx + dy * dy
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / aa))
    cx, cy = ax + abx * t, ay + aby * t
    dx, dy = px - cx, py - cy
    return dx * dx + dy * dy


def capsule_circle_hit(ax, ay, bx, by, r_caps, cx, cy, r_circ):
    """capsule（线段 + 半径 r_caps）与圆相交：距离 <= r_caps + r_circ。"""
    d2 = point_seg_dist2(cx, cy, ax, ay, bx, by)
    rr = r_caps + r_circ
    return d2 <= rr * rr


def seg_circle_hit(ax, ay, bx, by, cx, cy, r_circ, pad=None):
    """四肢线段（膨胀 pad 后按 capsule 处理）与圆相交。"""
    if pad is None:
        pad = config.LIMB_PAD
    return capsule_circle_hit(ax, ay, bx, by, pad, cx, cy, r_circ)


def hitbox_vs_hurtboxes(cx, cy, r, hurtboxes):
    """拳套判定圆 vs 一组 hurtbox：任一相交即命中，返回命中的 hurtbox（否则 None）。

    hurtbox 元组格式：
      ("circ", x, y, r)                        —— 头（圆）
      ("capsule", ax, ay, bx, by, r)           —— 躯干
      ("seg", ax, ay, bx, by)                 —— 四肢（用 LIMB_PAD 膨胀）
    """
    for hb in hurtboxes:
        kind = hb[0]
        if kind == "circ":
            if circle_circle_hit(cx, cy, r, hb[1], hb[2], hb[3]):
                return hb
        elif kind == "capsule":
            if capsule_circle_hit(hb[1], hb[2], hb[3], hb[4], hb[5], cx, cy, r):
                return hb
        elif kind == "seg":
            if seg_circle_hit(hb[1], hb[2], hb[3], hb[4], cx, cy, r):
                return hb
    return None


# ---------------- 数值曲线 ----------------
def combo_scale(hit_index):
    """连段系数：第 1~3 拳 ×0.95；第 4 拳 ×0.75；第 5 拳 ×0.6；第 6 拳及以后 ×0.5。

    hit_index 从 1 起（本次连段的第几下命中）。越界回退到最小/最大档。
    """
    idx = max(1, int(hit_index))
    for lo, hi, s in config.COMBO_SCALE:
        if lo <= idx <= hi:
            return s
    return config.COMBO_SCALE[-1][2]


def guard_reduce(dmg):
    """站立格挡削减：×10% 向上取整、保底 1 点。返回减掉的伤害（>=0）。"""
    return math.ceil(dmg * config.GUARD_REDUCE)


def knockback(dmg):
    """击退距离 px：按最终伤害线性 8~20（clamp）。"""
    return min(config.KNOCK_MAX, max(config.KNOCK_MIN, dmg * config.KNOCK_COEF))


def resolve_strike(base_damage, hit_index, guarded=False, counter=False,
                  opp_move_damage=0.0):
    """核心伤害解算（纯函数）：基础 → 连段系数 → 格挡 / counter。

    - 连段衰减：scale = combo_scale(hit_index)。
    - 普通命中：dmg = ceil(base × scale)。
    - 抱架格挡（非 counter）：仅承受 ×10%（向上取整、保底 1 点）。
    - 迎击 counter：伤害 = 对手这招若命中本应造成的伤害(opp_move_damage)
      + 自己这招的伤害；且 counter 不受格挡减免（规格 §5）。
    返回 (final_damage:int, detail:dict)。
    """
    scale = combo_scale(max(1, hit_index))
    own_scaled = base_damage * scale

    if counter:
        raw = opp_move_damage + own_scaled
        dmg_i = int(math.ceil(raw - 1e-9))
        guarded_eff = False
    elif guarded:
        dmg_i = max(1, int(math.ceil(own_scaled * config.GUARD_REDUCE)))
        guarded_eff = True
    else:
        dmg_i = int(math.ceil(own_scaled - 1e-9))
        guarded_eff = False

    detail = {
        "base": base_damage,
        "scale": scale,
        "own_scaled": round(own_scaled, 3),
        "counter": bool(counter),
        "opp_move_damage": opp_move_damage,
        "guarded": bool(guarded),
        "final": dmg_i,
    }
    return dmg_i, detail
