# === dj_panel.py (完全修正完全体版 - 左右分栏布局) ===
import tkinter as tk
from tkinter import colorchooser
import paho.mqtt.client as mqtt
import json
from payload_encoder6 import encode_payload
from network_chaos_interceptor2 import chaotic_publish

# === Master Dimmer Encoder（直接内嵌，避免 import 问题）===
def encode_master_dimmer(dim_percent: int) -> str:
    """
    Master Dimmer Payload
    M9 + FFFF + XX + F0
    """
    dim = max(0, min(100, dim_percent))
    return f"9FFFFF{dim:02X}F0"

BROKER = "127.0.0.1"
PORT = 1883


class DJLaunchpad:
    def __init__(self, root):
        self.root = root
        self.root.title("🎛️ DJ Pro State-Aware Console (Dual Panel)")
        self.root.geometry("900x600")  # 调整为更宽的布局
        self.root.configure(bg="#0f172a")

        # 状态字典中加入了 sub_mode 状态记忆
        # 初始化时使用深色背景色，用户选择颜色后才显示具体颜色
        self.zone_states = {
            "ZoneA": {"color": "#1e293b", "mode": "Solid", "rate": 0, "sub_mode": 0},
            "ZoneB": {"color": "#1e293b", "mode": "Solid", "rate": 0, "sub_mode": 0},
            "ZoneC": {"color": "#1e293b", "mode": "Solid", "rate": 0, "sub_mode": 0}
        }

        self.current_sub_mode = 0  # 当前选中的 Chaos 子模式状态
        self.blind_mode = False  # 盲切预演模式开关
        self.tap_timestamps = []  # BPM 节拍采样时间戳列表
        self.secondary_color = "#00FF00"  # 双色交错的次要颜色（默认绿色）
        self.master_dimmer = 100

        self.selected_zones = {
            "ZoneA": tk.BooleanVar(value=True),
            "ZoneB": tk.BooleanVar(value=True),
            "ZoneC": tk.BooleanVar(value=True)
        }

        self.energy_data = {"ZoneA": 0, "ZoneB": 0, "ZoneC": 0}
        self.max_history = 60
        self.history = {k: [0] * self.max_history for k in ["ZoneA", "ZoneB", "ZoneC", "Avg"]}

        self.client = mqtt.Client(
            client_id="DJ_Pro_Console",
            callback_api_version=mqtt.CallbackAPIVersion.VERSION1
        )
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.connect(BROKER, PORT)
        self.client.loop_start()

        self.build_ui()
        self.root.after(100, self.update_telemetry_loop)

    def build_ui(self):
        # 主标题
        tk.Label(self.root, text="⚡ STATE-AWARE CONSOLE", fg="#f26d50", bg="#0f172a", font=("Arial", 20, "bold")).pack(
            pady=10)

        # 左右分栏主容器
        main_container = tk.Frame(self.root, bg="#0f172a")
        main_container.pack(fill="both", expand=True, padx=10, pady=5)

        # === 左侧面板：核心控制区 ===
        left_panel = tk.Frame(main_container, bg="#0f172a", width=450)
        left_panel.pack(side="left", fill="both", expand=True, padx=(0, 5))

        # --- 0. BLIND MODE 盲切预演开关 ---
        self.blind_var = tk.BooleanVar(value=False)
        self.blind_btn = tk.Checkbutton(
            left_panel, text="🕶️ BLIND MODE", variable=self.blind_var,
            bg="#0f172a", fg="#94a3b8", selectcolor="#ef4444",
            font=("Arial", 12, "bold"), command=self.toggle_blind_mode
        )
        self.blind_btn.pack(pady=5)

        # --- 1. 区域多选 ---
        zone_frame = tk.LabelFrame(left_panel, text=" TARGET ZONES ", bg="#0f172a", fg="#3b82f6",
                                   font=("Arial", 10, "bold"))
        zone_frame.pack(fill="x", padx=5, pady=5)

        tk.Button(zone_frame, text="✅ SELECT ALL", bg="#1e293b", fg="white", font=("Arial", 9, "bold"),
                  command=self.select_all).pack(fill="x", padx=5, pady=3)

        check_frame = tk.Frame(zone_frame, bg="#0f172a")
        check_frame.pack(pady=3)
        for z in ["ZoneA", "ZoneB", "ZoneC"]:
            color = {"ZoneA": "#ef4444", "ZoneB": "#3b82f6", "ZoneC": "#10b981"}[z]
            tk.Checkbutton(check_frame, text=f" {z}", variable=self.selected_zones[z], bg="#0f172a", fg=color,
                           selectcolor="#1e293b", font=("Arial", 10, "bold")).pack(side="left", padx=15)

        # --- 2. 独立基本模式与频率控制 ---
        mode_frame = tk.LabelFrame(left_panel, text=" BASE MODE & RATE ", bg="#0f172a", fg="#3b82f6",
                                   font=("Arial", 10, "bold"))
        mode_frame.pack(fill="x", padx=5, pady=5)

        btn_frame = tk.Frame(mode_frame, bg="#0f172a")
        btn_frame.pack(fill="x", pady=3)

        mode_options = [("SOLID\n(常亮)", "Solid"), ("FLASH\n(爆闪)", "Flash"), ("FADE\n(呼吸)", "Fade"),
                        ("CHAOS\n(混沌)", "Chaos")]
        for m_name, m_val in mode_options:
            tk.Button(btn_frame, text=m_name, bg="#334155", fg="white", font=("Arial", 8, "bold"), height=2,
                      command=lambda m=m_val: self.apply_attribute_update(mode=m)).pack(side="left", expand=True,
                                                                                        fill="x", padx=1)

        self.rate_slider = tk.Scale(mode_frame, from_=0, to=15, orient="horizontal", bg="#0f172a", fg="#10b981",
                                    label="Speed", highlightthickness=0)
        self.rate_slider.set(8)
        self.rate_slider.pack(fill="x", padx=5, pady=3)
        self.rate_slider.bind("<ButtonRelease-1>", lambda e: self.apply_attribute_update())

        # --- STROBE INTENSITY 频闪占空比 ---
        self.strobe_slider = tk.Scale(mode_frame, from_=0, to=15, orient="horizontal", bg="#0f172a", fg="#f97316",
                                      label="Strobe", highlightthickness=0)
        self.strobe_slider.set(8)
        self.strobe_slider.pack(fill="x", padx=5, pady=3)

        # ✅ 默认隐藏
        self.strobe_slider.pack_forget()
        self.strobe_slider.bind("<ButtonRelease-1>", lambda e: self.apply_attribute_update())

        # --- BPM TAP SYNC 节拍同步器 ---
        tap_frame = tk.Frame(mode_frame, bg="#0f172a")
        tap_frame.pack(fill="x", padx=5, pady=3)
        self.tap_button = tk.Button(
            tap_frame, text="🎵 TAP SYNC\n(节拍同步)",
            bg="#22d3ee", fg="#0f172a",
            font=("Arial", 10, "bold"),
            height=2,
            command=self.tap_sync
        )
        self.tap_button.pack(fill="x")

        # --- 3. CHAOS 子键位专属控制板（默认隐藏）---
        self.sub_frame = tk.LabelFrame(left_panel, text=" CHAOS SUB-MODE ", bg="#0f172a", fg="#deff9a",
                                       font=("Arial", 10, "bold"))

        sub_btn_frame = tk.Frame(self.sub_frame, bg="#0f172a")
        sub_btn_frame.pack(fill="x", pady=3)

        sub_modes = [
            ("🌌 Particle\n粒子漫游", 0),
            ("🎛️ Dual-Color\n双色交错", 1),
            ("🌈 Flow\n流沙渐变", 2),
            ("⚡ Step\n步进爆闪", 3),
            #("✨ Sparkle\n星光闪烁", 4),  # 预留 - 与双色缓存码冲突
            ("🌊 Wipe\n扫光模式", 5),
            ("🌊 Ripple\n波纹扩散", 8)
        ]
        self.sub_buttons = {}
        for name, code in sub_modes:
            btn = tk.Button(sub_btn_frame, text=name, bg="#1e293b", fg="#94a3b8", font=("Arial", 8, "bold"), height=2,
                            command=lambda c=code: self.switch_sub_mode(c))
            btn.pack(side="left", expand=True, fill="x", padx=1)
            self.sub_buttons[code] = btn

        # ... 双色交错面板的代码保持不变 ...

        # --- 双色交错专属颜色设置（默认隐藏）---
        self.dual_color_panel = tk.Frame(self.sub_frame, bg="#0f172a")
        # 初始不显示，通过 switch_sub_mode 控制显示/隐藏

        dual_color_title = tk.Label(self.dual_color_panel, text="🎨 DUAL COLOR SETTINGS", bg="#0f172a", fg="#9333ea",
                                    font=("Arial", 9, "bold"))
        dual_color_title.pack(pady=3)

        # 主色预设面板（与单一颜色选择保持一致）
        primary_preset_frame = tk.Frame(self.dual_color_panel, bg="#0f172a")
        primary_preset_frame.pack(fill="x", padx=5, pady=2)
        tk.Label(primary_preset_frame, text="Primary", bg="#0f172a", fg="#64748b", font=("Arial", 8)).pack(side="left",
                                                                                                           padx=2)
        dual_palette = ["#FF0000", "#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#FF00FF", "#FF8800", "#FFFFFF"]
        for color in dual_palette:
            tk.Button(primary_preset_frame, bg=color, width=4, height=1,
                      command=lambda c=color: self.set_dual_primary(c)).pack(side="left", padx=1)

        # 次色预设面板（与单一颜色选择保持一致）
        secondary_preset_frame = tk.Frame(self.dual_color_panel, bg="#0f172a")
        secondary_preset_frame.pack(fill="x", padx=5, pady=2)
        tk.Label(secondary_preset_frame, text="Secondary", bg="#0f172a", fg="#9333ea", font=("Arial", 8)).pack(
            side="left", padx=2)
        for color in dual_palette:
            tk.Button(secondary_preset_frame, bg=color, width=4, height=1,
                      command=lambda c=color: self.set_dual_secondary(c)).pack(side="left", padx=1)

        dual_btn_frame = tk.Frame(self.dual_color_panel, bg="#0f172a")
        dual_btn_frame.pack(fill="x", padx=5, pady=2)
        self.primary_btn = tk.Button(dual_btn_frame, text="🎨 Primary", bg="#64748b", fg="white",
                                     font=("Arial", 8, "bold"), height=1,
                                     command=self.choose_custom_dual_primary)
        self.primary_btn.pack(side="left", expand=True, fill="x", padx=2)
        self.secondary_btn = tk.Button(dual_btn_frame, text="🎨 Secondary", bg="#9333ea", fg="white",
                                       font=("Arial", 8, "bold"), height=1,
                                       command=self.choose_custom_dual_secondary)
        self.secondary_btn.pack(side="left", expand=True, fill="x", padx=2)

        # 双色显示条
        dual_preview_frame = tk.Frame(self.dual_color_panel, bg="#0f172a")
        dual_preview_frame.pack(fill="x", padx=5, pady=2)
        self.primary_color_box = tk.Label(dual_preview_frame, bg="#FF0000", width=12, height=1)
        self.primary_color_box.pack(side="left", padx=5)
        tk.Label(dual_preview_frame, text="↔", bg="#0f172a", fg="#f59e0b", font=("Arial", 10)).pack(side="left", padx=4)
        self.secondary_color_box = tk.Label(dual_preview_frame, bg="#00FF00", width=12, height=1)
        self.secondary_color_box.pack(side="left", padx=5)

        # --- 4. 自由颜色控制 ---
        self.color_frame = tk.LabelFrame(left_panel, text=" COLOR ", bg="#0f172a", fg="#3b82f6",
                                         font=("Arial", 10, "bold"))
        self.color_frame.pack(fill="x", padx=5, pady=5)

        palette = [("#FF0000", "RED"), ("#FFFF00", "YELLOW"), ("#00FF00", "GREEN"), ("#00FFFF", "CYAN"),
                   ("#0000FF", "BLUE"), ("#FF00FF", "MAGENTA"), ("#FF8800", "ORANGE"), ("#FFFFFF", "WHITE")]

        grid_frame = tk.Frame(self.color_frame, bg="#0f172a")
        grid_frame.pack(pady=3)
        for i, (hex_c, name) in enumerate(palette):
            tk.Button(grid_frame, bg=hex_c, width=6, height=2,
                      command=lambda c=hex_c: self.apply_attribute_update(color=c)).grid(row=i // 4, column=i % 4,
                                                                                         padx=1, pady=1)

        tool_frame = tk.Frame(self.color_frame, bg="#0f172a")
        tool_frame.pack(fill="x", padx=5, pady=3)
        tk.Button(tool_frame, text="🎨 CUSTOM", bg="#64748b", fg="white", font=("Arial", 8, "bold"), height=2,
                  command=self.choose_custom).pack(side="left", expand=True, fill="x", padx=2)
        tk.Button(tool_frame, text="⬛ BLACKOUT", bg="black", fg="white", font=("Arial", 8, "bold"), height=2,
                  command=self.blackout).pack(side="left", expand=True, fill="x", padx=2)

        # === 右侧面板：执行与场景区 ===
        right_panel = tk.Frame(main_container, bg="#0f172a", width=450)
        right_panel.pack(side="right", fill="both", expand=True, padx=(5, 0))

        # --- GO! 一键执行按钮 ---
        go_frame = tk.Frame(right_panel, bg="#0f172a")
        go_frame.pack(fill="x", padx=5, pady=5)
        self.go_button = tk.Button(
            go_frame, text="🚀 GO!\n(EXECUTE)",
            bg="#f59e0b", fg="#0f172a",
            font=("Arial", 16, "bold"),
            height=4, width=20,
            command=self.go_execute
        )
        self.go_button.pack(fill="x", padx=5, pady=5)

        # --- 💾 SCENE SNAPSHOTS 场景快照记忆 ---
        scene_frame = tk.LabelFrame(right_panel, text=" 💾 SCENE SNAPSHOTS ", bg="#0f172a", fg="#a855f7",
                                    font=("Arial", 10, "bold"))
        scene_frame.pack(fill="x", padx=5, pady=5)

        # 保存按钮组
        save_frame = tk.Frame(scene_frame, bg="#0f172a")
        save_frame.pack(fill="x", pady=3)
        for i in range(1, 4):
            tk.Button(save_frame, text=f"SAVE\nCUE {i}", bg="#1e293b", fg="#a855f7", font=("Arial", 9, "bold"),
                      height=2,
                      command=lambda idx=i: self.save_scene_cue(idx)).pack(side="left", expand=True, fill="x", padx=2)

        # 读取按钮组
        load_frame = tk.Frame(scene_frame, bg="#0f172a")
        load_frame.pack(fill="x", pady=3)
        for i in range(1, 4):
            tk.Button(load_frame, text=f"LOAD\nCUE {i}", bg="#1e293b", fg="#10b981", font=("Arial", 9, "bold"),
                      height=2,
                      command=lambda idx=i: self.load_scene_cue(idx)).pack(side="left", expand=True, fill="x", padx=2)

        # === Master Dimmer ===
        dim_frame = tk.LabelFrame(right_panel, text=" 🎚️ MASTER DIMMER ",
                                  bg="#0f172a", fg="#facc15", font=("Arial", 10, "bold"))
        dim_frame.pack(fill="x", padx=5, pady=5)

        self.dim_slider = tk.Scale(dim_frame, from_=0, to=100, orient="horizontal",
                                   bg="#0f172a", fg="#facc15", highlightthickness=0)
        self.dim_slider.set(100)
        self.dim_slider.pack(fill="x", padx=5)
        self.dim_slider.bind("<ButtonRelease-1>", lambda e: self.send_master_dimmer())

        tk.Button(dim_frame, text="💡 FULL", bg="#facc15", fg="#000",
                  font=("Arial", 9, "bold"),
                  command=lambda: [self.dim_slider.set(100), self.send_master_dimmer()]).pack(fill="x", padx=5, pady=2)
        # 日志栏
        self.log_label = tk.Label(right_panel, text="Ready.", bg="#0f172a", fg="#94a3b8", font=("Arial", 10))
        self.log_label.pack(pady=5)

        # --- 5. 遥测数据 UI ---
        tk.Label(right_panel, text="📊 LIVE AUDIENCE ACTIVITY", fg="#94a3b8", bg="#0f172a",
                 font=("Arial", 11, "bold")).pack(pady=(5, 0))

        val_frame = tk.Frame(right_panel, bg="#0f172a")
        val_frame.pack(fill="x", padx=5, pady=5)
        self.labels = {
            "ZoneA": tk.Label(val_frame, text="A: 0%", fg="#ef4444", bg="#0f172a", font=("Arial", 10, "bold")),
            "ZoneB": tk.Label(val_frame, text="B: 0%", fg="#3b82f6", bg="#0f172a", font=("Arial", 10, "bold")),
            "ZoneC": tk.Label(val_frame, text="C: 0%", fg="#10b981", bg="#0f172a", font=("Arial", 10, "bold")),
            "Avg": tk.Label(val_frame, text="AVG: 0%", fg="#f26d50", bg="#0f172a", font=("Arial", 12, "bold"))
        }
        for l in self.labels.values(): l.pack(side="left", expand=True)

        self.canvas = tk.Canvas(right_panel, width=400, height=120, bg="#000", highlightthickness=1,
                                highlightbackground="#334155")
        self.canvas.pack(pady=5)

        # 日志栏初始化完毕后，再激活高亮第一个 Chaos 子模式子键位
        self.switch_sub_mode(0)

    def switch_sub_mode(self, code):
        """切换子模式并修改按钮高亮"""
        self.current_sub_mode = code
        for c, btn in self.sub_buttons.items():
            if c == code:
                btn.config(bg="#deff9a", fg="#000000")  # 激活时的高亮耀眼绿
            else:
                btn.config(bg="#1e293b", fg="#94a3b8")

        # 只有选择"双色交错"子模式(sub_mode == 1)时才显示双色设置面板
        if code == 1:
            self.dual_color_panel.pack(fill="x", padx=5, pady=3)
        else:
            self.dual_color_panel.pack_forget()

    def _bpm_to_chaos_rate(self, bpm):
        """非线性 BPM→rate 映射，中速区(90-150 BPM)更密集（所有模式统一使用）"""
        if bpm <= 60: return 0
        if bpm >= 180: return 15
        if bpm < 90:
            return int(0 + (bpm - 60) * (3 / 30))       # 60-90 → 0-3
        elif bpm <= 150:
            return int(3 + (bpm - 90) * (9 / 60))        # 90-150 → 3-12 (9档密集区)
        else:
            return int(12 + (bpm - 150) * (3 / 30))      # 150-180 → 12-15

        # 切换子模式时，自动刷新并立即下发带有新 SubMode 特效码的数据包
        self.apply_attribute_update()

    def select_all(self):
        for v in self.selected_zones.values(): v.set(True)

    def toggle_blind_mode(self):
        """切换盲切预演模式，更新按钮状态显示"""
        self.blind_mode = self.blind_var.get()
        if self.blind_mode:
            self.blind_btn.config(bg="#ef4444", fg="#ffffff")
            self.log_label.config(text="⚠️ BLIND MODE ACTIVE - Changes are cached", fg="#fbbf24")
        else:
            self.blind_btn.config(bg="#0f172a", fg="#94a3b8")
            self.log_label.config(text="✅ BLIND MODE OFF - Changes are live", fg="#10b981")

    def tap_sync(self):
        """BPM 节拍同步器：通过连续点击检测音乐节拍"""
        import time

        current_time = time.time()
        max_interval = 3.0  # 超过 3 秒视为新一轮采样

        # 检查是否需要重置（两次点击间隔超过 3 秒）
        if self.tap_timestamps and (current_time - self.tap_timestamps[-1]) > max_interval:
            self.tap_timestamps = []

        # 添加当前点击时间戳
        self.tap_timestamps.append(current_time)

        # 只保留最近 4 次点击用于计算
        if len(self.tap_timestamps) > 4:
            self.tap_timestamps = self.tap_timestamps[-4:]

        # 至少需要 2 次点击才能计算间隔
        if len(self.tap_timestamps) >= 2:
            # 计算相邻点击的时间间隔
            intervals = []
            for i in range(1, len(self.tap_timestamps)):
                intervals.append(self.tap_timestamps[i] - self.tap_timestamps[i - 1])

            # 计算平均间隔
            avg_interval = sum(intervals) / len(intervals)

            # 计算 BPM: BPM = 60 / 平均间隔（秒）
            bpm = 60.0 / avg_interval

            # BPM 映射到速率（统一非线性，中速区 90-150 BPM 更密集）
            rate = self._bpm_to_chaos_rate(bpm)

            # 更新滑块并触发下发
            self.rate_slider.set(rate)
            self.log_label.config(text=f"🎵 Detected BPM: {int(bpm)} -> Set Rate: {rate}", fg="#22d3ee")

            # 立即触发下发逻辑
            self.apply_attribute_update()
        else:
            self.log_label.config(text=f"🎵 Tap {len(self.tap_timestamps)}/4 - Keep tapping...", fg="#22d3ee")

    def choose_custom(self):
        """选择单颜色模式的颜色"""
        c = colorchooser.askcolor()[1]
        if c:
            color = c.upper()
            self.apply_attribute_update(color=color)

    def set_dual_primary(self, color):
        """快速设置双色交错的主色"""
        self.primary_color_box.config(bg=color)
        for z_name in self.zone_states:
            self.zone_states[z_name]["color"] = color
        self.log_label.config(text=f"🎨 Primary Color: {color}", fg="#64748b")
        if self.current_sub_mode == 1:
            self.apply_attribute_update()

    def set_dual_secondary(self, color):
        """快速设置双色交错的次色"""
        self.secondary_color = color
        self.secondary_color_box.config(bg=color)
        for z_name in self.zone_states:
            self.zone_states[z_name]["secondary_color"] = color
        self.log_label.config(text=f"🎨 Secondary Color: {color}", fg="#9333ea")
        if self.current_sub_mode == 1:
            self.apply_attribute_update()

    def choose_custom_dual_primary(self):
        """双色交错模式 - 选择主色"""
        c = colorchooser.askcolor()[1]
        if c:
            color = c.upper()
            # 更新主色显示框
            self.primary_color_box.config(bg=color)
            # 更新所有区域的主色
            for z_name in self.zone_states:
                self.zone_states[z_name]["color"] = color
            self.log_label.config(text=f"🎨 Primary Color set to {color}", fg="#64748b")
            # 如果当前是双色交错模式，立即下发
            if self.current_sub_mode == 1:
                self.apply_attribute_update()

    def choose_custom_dual_secondary(self):
        """双色交错模式 - 选择次要颜色"""
        c = colorchooser.askcolor()[1]
        if c:
            self.secondary_color = c.upper()
            # 更新次色显示框
            self.secondary_color_box.config(bg=self.secondary_color)
            # 更新所有区域的次要颜色
            for z_name in self.zone_states:
                self.zone_states[z_name]["secondary_color"] = self.secondary_color
            self.log_label.config(text=f"🎨 Secondary Color set to {self.secondary_color}", fg="#9333ea")
            # 如果当前是双色交错模式，立即下发
            if self.current_sub_mode == 1:
                self.apply_attribute_update()

    def go_execute(self):
        """一键 GO：将所有选中分区的缓存状态同步下发"""
        fired_zones = []
        for z_name, is_selected in self.selected_zones.items():
            if is_selected.get():
                s = self.zone_states[z_name]
                payload = encode_payload(s["mode"], s["color"], s["rate"], s["sub_mode"])
                chaotic_publish(self.client, f"live/show/{z_name}/control", payload)
                fired_zones.append(z_name)

        if fired_zones:
            self.log_label.config(text=f"🚀 GO! EXECUTED - Synced {len(fired_zones)} zones", fg="#f59e0b")
        else:
            self.log_label.config(text="⚠️ No zones selected!", fg="#ef4444")

    def save_scene_cue(self, idx):
        """保存当前场景状态到本地文件"""
        import os
        os.makedirs("scene_cues", exist_ok=True)
        scene_data = {
            "zone_states": self.zone_states,
            "current_sub_mode": self.current_sub_mode,
            "rate": self.rate_slider.get(),
            "secondary_color": self.secondary_color  # 保存次要颜色
        }
        file_path = f"scene_cues/scene_cue_{idx}.json"
        with open(file_path, 'w') as f:
            json.dump(scene_data, f, indent=2)
        self.log_label.config(text=f"💾 Scene {idx} Saved (with Dual-Color).", fg="#a855f7")

    def load_scene_cue(self, idx):
        """从本地文件加载场景状态并立即下发"""
        import os
        file_path = f"scene_cues/scene_cue_{idx}.json"

        if not os.path.exists(file_path):
            self.log_label.config(text=f"❌ Scene {idx} Not Found!", fg="#ef4444")
            return

        with open(file_path, 'r') as f:
            scene_data = json.load(f)

        self.zone_states = scene_data["zone_states"]
        if "current_sub_mode" in scene_data:
            self.current_sub_mode = scene_data["current_sub_mode"]
            self.switch_sub_mode(self.current_sub_mode)
        if "rate" in scene_data:
            self.rate_slider.set(scene_data["rate"])
        # 恢复次要颜色
        if "secondary_color" in scene_data:
            self.secondary_color = scene_data["secondary_color"]
            self.secondary_color_box.config(bg=self.secondary_color)

        fired_zones = []
        for z_name in ["ZoneA", "ZoneB", "ZoneC"]:
            s = self.zone_states[z_name]
            payload = encode_payload(s["mode"], s["color"], s["rate"], s["sub_mode"])
            chaotic_publish(self.client, f"live/show/{z_name}/control", payload)
            fired_zones.append(z_name)

        self.log_label.config(text=f"🔄 Scene {idx} Loaded & Synced", fg="#10b981")

    def apply_attribute_update(self, color=None, mode=None, force_send=False, is_secondary=False):
        rate = self.rate_slider.get()
        strobe = self.strobe_slider.get()

        # ✅ 控制 Strobe 显示 / 隐藏
        # ✅ 控制 Strobe 显示 / 隐藏（关键修复）
        if mode == "Flash":
            if not self.strobe_slider.winfo_ismapped():
                self.strobe_slider.pack(fill="x", padx=5, pady=3, after=self.rate_slider)
        elif mode is not None:
            if self.strobe_slider.winfo_ismapped():
                self.strobe_slider.pack_forget()
        fired_zones = []

        # 根据模式切换显示/隐藏 CHAOS 子模式面板
        if mode == "Chaos":
            self.sub_frame.pack(fill="x", padx=5, pady=5, before=self.color_frame)
        elif mode is not None and mode != "Chaos":
            self.sub_frame.pack_forget()

        for z_name, is_selected in self.selected_zones.items():
            if is_selected.get():
                if color and not is_secondary:
                    self.zone_states[z_name]["color"] = color
                if mode:
                    self.zone_states[z_name]["mode"] = mode

                # 始终同步次要颜色到状态字典
                self.zone_states[z_name]["secondary_color"] = self.secondary_color
                self.zone_states[z_name]["sub_mode"] = self.current_sub_mode

                current_m = self.zone_states[z_name]["mode"]
                # 复用 rate 参数：高4位=strobe占空比，低4位=速度
                combined_rate = (strobe << 4) | rate if current_m in ["Flash", "Chaos"] else rate
                self.zone_states[z_name]["rate"] = 0 if current_m == "Solid" else combined_rate

                if self.blind_mode and not force_send:
                    fired_zones.append(z_name)
                    continue

                s = self.zone_states[z_name]

                # 双色交错模式特殊处理（sub_mode == 1）
                if not is_secondary and s["mode"] == "Chaos" and s["sub_mode"] == 1:
                    # 使用局部变量捕获当前循环值，避免闭包问题
                    current_z_name = z_name
                    current_mode = s["mode"]
                    current_color = s["color"]
                    current_rate = s["rate"]
                    current_secondary = self.secondary_color

                    # 第一次发包：发送主色，使用 sub_mode=4 缓存主色
                    payload1 = encode_payload(current_mode, current_color, current_rate, 4)
                    chaotic_publish(self.client, f"live/show/{current_z_name}/control", payload1)

                    # 延迟 50ms 后发送第二次：次要颜色，正式激活双色交错
                    def send_secondary(z=current_z_name, m=current_mode, c=current_secondary, r=current_rate):
                        payload2 = encode_payload(m, c, r, 1)
                        chaotic_publish(self.client, f"live/show/{z}/control", payload2)

                    self.root.after(50, send_secondary)
                else:
                    # 普通模式：直接发送当前颜色
                    payload = encode_payload(s["mode"], s["color"], s["rate"], s["sub_mode"])
                    chaotic_publish(self.client, f"live/show/{z_name}/control", payload)

                fired_zones.append(z_name)

        if fired_zones:
            mode_text = mode if mode else 'Keep'
            if self.current_sub_mode == 1 and not is_secondary:
                self.log_label.config(
                    text=f"🎨 Dual-Color Sync: Primary={self.zone_states['ZoneA']['color']}, Secondary={self.secondary_color}",
                    fg="#9333ea")
            else:
                self.log_label.config(text=f"✅ Updated {len(fired_zones)} zones | Mode: {mode_text}")

    def blackout(self):
        fired_zones = []
        for z_name, is_selected in self.selected_zones.items():
            if is_selected.get():
                self.zone_states[z_name]["color"] = "#1e293b"
                self.zone_states[z_name]["mode"] = "Solid"
                self.zone_states[z_name]["rate"] = 0
                self.zone_states[z_name]["sub_mode"] = 0
                payload = encode_payload("Solid", "#1e293b", 0, 0)
                chaotic_publish(self.client, f"live/show/{z_name}/control", payload)
                fired_zones.append(z_name)
        if fired_zones:
            self.log_label.config(text=f"⬛ BLACKOUT EXECUTED", fg="#ef4444")

    def send_master_dimmer(self):
        dim = self.dim_slider.get()
        payload = encode_master_dimmer(dim)
        chaotic_publish(self.client, "live/show/master", payload)
        self.log_label.config(text=f"🎚️ Master Dimmer: {dim}%", fg="#facc15")

    def update_telemetry_loop(self):
        avg = int(sum(self.energy_data.values()) / 3)
        for k, v in self.energy_data.items(): self.labels[k].config(text=f"{k[4]}: {v}%")
        self.labels["Avg"].config(text=f"AVG: {avg}%")
        for k in ["ZoneA", "ZoneB", "ZoneC"]:
            self.history[k].pop(0);
            self.history[k].append(self.energy_data[k])
        self.history["Avg"].pop(0);
        self.history["Avg"].append(avg)
        self.canvas.delete("all")
        step = 400 / 59
        colors = {"ZoneA": "#ef4444", "ZoneB": "#3b82f6", "ZoneC": "#10b981", "Avg": "#f26d50"}
        for k in ["ZoneA", "ZoneB", "ZoneC", "Avg"]:
            pts = []
            for i, v in enumerate(self.history[k]):
                pts.extend([i * step, 120 - (v / 100 * 120)])
            self.canvas.create_line(pts, fill=colors[k], width=2 if k == "Avg" else 1,
                                    dash=None if k == "Avg" else (2, 2), smooth=True)
        self.root.after(100, self.update_telemetry_loop)

    def on_connect(self, client, userdata, flags, rc):
        client.subscribe("live/show/+/sensor/#")

    def on_message(self, client, userdata, msg):
        try:
            d = json.loads(msg.payload.decode())
            z = d.get("zone")
            if z in self.energy_data: self.energy_data[z] = d.get("energy", 0)
        except:
            pass


if __name__ == "__main__":
    root = tk.Tk()
    app = DJLaunchpad(root)
    root.mainloop()



