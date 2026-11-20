#!/usr/bin/env python3
"""
Chaos Demo — standalone network chaos simulation.
All chaos logic is inline so output is synchronous and web-visible.
"""
import os
import random
import time
import paho.mqtt.client as mqtt

BROKER = '127.0.0.1'
PORT = 1883
TOPIC = 'live/test/chaos_demo'
ROUNDS = 10

# Demo parameters
MIN_DELAY = 0.1
MAX_DELAY = 2.0
DROP_RATE = 0.2
MAX_RETRY = 3


def chaos_send(client, topic, payload):
    """Inline chaos logic — delay, drop, retry — with synchronous print."""
    retry = 0
    while retry < MAX_RETRY:
        delay = random.uniform(MIN_DELAY, MAX_DELAY)
        time.sleep(delay)
        print(f'  [Delay] {delay:.2f}s', flush=True)

        if random.random() < DROP_RATE:
            print(f'  [Drop sim] retry={retry+1}/{MAX_RETRY}', flush=True)
            retry += 1
            continue

        try:
            info = client.publish(topic, payload, qos=1)
            info.wait_for_publish()
            print(f'  [Sent OK] delay={delay:.2f}s retry={retry+1}', flush=True)
            return True
        except Exception as e:
            print(f'  [Send fail] error={e}', flush=True)
            retry += 1

    print(f'  [Final fail] all {MAX_RETRY} retries exhausted', flush=True)
    return False


def main():
    client = mqtt.Client(client_id='chaos_demo', callback_api_version=mqtt.CallbackAPIVersion.VERSION1)
    client.connect(BROKER, PORT)
    client.loop_start()
    time.sleep(0.3)

    print('=' * 50)
    print('   Network Chaos Simulation')
    print('=' * 50)
    print(f'  Broker:    {BROKER}:{PORT}')
    print(f'  Topic:     {TOPIC}')
    print(f'  Delay:     {MIN_DELAY:.1f} ~ {MAX_DELAY:.1f}s')
    print(f'  Drop rate: {DROP_RATE:.0%}')
    print(f'  Max retry: {MAX_RETRY}')
    print(f'  Rounds:    {ROUNDS}')
    print('-' * 50)

    ok = 0
    fail = 0

    for i in range(1, ROUNDS + 1):
        print(f'>>> Round {i}/{ROUNDS}')
        payload = f'{{"round":{i}}}'
        if chaos_send(client, TOPIC, payload):
            ok += 1
        else:
            fail += 1
        time.sleep(0.2)

    print()
    print('=' * 50)
    print('   Simulation Complete')
    print('=' * 50)
    print(f'  Successful: {ok}/{ROUNDS}')
    print(f'  Failed:     {fail}/{ROUNDS}')
    print(f'  Drop rate configured: {DROP_RATE:.0%}')
    print(f'  Max delay configured: {MAX_DELAY:.1f}s')
    print('-' * 50)
    print(f'  This demonstrates how the system tolerates')
    print(f'  network delay and packet loss via retry.')
    print('=' * 50)

    client.loop_stop()
    client.disconnect()


if __name__ == '__main__':
    main()
