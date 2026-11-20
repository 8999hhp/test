# network_chaos_interceptor.py
import os
import random
import sys
import threading
import time
import paho.mqtt.client as mqtt

# Fix Unicode emoji crash on Windows GBK consoles
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

# Shared chaos toggle file — web writes/deletes this, all processes read it
CHAOS_TOGGLE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.chaos_enabled')


def _chaos_is_enabled():
    """Check if chaos mode is active. File-based, cross-process."""
    return os.path.exists(CHAOS_TOGGLE_FILE)


class ChaosConfig:
    ENABLED = False
    MIN_DELAY = 0.1
    MAX_DELAY = 2.0
    DROP_RATE = 0.1
    MAX_RETRY = 3

def chaotic_publish(client: mqtt.Client, topic: str, payload: str, qos=1):
    """
    Network chaos layer — simulates delay, drop, and retry.
    Checks .chaos_enabled file so web can toggle chaos for ALL processes.
    """
    if not _chaos_is_enabled():
        try:
            info = client.publish(topic, payload, qos=qos)
            info.wait_for_publish()
            print(f"[Sent OK] topic={topic}")
        except Exception as e:
            print(f"[Send fail] topic={topic} error={e}")
        return

    threading.Thread(
        target=_worker,
        args=(client, topic, payload, qos),
        daemon=True
    ).start()

def _worker(client, topic, payload, qos):
    retry = 0
    while retry < ChaosConfig.MAX_RETRY:
        delay = random.uniform(ChaosConfig.MIN_DELAY, ChaosConfig.MAX_DELAY)
        time.sleep(delay)

        # Simulate random packet loss
        if random.random() < ChaosConfig.DROP_RATE:
            print(f"[Drop sim] topic={topic} retry={retry+1}")
            retry += 1
            continue

        try:
            info = client.publish(topic, payload, qos=qos)
            info.wait_for_publish()  # Wait for PUBACK
            print(f"[Sent OK] topic={topic} delay={delay:.2f}s retry={retry+1}")
            return
        except Exception as e:
            print(f"[Send fail] topic={topic} error={e}")
            retry += 1

    print(f"[Final fail] topic={topic}")