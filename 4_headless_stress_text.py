#!/usr/bin/env python3
"""
MQTT Stress Test - Fixed Version
修复了语法错误和环境变量读取问题
"""

import os
import asyncio
import sys

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import time

from aiomqtt import Client, MqttError

BROKER_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC = os.getenv("MQTT_TOPIC", "stress/test")
PAYLOAD = b"0123456789A"  # 11 字节
assert len(PAYLOAD) == 11, f"PAYLOAD must be 11 bytes, got {len(PAYLOAD)}"

NUM_WORKERS = int(os.getenv("MQTT_WORKERS", "5"))
DURATION = int(os.getenv("MQTT_DURATION", "30"))
QOS = int(os.getenv("MQTT_QOS", "0"))

USERNAME = os.getenv("MQTT_USERNAME", "admin")
PASSWORD = os.getenv("MQTT_PASSWORD", "12345678")

# ── 全局计数器 ───────────────────────────────────────────────────────
_lock: asyncio.Lock
_start_ts: float
_pub_count = 0


async def publisher(worker_id: int) -> None:
    global _pub_count

    client_kwargs = {
        "hostname": BROKER_HOST,
        "port": BROKER_PORT,
        "identifier": f"stressor-{worker_id}",
        "keepalive": 60,
    }

    if USERNAME:
        client_kwargs["username"] = USERNAME
    if PASSWORD:
        client_kwargs["password"] = PASSWORD

    deadline = _start_ts + DURATION

    try:
        async with Client(**client_kwargs) as client:
            while True:
                if time.monotonic() >= deadline:
                    return

                try:
                    await client.publish(TOPIC, PAYLOAD, qos=QOS)
                    async with _lock:
                        _pub_count += 1
                    await asyncio.sleep(0)
                except MqttError as e:
                    await asyncio.sleep(0.01)
                except Exception:
                    await asyncio.sleep(0.01)

    except (MqttError, ConnectionError, OSError) as e:
        print(f"[worker-{worker_id}] False: {e}", file=sys.stderr)


async def reporter() -> None:
    last_count = 0
    last_ts = _start_ts

    while True:
        await asyncio.sleep(1)
        now = time.monotonic()
        async with _lock:
            cur = _pub_count

        elapsed_total = now - _start_ts
        instant_rate = (cur - last_count) / max(now - last_ts, 0.001)
        avg_rate = cur / max(elapsed_total, 0.001)

        print(
            f"[{elapsed_total:6.1f}s] "
            f"Total: {cur:>10d}  "
            f"Instant Rate: {instant_rate:>10.1f} msg/s  "
            f"Average Rate: {avg_rate:>10.1f} msg/s"
        )
        last_count = cur
        last_ts = now


async def main() -> None:
    global _lock, _start_ts
    _lock = asyncio.Lock()
    _start_ts = time.monotonic()

    print("=" * 55)
    print("  MQTT Stress Test — 11-Byte Injection")
    print("=" * 55)
    print(f"  Broker:   {BROKER_HOST}:{BROKER_PORT}")
    print(f"  Topic:    {TOPIC}")
    print(f"  Payload:  {len(PAYLOAD)} Byte ({PAYLOAD!r})")
    print(f"  QoS:      {QOS}")
    print(f"  Workers:  {NUM_WORKERS}")
    print(f"  Duration: {DURATION} s")
    print(f"  Username: {USERNAME}")
    print("-" * 55)

    workers = [asyncio.create_task(publisher(i)) for i in range(NUM_WORKERS)]
    stats_task = asyncio.create_task(reporter())

    await asyncio.sleep(DURATION + 0.5)

    stats_task.cancel()
    for t in workers:
        t.cancel()
    await asyncio.gather(stats_task, *workers, return_exceptions=True)

    # ── 最终报告 ──────────────────────────────────────────────────
    elapsed = time.monotonic() - _start_ts
    print("-" * 55)
    print(f"  Total Published:  {_pub_count}")
    print(f"  Total Duration:   {elapsed:.2f} s")
    print(f"  Average Rate:     {_pub_count / max(elapsed, 0.001):.1f} msg/s")
    print(f"  Avg Throughput:   {_pub_count * 11 / max(elapsed, 0.001) / 1024:.1f} KiB/s")
    print("=" * 55)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nError。")