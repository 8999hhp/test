# === virtual_client_node.py ===
import tkinter as tk
import paho.mqtt.client as mqtt
import asyncio
import random
import json
import math
import time
import queue
import random
from payload_encoder6 import decode_payload

BROKER = "127.0.0.1"
PORT = 1883
NUM_CLIENTS = 100
OFF_COLOR = "#1e293b"

# 高饱和度随机色盘（自由漫游专用）
CHAOS_PALETTE = ["#39FF14", "#00FFFF", "#FF00FF", "#FDEE00", "#9D00FF", "#FF3131", "#FFFFFF"]
# 专业舞美单色交替步进色盘（步进爆闪专用）
STEPPING_PALETTE = ["#FF0000", "#00FF00", "#0000FF", "#FFFF00", "#FF00FF", "#00FFFF", "#FF8800"]


def rgb_to_hex(r, g, b):
    return f"#{int(r):02x}{int(g):02x}{int(b):02x}"


def hsv_to_rgb(h, s, v):
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if 0 <= h < 60:
        r, g, b = c, x, 0
    elif 60 <= h < 120:
        r, g, b = x, c, 0
    elif 120 <= h < 180:
        r, g, b = 0, c, x
    elif 180 <= h < 240:
        r, g, b = 0, x, c
    elif 240 <= h < 300:
        r, g, b = x, 0, c
    else:
        r, g, b = c, 0, x
    return int((r + m) * 255), int((g + m) * 255), int((b + m) * 255)


def hex_to_hsv(hex_str):
    hex_str = hex_str.replace("#", "")
    if len(hex_str) != 6: return 0, 1.0, 1.0
    r, g, b = int(hex_str[0:2], 16) / 255.0, int(hex_str[2:4], 16) / 255.0, int(hex_str[4:6], 16) / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    df = mx - mn
    if mx == mn:
        h = 0
    elif mx == r:
        h = (60 * ((g - b) / df) + 360) % 360
    elif mx == g:
        h = (60 * ((b - r) / df) + 120) % 360
    elif mx == b:
        h = (60 * ((r - g) / df) + 240) % 360
    s = 0 if mx == 0 else df / mx
    v = mx
    return h, s, v


class EdgeSimulation:
    def __init__(self, root):
        self.root = root
        self.root.title(f"Edge Sim: {NUM_CLIENTS} Nodes (Industrial Sub-FX Active)")
        self.root.configure(bg="#000000")

        self.canvas = tk.Canvas(root, width=980, height=350, bg="#0f172a", highlightthickness=0)
        self.canvas.pack(padx=20, pady=20)

        # 双色交错模式的主色缓存
        self.primary_color_cache = "#FF0000"
        self.master_dimmer = 1.0

        self.sticks = {}
        self.clients = []
        self.msg_queue = queue.Queue()
        self.node_states = {}

        self.setup_nodes()

    def setup_nodes(self):
        size = 30
        margin = 10
        zone_spacing = 60
        top_offset = 60

        for i in range(NUM_CLIENTS):
            if i < 35:
                zone, border_color, cols, start_x = "ZoneA", "#ef4444", 7, 20
                local_i = i
            elif i < 70:
                zone, border_color, cols, start_x = "ZoneB", "#3b82f6", 7, 20 + (7 * 40) + zone_spacing
                local_i = i - 35
            else:
                zone, border_color, cols, start_x = "ZoneC", "#10b981", 6, 20 + (14 * 40) + (2 * zone_spacing)
                local_i = i - 70

            row, col = local_i // cols, local_i % cols
            x, y = start_x + col * (size + margin), top_offset + row * (size + margin)

            rect = self.canvas.create_rectangle(x, y, x + size, y + size, fill=OFF_COLOR, outline=border_color, width=2)
            self.sticks[i] = rect

            self.node_states[i] = {"color": OFF_COLOR, "mode": "Solid", "rate": 0, "sub_mode": 0}

            if local_i == 0:
                center_x = start_x + (cols * 40) / 2 - 5
                self.canvas.create_text(center_x, 30, text=f"▌{zone}", fill=border_color,
                                        font=("Arial", 14, "bold"))

            client = mqtt.Client(
                client_id=f"Glowstick_{i}",
                callback_api_version=mqtt.CallbackAPIVersion.VERSION1
            )
            client.user_data_set({"id": i, "zone": zone})
            client.on_connect = self.on_connect
            client.on_message = self.on_message
            client.connect(BROKER, PORT)
            self.clients.append(client)

    def on_connect(self, client, userdata, flags, rc):
        zone = userdata["zone"]
        client.subscribe("live/show/all/control")
        client.subscribe(f"live/show/{zone}/control")
        client.subscribe("live/show/master")

    def on_message(self, client, userdata, msg):
        topic = msg.topic
        payload = msg.payload.decode()

        # Master Dimmer
        if topic.endswith("/master"):
            try:
                dim = int(payload[6:8], 16)  # 修复索引：亮度值在第6-7位
                self.master_dimmer = dim / 100.0
            except:
                pass
            return

        data = decode_payload(payload)
        idx = userdata["id"]
        self.msg_queue.put((idx, data["color"], data["mode"], data["rate"], data["sub_mode"]))

    async def run_mqtt_loop(self):
        for c in self.clients: c.loop_start()

        while True:
            while not self.msg_queue.empty():
                try:
                    idx, color, mode, rate, sub_mode = self.msg_queue.get_nowait()
                    # sub_mode=4 是缓存主色指令，只缓存不改变状态
                    if sub_mode == 4 and mode == "Chaos":
                        self.primary_color_cache = color
                        # 不更新状态，等待真正的双色交错指令
                        continue
                    
                    # 分离 rate 参数：高4位=strobe占空比，低4位=速度
                    strobe = (rate >> 4) & 0x0F  # 高4位
                    speed = rate & 0x0F          # 低4位
                    self.node_states[idx] = {"color": color, "mode": mode, "rate": speed, "sub_mode": sub_mode, "strobe": strobe}
                except queue.Empty:
                    break

            t = time.time()
            for idx, state in self.node_states.items():
                target_color = state["color"]
                mode = state["mode"]
                rate = state["rate"]
                sub_mode = state["sub_mode"]

                if target_color == OFF_COLOR:
                    current_fill = target_color
                elif rate == 0 and mode != "Chaos":
                    # 非 Chaos 模式且 rate=0 时显示常亮
                    current_fill = target_color
                elif mode == "Flash":
                    strobe = state.get("strobe", 8)  # 获取 strobe 值，默认8
                    period = 1.0 / (rate * 0.5 + 0.1)
                    # strobe 控制占空比：0=常亮(100%), 15=爆闪(6%)
                    duty_cycle = 1.0 - (strobe / 15.0) * 0.94  # 6% ~ 100%
                    current_fill = target_color if (t % period) < (period * duty_cycle) else OFF_COLOR
                elif mode == "Fade":
                    freq = rate * 0.2 + 0.1
                    ratio = (math.sin(t * freq * 2 * math.pi) + 1) / 2
                    current_fill = self.blend_color(OFF_COLOR, target_color, ratio)

                # 🌟 【具有独立子键位路由的高级 Chaos 模式引擎】
                # 在 Chaos 模式的 elif 链中添加新的分支

                elif mode == "Chaos":
                    # --- Sub-Mode 0: 🌌 传统粒子漫游 ---
                    if sub_mode == 0:
                        freq = rate * 0.5 + 0.5
                        interval_id = int((t + idx * 1.3) * freq)
                        color_idx = (interval_id * 9301 + idx * 49297) % len(CHAOS_PALETTE)
                        current_fill = CHAOS_PALETTE[color_idx]

                    # --- Sub-Mode 1: 🎛️ DJ自定义双色交错对冲浪潮 ---
                    elif sub_mode == 1:
                        # 使用 rate（Speed滑块）来控制闪烁强度，避免strobe=0导致常亮不闪烁
                        # rate=0 时 duty_cycle=1.0(常亮)，rate=15 时 duty_cycle=0.1(快闪)
                        strobe_val = max(1, rate)  # 确保至少为1，避免常亮
                        freq = rate * 0.4 + 0.1
                        period = 1.0 / freq
                        # rate 控制占空比：0=慢闪(94%), 15=快闪(10%)
                        duty_cycle = 1.0 - (strobe_val / 15.0) * 0.90

                        primary_color = self.primary_color_cache
                        secondary_color = target_color

                        if idx % 2 == 0:
                            current_fill = primary_color if (t % period) < (period * duty_cycle) else OFF_COLOR
                        else:
                            current_fill = secondary_color if (t % period) >= (period * (1 - duty_cycle)) else OFF_COLOR

                    # --- Sub-Mode 2: 🌈 渐变流沙流光波浪 ---
                    elif sub_mode == 2:
                        speed = rate * 20 + 5
                        h_offset, _, _ = hex_to_hsv(target_color)
                        hue = (t * speed - idx * 8 + h_offset) % 360
                        r, g, b = hsv_to_rgb(hue, 1.0, 1.0)
                        current_fill = rgb_to_hex(r, g, b)

                    # --- Sub-Mode 3: ⚡ 离散单色步进爆闪 ---
                    elif sub_mode == 3:
                        strobe = state.get("strobe", 8)
                        freq = rate * 0.5 + 0.2
                        period = 1.0 / freq
                        flash_count = int(t / period)
                        # strobe 控制占空比：0=常亮(100%), 15=爆闪(6%)
                        duty_cycle = 1.0 - (strobe / 15.0) * 0.94
                        if (t % period) < (period * duty_cycle):
                            current_fill = STEPPING_PALETTE[flash_count % len(STEPPING_PALETTE)]
                        else:
                            current_fill = OFF_COLOR



                    # --- Sub-Mode 5: 🌊 扫光模式（Wipe）---
                    elif sub_mode == 5:
                        # 扫光速度：rate 越快，扫光越快
                        wipe_speed = rate * 0.5 + 0.3  # 速度范围 0.3-7.8
                        period = 2.0 / wipe_speed  # 完整扫过一个周期的时间

                        # 计算当前相位位置（0-1之间）
                        phase = (t % period) / period

                        # 获取当前区域中节点的总数量和位置范围
                        # 根据节点 ID 映射到其在区域内的相对位置
                        zone_id = idx // 35 if idx < 70 else 2  # 0=ZoneA, 1=ZoneB, 2=ZoneC
                        if zone_id == 0:  # Zone A: idx 0-34
                            local_idx = idx
                            max_idx = 35
                        elif zone_id == 1:  # Zone B: idx 35-69
                            local_idx = idx - 35
                            max_idx = 35
                        else:  # Zone C: idx 70-99
                            local_idx = idx - 70
                            max_idx = 30

                        # 节点在区域内的归一化位置 (0-1)
                        node_pos = local_idx / max_idx

                        # 计算扫光强度（使用高斯分布或三角形波形）
                        # 光束宽度 = 0.2（占区域20%的宽度）
                        beam_width = 0.2
                        distance_to_beam = min(abs(node_pos - phase), 1 - abs(node_pos - phase))

                        if distance_to_beam < beam_width:
                            # 在光束内：根据距离中心的远近计算亮度
                            intensity = 1.0 - (distance_to_beam / beam_width)
                            # 增强中心亮度
                            intensity = intensity ** 0.7

                            # 混合目标色和亮白色
                            r = int(target_color[1:3], 16)
                            g = int(target_color[3:5], 16)
                            b = int(target_color[5:7], 16)

                            # 添加白色光晕效果
                            r = min(255, int(r + (255 - r) * intensity * 0.5))
                            g = min(255, int(g + (255 - g) * intensity * 0.5))
                            b = min(255, int(b + (255 - b) * intensity * 0.5))

                            current_fill = rgb_to_hex(r, g, b)
                        else:
                            # 不在光束内：关闭
                            current_fill = OFF_COLOR

                    # --- Sub-Mode 8: 🌊 Ripple 波纹扩散 --
                    elif sub_mode == 8:

                        # 区域映射
                        zone_id = idx // 35 if idx < 70 else 2

                        if zone_id == 0:
                            local_idx = idx
                            max_idx = 35

                        elif zone_id == 1:
                            local_idx = idx - 35
                            max_idx = 35

                        else:
                            local_idx = idx - 70
                            max_idx = 30

                        # 波纹中心
                        center_idx = max_idx // 2

                        # 当前节点距离中心距离
                        distance = abs(local_idx - center_idx)

                        # 速度控制
                        speed = rate * 0.3 + 0.2

                        # 波纹传播半径
                        ripple_radius = (t * speed * 10) % max_idx

                        # 波纹宽度
                        ripple_width = 2.5

                        wave_count = 3

                        current_fill = OFF_COLOR

                        for i in range(wave_count):

                            wave_radius = (
                                                  ripple_radius
                                                  - i * 5
                                          ) % max_idx

                            delta = abs(distance - wave_radius)

                            if delta < ripple_width:
                                intensity = (
                                                    1.0 - delta / ripple_width
                                            ) * (1.0 - i * 0.25)

                                r = int(target_color[1:3], 16)
                                g = int(target_color[3:5], 16)
                                b = int(target_color[5:7], 16)

                                r = int(r * intensity)
                                g = int(g * intensity)
                                b = int(b * intensity)

                                current_fill = rgb_to_hex(r, g, b)

                                break

                        if delta < ripple_width:

                            intensity = 1.0 - (delta / ripple_width)

                            intensity = intensity ** 0.7

                            r = int(target_color[1:3], 16)
                            g = int(target_color[3:5], 16)
                            b = int(target_color[5:7], 16)

                            r = int(r * intensity)
                            g = int(g * intensity)
                            b = int(b * intensity)

                            current_fill = rgb_to_hex(r, g, b)
                        else:
                            # 不在光束内：轻微亮度或关闭
                            current_fill = OFF_COLOR

                    else:
                        # 未定义的子模式，使用目标色
                        current_fill = target_color
                # Apply Master Dimmer
                r = int(current_fill[1:3], 16)
                g = int(current_fill[3:5], 16)
                b = int(current_fill[5:7], 16)

                r = int(r * self.master_dimmer)
                g = int(g * self.master_dimmer)
                b = int(b * self.master_dimmer)

                current_fill = rgb_to_hex(r, g, b)
                self.canvas.itemconfig(self.sticks[idx], fill=current_fill)

            self.root.update()
            await asyncio.sleep(0.03)

    def blend_color(self, base_hex, target_hex, ratio):
        r1, g1, b1 = int(base_hex[1:3], 16), int(base_hex[3:5], 16), int(base_hex[5:7], 16)
        r2, g2, b2 = int(target_hex[1:3], 16), int(target_hex[3:5], 16), int(target_hex[5:7], 16)
        return rgb_to_hex(r1 + (r2 - r1) * ratio, g1 + (g2 - g1) * ratio, b1 + (b2 - b1) * ratio)

    async def telemetry_loop(self):
        while True:
            active = random.sample(self.clients, k=5)
            for c in active:
                cid = c._userdata["id"]
                zone = c._userdata["zone"]
                energy = int(abs(math.sin(time.time() + cid)) * 100)
                payload = json.dumps({"client": cid, "zone": zone, "energy": energy})
                c.publish(f"live/show/{zone}/sensor/{cid}", payload, qos=0)
            await asyncio.sleep(1.0)


async def main():
    root = tk.Tk()
    app = EdgeSimulation(root)
    await asyncio.gather(app.run_mqtt_loop(), app.telemetry_loop())


if __name__ == "__main__":
    asyncio.run(main())
