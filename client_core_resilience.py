# === client_core_resilience.py ===
import paho.mqtt.client as mqtt
import time
import logging

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("ResilientClient")


class ResilientMQTTClient:
    def __init__(self, client_id: str, broker: str, port: int = 1883):
        self.broker = broker
        self.port = port
        self.client = mqtt.Client(
            client_id=client_id,
            callback_api_version=mqtt.CallbackAPIVersion.VERSION1
        )
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect

        self.retry_delay = 2

    def connect_with_retry(self):
        while True:
            try:
                self.client.connect(self.broker, self.port)
                self.retry_delay = 2
                break
            except Exception as e:
                logger.error(f"[RETRY] {e}")
                time.sleep(self.retry_delay)
                self.retry_delay = min(self.retry_delay * 2, 60)

    def on_connect(self, client, userdata, flags, rc):
        logger.warning("[MQTT] Connected")

    def on_disconnect(self, client, userdata, rc):
        logger.error("[MQTT] Disconnected, reconnecting...")
        self.connect_with_retry()
