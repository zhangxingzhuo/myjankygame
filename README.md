# 火柴拳斗 · StickFight

一个用 **Python + pygame** 写的 2D 火柴人格斗小游戏：固定 60 FPS 逻辑、帧数据驱动、程序化绘制（无任何外部图片/音频素材），支持普通攻击、抱架格挡、下潜闪避、迎击、连段衰减、移动冲拳和一个会读招的 AI 对手。


## 直接游玩

Windows 10/11（64 位）双击即可，不需要安装 Python：

- 下载 [`release/StickFight.exe`](release/StickFight.exe) 后运行
- 首次运行若出现 **“Windows 已保护你的电脑”**，点 **更多信息 → 仍要运行**

如果只是想玩，直接下载发布里的.exe运行即可
懒得写代码用了AI

哦对了，你知道吗，如果打不过，开局前压一直按J出直拳就能赢，哈哈哈，以后可能会改掉


## 操作

| 按键 | 动作 |
|---|---|
| `1` `2` `3` `4` | 选人界面选择颜色（红 / 蓝 / 绿 / 紫） |
| `Enter` | 确认选人并开战 |
| `A` / `D` | 左右移动 |
| `J` | 直拳 |
| `K` | 摆拳 |
| `L` | 上勾拳 |
| `S` | 下潜闪避（下潜中按 `L` 为下潜反击上勾） |
| 什么都不按 | 站立抱架（减伤 90%，持续消耗体力，体力耗尽会破防） |
| `` ` `` | 打开/关闭调试面板 |
| `R` | 结算界面重开 |
| `Esc` | 返回选人界面 |

## 玩法要点

- 双方各 100 HP、100 体力；静止即抱架，格挡后伤害至少保留 1 点
- **连段衰减**：连续命中第 1~3 拳 ×0.95，第 4 拳 ×0.75，第 5 拳 ×0.6，第 6 拳起 ×0.5
- **迎击（counter）**：在对手出招前摇/判定期间命中，打断对手动作，伤害为双方招式伤害之和
- **下潜**：开场 10 帧上半身无敌且成功躲开一次攻击回满体力；躲空则 1 秒内不能再次下潜
- **空挥惩罚**：招式判定帧未命中，后摇延长 20%
- **AI**：按预设连招串出拳；除刺拳外，摆拳/上勾出拳前都有明显的抬手预警（tell）
- 输入有 8 帧缓冲，后摇期间按下的招式可在动作结束后自动接续


## 从源码运行

需要 Python 3.10+（开发用 3.11）和 pygame：

```bash
pip install pygame
python main.py
```

## 测试与无头自检

```bash
# 规则单元测试（帧数据、格挡、连段、迎击、下潜、AI tell 等）
python -m unittest -v test_rules

# 无头运行一场脚本化对局并输出报告和三张截图
python main.py --selftest selftest_report.json
```

## 重新打包 exe

```bash
pip install pygame pyinstaller
pyinstaller --noconfirm --clean --onefile --windowed --name StickFight --add-data "assets;assets" main.py
# 产物在 dist/StickFight.exe（已内置开源字体 assets/fonts/NotoSansSC-VF.ttf）
```

## 项目结构

```
stick_fight/
├── main.py          # 入口：选人界面、60Hz 固定步长主循环、输入缓冲、音效、屏幕震动、--selftest
├── config.py        # 所有数值与帧数据集中配置
├── fighter.py       # 角色状态机（移动/出拳/受击/格挡/下潜/破防/体力）
├── physics.py       # 纯函数 hitbox/hurtbox 判定与击退
├── combat.py        # 出拳判定、伤害结算、连段与迎击、飘字事件
├── ai.py            # 敌方 AI 状态机与反应式行为
├── figure.py        # 程序化火柴人姿势（含招式动作与 AI 抬手预警）
├── hud.py           # 背景、血条/体力条、选人卡片、结算页、调试面板、中文描边字
├── test_rules.py    # 规则与回放单元测试
├── assets/fonts/    # 内置开源字体 Noto Sans SC 与 OFL.txt
├── LICENSE          # MIT 开源协议
└── release/         # 打包好的 StickFight.exe
```

## 开源协议

本项目采用 [MIT License](LICENSE) 开源，你可以自由游玩、修改、分发，或用于其他项目，只需保留原始版权声明。

## 字体说明

游戏界面中英文统一使用随项目分发的开源字体 **Noto Sans SC（思源黑体同源）**：`assets/fonts/NotoSansSC-VF.ttf`，采用 **SIL Open Font License 1.1**，授权全文见 [`assets/fonts/OFL.txt`](assets/fonts/OFL.txt)，可用于视频录制、商用与再分发。

当内置字体缺失时，会回退到 Windows 自带的微软雅黑 `msyh.ttc` / 黑体 `simhei.ttf` 等系统字体，不会把系统商业字体打包进项目。

## 音效说明

打击、重击、受击、格挡、挥空、闪避、选人、确认、KO 等音效**全部由 `main.py` 在运行时用代码合成**（振荡器、噪声、包络），不包含也不依赖任何外部音频采样或第三方音效素材，随本项目一并按 **MIT License** 开源，可自由使用和修改。
