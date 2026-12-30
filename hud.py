# -*- coding: utf-8 -*-
"""HUD / 场景 / 火柴人渲染 / 选人界面 / 结算与调试面板（pygame 绘制层）。"""
import math
import os
import sys

import pygame

import config

OUTLINE = (8, 10, 18)
INK = (235, 240, 250)
DIM = (135, 148, 170)
ACCENT_BLUE = (86, 205, 255)
ACCENT_GOLD = (255, 208, 92)

_fonts = {}
_bg_cache = None
_FONT_CACHE = {}


def _asset_path(*parts):
    """源码运行与 PyInstaller 单文件运行时都能定位内置资源。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def _load_cjk_font(size, bold):
    # 优先使用随游戏分发的开源字体 Noto Sans SC（SIL OFL 1.1，覆盖中英文）
    candidates = [_asset_path("assets", "fonts", "NotoSansSC-VF.ttf")]
    windir = os.environ.get("WINDIR", r"C:\Windows")
    if bold:
        candidates += [os.path.join(windir, "Fonts", "msyhbd.ttc"),
                       os.path.join(windir, "Fonts", "simhei.ttf")]
    candidates += [os.path.join(windir, "Fonts", "msyh.ttc"),
                   os.path.join(windir, "Fonts", "simhei.ttf"),
                   os.path.join(windir, "Fonts", "msyh.ttc"),
                   os.path.join(windir, "Fonts", "arialuni.ttf")]
    for path in candidates:
        if os.path.exists(path):
            try:
                fnt = pygame.font.Font(path, size)
                fnt.set_bold(bool(bold) and "bd" not in os.path.basename(path).lower())
                return fnt
            except Exception:
                continue
    try:
        return pygame.font.SysFont("arial", size, bold=bold)
    except Exception:
        return pygame.font.Font(None, size)


def get_font(size, bold=False):
    key = (size, bold)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = _load_cjk_font(size, bold)
    return _FONT_CACHE[key]


def mix(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def shade(c, factor):
    return tuple(max(0, min(255, int(v * factor))) for v in c)


def text_outline(surface, font, text, pos, color, outline=OUTLINE, center=False, alpha=255):
    img = font.render(str(text), True, color)
    if alpha < 255:
        img.set_alpha(alpha)
    sh = font.render(str(text), True, outline)
    if alpha < 255:
        sh.set_alpha(alpha)
    rect = img.get_rect()
    if center:
        rect.center = pos
    else:
        rect.topleft = pos
    for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-2, -2), (2, 2)):
        surface.blit(sh, (rect.x + ox, rect.y + oy))
    surface.blit(img, rect)
    return rect


# ---------------- 背景 ----------------
def _build_bg():
    w, h = config.SCREEN_W, config.SCREEN_H
    surf = pygame.Surface((w, h))
    top = (9, 13, 24)
    bot = (26, 30, 48)
    for y in range(h):
        t = y / (h - 1)
        c = mix(top, bot, t)
        pygame.draw.line(surf, c, (0, y), (w, y))

    # 远处圆环与光晕
    glow = pygame.Surface((w, h), pygame.SRCALPHA)
    for r, a in ((330, 10), (260, 14), (190, 18)):
        pygame.draw.circle(glow, (80, 130, 200, a), (w // 2, 330), r)
    surf.blit(glow, (0, 0))
    pygame.draw.circle(surf, (38, 52, 82), (w // 2, 330), 190, 3)
    pygame.draw.circle(surf, (30, 42, 68), (w // 2, 330), 150, 2)
    # 远处立柱与灯带
    for x in (120, 300, 980, 1160):
        pygame.draw.rect(surf, (12, 17, 30), (x - 18, 110, 36, config.GROUND_Y - 110))
        pygame.draw.rect(surf, (24, 38, 62), (x - 3, 110, 6, config.GROUND_Y - 110))
    # 地面
    floor_top = config.GROUND_Y
    for y in range(floor_top, h):
        t = (y - floor_top) / (h - floor_top)
        c = mix((17, 21, 36), (10, 12, 22), t)
        pygame.draw.line(surf, c, (0, y), (w, y))
    pygame.draw.line(surf, (74, 190, 238), (0, floor_top), (w, floor_top), 3)
    pygame.draw.line(surf, (24, 70, 96), (0, floor_top + 5), (w, floor_top + 5), 2)
    # 地面透视格线
    vx, vy = w // 2, 300
    for bx in range(-200, w + 201, 160):
        pygame.draw.line(surf, (30, 40, 62), (vx + (bx - vx) * 0.45, floor_top),
                         (bx, h), 1)
    for k in range(1, 4):
        yy = floor_top + int((h - floor_top) * (k / 4) ** 1.4)
        pygame.draw.line(surf, (26, 34, 54), (0, yy), (w, yy), 1)
    # 底部暗角
    vign = pygame.Surface((w, h), pygame.SRCALPHA)
    for i in range(6):
        a = 18 - i * 3
        pygame.draw.rect(vign, (0, 0, 0, a), (i * 18, i * 10, w - i * 36, h - i * 10))
    surf.blit(vign, (0, 0))
    return surf


def draw_background(surface, t=0.0):
    global _bg_cache
    if _bg_cache is None:
        _bg_cache = _build_bg()
    surface.blit(_bg_cache, (0, 0))
    # 中央呼吸光环
    pulse = int(3 + 2 * math.sin(t * 1.8))
    pygame.draw.circle(surface, (45, 68, 108), (config.SCREEN_W // 2, 330), 214, pulse)


# ---------------- 火柴人 ----------------
def _limb(surface, pts, color, width):
    for a, b in zip(pts, pts[1:]):
        pygame.draw.line(surface, OUTLINE, a, b, width + 5)
    for a, b in zip(pts, pts[1:]):
        pygame.draw.line(surface, color, a, b, width)
    for p in pts[:-1]:
        pygame.draw.circle(surface, OUTLINE, (int(p[0]), int(p[1])), width // 2 + 2)
        pygame.draw.circle(surface, color, (int(p[0]), int(p[1])), max(2, width // 2))


def _shadow(surface, x, base):
    sh = pygame.Surface((150, 30), pygame.SRCALPHA)
    pygame.draw.ellipse(sh, (0, 0, 0, 105), (10, 4, 130, 22))
    surface.blit(sh, (int(x - 75), int(base - 10)))


def draw_fighter(surface, f, pose, anim_t=0.0, preview=False):
    base = (f.y if not preview else f.y)
    x = f.x
    facing = f.facing
    body = f.color if isinstance(f.color, tuple) else (235, 64, 52)

    if getattr(f, "flash", 0) > 0:
        k = min(1.0, f.flash / 6.0)
        body = mix(body, (255, 255, 255), 0.35 + 0.55 * k)
        outline = (255, 140, 120)
    else:
        outline = OUTLINE
    dark = shade(body, 0.78)
    light = mix(body, (255, 255, 255), 0.35)

    if not preview:
        _shadow(surface, x, config.GROUND_Y)

    arms = pose["arms"]      # (back, front)
    legs = pose["legs"]

    # 后臂、后腿（略暗）
    _limb(surface, legs[0], dark, 8)
    _limb(surface, arms[0], dark, 8)

    # 躯干
    hip, sh = pose["spine"]
    pygame.draw.line(surface, outline, hip, sh, 17)
    pygame.draw.line(surface, body, hip, sh, 11)
    # 腰带
    pygame.draw.circle(surface, outline, (int(hip[0]), int(hip[1])), 11)
    pygame.draw.circle(surface, shade(body, 0.55), (int(hip[0]), int(hip[1])), 7)

    # 前腿、前臂
    _limb(surface, legs[1], body, 8)
    _limb(surface, arms[1], body, 8)

    # 头
    hx, hy, hr = pose["head"]
    pygame.draw.circle(surface, outline, (int(hx), int(hy)), int(hr + 3))
    pygame.draw.circle(surface, body, (int(hx), int(hy)), int(hr + 1))
    # 额头高光
    pygame.draw.arc(surface, mix(body, (255, 255, 255), 0.5),
                    (int(hx - hr + 3), int(hy - hr + 3), int(hr * 2 - 6), int(hr * 2 - 6)),
                    math.radians(65), math.radians(155), 4)
    # 眼睛（朝向对手）
    ex, ey = hx + facing * 8, hy - 3
    pygame.draw.circle(surface, (250, 250, 252), (int(ex), int(ey)), 5)
    pygame.draw.circle(surface, (26, 28, 40), (int(ex + facing * 1.5), int(ey)), 2.6)
    # 眉线
    pygame.draw.line(surface, outline, (ex - facing * 6, ey - 8), (ex + facing * 4, ey - 6), 2)

    # 拳套
    for i, (gx, gy) in enumerate(pose["gloves"]):
        gcol = light if i == 1 else mix(light, dark, 0.4)
        pygame.draw.circle(surface, outline, (int(gx), int(gy)), 17)
        pygame.draw.circle(surface, gcol, (int(gx), int(gy)), 14)
        pygame.draw.circle(surface, mix(gcol, (255, 255, 255), 0.55),
                           (int(gx - 4), int(gy - 5)), 4)
    # 抱架护盾弧线提示
    if pose.get("guarding"):
        rect = pygame.Rect(0, 0, 86, 86)
        rect.center = (int(x + facing * 34), int(base - 112))
        if facing > 0:
            pygame.draw.arc(surface, (70, 160, 215), rect, math.radians(-55), math.radians(55), 3)
        else:
            pygame.draw.arc(surface, (70, 160, 215), rect, math.radians(125), math.radians(235), 3)

    # 出拳拖尾
    if pose.get("punch_side") and getattr(f, "state", "") == "attack":
        pg = pose["punching"]
        if pg:
            trail_len = 26.0 if f.in_active() else 12.0
            if getattr(f, "move_name", None) == "upper":
                # 上勾拳：拖尾沿自下而上的上升轨迹
                pygame.draw.line(surface, mix(light, (255, 255, 255), 0.35),
                                 (pg[0], pg[1] + trail_len),
                                 (pg[0], pg[1] + 4), 5)
            else:
                pygame.draw.line(surface, mix(light, (255, 255, 255), 0.35),
                                 (pg[0] - facing * trail_len, pg[1]),
                                 (pg[0] - facing * 4, pg[1]), 5)

    # 破防星星
    if getattr(f, "state", "") == "guardbreak":
        for i in range(3):
            ang = anim_t * 4.0 + i * (2 * math.pi / 3)
            sx = hx + math.cos(ang) * 34
            sy = hy - 34 + math.sin(ang) * 9
            pygame.draw.circle(surface, ACCENT_GOLD, (int(sx), int(sy)), 4)

    # AI 抬手预警（tell）
    if pose.get("telling"):
        pg = pose.get("punching")
        if pg:
            r = 22 + int(3 * math.sin(anim_t * 18.0))
            pygame.draw.circle(surface, ACCENT_GOLD, (int(pg[0]), int(pg[1])), r, 3)
            for k in range(4):
                ang = anim_t * 3.0 + k * math.pi / 2
                x1 = pg[0] + math.cos(ang) * (r + 4)
                y1 = pg[1] + math.sin(ang) * (r + 4)
                x2 = pg[0] + math.cos(ang) * (r + 12)
                y2 = pg[1] + math.sin(ang) * (r + 12)
                pygame.draw.line(surface, ACCENT_GOLD, (x1, y1), (x2, y2), 3)
        bob = int(4 * math.sin(anim_t * 12.0))
        text_outline(surface, get_font(34, True), "!", (hx, hy - 52 + bob),
                     ACCENT_GOLD, center=True)


# ---------------- HUD ----------------
def _bar(surface, x, y, w, h, ratio, color, trail=None, flash=False, right=False, radius=6):
    radius = max(0, min(radius, h // 2))
    bg = pygame.Rect(x, y, w, h)
    pygame.draw.rect(surface, (18, 22, 34), bg, border_radius=radius)
    if trail is not None and trail > ratio:
        tw = int(w * max(0.0, min(1.0, trail)))
        if right:
            r = pygame.Rect(x + w - tw, y, tw, h)
        else:
            r = pygame.Rect(x, y, tw, h)
        pygame.draw.rect(surface, (250, 126, 110), r, border_radius=radius)
    fw = int(w * max(0.0, min(1.0, ratio)))
    if fw > 0:
        r = pygame.Rect(x + w - fw, y, fw, h) if right else pygame.Rect(x, y, fw, h)
        pygame.draw.rect(surface, color, r, border_radius=radius)
        hi = pygame.Rect(r.x + 3, r.y + 2, max(0, r.w - 6), max(2, h // 4))
        pygame.draw.rect(surface, mix(color, (255, 255, 255), 0.35), hi, border_radius=3)
    border = (255, 120, 108) if flash else (86, 104, 134)
    pygame.draw.rect(surface, border, bg, 2, border_radius=radius)


def _name_tag(surface, x, y, name, color, right=False, small=False):
    fnt = get_font(20 if not small else 17, True)
    tw = fnt.size(name)[0]
    if right:
        px = x - 16 - tw
    else:
        px = x + 16
    pygame.draw.circle(surface, OUTLINE, (int(x if not right else x), int(y)), 10)
    pygame.draw.circle(surface, color, (int(x if not right else x), int(y)), 7)
    text_outline(surface, fnt, name, (px, y - 13), INK)


def draw_hud(surface, p, a, trail_p=1.0, trail_a=1.0):
    w = config.SCREEN_W
    top = 30
    bar_w, bar_h = 476, 22
    lx = 40
    rx = w - 40 - bar_w

    # 名称
    _name_tag(surface, lx + 10, top - 1, p.name, p.color, right=False)
    _name_tag(surface, rx + bar_w - 10, top - 1, a.name, a.color, right=True)

    # HP 条
    rp = max(0.0, p.hp / config.MAX_HP)
    ra = max(0.0, a.hp / config.MAX_HP)
    cp = (96, 220, 140) if rp > 0.55 else (250, 204, 96) if rp > 0.28 else (244, 96, 92)
    ca = (96, 220, 140) if ra > 0.55 else (250, 204, 96) if ra > 0.28 else (244, 96, 92)
    if p.flash > 0:
        cp = mix(cp, (255, 255, 255), 0.6)
    if a.flash > 0:
        ca = mix(ca, (255, 255, 255), 0.6)
    _bar(surface, lx, top + 12, bar_w, bar_h, rp, cp, trail=trail_p, flash=p.flash > 0)
    _bar(surface, rx, top + 12, bar_w, bar_h, ra, ca, trail=trail_a, flash=a.flash > 0, right=True)

    # HP 数值
    hp_font = get_font(16, True)
    text_outline(surface, hp_font, f"{int(math.ceil(p.hp))}", (lx + 10, top + 15), (245, 248, 252))
    text_outline(surface, hp_font, f"{int(math.ceil(a.hp))}", (rx + bar_w - 10 - hp_font.size(f"{int(math.ceil(a.hp))}")[0], top + 15), (245, 248, 252))

    # 体力条
    sy = top + 42
    sp = max(0.0, p.stamina / config.MAX_STAMINA)
    sa = max(0.0, a.stamina / config.MAX_STAMINA)
    scp = (90, 205, 255) if sp > 0.35 else (255, 170, 80)
    sca = (90, 205, 255) if sa > 0.35 else (255, 170, 80)
    _bar(surface, lx, sy, bar_w, 7, sp, scp, radius=4)
    _bar(surface, rx, sy, bar_w, 7, sa, sca, right=True, radius=4)
    text_outline(surface, get_font(12), "体力", (lx, sy + 8), DIM)
    text_outline(surface, get_font(12), "体力", (rx + bar_w - 24, sy + 8), DIM)

    # 中央 VS
    cxf = w // 2
    text_outline(surface, get_font(30, True), "VS", (cxf, top + 28), (225, 232, 246), center=True)

    # 连段提示
    if p.combo >= 2:
        text_outline(surface, get_font(17, True), f"连击 ×{p.combo}", (lx, sy + 20), ACCENT_GOLD)
    if a.combo >= 2:
        tw = get_font(17, True).size(f"连击 ×{a.combo}")[0]
        text_outline(surface, get_font(17, True), f"连击 ×{a.combo}", (rx + bar_w - tw, sy + 20), ACCENT_GOLD)

    # 底部操作提示
    hint = "A / D 移动   J 直拳   K 摆拳   L 上勾拳   S 下潜   静止不动=抱架   ` 调试面板"
    fnt = get_font(15)
    tw = fnt.size(hint)[0]
    text_outline(surface, fnt, hint, (w // 2 - tw // 2, config.SCREEN_H - 30), (150, 162, 184), alpha=210)


# ---------------- 飘字 / 火花 ----------------
def draw_popups(surface, popups):
    for p in popups:
        life = max(0, p["life"])
        maxlife = max(1, p.get("maxlife", config.POPUP_LIFE))
        alpha = int(255 * min(1.0, life / (maxlife * 0.45)))
        fnt = get_font(p.get("size", 26), True)
        # 缩放弹出感
        scale = 1.0 + 0.35 * max(0.0, (life - maxlife + 6) / 6.0)
        img = fnt.render(p["text"], True, p["color"])
        if scale != 1.0:
            nw, nh = int(img.get_width() * scale), int(img.get_height() * scale)
            img = pygame.transform.smoothscale(img, (max(1, nw), max(1, nh)))
        img.set_alpha(alpha)
        sh = fnt.render(p["text"], True, OUTLINE)
        if scale != 1.0:
            sh = pygame.transform.smoothscale(sh, (max(1, sh.get_width() * 1), max(1, sh.get_height())))
        sh_alpha = alpha
        # 简化：用暗色小块描边
        rect = img.get_rect(center=(int(p["x"]), int(p["y"])))
        for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
            surface.blit(img, (rect.x + ox, rect.y + oy))
        surface.blit(img, rect)


def draw_sparks(surface, sparks):
    for s in sparks:
        ratio = max(0.0, s["life"] / max(1, s["maxlife"]))
        col = mix((40, 46, 66), s["color"], min(1.0, ratio * 1.6))
        for ang, length, spread in s["rays"]:
            r0 = 4 + (1 - ratio) * 10
            r1 = r0 + length * (0.4 + 0.6 * ratio)
            x0 = s["x"] + math.cos(ang) * r0
            y0 = s["y"] + math.sin(ang) * r0
            x1 = s["x"] + math.cos(ang + spread) * r1
            y1 = s["y"] + math.sin(ang + spread) * r1
            pygame.draw.line(surface, col, (x0, y0), (x1, y1), 2 if ratio > 0.4 else 1)


# ---------------- 调试面板 ----------------
def _state_desc(f):
    if f.state == "attack" and f.move is not None:
        if f.in_startup():
            ph = "前摇"
        elif f.in_active():
            ph = "判定"
        else:
            ph = "后摇"
        return f"attack/{f.move_name} {ph} 帧 {f.move_frame}/{f.move_total()}"
    return f"{f.state} 帧 {f.state_frame}"


def _event_desc(ev):
    if not ev:
        return "上次命中: 无"
    if ev.get("type") == "dodge":
        return f"下潜躲闪成功（{ev.get('who', '')}）：伤害 0，体力回满"
    d = ev.get("detail", {})
    base, scale, own = d.get("base", 0), d.get("scale", 1), d.get("own_scaled", 0)
    who = f"{ev.get('attacker', '?')} → {ev.get('target', '?')}"
    hid = ev.get("hit_id")
    if ev.get("counter"):
        return (f"COUNTER {who}: 对手招 {d.get('opp_move_damage', 0):g} + 己方 "
                f"{base:g}×{scale:g}={own:g} → {d.get('final', 0)}")
    if ev.get("guarded"):
        return (f"格挡 {who}: {base:g}×{scale:g}={own:g} → ×10% 向上取整 = {d.get('final', 0)}"
                f" (hit#{ev.get('hit_index')}, id={hid})")
    return (f"命中 {who}: {base:g}×{scale:g}={own:g} → 向上取整 = {d.get('final', 0)}"
            f" (hit#{ev.get('hit_index')}, id={hid})")


def draw_debug(surface, p, a, input_log, last_event, extra_lines=None):
    panel = pygame.Surface((640, 312), pygame.SRCALPHA)
    panel.fill((5, 8, 14, 214))
    pygame.draw.rect(panel, (78, 118, 158, 230), panel.get_rect(), 1, border_radius=8)
    surface.blit(panel, (20, 112))

    f15 = get_font(15)
    f14 = get_font(14)
    lines = [
        f"玩家  {_state_desc(p)}  HP {p.hp:.0f}  体力 {p.stamina:.0f}  连段 {p.combo}  hitstop {p.hitstop}  whiff_lock {p.whiff_lock}",
        f"机器人 {_state_desc(a)}  HP {a.hp:.0f}  体力 {a.stamina:.0f}  连段 {a.combo}  hitstop {a.hitstop}",
        f"输入缓冲(最近8次): {'  '.join(input_log) if input_log else '（空）'}",
        _event_desc(last_event),
    ]
    if extra_lines:
        lines.extend(extra_lines)
    y = 122
    for i, line in enumerate(lines):
        fnt = f15 if i < 2 else f14
        col = INK if i < 2 else (198, 214, 232)
        if len(lines) > 4 and i >= 4:
            col = ACCENT_GOLD if "tell" in line.lower() or "预警" in line else DIM
        img = fnt.render(line, True, col)
        surface.blit(img, (32, y))
        y += 25 if i < 2 else 23


# ---------------- 选人 / 结算 ----------------
def draw_select(surface, previews, selected_idx, enemy_idx, anim_t):
    draw_background(surface, anim_t)
    w = config.SCREEN_W
    # 标题
    title_f = get_font(78, True)
    text_outline(surface, title_f, "火柴拳斗", (w // 2, 88), (250, 240, 214), center=True)
    sub_f = get_font(23, True)
    text_outline(surface, sub_f, f"S T I C K   F I G H T   ·   {config.VERSION}",
                 (w // 2, 144), (160, 205, 240), center=True)

    card_w, card_h = 260, 356
    gap = 24
    start_x = (w - (4 * card_w + 3 * gap)) // 2
    y = 176
    for i, pv in enumerate(previews):
        x = start_x + i * (card_w + gap)
        rect = pygame.Rect(x, y, card_w, card_h)
        chosen = i == selected_idx
        enemy = i == enemy_idx
        pygame.draw.rect(surface, (14, 20, 36), rect, border_radius=18)
        border_col = ACCENT_GOLD if chosen else (74, 150, 220) if enemy else (58, 72, 98)
        pygame.draw.rect(surface, border_col, rect, 4 if chosen else 2, border_radius=18)
        if chosen:
            glow = pygame.Rect(x - 4, y - 4, card_w + 8, card_h + 8)
            pygame.draw.rect(surface, ACCENT_GOLD, glow, 2, border_radius=22)
        # 顶部角标
        if chosen:
            tag = "玩家"
            tag_col = ACCENT_GOLD
        elif enemy:
            tag = "AI 对手"
            tag_col = (120, 200, 255)
        else:
            tag = ""
            tag_col = DIM
        if tag:
            tf = get_font(17, True)
            tw = tf.size(tag)[0] + 18
            tr = pygame.Rect(x + 12, y + 12, tw, 26)
            pygame.draw.rect(surface, tag_col, tr, border_radius=13)
            img = tf.render(tag, True, (18, 22, 34))
            surface.blit(img, (tr.x + 9, tr.y + 3))
        # 编号
        text_outline(surface, get_font(30, True), str(i + 1), (x + card_w - 26, y + 14),
                     (235, 240, 250) if chosen else DIM, center=True)

        # 火柴人预览
        f = pv["fighter"]
        pose = pv["pose"]
        draw_fighter(surface, f, pose, anim_t, preview=True)

        # 名称
        nm_f = get_font(22, True)
        text_outline(surface, nm_f, pv["name"], (x + card_w // 2, y + card_h - 28),
                     pv["color"], center=True)

    # 提示
    hint_f = get_font(23, True)
    text_outline(surface, hint_f, "按 1 - 4 选择颜色      Enter 开始对战", (w // 2, 588),
                 (238, 242, 250), center=True)
    small = get_font(15)
    text_outline(surface, small,
                 "A / D 移动   J 直拳   K 摆拳   L 上勾拳   S 下潜   什么都不按=抱架",
                 (w // 2, 628), DIM, center=True)
    text_outline(surface, small,
                 "被击中时：前摇/判定帧里先打中对手 = 迎击 COUNTER；下潜成功可回满体力",
                 (w // 2, 656), (120, 138, 162), center=True)


def draw_result(surface, winner_is_player, winner_color, anim_t):
    w, h = config.SCREEN_W, config.SCREEN_H
    ov = pygame.Surface((w, h), pygame.SRCALPHA)
    ov.fill((0, 0, 0, 155))
    surface.blit(ov, (0, 0))
    title = "玩家胜利！" if winner_is_player else "机器人胜利！"
    big = get_font(86, True)
    col = mix(winner_color, (255, 245, 210), 0.45)
    bob = int(4 * math.sin(anim_t * 3.0))
    text_outline(surface, big, title, (w // 2, 286 + bob), col, center=True)
    mid = get_font(28, True)
    text_outline(surface, mid, "K.O.", (w // 2, 208), (250, 235, 190), center=True)
    sub = get_font(25, True)
    text_outline(surface, sub, "按 R 再来一局     ·     Esc 返回选人", (w // 2, 388),
                 (238, 242, 250), center=True)
