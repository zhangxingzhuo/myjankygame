# -*- coding: utf-8 -*-
"""火柴人纯几何姿势：不依赖 pygame，可单测。

坐标约定：内部用「相对脚底」的局部坐标 (rx, ry)，rx 向前（朝向对手）为正、
ry 向上为正；返回屏幕坐标（y 向下）。所有攻击出拳手套位置与 Fighter.active_hitbox
的插值一致，保证「看到拳头碰到就是真的碰到」。
"""
import math

import config
import fighter


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _ease(t):
    t = _clamp(t)
    return t * t * (3.0 - 2.0 * t)


def _elbow(shoulder, glove, bend=-9.0):
    """由肩与手套求肘：取连线中垂线偏移，形成自然弯曲。"""
    dx = glove[0] - shoulder[0]
    dy = glove[1] - shoulder[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return ((shoulder[0] + glove[0]) * 0.5, (shoulder[1] + glove[1]) * 0.5)
    nx, ny = -dy / dist, dx / dist
    return (shoulder[0] + dx * 0.5 + nx * bend,
            shoulder[1] + dy * 0.5 + ny * bend)


def _attack_info(f):
    """返回 (name, wing_phase, u, reach_frac) 或 None。

    phase: 'startup' | 'active' | 'recovery'
    """
    m = f.move
    if m is None:
        return None
    mf = f.move_frame
    start, act, rec = m["start"], m["act"], m["rec"]
    if mf < start:
        return (f.move_name, "startup", _clamp((mf + 1) / max(1, start)), 0.0)
    if mf < start + act:
        prog = (mf - start + 1) / max(1, act)
        return (f.move_name, "active", _clamp(prog), 0.55 + 0.45 * _clamp(prog))
    return (f.move_name, "recovery", _clamp((mf - start - act + 1) / max(1, rec)), 1.0)


def build_pose(f, anim_t=0.0, tell_left=0, tell_move=None):
    """构造当前帧姿势，返回屏幕坐标的骨架字典。

    f: Fighter；anim_t: 渲染用时间(秒)；
    tell_left/tell_move: AI 抬手预警状态（>0 时摆出蓄力抬手姿势）。
    """
    x, base_y = f.x, f.y
    facing = f.facing if f.facing else 1
    state = f.state

    drop = 0.0
    lean = 0.0
    wing_extra_drop = 0.0
    wing_lean = 0.0
    override = {}        # 'front' / 'rear' -> 手套局部坐标
    punching = None      # 'front' | 'rear' | None
    is_tell = False
    telling_move = None

    guarding = bool(f.guard_hold and f.stamina > 0.0
                    and state in ("idle", "walk"))

    # ---- 状态基础调整 ----
    if state == "duck":
        drop = 58.0 * _ease(_clamp((f.state_frame + 2) / 5.0))
    elif state == "duck_rise":
        drop = 58.0 * (1.0 - _ease(_clamp(f.state_frame / float(config.DUCK_RECOVER))))
    elif state == "hitstun":
        drop = 4.0
        lean = -15.0 - 4.0 * math.sin(anim_t * 30.0)
    elif state == "guardbreak":
        drop = 6.0
        lean = 6.0 * math.sin(anim_t * 14.0)

    # ---- 攻击/下潜反击 ----
    atk = _attack_info(f) if state == "attack" else None
    if atk is not None:
        name, phase, u, frac = atk
        if name in ("jab", "hook"):
            punching = "front"
        else:
            punching = "rear"

        if name == "upper":
            # 蓄力下蹲沉髋，随后蹬地起身：拳从低位沿自下而上的弧线撩向对手头部
            if phase == "startup":
                wing_extra_drop = 18.0 * math.sin(math.pi * _clamp(u))
                wing_lean = -4.0 * _clamp(u)
            elif phase == "active":
                wing_extra_drop = -10.0 * _clamp(u)
                wing_lean = 2.0 * _clamp(u)
            else:
                wing_extra_drop = 0.0
                wing_lean = 0.0
        else:
            if phase == "active":
                wing_lean = 5.0 * frac + (5.0 if name == "hook" else 2.0)
            elif phase == "startup":
                wing_lean = 1.0 * _clamp(u)
            else:
                wing_lean = 3.0 * (1.0 - _clamp(u))
        lean += wing_lean
        drop += wing_extra_drop

    # ---- 移动冲拳突进姿态：身体大幅前倾、沉髋蓄力爆发 ----
    dash_k = 0.0
    if getattr(f, "_dash", False) and state == "attack" and f.move is not None:
        lf = config.DASH_LUNGE_FRAMES
        mf = f.move_frame
        dash_k = 1.0 if mf < lf else max(0.0, 1.0 - (mf - lf) / 8.0)
    if dash_k > 0.0:
        lean += 18.0 * dash_k
        drop += 12.0 * dash_k

    # ---- 骨架高度 ----
    hip_h = 80.0 - drop * 0.55
    shoulder_h = 138.0 - drop
    head_h = 158.0 - drop

    hip = (0.0, hip_h)
    shoulder = (lean, shoulder_h)
    head = (lean + 4.0, head_h)

    # 双腿
    walk_swing = 0.0
    if state == "walk" and not guarding:
        walk_swing = math.sin(anim_t * 13.0 + x * 0.013)
    duck_k = _clamp(drop / 58.0)
    foot_f = (26.0 + 15.0 * walk_swing + 4.0 * duck_k,
              max(0.0, math.cos(anim_t * 13.0 + x * 0.013)) * 8.0 if walk_swing else 0.0)
    foot_b = (-22.0 - 15.0 * walk_swing - 4.0 * duck_k,
              max(0.0, -math.cos(anim_t * 13.0 + x * 0.013)) * 8.0 if walk_swing else 0.0)
    if state == "duck" or state == "duck_rise":
        foot_f = (32.0 + 8.0 * duck_k, 0.0)
        foot_b = (-28.0 - 8.0 * duck_k, 0.0)
    knee_f = (12.0 + 22.0 * duck_k + 5.0 * walk_swing, 40.0 - 6.0 * duck_k)
    knee_b = (-12.0 - 22.0 * duck_k - 5.0 * walk_swing, 40.0 - 6.0 * duck_k)
    if dash_k > 0.0:
        # 突进弓步：前腿大幅跨出、后腿蹬直，配合高速窜步位移
        foot_f = (foot_f[0] + 40.0 * dash_k, foot_f[1])
        foot_b = (foot_b[0] - 30.0 * dash_k, foot_b[1])
        knee_f = (knee_f[0] + 18.0 * dash_k, knee_f[1] - 8.0 * dash_k)
        knee_b = (knee_b[0] - 16.0 * dash_k, knee_b[1] - 4.0 * dash_k)

    # 双肩
    sh_f = (lean + 9.0, shoulder_h - 3.0)
    sh_b = (lean - 9.0, shoulder_h + 1.0)

    # 默认手 / 抱架手位置
    if guarding:
        glove_f = (lean + 26.0, shoulder_h + 8.0)
        glove_b = (lean + 8.0, shoulder_h + 4.0)
        bend_f, bend_b = -9.0, -9.0
    elif state in ("duck", "duck_rise"):
        glove_f = (lean + 22.0, shoulder_h + 6.0)
        glove_b = (lean + 5.0, shoulder_h + 2.0)
        bend_f, bend_b = -8.0, -8.0
    elif state == "hitstun":
        glove_f = (lean + 28.0, shoulder_h + 24.0 + 6.0 * math.sin(anim_t * 25.0))
        glove_b = (lean - 20.0, shoulder_h + 18.0 - 5.0 * math.sin(anim_t * 25.0))
        bend_f, bend_b = -8.0, 8.0
    elif state == "guardbreak":
        glove_f = (lean + 22.0, shoulder_h - 24.0)
        glove_b = (lean - 20.0, shoulder_h - 28.0)
        bend_f, bend_b = -10.0, 10.0
    else:
        # idle 放松架势
        glove_f = (lean + 28.0, shoulder_h - 18.0 + 1.5 * math.sin(anim_t * 4.0))
        glove_b = (lean + 8.0, shoulder_h - 24.0 + 1.5 * math.sin(anim_t * 4.0 + 1.0))
        bend_f, bend_b = -10.0, -10.0

    # ---- 攻击手覆盖（拳套轨迹与 Fighter.active_hitbox 完全一致）----
    if atk is not None:
        name, phase, u, frac = atk
        m = f.move
        reach = m["reach"]
        s_frac, s_gy = fighter.glove_offset(m, 0.0)
        e_frac, e_gy = fighter.glove_offset(m, 1.0)
        active_start = (reach * s_frac, s_gy)
        active_end = (reach * e_frac, e_gy)

        if name == "jab":
            guard_pt = (lean + 24.0, shoulder_h + 6.0)
            windup = (lean + 14.0, shoulder_h + 8.0)
        elif name == "straight":
            guard_pt = (lean + 6.0, shoulder_h + 4.0)
            windup = (lean - 14.0, shoulder_h + 6.0)
        elif name == "hook":
            guard_pt = (lean + 24.0, shoulder_h + 6.0)
            windup = (lean - 10.0, shoulder_h + 2.0)
        else:  # upper：拳从低位后拉，再自下而上撩向头部
            guard_pt = (lean + 4.0, shoulder_h + 2.0)
            windup = (lean + 10.0, 52.0)

        if phase == "startup":
            if u < 0.55:
                g = _lerp(guard_pt, windup, _ease(u / 0.55))
            else:
                g = _lerp(windup, active_start, _ease((u - 0.55) / 0.45))
        elif phase == "active":
            a_frac, a_gy = fighter.glove_offset(m, u)
            g = (reach * a_frac, a_gy)
        else:
            g = _lerp(active_end, guard_pt, _ease(u))

        if name == "hook" and phase == "active":
            # 摆拳略带上扬弧线
            g = (g[0], g[1] + 8.0 * math.sin(math.pi * _clamp(u)))

        if punching == "front":
            glove_f = g
            bend_f = -7.0 if phase != "startup" else -10.0
        else:
            glove_b = g
            bend_b = -7.0 if phase != "startup" else -10.0

    # ---- AI 抬手预警姿势（tell） ----
    if tell_left > 0 and tell_move:
        is_tell = True
        telling_move = tell_move
        if tell_move == "upper":
            drop = max(drop, 14.0)
            # 重新计算骨架高度：主要通过整体下压实现
            hip_h = 80.0 - drop * 0.55
            shoulder_h = 138.0 - drop
            head_h = 158.0 - drop
            hip = (0.0, hip_h)
            shoulder = (lean, shoulder_h)
            head = (lean + 4.0, head_h)
            sh_f = (lean + 9.0, shoulder_h - 3.0)
            sh_b = (lean - 9.0, shoulder_h + 1.0)
            glove_b = (lean + 16.0, 74.0)
            bend_b = -10.0
            punching = "rear"
        elif tell_move == "hook":
            glove_f = (lean - 8.0, shoulder_h + 24.0)
            bend_f = -14.0
            punching = "front"
        else:  # straight
            glove_b = (lean - 18.0, shoulder_h + 10.0)
            bend_b = -10.0
            punching = "rear"

    elbow_f = _elbow(sh_f, glove_f, bend_f)
    elbow_b = _elbow(sh_b, glove_b, bend_b)

    # ---- 转屏幕坐标 ----
    def P(pt):
        return (x + facing * pt[0], base_y - pt[1])

    head_s = P(head)
    hip_s = P(hip)
    sh_s = P(shoulder)

    pose = {
        "head": (head_s[0], head_s[1], config.HEAD_R),
        "spine": (hip_s, sh_s),
        "legs": (
            (hip_s, P(knee_b), P(foot_b)),
            (hip_s, P(knee_f), P(foot_f)),
        ),
        "arms": (
            (P(sh_b), P(elbow_b), P(glove_b)),
            (P(sh_f), P(elbow_f), P(glove_f)),
        ),
        "gloves": (P(glove_b), P(glove_f)),
        "punching": P(glove_f if punching == "front" else glove_b) if punching else None,
        "punch_side": punching,
        "guarding": guarding,
        "telling": is_tell,
        "tell_move": telling_move,
        "facing": facing,
    }
    return pose
