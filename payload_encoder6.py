# === payload_encoder4.py ===
def encode_payload(mode: str, color_hex: str, rate: int, sub_mode: int = 0) -> str:
    """
    编码规则: M(1) + Color(6) + Rate/SubMode(2) + End(2) = 11 Bytes
    利用高位比特复用，将 sub_mode 嵌入到 rate 字节中
    sub_mode 范围: 0-15
    """
    mode_map = {"Solid": "1", "Flash": "2", "Fade": "3", "Chaos": "4"}
    m_str = mode_map.get(mode, "1")

    c_str = color_hex.replace("#", "").upper().zfill(6)

    # 如果是 Chaos 模式，将子模式 ID 嵌入到十六进制的高位 (4位)，速率占低位 (4位)
    if mode == "Chaos":
        # sub_mode 范围 0-15，rate 范围 0-15
        combined_rate = (int(sub_mode) << 4) | (int(rate) & 0x0F)
    else:
        combined_rate = int(rate) & 0xFF

    r_str = f"{combined_rate:02X}"
    payload = f"{m_str}{c_str}{r_str}F0"
    return payload[:11]


def decode_payload(payload: str):
    """边缘客户端解码 11 字节报文"""
    if len(payload) != 11:
        return {"mode": "Solid", "color": "#000000", "rate": 0, "sub_mode": 0}

    m_str = payload[0]
    c_str = f"#{payload[1:7]}"
    combined_rate = int(payload[7:9], 16)

    mode_inv = {"1": "Solid", "2": "Flash", "3": "Fade", "4": "Chaos"}
    mode = mode_inv.get(m_str, "Solid")

    if mode == "Chaos":
        sub_mode = (combined_rate >> 4) & 0x0F
        rate = combined_rate & 0x0F
    else:
        sub_mode = 0
        rate = combined_rate

    return {"mode": mode, "color": c_str, "rate": rate, "sub_mode": sub_mode}


def encode_master_dimmer(dim_percent: int) -> str:
    """
    Master Dimmer Payload
    M9 + FFFF + XX + F0
    """
    dim = max(0, min(100, dim_percent))
    return f"9FFFFF{dim:02X}F0"