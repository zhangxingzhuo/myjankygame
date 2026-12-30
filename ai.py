# -*- coding: utf-8 -*-
"""反应式 / 状态机 AI 对手（确定性，注入 random.Random）。

行为结构（对应规格 §6）：
  - 决策节奏：每 AI_DECIDE_MIN~MAX 帧做一次意图选择（内部计时器 + 随机抖动），
    期间保持游走/接近，不会逐帧随机出拳。
  - 出拳串：加权随机预设连段（骚扰型刺拳连 / 三连重击 / 安全直拳）；
    刺拳无预警（4 帧前摇直接出），直拳/摆拳/上勾在出手前先进入
    AI_TELL_MIN~MAX 帧的可见抬手预备（tell，主循环绘制）。
  - 反应式：识别到玩家起手按格挡率概率延迟举盾；玩家落空后按概率冲刺刺拳惩罚；
    玩家连续抱架 ≥3 秒按概率改用冲拳/上勾破防；玩家反复下潜则减少刺拳，改用摆拳/上勾。
  - 执行连段前先校验拳距，够不着先迈步，避免无意义的空挥。

对外仅暴露 AI 类：主循环每逻辑帧调用 think() → (move_dir, action)；
action 为 None 或 {"name": 招式, "dash": bool, "duck_counter": bool}，
以及 guard_left / tell_left / tell_action 供主循环做格挡与预警表现。
"""
import random

import config
from fighter import move_cost


class AI:
    def __init__(self, me, foe, rng=None, difficulty="normal"):
        self.me = me
        self.foe = foe
        self.rng = rng if rng is not None else random.Random(0xC0FFEE)
        self.move_dir = 0
        # 决策计时器（首次延迟随机化，避免开局同步）
        self.timer = self._next_delay()
        # 连段计划
        self.combo = None
        self.combo_i = 0
        # 举盾
        self.guard_left = 0
        self._block_at = -1
        self._block_dur = 0
        # 抬手预备（tell）
        self.tell_left = 0
        self.tell_action = None
        # 游走
        self.walk_left = 0
        self.walk_dir = 0
        # 观测
        self._frame = 0
        self._guard_frames = 0
        self._last_block_roll_inst = -1
        self._punish_inst = -1
        self._punish_cd = 0
        self._duck_stamps = []
        self._foe_was_duck = False

    # ---------- 工具 ----------
    def _next_delay(self):
        return self.rng.randint(config.AI_DECIDE_MIN, config.AI_DECIDE_MAX)

    def _start_tell(self, action):
        self.tell_action = action
        self.tell_left = self.rng.randint(config.AI_TELL_MIN, config.AI_TELL_MAX)

    def _can_punch(self, name, duck_counter=False):
        """体力是否够出这一拳（不够则 AI 不出拳，改为走位恢复）。"""
        return self.me.stamina >= move_cost(name, duck_counter)

    def _pick_combo(self):
        """加权随机选择出拳串；玩家近期反复下潜 → 不用刺拳、改摆拳/上勾。"""
        recent = [f for f in self._duck_stamps if self._frame - f <= 240]
        self._duck_stamps = recent
        if len(recent) >= 2:
            choices = [(["hook", "upper"], 2.0), (["straight", "upper"], 1.0)]
        else:
            choices = [(list(names), weight) for names, weight, _ in config.AI_COMBOS]
        total = sum(w for _, w in choices)
        roll = self.rng.uniform(0.0, total)
        acc = 0.0
        for names, weight in choices:
            acc += weight
            if roll <= acc:
                return list(names)
        return list(choices[-1][0])

    def _abort(self):
        self.tell_left = 0
        self.tell_action = None
        self.guard_left = 0
        self._block_at = -1
        self.combo = None
        self.combo_i = 0

    # ---------- 主思考 ----------
    def think(self):
        """推进 1 帧并返回 (move_dir, action)。"""
        self._frame += 1
        self.move_dir = 0
        me, foe = self.me, self.foe
        toward = 1 if foe.x >= me.x else -1
        d = abs(foe.x - me.x)

        # 观测
        if foe.guard_hold:
            self._guard_frames += 1
        else:
            self._guard_frames = 0
        is_duck = foe.state in ("duck", "duck_rise")
        if is_duck and not self._foe_was_duck:
            self._duck_stamps.append(self._frame)
        self._foe_was_duck = is_duck
        if self._punish_cd > 0:
            self._punish_cd -= 1

        # 被击中 / 破防：中断所有计划
        if me.state in ("hitstun", "guardbreak"):
            self._abort()
            return 0, None
        # 出招等自身动作未结束：等待
        if me.busy():
            return 0, None
        if not me.can_act():
            return 0, None

        # 举盾中（站立不动，体力为 0 时自动结束）
        if self.guard_left > 0:
            if me.stamina <= 0.0:
                self.guard_left = 0
            else:
                self.guard_left -= 1
                return 0, None

        # 延迟格挡到期 → 举盾并取消当前 tell / 连段
        if self._block_at >= 0 and self._frame >= self._block_at:
            self._block_at = -1
            self.tell_left = 0
            self.tell_action = None
            self.combo = None
            self.combo_i = 0
            self.guard_left = self._block_dur
            return 0, None

        # 观察到玩家新起手：按格挡率决定是否延迟举盾（每个出招实例只判定一次）
        if foe.state == "attack" and foe.move is not None:
            inst = foe.instance
            if inst != self._last_block_roll_inst:
                self._last_block_roll_inst = inst
                if self._block_at < 0 and self.guard_left <= 0:
                    if self.rng.random() < config.AI_GUARD_RATE:
                        self._block_at = self._frame + self.rng.randint(1, 6)
                        self._block_dur = self.rng.randint(12, 22)

        # 抬手预备（tell）倒计时
        if self.tell_left > 0:
            self.tell_left -= 1
            if self.tell_left > 0:
                return 0, None
            act = self.tell_action
            self.tell_action = None
            if (act is not None and me.can_act()
                    and self._can_punch(act["name"], act.get("duck_counter", False))):
                return 0, act
            return 0, None

        # 抓落空：玩家出招落空（后摇期）→ 概率冲刺刺拳惩罚（每个实例只判定一次）
        if (foe.whiff_lock > 0 and self._punish_cd <= 0
                and self._punish_inst != foe.instance):
            self._punish_inst = foe.instance
            if self.rng.random() < config.AI_WHIFF_COUNTER_P:
                if d <= config.AI_PUNCH_RANGE + 35 and self._can_punch("jab"):
                    self._punish_cd = 45
                    self.combo = None
                    self.combo_i = 0
                    return 0, {"name": "jab", "dash": True, "duck_counter": False}
                self.move_dir = toward
                return self.move_dir, None

        # 执行连段
        if self.combo:
            if self.combo_i >= len(self.combo):
                self.combo = None
                self.combo_i = 0
            else:
                name = self.combo[self.combo_i]
                if d > config.AI_PUNCH_RANGE:
                    self.move_dir = toward
                    return self.move_dir, None
                if not self._can_punch(name):
                    # 体力不足出不了这一拳：中断本串，走位恢复后重新决策
                    self.combo = None
                    self.combo_i = 0
                    self.move_dir = toward
                    return self.move_dir, None
                self.combo_i += 1
                if self.combo_i >= len(self.combo):
                    self.combo = None
                    self.combo_i = 0
                act = {"name": name, "dash": False, "duck_counter": False}
                if name != "jab":
                    # 除刺拳外都要给足可见抬手预警
                    self._start_tell(act)
                    return 0, None
                return 0, act

        # 距离远：主动接近
        if d > 240:
            self.move_dir = toward
            return self.move_dir, None

        # 游走步
        if self.walk_left > 0:
            self.walk_left -= 1
            self.move_dir = self.walk_dir
            return self.move_dir, None

        # 决策节奏
        self.timer -= 1
        if self.timer > 0:
            return 0, None
        self.timer = self._next_delay()

        # 破防压制：玩家连续抱架 ≥ 3 秒 → 移动冲拳 / 上勾（带 tell）
        if (self._guard_frames >= config.AI_GUARD_BREAK_TIME
                and self.rng.random() < config.AI_GUARD_BREAK_P):
            if d > config.AI_PUNCH_RANGE:
                self.walk_left = 3
                self.walk_dir = toward
                self.move_dir = toward
                return self.move_dir, None
            if self.rng.random() < 0.5 and self._can_punch("jab"):
                return 0, {"name": "jab", "dash": True, "duck_counter": False}
            if self._can_punch("upper"):
                self._start_tell({"name": "upper", "dash": False, "duck_counter": False})
                return 0, None
            # 两拳都出不起：走近对手边恢复体力边等下次决策
            self.walk_left = 3
            self.walk_dir = toward
            self.move_dir = toward
            return self.move_dir, None

        # 常规：选择出拳串并走近；或短距离游走/后撤
        if self.rng.random() < 0.65 or d <= config.AI_APPROACH_DIST:
            self.combo = self._pick_combo()
            self.combo_i = 0
            return 0, None

        if d < config.AI_WANDER_MIN:
            self.walk_dir = -toward
        elif d > config.AI_WANDER_MAX:
            self.walk_dir = toward
        else:
            self.walk_dir = self.rng.choice([-1, 0, 0, 1])
        self.walk_left = self.rng.randint(12, 28)
        self.move_dir = self.walk_dir
        return self.move_dir, None
