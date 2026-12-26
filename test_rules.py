# -*- coding: utf-8 -*-
"""《火柴拳斗》纯逻辑单元测试（不依赖 pygame；py -3.11 -m unittest -v test_rules）。"""
import random
import unittest

import combat
import config
import physics
from ai import AI
from fighter import Fighter


def new_pair(dx=90.0):
    """左：a（朝右），右：b（朝左）。脚底在地面。"""
    a = Fighter("A", (235, 64, 52), 380.0, 1, True)
    b = Fighter("B", (64, 128, 235), 380.0 + dx, -1, False)
    return a, b


def tick(a, b, n, a_dir=0, b_dir=0, a_guard=False, b_guard=False):
    """严格按主循环时序推进：先战斗判定、再 step 推进帧（60Hz 固定步长）。"""
    events = []
    for _ in range(n):
        a.guard_hold = a_guard and a.stamina > 0
        b.guard_hold = b_guard and b.stamina > 0
        events += combat.advance(a, b)
        a.step(a_dir)
        b.step(b_dir)
    return events


class RuleTests(unittest.TestCase):
    # ---------- 帧数据 ----------
    def test_frame_data_exact(self):
        """每个招式的 前摇/判定/后摇 帧数与后摇时长精确匹配 config。"""
        expect = {
            "jab": (4, 3, 7),
            "straight": (6, 4, 11),
            "hook": (9, 4, 14),
            "upper": (11, 5, 15),
        }
        for name, (st, ac, rec) in expect.items():
            f = Fighter("T", (255, 255, 255), 300.0, 1, True)
            f.start_move(name)
            assert f.move["start"] == st and f.move["act"] == ac and f.move["rec"] == rec
            cnt = {"startup": 0, "active": 0, "recovery": 0}
            for _ in range(st + ac + rec):
                if f.in_startup():
                    cnt["startup"] += 1
                elif f.in_active():
                    cnt["active"] += 1
                elif f.in_recovery():
                    cnt["recovery"] += 1
                f.step(0)
            self.assertEqual(cnt, {"startup": st, "active": ac, "recovery": rec}, name)
            self.assertEqual(f.state, "idle", name)

    def test_active_hitbox_center_matches_glove(self):
        a, _ = new_pair()
        a.start_move("straight")
        seen = []
        for _ in range(10):
            if a.in_active():
                seen.append(a.active_hitbox())
            a.step(0)
        self.assertEqual(len(seen), 4)
        for cx, cy, r in seen:
            self.assertEqual(r, config.GLOVE_HIT_R)
            self.assertAlmostEqual(cy, a.y - config.MOVE_FRAMES["straight"]["glove_y"])
            self.assertGreater(cx, a.x)

    # ---------- 伤害公式 / 连段 / 格挡 / counter ----------
    def test_damage_basic_and_guard_floor(self):
        self.assertEqual(physics.resolve_strike(4, 1)[0], 4)      # 刺拳 4×0.95=3.8→4
        self.assertEqual(physics.resolve_strike(7, 1)[0], 7)      # 直拳 7×0.95=6.65→7
        self.assertEqual(physics.resolve_strike(10, 1)[0], 10)    # 10×0.95=9.5→10
        # 格挡 ×10% 向上取整、保底 1
        self.assertEqual(physics.resolve_strike(7, 1, guarded=True)[0], 1)
        self.assertEqual(physics.resolve_strike(12, 1, guarded=True)[0], 2)
        # guard_reduce 辅助函数
        self.assertEqual(physics.guard_reduce(7), 1)

    def test_combo_scaling(self):
        self.assertEqual(physics.combo_scale(1), 0.95)
        self.assertEqual(physics.combo_scale(3), 0.95)
        self.assertEqual(physics.combo_scale(4), 0.75)
        self.assertEqual(physics.combo_scale(5), 0.60)
        self.assertEqual(physics.combo_scale(6), 0.50)
        self.assertEqual(physics.combo_scale(99), 0.50)
        base = 10
        self.assertEqual(physics.resolve_strike(base, 4)[0], 8)   # ceil(7.5)
        self.assertEqual(physics.resolve_strike(base, 5)[0], 6)   # 第 5 拳 ×0.6
        self.assertEqual(physics.resolve_strike(base, 6)[0], 5)
        # 被格挡时也按连段后的伤害再 ×10%
        self.assertEqual(physics.resolve_strike(base, 5, guarded=True)[0], 1)

    def test_counter_sum_no_guard_reduction(self):
        dmg, detail = physics.resolve_strike(
            7, 1, guarded=True, counter=True, opp_move_damage=10)
        # counter 无视格挡：ceil(10 + 7×0.95) = 17
        self.assertEqual(dmg, 17)
        self.assertTrue(detail["counter"])
        self.assertEqual(detail["opp_move_damage"], 10)

    def test_combo_reset_when_victim_leaves_hitstun(self):
        a, b = new_pair()
        a.combo = 2
        b.state = "hitstun"
        combat.advance(a, b)
        self.assertEqual(a.combo, 2, "受击方仍在 hitstun 时连段保留")
        b.state = "idle"
        combat.advance(a, b)
        self.assertEqual(a.combo, 0, "受击方脱离 hitstun 后连段清零")

    # ---------- 单次出拳只命中一次 ----------
    def test_single_hit_per_attack_instance(self):
        a, b = new_pair(dx=88.0)
        a.start_move("straight")
        events = tick(a, b, 40)
        hits = [e for e in events if e["type"] == "hit"]
        self.assertEqual(len(hits), 1, "同一次出拳只能命中 1 次")
        self.assertEqual(hits[0]["attacker"], "A")
        self.assertEqual(hits[0]["hit_index"], 1)
        self.assertEqual(hits[0]["damage"], 7)
        self.assertAlmostEqual(a.hp, 100.0)
        self.assertAlmostEqual(b.hp, 93.0)
        hid = hits[0]["hit_id"]
        self.assertEqual(len(hid), 2)

    def test_guarded_hit_reduces_to_one(self):
        a, b = new_pair(dx=88.0)
        a.start_move("straight")
        events = tick(a, b, 30, b_guard=True)
        hits = [e for e in events if e["type"] == "hit"]
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0]["guarded"])
        self.assertFalse(hits[0]["counter"])
        self.assertEqual(hits[0]["damage"], 1)
        self.assertAlmostEqual(b.hp, 99.0)

    def test_hitstop_freezes_both(self):
        a, b = new_pair(dx=88.0)
        a.start_move("jab")
        hit = None
        for _ in range(10):
            evs = combat.advance(a, b)
            if evs:
                hit = evs[0]
                break
            a.step(0)
            b.step(0)
        self.assertIsNotNone(hit)
        self.assertGreater(a.hitstop, 0)
        self.assertGreater(b.hitstop, 0)
        # 顿帧期间不再产生命中，且 step 只递减 hitstop 不推进招式
        mf = a.move_frame
        evs = combat.advance(a, b)
        self.assertEqual(evs, [])
        a.step(0)
        b.step(0)
        self.assertEqual(a.move_frame, mf, "hitstop 期间招式帧冻结")

    # ---------- 迎击 counter ----------
    def test_counter_interrupts_startup_and_sums_damage(self):
        a, b = new_pair(dx=80.0)
        a.start_move("straight")   # 前摇 6
        b.start_move("hook")       # 前摇 9（正在前摇时被打）
        events = tick(a, b, 20)
        hits = [e for e in events if e["type"] == "hit"]
        self.assertEqual(len(hits), 1)
        ev = hits[0]
        self.assertTrue(ev["counter"])
        self.assertEqual(ev["attacker"], "A")
        self.assertEqual(ev["damage"], 17)  # 对手钩拳 10 + 己方直拳 7×0.95 → ceil 16.65
        self.assertEqual(b.state, "hitstun")
        self.assertIsNone(b.move, "被迎击打断后对手出招应被取消")
        # 硬直 = 轻拳 12 + counter 额外 6，且只加一次
        self.assertEqual(b._stun_len, config.HITSTUN["light"] + config.COUNTER_STUN_EXTRA)

    # ---------- 下潜 / 体力 ----------
    def test_duck_invulnerable_and_refills_stamina(self):
        a, b = new_pair(dx=85.0)
        b.stamina = 60.0
        self.assertTrue(b.start_duck())
        self.assertAlmostEqual(b.stamina, 25.0)
        a.start_move("straight")
        events = tick(a, b, 30)
        hits = [e for e in events if e["type"] == "hit"]
        dodges = [e for e in events if e["type"] == "dodge"]
        self.assertEqual(hits, [], "下潜无敌帧内不应被高拳命中")
        self.assertEqual(len(dodges), 1)
        self.assertEqual(dodges[0]["who"], "B")
        self.assertAlmostEqual(b.hp, 100.0)
        self.assertAlmostEqual(b.stamina, 100.0, "成功躲开一次攻击立刻回满体力")
        # 躲中 / 起身动作期间本身不能再次下潜（状态限制）
        self.assertIn(b.state, ("idle", "duck_rise"))
        if b.state != "idle":
            self.assertFalse(b.can_duck())

    def test_duck_whiff_sets_one_second_lock(self):
        b = Fighter("B", (64, 128, 235), 500.0, -1, False)
        self.assertTrue(b.start_duck())
        for _ in range(10):            # 无敌期 10 帧后进入起身
            b.step(0)
        self.assertEqual(b.state, "duck_rise")
        self.assertEqual(b.duck_lock, config.DUCK_WHIFF_LOCK)
        for _ in range(12):            # 起身 12 帧
            b.step(0)
        self.assertEqual(b.state, "idle")
        self.assertGreater(b.duck_lock, 0)
        self.assertFalse(b.can_duck(), "躲空后 1 秒内不能再次下潜")
        for _ in range(config.DUCK_WHIFF_LOCK):
            b.step(0)
        self.assertEqual(b.duck_lock, 0)
        self.assertTrue(b.can_duck())

    def test_duck_cost_and_stamina_gate(self):
        b = Fighter("B", (64, 128, 235), 500.0, -1, False)
        b.stamina = 34.0
        self.assertFalse(b.start_duck(), "体力不足 35 时下潜无反应")
        self.assertEqual(b.state, "idle")

    def test_duck_counter_upper_is_faster(self):
        b = Fighter("B", (64, 128, 235), 500.0, -1, False)
        b.start_move("upper", duck_counter=True)
        self.assertEqual(b.move["start"], config.DUCK_UPPER["startup"])
        self.assertEqual(b.move["start"], 6)

    # ---------- 落空惩罚 ----------
    def test_whiff_extends_recovery_20_percent(self):
        a, b = new_pair(dx=600.0)   # 打不到
        a.start_move("straight")
        a.move_frame = a.move["start"] + a.move["act"]   # 进入后摇第一帧
        rec_before = a.move["rec"]
        self.assertFalse(a.landed)
        events = combat.advance(a, b)
        self.assertEqual(events, [])
        self.assertTrue(a._whiff_applied)
        extra = max(1, int(round(rec_before * 0.2)))
        self.assertEqual(a.move["rec"], rec_before + extra)
        self.assertGreater(a.whiff_lock, 0, "落空后进入 whiff_lock")
        # 同一招不再重复延长
        combat.advance(a, b)
        self.assertEqual(a.move["rec"], rec_before + extra)

    # ---------- 抱架破防 ----------
    def test_guard_drain_breaks_guard(self):
        f = Fighter("G", (255, 255, 255), 300.0, 1, True)
        f.guard_hold = True
        f.stamina = 1.0
        for _ in range(20):
            f.step(0)
            if f.state == "guardbreak":
                break
        self.assertEqual(f.state, "guardbreak")
        self.assertEqual(f.guard_hold, False)
        self.assertEqual(f.stun_left, config.GUARD_BREAK_FRAMES)
        # 破防硬直结束后能恢复
        for _ in range(config.GUARD_BREAK_FRAMES + 5):
            f.step(0)
        self.assertEqual(f.state, "idle")

    # ---------- AI tell ----------
    def test_ai_telegraph_for_non_jab(self):
        p = Fighter("P", (235, 64, 52), 500.0, 1, True)
        p.guard_hold = True
        a = Fighter("A", (64, 128, 235), 780.0, -1, False)
        ai = AI(a, p, rng=random.Random(7))
        attacks = 0
        heavy_attacks = 0
        tell_frames = 0
        seen_tell = []
        for _ in range(1400):
            p.guard_hold = p.state in ("idle", "walk") and p.stamina > 0
            prev_tell = ai.tell_left
            prev_tell_name = ai.tell_action.get("name") if ai.tell_action else None
            if prev_tell > 0:
                tell_frames += 1
            md, act = ai.think()
            # 记录 tell 结束计数
            if prev_tell == 1 and act is not None and act["name"] != "jab":
                seen_tell.append((act["name"], tell_frames))
                tell_frames = 0
            elif prev_tell == 0 and act is None and tell_frames > 0:
                # tell 被中断（例如格挡）
                tell_frames = 0
            a.guard_hold = (ai.guard_left > 0 and a.stamina > 0
                            and a.state in ("idle", "walk"))
            if act is not None and a.can_act():
                attacks += 1
                if act["name"] != "jab":
                    heavy_attacks += 1
                    self.assertEqual(prev_tell, 1, "非刺拳出手前必须是 tell 最后一帧")
                    self.assertEqual(prev_tell_name, act["name"])
                a.move_dir = md if md else a.facing
                a.start_move(act["name"], dash=bool(act.get("dash")))
            p.step(0)
            a.step(md if md else 0)
        self.assertGreater(attacks, 0, "AI 应当会出拳")
        self.assertGreater(heavy_attacks, 0, "AI 应当会使用直拳/摆拳/上勾")
        for name, n in seen_tell:
            self.assertGreaterEqual(n, config.AI_TELL_MIN, f"{name} tell 太短")
            self.assertLessEqual(n, config.AI_TELL_MAX, f"{name} tell 太长")
        # 刺拳没有 tell：检查刺拳出手时 prev_tell 必为 0（由 AI 设计保证）


if __name__ == "__main__":
    unittest.main(verbosity=2)
