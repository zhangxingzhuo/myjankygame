# -*- coding: utf-8 -*-
"""《火柴拳斗》入口：窗口、选人、主循环（60Hz 固定步长累加器）、输入缓冲、
AI 调度、音效与反馈、调试面板与 --selftest 无头自检。
"""
import array
import json
import math
import os
import random
import sys
from collections import deque

# 必须在 pygame 初始化前设置无头参数（--selftest 使用）
if "--selftest" in sys.argv:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

import config
import combat
import figure
import hud
from ai import AI
from fighter import Fighter, move_cost

COLOR_NAMES = {"red": "红色", "blue": "蓝色", "green": "绿色", "purple": "紫色"}
KEY_TO_ACTION = {
    pygame.K_j: ("straight", "J"),
    pygame.K_k: ("hook", "K"),
    pygame.K_l: ("upper", "L"),
    pygame.K_s: ("duck", "S"),
}

SOUNDS = {}
AUDIO_RATE = 44100


# ---------------- 程序化音效（无外部素材） ----------------
def _pack_sound(samples, volume=1.0):
    """把浮点采样归一化成 16bit 单声道 Sound，并按设定音量播放。"""
    peak = max(1e-6, max(abs(v) for v in samples))
    data = array.array("h", (
        int(max(-1.0, min(1.0, v / peak * 0.98)) * 32767) for v in samples
    ))
    snd = pygame.mixer.Sound(buffer=data.tobytes())
    snd.set_volume(max(0.0, min(1.0, volume)))
    return snd


def _impact(ms, f0, f1, body, noise, crack, seed, tail=2.4, sub=0.0):
    """拳头到肉的撞击：低频下潜 + 快速衰减噪声 + 极短敲击瞬态。"""
    n = max(1, int(AUDIO_RATE * ms / 1000.0))
    rng = random.Random(seed)
    two_pi = 2.0 * math.pi
    buf = [0.0] * n
    phase = 0.0
    prev_nz = 0.0
    for i in range(n):
        t = i / n
        tt = i / AUDIO_RATE
        freq = f1 + (f0 - f1) * (1.0 - t) ** 2.0
        phase += two_pi * freq / AUDIO_RATE
        env = (1.0 - t) ** tail
        attack = min(1.0, tt / 0.0025)
        v = (math.sin(phase) + 0.35 * math.sin(2.0 * phase + 0.4)) * body * env * attack
        if sub:
            v += math.sin(phase * 0.5) * sub * env * attack
        nz = rng.uniform(-1.0, 1.0)
        v += (nz - prev_nz * 0.7) * noise * math.exp(-tt * 55.0) * attack
        prev_nz = nz
        v += nz * crack * math.exp(-tt * 260.0)
        buf[i] = v
    return buf


def _whoosh(ms, low, high, seed, power=1.4):
    """挥空/闪避的气流声：带通噪声，先涨后消。"""
    n = max(1, int(AUDIO_RATE * ms / 1000.0))
    rng = random.Random(seed)
    buf = [0.0] * n
    lp = 0.0
    prev = 0.0
    for i in range(n):
        t = i / n
        tt = i / AUDIO_RATE
        nz = rng.uniform(-1.0, 1.0)
        lp += (nz - lp) * low
        hp = nz - prev
        prev = nz
        env = math.sin(math.pi * (t ** 0.72)) ** power
        env *= (1.0 - t) ** 0.35
        buf[i] = (lp * (1.0 - high) + hp * high) * env * (0.8 + 0.2 * math.sin(tt * 70.0))
    return buf


def _grunt(ms, f0, f1, seed):
    """受击短促闷哼：带轻微颤音的低频谐波。"""
    n = max(1, int(AUDIO_RATE * ms / 1000.0))
    rng = random.Random(seed)
    two_pi = 2.0 * math.pi
    buf = [0.0] * n
    phase = 0.0
    for i in range(n):
        t = i / n
        tt = i / AUDIO_RATE
        f = (f1 + (f0 - f1) * (1.0 - t) ** 1.1) * (1.0 + 0.025 * math.sin(two_pi * 27.0 * tt))
        phase += two_pi * f / AUDIO_RATE
        env = min(1.0, tt / 0.012) * (1.0 - t) ** 1.5
        v = (0.70 * math.sin(phase) + 0.42 * math.sin(2.0 * phase + 0.3)
             + 0.16 * math.sin(3.1 * phase))
        buf[i] = v * env + rng.uniform(-1.0, 1.0) * 0.05 * env
    return buf


def _chime(notes, note_ms, seed=0):
    """连续提示音（选人确认/重开）。"""
    n_note = max(1, int(AUDIO_RATE * note_ms / 1000.0))
    two_pi = 2.0 * math.pi
    buf = []
    for f in notes:
        phase = 0.0
        for i in range(n_note):
            t = i / n_note
            tt = i / AUDIO_RATE
            phase += two_pi * f / AUDIO_RATE
            env = min(1.0, tt / 0.003) * (1.0 - t) ** 1.8
            buf.append((math.sin(phase) + 0.25 * math.sin(2.0 * phase)) * env)
    return buf


def init_audio():
    global SOUNDS
    SOUNDS = {}
    try:
        info = pygame.mixer.get_init()
        if info and (info[0] != AUDIO_RATE or info[2] != 1):
            pygame.mixer.quit()
            info = None
        if not info:
            pygame.mixer.init(frequency=AUDIO_RATE, size=-16, channels=1, buffer=512)
        SOUNDS = {
            "hit": _pack_sound(
                _impact(150, 200, 58, 0.85, 0.38, 0.55, 11, tail=2.5), 0.9),
            "hit_heavy": _pack_sound(
                _impact(270, 150, 38, 1.0, 0.46, 0.60, 12, tail=2.0, sub=0.35), 1.0),
            "hurt": _pack_sound(_grunt(150, 175, 92, 21), 0.55),
            "block": _pack_sound(
                _impact(95, 1100, 430, 0.45, 0.24, 0.85, 13, tail=4.2), 0.65),
            "whiff": _pack_sound(_whoosh(200, 0.16, 0.35, 14), 0.5),
            "dodge": _pack_sound(_whoosh(130, 0.06, 0.75, 15), 0.55),
            "select": _pack_sound(
                _impact(55, 1500, 620, 0.5, 0.30, 0.95, 16, tail=3.0), 0.6),
            "confirm": _pack_sound(_chime([660.0, 990.0], 70, 17), 0.65),
            "ko": _pack_sound(
                _impact(520, 170, 34, 1.0, 0.35, 0.5, 18, tail=1.6, sub=0.45), 1.0),
        }
    except Exception:
        SOUNDS = {}


def play_sound(name, volume=None):
    snd = SOUNDS.get(name)
    if snd is None:
        return
    try:
        if volume is not None:
            snd.set_volume(max(0.0, min(1.0, volume)))
        snd.play()
    except Exception:
        pass


# ---------------- 游戏主体 ----------------
class Game:
    def __init__(self, screen):
        self.screen = screen
        self.scene = pygame.Surface((config.SCREEN_W, config.SCREEN_H))
        self.phase = "select"          # select / fight / result
        self.debug = False
        self.anim_t = 0.0
        self.rng = random.Random()
        self.match_no = 0

        self.selected_idx = 0
        self.enemy_idx = 1

        # 选人预览
        self.previews = []
        self._build_previews()

        # 战斗状态
        self.player = None
        self.ai_f = None
        self.ai = None
        self.match_over = False
        self.winner_is_player = False
        self.winner_color = (255, 210, 90)
        self.held_left = False
        self.held_right = False
        self.pending_actions = []
        self.buffer = None
        self.recent_inputs = deque(maxlen=8)
        self.last_event = None
        self.popups = []
        self.sparks = []
        self.shake_t = 0
        self.shake_amp = 0
        self.trail_p = 1.0
        self.trail_a = 1.0
        self._whiff_sounded = {}
        self._ko_played = False

    # ---------- 选人 ----------
    def _build_previews(self):
        self.previews = []
        start_x = (config.SCREEN_W - (4 * 260 + 3 * 24)) // 2
        for i, cname in enumerate(config.COLOR_ORDER):
            rgb = config.COLORS[cname]
            f = Fighter("预览", rgb, start_x + i * 284 + 130, 1, True)
            f.y = 482.0
            f.guard_hold = True
            self.previews.append({
                "name": COLOR_NAMES.get(cname, cname),
                "color": rgb,
                "fighter": f,
                "pose": figure.build_pose(f, 0.0),
            })

    def _update_enemy_idx(self):
        self.enemy_idx = 0 if self.selected_idx == 1 else 1

    def start_match(self):
        self.match_no += 1
        pcol = config.COLORS[config.COLOR_ORDER[self.selected_idx]]
        acol = config.COLORS[config.COLOR_ORDER[self.enemy_idx]]
        self.player = Fighter("玩家", pcol, 380.0, 1, True)
        self.ai_f = Fighter("机器人", acol, 900.0, -1, False)
        self.ai = AI(self.ai_f, self.player, rng=random.Random(0xA11CE + self.match_no * 977))
        self.phase = "fight"
        self.match_over = False
        self.held_left = self.held_right = False
        self.pending_actions = []
        self.buffer = None
        self.recent_inputs = deque(maxlen=8)
        self.last_event = None
        self.popups = []
        self.sparks = []
        self.shake_t = 0
        self.shake_amp = 0
        self.trail_p = 1.0
        self.trail_a = 1.0
        self._whiff_sounded = {}
        self._ko_played = False

    def back_to_select(self):
        self.phase = "select"
        self.match_over = False
        self.held_left = self.held_right = False
        self.pending_actions = []
        self.buffer = None
        self._update_enemy_idx()

    # ---------- 事件 ----------
    def handle_event(self, ev):
        if ev.type == pygame.QUIT:
            return False
        if ev.type == pygame.WINDOWFOCUSLOST:
            self.held_left = self.held_right = False
            return True

        if ev.type == pygame.KEYDOWN:
            key = ev.key
            if key == pygame.K_BACKQUOTE:
                self.debug = not self.debug
                return True
            if self.phase == "select":
                num_keys = {
                    pygame.K_1: 0, pygame.K_KP1: 0,
                    pygame.K_2: 1, pygame.K_KP2: 1,
                    pygame.K_3: 2, pygame.K_KP3: 2,
                    pygame.K_4: 3, pygame.K_KP4: 3,
                }
                if key in num_keys:
                    self.selected_idx = num_keys[key]
                    self._update_enemy_idx()
                    play_sound("select")
                elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    play_sound("confirm")
                    self.start_match()
                return True

            if self.phase == "result":
                if key == pygame.K_r:
                    play_sound("confirm")
                    self.start_match()
                elif key == pygame.K_ESCAPE:
                    play_sound("select")
                    self.back_to_select()
                return True

            if self.phase == "fight":
                if key in (pygame.K_a, pygame.K_LEFT):
                    self.held_left = True
                elif key in (pygame.K_d, pygame.K_RIGHT):
                    self.held_right = True
                elif key == pygame.K_ESCAPE:
                    self.back_to_select()
                elif key in KEY_TO_ACTION and not self.match_over:
                    act, label = KEY_TO_ACTION[key]
                    if act == "duck":
                        self.pending_actions.append("duck")
                        self._note_input("S")
                    else:
                        self.pending_actions.append(act)
                        self._note_input(label)
                return True

        if ev.type == pygame.KEYUP and self.phase in ("fight", "result"):
            key = ev.key
            if key in (pygame.K_a, pygame.K_LEFT):
                self.held_left = False
            elif key in (pygame.K_d, pygame.K_RIGHT):
                self.held_right = False
            return True
        return True

    def _note_input(self, label):
        self.recent_inputs.append({"label": label, "ttl": config.INPUT_BUFFER})

    # ---------- 固定步长逻辑 ----------
    def tick(self):
        self._update_fx()
        if self.phase != "fight" or self.match_over or self.player is None:
            return

        p, ai_f = self.player, self.ai_f

        # 面朝对手（非忙碌状态）
        p.face(ai_f)
        ai_f.face(p)
        mdir = (1 if self.held_right else 0) - (1 if self.held_left else 0)

        # 衰减输入历史显示
        for it in self.recent_inputs:
            if it["ttl"] > 0:
                it["ttl"] -= 1

        # ---- 玩家输入缓冲 ----
        if self.buffer is not None:
            self.buffer["ttl"] -= 1
            if self.buffer["ttl"] <= 0:
                self.buffer = None
        if self.buffer is not None and p.can_act():
            b = self.buffer
            if p.stamina >= move_cost(b["name"]):
                self.buffer = None
                self._start_player_move(b["name"], mdir)
            # 体力不足：保留缓冲等待恢复（TTL 耗尽自然过期）
        actions = self.pending_actions
        self.pending_actions = []
        for name in actions:
            if name == "duck":
                p.start_duck()
                continue
            if name == "upper" and p.state in ("duck", "duck_rise"):
                if p.stamina >= move_cost("upper", duck_counter=True):
                    p.move_dir = mdir
                    p.start_move("upper", duck_counter=True)
                else:
                    self._popup_no_stamina()
                continue
            if p.can_act():
                if p.stamina >= move_cost(name):
                    self._start_player_move(name, mdir)
                else:
                    self._popup_no_stamina()
            elif p.state == "attack":
                self.buffer = {"name": name, "ttl": config.INPUT_BUFFER, "dash": mdir != 0}
            # 受击硬直/破防中不缓存出招

        # 玩家抱架：站立不动（没按 A/D）且体力 > 0，且不处于攻击等动作
        p.guard_hold = (p.state in ("idle", "walk") and mdir == 0 and p.stamina > 0.0
                        and not (self.buffer is not None and p.state == "idle"))

        # ---- AI ----
        ai_mdir, ai_act = self.ai.think()
        ai_f.guard_hold = (self.ai.guard_left > 0 and ai_f.stamina > 0.0
                           and ai_f.state in ("idle", "walk"))
        if ai_act is not None and ai_f.can_act():
            ai_f.move_dir = ai_mdir if ai_mdir != 0 else ai_f.facing
            if ai_act["name"] == "upper" and ai_act.get("duck_counter"):
                ai_f.start_move("upper", duck_counter=True)
            else:
                ai_f.start_move(ai_act["name"], dash=bool(ai_act.get("dash")))

        # ---- 战斗判定（先判定、再推进帧：帧数据启动/判定/后摇长度精确）----
        events = combat.advance(p, ai_f)

        p.step(mdir)
        ai_f.step(ai_mdir)

        # 简单推挤，避免两人重叠穿过
        dx = ai_f.x - p.x
        min_dx = 74.0
        if abs(dx) < min_dx:
            s = 1.0 if dx >= 0 else -1.0
            push = (min_dx - abs(dx)) * 0.5
            p.x -= s * push
            ai_f.x += s * push
        p.x = max(60.0, min(config.SCREEN_W - 60.0, p.x))
        ai_f.x = max(60.0, min(config.SCREEN_W - 60.0, ai_f.x))
        p.face(ai_f)
        ai_f.face(p)

        # ---- 事件 → 表现反馈 ----
        self._handle_combat_events(events)
        self._check_whiff_sounds()

        # ---- KO 检查 ----
        if p.hp <= 0.0 or ai_f.hp <= 0.0:
            self._finish_match(ai_f.hp <= 0.0 and p.hp > 0.0)

    def _start_player_move(self, name, mdir):
        p = self.player
        p.move_dir = mdir
        p.start_move(name, dash=(mdir != 0))

    def _popup_no_stamina(self):
        """体力不足出拳被拒时的小提示。"""
        if self.player is None:
            return
        self.popups.append({
            "x": self.player.x, "y": config.GROUND_Y - 205,
            "text": "体力不足", "color": (150, 165, 190),
            "life": 20, "maxlife": 20, "size": 17,
        })

    def _whiff_sounds(self):
        self._check_whiff_sounds()

    def _check_whiff_sounds(self):
        for f in (self.player, self.ai_f):
            if f is None:
                continue
            if f.state == "attack" and self._whiff_flag(f):
                if self._whiff_sounded.get(f.name) != f.instance:
                    self._whiff_sounded[f.name] = f.instance
                    play_sound("whiff")

    @staticmethod
    def _whiff_flag(f):
        return bool(getattr(f, "_whiff_applied", False) and not f.landed)

    # ---------- 反馈 ----------
    def _handle_combat_events(self, events):
        for ev in events:
            self.last_event = ev
            if ev.get("type") == "dodge":
                self.popups.append({
                    "x": self._who(ev["who"]).x, "y": config.GROUND_Y - 210,
                    "text": "闪避成功 · 体力回满", "color": (120, 235, 255),
                    "life": 42, "maxlife": 42, "size": 24,
                })
                self._spawn_sparks(ev["hit_pos"], (120, 235, 255), 5)
                play_sound("dodge")
                continue
            if ev.get("type") != "hit":
                continue
            x, y = ev["hit_pos"]
            counter = ev.get("counter", False)
            guarded = ev.get("guarded", False)
            dmg = ev.get("damage", 0)
            if counter:
                color, text, size = hud.ACCENT_GOLD, f"迎击 -{dmg}", 32
            elif guarded:
                color, text, size = (120, 195, 255), f"格挡 -{dmg}", 23
            else:
                color, text, size = (250, 250, 252), f"-{dmg}", 28
            self.popups.append({
                "x": x + self.rng.randint(-10, 10), "y": y - 26 + self.rng.randint(-6, 6),
                "text": text, "color": color, "life": config.POPUP_LIFE,
                "maxlife": config.POPUP_LIFE, "size": size,
            })
            spark_col = (255, 220, 120) if counter else ((150, 205, 255) if guarded else (255, 245, 180))
            self._spawn_sparks((x, y), spark_col, 6 if (counter or ev.get("tier") == "heavy") else 4)

            if guarded:
                play_sound("block")
            elif ev.get("tier") == "heavy" or counter or dmg >= config.HEAVY_DMG_THRESHOLD:
                play_sound("hit_heavy")
            else:
                play_sound("hit")
            if not guarded and ev.get("target") == self.player.name:
                play_sound("hurt")

            if ev.get("tier") == "heavy" or counter or dmg >= config.HEAVY_DMG_THRESHOLD:
                self.shake_t = config.SHAKE_FRAMES
                self.shake_amp = config.SHAKE_AMP + (1 if counter else 0)

    def _who(self, name):
        if self.player is not None and self.player.name == name:
            return self.player
        return self.ai_f

    def _spawn_sparks(self, pos, color, count):
        rays = []
        for k in range(count):
            ang = self.rng.uniform(0, 2 * math.pi)
            rays.append((ang, self.rng.uniform(14, 34), self.rng.uniform(-0.35, 0.35)))
        life = self.rng.randint(config.SPARK_FRAMES[0], config.SPARK_FRAMES[1])
        self.sparks.append({
            "x": pos[0], "y": pos[1], "rays": rays,
            "life": life, "maxlife": life, "color": color,
        })

    def _finish_match(self, player_won):
        self.match_over = True
        self.phase = "result"
        self.winner_is_player = bool(player_won)
        self.winner_color = self.player.color if player_won else self.ai_f.color
        self.player.guard_hold = False
        self.ai_f.guard_hold = False
        self.shake_t = 10
        self.shake_amp = 6
        if not self._ko_played:
            self._ko_played = True
            play_sound("ko")

    def _update_fx(self):
        for p in self.popups:
            p["life"] -= 1
            p["y"] -= 0.85
        self.popups = [p for p in self.popups if p["life"] > 0]
        for s in self.sparks:
            s["life"] -= 1
        self.sparks = [s for s in self.sparks if s["life"] > 0]
        if self.shake_t > 0:
            self.shake_t -= 1
        if self.player is not None and self.ai_f is not None:
            hp_p = max(0.0, self.player.hp / config.MAX_HP)
            hp_a = max(0.0, self.ai_f.hp / config.MAX_HP)
            self.trail_p = max(hp_p, self.trail_p - 0.010)
            self.trail_a = max(hp_a, self.trail_a - 0.010)
            if self.trail_p < hp_p:
                self.trail_p = hp_p
            if self.trail_a < hp_a:
                self.trail_a = hp_a

    # ---------- 渲染 ----------
    def render(self):
        if self.phase == "select":
            self._render_select()
            return
        self._render_fight()

    def _render_select(self):
        previews = []
        for pv in self.previews:
            f = pv["fighter"]
            f.y = 482.0
            f.guard_hold = True
            pose = figure.build_pose(f, self.anim_t)
            previews.append({"name": pv["name"], "color": pv["color"], "fighter": f, "pose": pose})
        hud.draw_select(self.screen, previews, self.selected_idx, self.enemy_idx, self.anim_t)

    def _render_fight(self):
        p, a = self.player, self.ai_f
        scene = self.scene
        hud.draw_background(scene, self.anim_t)

        p_pose = figure.build_pose(p, self.anim_t)
        tell_move = None
        tell_left = 0
        if self.ai is not None and self.ai.tell_left > 0 and self.ai.tell_action:
            tell_left = self.ai.tell_left
            tell_move = self.ai.tell_action.get("name")
        a_pose = figure.build_pose(a, self.anim_t + 0.35, tell_left=tell_left, tell_move=tell_move)

        hud.draw_fighter(scene, p, p_pose, self.anim_t)
        hud.draw_fighter(scene, a, a_pose, self.anim_t)
        hud.draw_sparks(scene, self.sparks)
        hud.draw_popups(scene, self.popups)

        ox = oy = 0
        if self.shake_t > 0 and self.shake_amp > 0:
            ox = self.rng.randint(-self.shake_amp, self.shake_amp)
            oy = self.rng.randint(-self.shake_amp, self.shake_amp)
        self.screen.fill((9, 13, 24))
        self.screen.blit(scene, (ox, oy))

        hud.draw_hud(self.screen, p, a, self.trail_p, self.trail_a)
        if self.debug:
            log = [f"{it['label']}({it['ttl']})" for it in self.recent_inputs]
            if self.buffer is not None:
                log.append(f"缓冲:{self.buffer['name']}({self.buffer['ttl']})")
            extra = []
            if self.ai is not None:
                extra.append(
                    f"AI 意图: tell={self.ai.tell_left} "
                    f"{self.ai.tell_action.get('name') if self.ai.tell_action else '-'}  "
                    f"guard={self.ai.guard_left}  combo={self.ai.combo}")
            extra.append("逻辑 60Hz 固定步长（accumulator） · 按 ` 关闭本面板")
            hud.draw_debug(self.screen, p, a, log, self.last_event, extra_lines=extra)
        if self.phase == "result":
            hud.draw_result(self.screen, self.winner_is_player, self.winner_color, self.anim_t)


# ---------------- 无头自检 / 截图 ----------------
def run_selftest(report_path):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    pygame.mixer.pre_init(AUDIO_RATE, -16, 1, 512)
    pygame.init()
    init_audio()
    screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H))
    shots_dir = os.path.dirname(os.path.abspath(report_path))
    report = {"ok": False, "ticks": 0, "shots": {}, "errors": []}
    try:
        game = Game(screen)
        game.anim_t = 0.4
        game.render()
        sel_shot = os.path.join(shots_dir, "selftest_select.png")
        pygame.image.save(screen, sel_shot)
        report["shots"]["select"] = sel_shot

        # 选择 2（蓝色）并开始
        game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2))
        assert game.selected_idx == 1 and game.enemy_idx == 0
        game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
        assert game.phase == "fight"

        # 脚本化试玩：接近 + 几次攻击 + 下潜 + 缓冲连按
        script = {
            20: [pygame.K_d], 45: [pygame.K_d],
            70: [pygame.K_j], 76: [pygame.K_k],
            105: [pygame.K_s], 116: [pygame.K_l],
            150: [pygame.K_d], 175: [pygame.K_j], 181: [pygame.K_j], 187: [pygame.K_k],
            230: [pygame.K_s],
        }
        shot_fight = os.path.join(shots_dir, "selftest_fight.png")
        fight_saved = False
        max_ticks = 900
        for t in range(1, max_ticks + 1):
            # 释放移动键
            if t in (48, 62, 90, 160):
                game.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_d))
            if t in script:
                for key in script[t]:
                    game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))
            game.anim_t += 1.0 / config.FPS
            game.tick()
            report["ticks"] = t
            # 防止脚本角色被 AI 连续打死后提前结束
            if game.phase == "result":
                game.start_match()
            if not fight_saved and (t % 90 == 0 or (game.player.state == "attack" and t > 70)):
                game.render()
                pygame.image.save(screen, shot_fight)
                fight_saved = True
                report["shots"]["fight"] = shot_fight
            if t % 30 == 0:
                game.debug = (t == 240)
                game.render()
                game.debug = False
        # 强制一次真实 KO 验证结算
        game.start_match()
        game.player.x, game.ai_f.x = 560.0, 648.0
        game.ai_f.hp = 1.0
        game.player.face(game.ai_f)
        game.ai_f.face(game.player)
        game.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_k))
        ko_reached = False
        for t in range(1, 180):
            game.anim_t += 1.0 / config.FPS
            game.tick()
            if game.phase == "result":
                ko_reached = True
                break
        game.render()
        res_shot = os.path.join(shots_dir, "selftest_result.png")
        pygame.image.save(screen, res_shot)
        report["shots"]["result"] = res_shot
        report["ko_reached"] = ko_reached
        report["winner_is_player"] = game.winner_is_player
        assert ko_reached, "KO 结算未触发"
        report["ok"] = True
    except Exception as e:
        import traceback
        report["errors"].append(traceback.format_exc())
        report["error"] = repr(e)
    finally:
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        pygame.quit()
    return 0 if report.get("ok") else 1


# ---------------- 正常主循环 ----------------
def main():
    if "--selftest" in sys.argv:
        idx = sys.argv.index("--selftest")
        path = sys.argv[idx + 1] if len(sys.argv) > idx + 1 else os.path.join(
            os.getcwd(), "selftest_report.json")
        sys.exit(run_selftest(path))

    pygame.mixer.pre_init(AUDIO_RATE, -16, 1, 512)
    pygame.init()
    init_audio()
    screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H))
    pygame.display.set_caption("火柴拳斗 · Stick Fight")
    # 窗口图标（程序化）
    try:
        icon = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.circle(icon, (235, 64, 52), (16, 16), 13)
        pygame.draw.circle(icon, (250, 246, 238), (16, 16), 5)
        pygame.display.set_icon(icon)
    except Exception:
        pass

    game = Game(screen)
    running = True
    last = pygame.time.get_ticks()
    acc = 0.0
    while running:
        now = pygame.time.get_ticks()
        delta = max(0, min(100, now - last))
        last = now
        acc += delta

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            else:
                game.handle_event(ev)
        if not running:
            break

        steps = 0
        while acc >= config.STEP_MS and steps < 5:
            acc -= config.STEP_MS
            game.tick()
            steps += 1
        if steps == 5:
            acc = 0.0

        game.anim_t = pygame.time.get_ticks() / 1000.0
        game.render()
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
