# -*- coding: utf-8 -*-
"""战斗解算核心（纯逻辑，无 pygame，无随机）：命中判定 / 伤害 / 击退 / 格挡 /
迎击 / 连段 / 下潜成功判定 / 落空。主循环每逻辑帧调用 advance()；单测可对给定
输入序列做确定性回放。

约束（对齐规格）：
  - 每次攻击实例对同一目标最多命中 1 次（Fighter.landed 保证）。
  - 命中号 hit_id = (id(self), instance)。
  - 下潜时上半身 hurtbox 消失；若该拳站立会被命中而下潜后不中，记为躲闪成功并回满体力。
  - counter（迎击）= 命中时对手正处于出招前摇或判定帧 → 伤害加算对手这招基础伤害，
    不受格挡减免，并追加 COUNTER_STUN_EXTRA 帧硬直。
  - 站立抱架且面向攻击者：伤害 ×10%（向上取整、保底 1 点）；counter 不吃减免。
  - 判定帧内未命中：进入后摇时后摇 ×1.2（额外延长 20%）。
  - 连段计数：受击方脱离 hitstun 或攻击方被反击后重新计数。
"""
import config
import physics


def _dirn(attacker, defender):
    """击退方向：把受击方推离攻击方（+1 右 / -1 左）。"""
    return 1 if defender.x >= attacker.x else -1


def _faces(attacker, defender):
    """受击方是否正面向攻击者（格挡仅挡正面）。"""
    if defender.facing == 1:
        return attacker.x >= defender.x
    if defender.facing == -1:
        return attacker.x <= defender.x
    return False


def _active_box_hit(atk, dfd):
    """返回 (hitbox 圆心 x, y, r, 命中的 hurtbox) 或 None。"""
    box = atk.active_hitbox()
    if box is None:
        return None
    cx, cy, r = box
    hb = physics.hitbox_vs_hurtboxes(cx, cy, r, dfd.hurtboxes())
    if hb is None:
        return None
    return cx, cy, r, hb


def resolve_pair(atk, dfd, events):
    """处理 atk 对 dfd 的一次判定帧（若命中）。命中则写入 events。"""
    if atk.state != "attack" or atk.landed or atk.move is None or atk.hitstop > 0:
        return
    if not atk.in_active():
        return
    hit = _active_box_hit(atk, dfd)
    if hit is None:
        return
    cx, cy, _r, _hb = hit

    # 迎击：对手正在前摇 / 判定帧中且本招尚未命中
    counter = (dfd.state == "attack" and dfd.move is not None and not dfd.landed
               and (dfd.in_startup() or dfd.in_active()))
    opp_dmg = dfd.move["damage"] if (counter and dfd.move is not None) else 0.0
    guarded = (dfd.guard_hold and dfd.stamina > 0.0
               and _faces(atk, dfd) and not counter)
    hit_index = atk.combo + 1
    dmg, detail = physics.resolve_strike(
        atk.move["damage"], hit_index,
        guarded=guarded, counter=counter, opp_move_damage=opp_dmg,
    )
    tier = atk.move.get("tier", "light")
    d = _dirn(atk, dfd)

    dfd.apply_hit(dmg, d, tier=tier, counter=counter)
    dfd.knock(d, physics.knockback(dmg))
    # 抱架挡拳：按拳重消耗受击方体力，耗光 → 破防（抱架本身不掉体力）
    if guarded:
        dfd.stamina = max(0.0, dfd.stamina
                          - config.GUARD_HIT_STAMINA.get(tier, 5))
        if dfd.stamina <= 0.0:
            dfd.guard_break()
    atk.landed = True
    atk.combo = hit_index
    atk.hitstop = max(atk.hitstop, config.HITSTOP_ATK)
    events.append({
        "type": "hit",
        "attacker": atk.name, "target": dfd.name, "hit_id": atk.hit_id(),
        "hit_index": hit_index, "damage": dmg, "counter": counter,
        "guarded": guarded, "tier": tier, "scale": detail["scale"],
        "detail": detail, "hit_pos": (cx, cy),
    })


def _check_dodge(atk, dfd, events):
    """下潜无敌期内，站姿会被这一拳命中但下潜后不中 → 躲闪成功（回满体力）。"""
    if dfd.state != "duck" or not dfd.invulnerable() or dfd.dodged:
        return
    if atk.state != "attack" or atk.move is None or atk.landed or atk.hitstop > 0:
        return
    if not atk.in_active():
        return
    box = atk.active_hitbox()
    if box is None:
        return
    cx, cy, r = box
    if physics.hitbox_vs_hurtboxes(cx, cy, r, dfd.standing_hurtboxes()) is None:
        return
    if physics.hitbox_vs_hurtboxes(cx, cy, r, dfd.hurtboxes()) is not None:
        return
    dfd.dodged = True
    dfd.stamina = float(config.MAX_STAMINA)
    events.append({"type": "dodge", "who": dfd.name, "hit_pos": (cx, cy)})


def _apply_whiff(f):
    """进入后摇且本招未命中 → 后摇 ×1.2（额外延长 20%），只结算一次。"""
    if f.state != "attack" or f.move is None:
        return
    if f.hitstop > 0 or f.landed or f._whiff_applied:
        return
    if not f.in_recovery():
        return
    extra = max(1, int(round(f.move["rec"] * 0.2)))
    f.move["rec"] += extra
    f._whiff_applied = True
    f.whiff_lock = max(f.whiff_lock, f.move_total() - f.move_frame)


def advance(a, b):
    """推进一逻辑帧的战斗判定。返回事件列表（hit / dodge）。"""
    events = []
    # 连段中断：受击方已脱离 hitstun → 攻击方连段计数清零
    if a.combo > 0 and b.state != "hitstun":
        a.combo = 0
    if b.combo > 0 and a.state != "hitstun":
        b.combo = 0
    # 命中顿帧：双方都冻结判定（step 负责递减 hitstop）
    if a.hitstop > 0 or b.hitstop > 0:
        return events

    resolve_pair(a, b, events)
    resolve_pair(b, a, events)
    _check_dodge(a, b, events)
    _check_dodge(b, a, events)
    _apply_whiff(a)
    _apply_whiff(b)
    return events
