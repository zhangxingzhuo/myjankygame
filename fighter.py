# -*- coding: utf-8 -*-
"""火柴人战士状态机：移动 / 攻击 / 抱架 / 下潜 / 受击。帧数据全部来自 config。

60 FPS 定步长：外部每调用一次 step() 即推进 1 逻辑帧（渲染与逻辑分离）。
状态：idle / walk / attack / hitstun / guardbreak / duck / duck_rise / jump。
"""
import config

GROUND_Y = config.GROUND_Y
_STUN = config.HITSTUN


def glove_offset(move, prog):
    """判定帧内拳套相对位置 (水平系数, 高度)，fighter 判定与 figure 渲染共用。

    水平系数 0.55→1.0；高度从 glove_y 线性升至 glove_y2（若配置）——
    上勾拳即由此实现「自下而上撩向对手头部」的上升轨迹。
    """
    prog = max(0.0, min(1.0, prog))
    frac = 0.55 + 0.45 * prog
    gy = move["glove_y"]
    gy2 = move.get("glove_y2")
    if gy2 is not None:
        gy = gy + (gy2 - gy) * prog
    return frac, gy


def move_cost(name, duck_counter=False):
    """出招耗体力（供主循环 / AI 做体力门槛判断）。"""
    if name == "upper" and duck_counter:
        return config.DUCK_UPPER.get("stamina", 0)
    return config.MOVE_FRAMES[name].get("stamina", 0)


class Fighter:
    def __init__(self, name, color, x, facing, is_human):
        self.name = name
        self.color = color
        self.is_human = is_human
        self.x = float(x)
        self.y = float(GROUND_Y)
        self.facing = facing                 # +1 右 / -1 左
        self.hp = float(config.MAX_HP)
        self.stamina = float(config.MAX_STAMINA)
        self.state = "idle"
        self.state_frame = 0                 # 当前状态已持续帧数
        self._stun_len = 0                   # 当前硬直总帧
        self.move = None                     # 当前招式帧数据（dict 副本）
        self.move_name = None
        self.move_frame = 0                  # 招式内帧计数
        self.vx = 0.0
        self.vy = 0.0
        self.airborne = False
        self.move_dir = 0
        self.combo = 0                       # 己方连续命中计数（连段）
        self.landed = False                  # 当前招式实例是否已命中（同招最多 1 命中）
        self.instance = 0                    # 招式实例号（每次出拳自增，用于 hit_id）
        self.duck_lock = 0                   # 躲空后 60 帧禁下潜
        self.dodged = False                  # 本次下潜是否成功躲开
        self.guard_hold = False              # 站立抱架按住
        self.stun_left = 0                   # 命中硬直剩余帧
        self.hitstop = 0                     # 命中顿帧（>0 冻结推进）
        self.whiff_lock = 0                  # whiff（落空）后硬直锁定剩余帧
        self.inertia = 0                     # 移动冲拳剩余惯性帧
        self.alive = True
        self.flash = 0                       # 受击红闪
        self._dash = False
        self._whiff_applied = False          # 本次招式是否已结算落空惩罚
        self.dash_dir = 0                    # 移动冲拳的惯性方向

    # ---------- 查询 ----------
    def busy(self):
        return self.state in ("attack", "hitstun", "guardbreak",
                              "duck", "duck_rise", "jump")

    def can_act(self):
        """能否响应新的招式输入（后摇/硬直/落空锁定中不可）。"""
        return (self.state in ("idle", "walk")
                and self.whiff_lock <= 0 and self.stun_left <= 0)

    def is_attacking(self):
        return self.state == "attack"

    def in_startup(self):
        return self.state == "attack" and self.move is not None \
            and self.move_frame < self.move["start"]

    def in_active(self):
        if self.state != "attack" or self.move is None:
            return False
        return self.move["start"] <= self.move_frame < \
            self.move["start"] + self.move["act"]

    def in_recovery(self):
        if self.state != "attack" or self.move is None:
            return False
        return self.move["start"] + self.move["act"] <= \
            self.move_frame < self.move_total()

    def move_total(self):
        m = self.move
        return m["start"] + m["act"] + m["rec"]

    def invulnerable(self):
        return self.state == "duck" and self.state_frame < config.DUCK_INVULN

    def low_profile(self):
        return self.state in ("duck", "duck_rise")

    def hit_id(self):
        """本招式实例唯一命中号（保证同招对同目标只命中 1 次）。"""
        return (id(self), self.instance)

    def can_duck(self):
        # duck_rise 也可再次下潜：躲闪成功后（无 duck_lock）可无缝连躲；
        # 躲闪失败后 duck_lock>0 仍然锁住，不能连躲。
        return (self.state in ("idle", "walk", "duck_rise")
                and self.stamina >= config.DUCK_COST and self.duck_lock == 0)

    # ---------- 判定盒 ----------
    def active_hitbox(self):
        """本帧拳套判定圆 (cx, cy, r) 或 None（仅判定帧返回）。"""
        if self.state != "attack" or self.move is None:
            return None
        m = self.move
        if m["start"] <= self.move_frame < m["start"] + m["act"]:
            prog = (self.move_frame - m["start"] + 1) / m["act"]
            frac, gy = glove_offset(m, prog)
            return (self.x + self.facing * m["reach"] * frac,
                    self.y - gy, config.GLOVE_HIT_R)
        return None

    def standing_hurtboxes(self):
        """站立姿态的全部 hurtbox（头 / 躯干 / 双腿 / 双臂）。"""
        boxes = [
            ("circ", self.x, self.y - config.HEAD_CENTER_Y, config.HEAD_R),
            ("capsule", self.x, self.y - config.BODY_TOP,
             self.x, self.y - config.BODY_BOT, config.BODY_R),
        ]
        boxes += self._leg_hurtboxes()
        boxes += self._arm_hurtboxes()
        return boxes

    def hurtboxes(self):
        """头圆 + 躯干 capsule + 四肢线段。下潜时上半身判定消失（仅腿部）。"""
        if self.state == "duck":
            return self._leg_hurtboxes()
        return self.standing_hurtboxes()

    def _leg_hurtboxes(self):
        return [("seg", self.x - 6, self.y - config.BODY_BOT,
                 self.x - 14, self.y),
                ("seg", self.x + 6, self.y - config.BODY_BOT,
                 self.x + 14, self.y)]

    def _arm_hurtboxes(self):
        sy = self.y - config.BODY_TOP
        return [("seg", self.x, sy, self.x - self.facing * 18, sy + 34),
                ("seg", self.x, sy, self.x + self.facing * 20, sy + 30)]

    # ---------- 出招 ----------
    def start_move(self, name, dash=False, duck_counter=False):
        """出招并消耗体力；体力不足返回 False（不出拳）。"""
        if name == "upper" and duck_counter:
            fd = config.DUCK_UPPER
        else:
            fd = config.MOVE_FRAMES[name]
        cost = fd.get("stamina", 0)
        if self.stamina < cost:
            return False
        self.stamina -= cost
        mv = dict(fd)
        mv["start"] = fd["startup"]
        mv["act"] = fd["active"]
        mv["rec"] = fd["recovery"]
        mv["damage"] = fd["damage"]
        mv["reach"] = fd["reach"]
        mv["glove_y"] = fd["glove_y"]
        mv["tier"] = fd["tier"]
        mv["telegraph"] = fd.get("telegraph", True)
        if dash:
            mv["start"] += config.DASH_PUNCH_MOD["startup_add"]
            mv["rec"] = max(2, mv["rec"] - config.DASH_PUNCH_MOD["recovery_sub"])
            mv["damage"] = mv["damage"] * config.DASH_PUNCH_MOD["dmg_mul"]
            mv["reach"] = mv["reach"] * (1.0 + config.DASH_INERTIA_MUL)
        self.move = mv
        self.move_name = name
        self.move_frame = 0
        self.landed = False
        self.instance += 1
        self.state = "attack"
        self.state_frame = 0
        self.guard_hold = False
        self._dash = dash
        self._whiff_applied = False
        self.inertia = config.DASH_INERTIA_FRAMES if dash else 0
        self.dash_dir = self.move_dir if self.move_dir else self.facing
        return True

    def start_duck(self):
        """开始下潜（消耗 35 体力）。成功返回 True。"""
        if not self.can_duck():
            return False
        self.stamina = max(0.0, self.stamina - config.DUCK_COST)
        self.state = "duck"
        self.state_frame = 0
        self.move = None
        self.move_name = None
        self.landed = False
        self.inertia = 0
        self._dash = False
        self.vx = 0.0
        self.guard_hold = False
        self.dodged = False
        return True

    def face(self, foe):
        """自动转身面向对方（非动作期间）。"""
        if not self.busy():
            self.facing = 1 if foe.x >= self.x else -1

    # ---------- 每逻辑帧推进 ----------
    def step(self, move_dir, action=None):
        """推进 1 帧。move_dir ∈ {-1,0,1}；action 为 None 或环境动作（招式由 start_move 决定）。"""
        self.move_dir = move_dir
        if self.hitstop > 0:                 # 顿帧：冻结推进
            self.hitstop -= 1
            return
        self.state_frame += 1
        if self.duck_lock > 0:
            self.duck_lock -= 1
        if self.whiff_lock > 0:
            self.whiff_lock -= 1
        st = self.state
        if st == "attack":
            self._step_attack()
        elif st in ("hitstun", "guardbreak"):
            self.x += self.vx
            self.vx *= 0.85
            if self.stun_left > 0:
                self.stun_left -= 1
            if self.stun_left <= 0 and self.state_frame >= self._stun_target():
                self.state, self.state_frame, self.vx = "idle", 0, 0.0
        elif st == "duck":
            self.vx = 0.0
            if self.state_frame >= config.DUCK_INVULN:
                # 无敌期结束仍没躲到攻击：1 秒内不能再次下潜
                if not self.dodged:
                    self.duck_lock = config.DUCK_WHIFF_LOCK
                self.state, self.state_frame = "duck_rise", 0
        elif st == "duck_rise":
            self.vx = 0.0
            if self.state_frame >= config.DUCK_RECOVER:
                self.state, self.state_frame = "idle", 0
        elif st == "jump":
            self._step_jump()
        else:
            self._step_ground(move_dir)
        self.x = max(60.0, min(config.SCREEN_W - 60.0, self.x))
        if self.flash > 0:
            self.flash -= 1

    def _stun_target(self):
        if self.state == "guardbreak":
            return config.GUARD_BREAK_FRAMES
        return self._stun_len

    def _step_ground(self, move_dir):
        # 体力模型：出拳 / 下潜 / 挡拳消耗，站立 / 移动 / 抱架均缓慢恢复。
        # 抱架本身不再掉体力；破防改由「挡拳耗光体力」触发（见 combat.resolve_pair）。
        guarding = self.guard_hold and move_dir == 0 and self.stamina > 0.0
        if guarding:
            self.stamina = min(config.MAX_STAMINA,
                               self.stamina + config.STAMINA_REGEN / config.FPS)
            self.vx = 0.0
            self.state = "idle"
        else:
            spd = config.WALK_SPEED
            if self.guard_hold and self.stamina > 0.0:
                spd *= config.MOVE_GUARD_FACTOR
            self.vx = move_dir * spd
            self.stamina = min(config.MAX_STAMINA,
                               self.stamina + config.STAMINA_REGEN / config.FPS)
            self.state = "walk" if move_dir else "idle"
        self.x += self.vx

    def guard_break(self):
        """抱架中被击中耗光体力 → 破防：张开抱架进入长硬直。"""
        self.state = "guardbreak"
        self.state_frame = 0
        self.guard_hold = False
        self._stun_len = config.GUARD_BREAK_FRAMES
        self.stun_left = config.GUARD_BREAK_FRAMES

    def _step_attack(self):
        # 移动冲拳：前 DASH_LUNGE_FRAMES 帧高速窜步（明显突进），
        # 之后保留惯性帧内低速滑行；其余招式锁位移
        if self._dash:
            if self.move_frame < config.DASH_LUNGE_FRAMES:
                self.x += self.dash_dir * config.DASH_LUNGE_SPEED
                self.inertia = max(0, self.inertia - 1)
            elif self.inertia > 0:
                self.inertia -= 1
                self.x += self.dash_dir * config.WALK_SPEED * config.DASH_INERTIA_MUL
            else:
                self.vx = 0.0
        else:
            self.vx = 0.0
        m = self.move
        if self.move_frame >= m["start"] + m["act"] + m["rec"] - 1:
            self.state, self.state_frame = "idle", 0
            self.move = None
            self.move_name = None
            self._dash = False
        self.move_frame += 1

    def _step_jump(self):
        self.vy += config.GRAVITY / config.FPS
        self.y += self.vy / config.FPS
        self.x += self.vx
        if self.y >= GROUND_Y:
            self.y = GROUND_Y
            self.vy = 0.0
            self.airborne = False
            self.state, self.state_frame = "idle", 0

    # ---------- 受击 ----------
    def apply_hit(self, dmg, dirn, tier="light", counter=False):
        """承受伤害：轻/中/重 → 硬直 12/18/24；击退由 knock() 施加；hitstop 顿帧。"""
        self.hp = max(0.0, self.hp - dmg)
        if self.hp <= 0.0:
            self.hp = 0.0
            self.alive = False
        self.state = "hitstun"
        self.state_frame = 0
        self.move = None
        self.move_name = None
        self.guard_hold = False
        self.whiff_lock = 0
        self.inertia = 0
        self._dash = False
        self.dodged = False
        self.combo = 0                        # 被打断 → 己方连段重置
        self._stun_len = _STUN[tier] + (config.COUNTER_STUN_EXTRA if counter else 0)
        self.stun_left = self._stun_len
        self.hitstop = config.HITSTOP_VIC
        self.vx = dirn * (8.0 if tier == "light" else 14.0 if tier == "mid" else 20.0)
        self.flash = 6

    def knock(self, dirn, dist):
        """施加击退（px），由物理层计算后调用。"""
        self.x = max(60.0, min(config.SCREEN_W - 60.0, self.x + dirn * dist))

    def add_stun(self, extra):
        """counter/抓迎击造成的额外 full stun（延长当前硬直）。"""
        self._stun_len += extra
        self.stun_left = self._stun_len
        self.state = "hitstun"
        self.flash = 6

    def whiff(self, frames):
        """落空惩罚：进入 whiff_lock（期间不可出招）。"""
        self.whiff_lock = frames

    def recover_stamina(self, amount):
        self.stamina = min(config.MAX_STAMINA, self.stamina + amount)

