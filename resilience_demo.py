#!/usr/bin/env python3
"""
Resilience Demo -- uses ResilientMQTTClient to demonstrate auto-reconnect.
Outputs JSON state lines to stdout for SSE consumption by the web frontend.
"""
import sys
import json
import time
import os

from client_core_resilience import ResilientMQTTClient

BROKER = '127.0.0.1'
PORT = 1883
TRIGGER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.resilience_trigger')


def emit(event_type: str, **kwargs):
    """Write a JSON state line to stdout for the SSE stream."""
    payload = {'event': event_type, **kwargs}
    print(json.dumps(payload), flush=True)


def main():
    emit('state', state='connecting', message='Creating ResilientMQTTClient...')
    client = ResilientMQTTClient(client_id='resilience_demo', broker=BROKER, port=PORT)

    # Override callbacks to emit state events
    original_on_connect = client.on_connect
    original_on_disconnect = client.on_disconnect

    def on_connect_wrapper(c, userdata, flags, rc):
        emit('state', state='connected', rc=rc, message=f'Connected to {BROKER}:{PORT} (rc={rc})')
        if original_on_connect:
            original_on_connect(c, userdata, flags, rc)

    def on_disconnect_wrapper(c, userdata, rc):
        emit('state', state='disconnected', rc=rc, message=f'Disconnected (rc={rc})')
        if original_on_disconnect:
            original_on_disconnect(c, userdata, rc)

    client.client.on_connect = on_connect_wrapper
    client.client.on_disconnect = on_disconnect_wrapper

    # Connect
    try:
        client.client.connect(BROKER, PORT, keepalive=10)
        client.client.loop_start()
    except Exception as e:
        emit('state', state='error', message=str(e))
        return

    # Monitor trigger file for manual disconnect signal
    tick = 0
    try:
        while True:
            time.sleep(1)
            tick += 1

            # Emit heartbeat with retry info
            emit('heartbeat', tick=tick, retry_delay=client.retry_delay)

            # Check for trigger file
            if os.path.exists(TRIGGER_FILE):
                os.remove(TRIGGER_FILE)
                emit('state', state='force_disconnect', message='Manual disconnect triggered')
                client.client.disconnect()
                # The on_disconnect callback will fire, then ResilientMQTTClient
                # will auto-reconnect via connect_with_retry.

    except KeyboardInterrupt:
        pass
    finally:
        client.client.loop_stop()
        if client.client.is_connected():
            client.client.disconnect()
        emit('state', state='stopped', message='Demo stopped')


if __name__ == '__main__':
    main()
