"""
Glowstick Control Center - Unified Web Backend
Flask + SSE + MQTT process management
"""
import random
import subprocess
import os
import sys
import time
import json
import queue
import threading
from datetime import datetime
import atexit

from flask import Flask, jsonify, request, Response

# ── App Setup ──────────────────────────────────────────────────
app = Flask(__name__)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VENV_PYTHON = os.path.join(BASE_DIR, '.venv', 'Scripts', 'python.exe')
MOSQUITTO_EXE = r'D:\DMyCX\anaconda\envs\mqtt_env\Library\sbin\mosquitto.exe'

# ── Component Registry ─────────────────────────────────────────
COMPONENTS = {
    'mosquitto': {
        'name': 'Mosquitto Broker',
        'desc': 'MQTT message broker',
        'cmd': f'"{MOSQUITTO_EXE}" -c mosquitto.conf',
        'port': 1883,
        'color': '#22c55e',
        'capture_stdout': True
    },
    'virtual_client': {
        'name': 'Virtual Clients',
        'desc': '100 concurrent edge nodes',
        'cmd': 'python virtual_client_node6.py',
        'port': None,
        'color': '#3b82f6',
        'capture_stdout': False
    },
    'dj_panel': {
        'name': 'DJ Control Panel',
        'desc': 'Primary console (UI10)',
        'cmd': 'python dj_dashboard_ui11.py',
        'port': None,
        'color': '#f59e0b',
        'capture_stdout': False
    }
}

# ── Process Manager ────────────────────────────────────────────
processes: dict[str, subprocess.Popen] = {}
_process_lock = threading.Lock()

# ── SSE Log System ─────────────────────────────────────────────
_log_queue: queue.Queue = queue.Queue()
_log_listeners: list[queue.Queue] = []
_log_listeners_lock = threading.Lock()
_log_history: list[dict] = []
MAX_LOG_HISTORY = 500


def _broadcast_log(component_id: str, message: str, level: str = 'info'):
    entry = {
        'time': datetime.now().strftime('%H:%M:%S'),
        'component': component_id,
        'message': message,
        'level': level
    }
    _log_history.append(entry)
    if len(_log_history) > MAX_LOG_HISTORY:
        _log_history.pop(0)

    payload = f"data: {json.dumps(entry)}\n\n"
    dead = []
    with _log_listeners_lock:
        for q in _log_listeners:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _log_listeners.remove(q)


def log_from_subprocess(component_id: str, proc: subprocess.Popen):
    try:
        for raw in proc.stdout:
            line = raw.strip()
            if line:
                _broadcast_log(component_id, line, level='output')
    except Exception as e:
        _broadcast_log(component_id, f'Log reader error: {e}', 'error')


def _component_state(comp_id: str) -> dict:
    with _process_lock:
        if comp_id in processes:
            proc = processes[comp_id]
            running = proc.poll() is None
            return {'running': running, 'pid': proc.pid if running else None}
    # For mosquitto, check if an external broker is already on port 1883
    if comp_id == 'mosquitto':
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        try:
            s.connect(('127.0.0.1', 1883))
            s.close()
            return {'running': True, 'pid': 'service'}
        except Exception:
            pass
    return {'running': False, 'pid': None}


def _start_one(comp_id: str) -> bool:
    config = COMPONENTS[comp_id]
    with _process_lock:
        if comp_id in processes and processes[comp_id].poll() is None:
            _broadcast_log(comp_id, 'Already running', 'warning')
            return False
    # For mosquitto: if already running as service, don't try to launch another
    if comp_id == 'mosquitto':
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        try:
            s.connect(('127.0.0.1', 1883))
            s.close()
            _broadcast_log(comp_id, 'Broker already running (Windows service)', 'info')
            return False
        except Exception:
            pass
    try:
        cmd = config['cmd']
        capture = config.get('capture_stdout', True)
        stdout_target = subprocess.PIPE if capture else subprocess.DEVNULL

        # Build args list — avoid shell=True + cmd.exe overhead on Windows
        if cmd.startswith('python '):
            script = cmd.split(' ', 1)[1]  # e.g. 'virtual_client_node6.py'
            args = [VENV_PYTHON, script]
        elif comp_id == 'mosquitto':
            args = [MOSQUITTO_EXE, '-c', 'mosquitto.conf']
        else:
            args = cmd  # fallback

        proc = subprocess.Popen(
            args, shell=False,
            stdout=stdout_target, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', cwd=BASE_DIR
        )
        with _process_lock:
            processes[comp_id] = proc
        _broadcast_log(comp_id, f'Started (PID: {proc.pid})', 'success')
        if capture:
            threading.Thread(target=log_from_subprocess, args=(comp_id, proc), daemon=True).start()
        return True
    except Exception as e:
        _broadcast_log(comp_id, f'Start failed: {e}', 'error')
        return False


def _stop_one(comp_id: str) -> bool:
    with _process_lock:
        if comp_id not in processes:
            _broadcast_log(comp_id, 'Not running', 'warning')
            return False
        proc = processes.pop(comp_id)
    try:
        if sys.platform == 'win32':
            subprocess.run(f'taskkill /F /T /PID {proc.pid}', shell=True, capture_output=True)
        else:
            proc.terminate()
            proc.wait(timeout=5)
        _broadcast_log(comp_id, 'Stopped', 'info')
        return True
    except Exception as e:
        _broadcast_log(comp_id, f'Stop failed: {e}', 'error')
        return False


def _cleanup_processes():
    with _process_lock:
        for comp_id, proc in list(processes.items()):
            if proc.poll() is None:
                try:
                    if sys.platform == 'win32':
                        subprocess.run(f'taskkill /F /T /PID {proc.pid}', shell=True, capture_output=True)
                    else:
                        proc.terminate()
                        proc.wait(timeout=3)
                except Exception:
                    pass


atexit.register(_cleanup_processes)


# ── API: Status & Lifecycle ─────────────────────────────────────

@app.route('/api/status')
def api_status():
    result = {}
    for comp_id, config in COMPONENTS.items():
        state = _component_state(comp_id)
        result[comp_id] = {
            **state,
            'name': config['name'],
            'desc': config['desc'],
            'color': config['color']
        }
    return jsonify(result)


@app.route('/api/start/<comp_id>', methods=['POST'])
def api_start(comp_id):
    if comp_id not in COMPONENTS:
        return jsonify({'success': False, 'message': 'Unknown component'}), 404
    ok = _start_one(comp_id)
    return jsonify({'success': ok, 'message': 'Started' if ok else 'Failed'})


@app.route('/api/stop/<comp_id>', methods=['POST'])
def api_stop(comp_id):
    if comp_id not in COMPONENTS:
        return jsonify({'success': False, 'message': 'Unknown component'}), 404
    ok = _stop_one(comp_id)
    return jsonify({'success': ok, 'message': 'Stopped' if ok else 'Failed'})


@app.route('/api/start_all', methods=['POST'])
def api_start_all():
    for comp_id in COMPONENTS:
        _start_one(comp_id)
        time.sleep(1)
    return jsonify({'success': True})


@app.route('/api/stop_all', methods=['POST'])
def api_stop_all():
    for comp_id in COMPONENTS:
        _stop_one(comp_id)
    return jsonify({'success': True})


# ── API: Logs ───────────────────────────────────────────────────

@app.route('/api/logs/stream')
def api_logs_stream():
    def generate():
        q: queue.Queue = queue.Queue(maxsize=256)
        with _log_listeners_lock:
            _log_listeners.append(q)
        try:
            for entry in _log_history[-200:]:
                yield f"data: {json.dumps(entry)}\n\n"
            while True:
                try:
                    payload = q.get(timeout=15)
                    yield payload
                except queue.Empty:
                    yield ": keepalive\n\n"
        except GeneratorExit:
            pass
        finally:
            with _log_listeners_lock:
                if q in _log_listeners:
                    _log_listeners.remove(q)
    return Response(generate(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.route('/api/logs/<comp_id>')
def api_logs_history(comp_id):
    if comp_id == 'all':
        return jsonify({'logs': _log_history[-200:]})
    filtered = [e for e in _log_history if e['component'] == comp_id]
    return jsonify({'logs': filtered[-100:]})


# ── API: Chaos Test ─────────────────────────────────────────────
_chaos_proc: subprocess.Popen | None = None


@app.route('/api/chaos/run', methods=['POST'])
def api_chaos_run():
    global _chaos_proc
    if _chaos_proc and _chaos_proc.poll() is None:
        _broadcast_log('chaos', 'Simulation already running', 'warning')
        return jsonify({'success': False, 'message': 'Already running'})
    _broadcast_log('chaos', 'Starting chaos simulation...', 'info')
    try:
        args = [VENV_PYTHON, 'chaos_demo.py']
        _chaos_proc = subprocess.Popen(
            args, shell=False,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', cwd=BASE_DIR
        )
        threading.Thread(target=log_from_subprocess, args=('chaos', _chaos_proc), daemon=True).start()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

# ── API: Stress Test ────────────────────────────────────────────
_stress_proc: subprocess.Popen | None = None


@app.route('/api/stress/run', methods=['POST'])
def api_stress_run():
    global _stress_proc
    if _stress_proc and _stress_proc.poll() is None:
        return jsonify({'success': False, 'message': 'Already running'})
    data = request.json
    env = os.environ.copy()
    env['MQTT_WORKERS'] = str(data.get('workers', 5))
    env['MQTT_DURATION'] = str(data.get('duration', 30))
    env['MQTT_QOS'] = str(data.get('qos', 0))
    env['MQTT_TOPIC'] = data.get('topic', 'stress/test')

    _broadcast_log('stress', f'Starting: {env["MQTT_WORKERS"]} workers x {env["MQTT_DURATION"]}s QoS={env["MQTT_QOS"]}', 'info')
    try:
        _stress_proc = subprocess.Popen(
            [sys.executable, '4_headless_stress_text.py'],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', cwd=BASE_DIR
        )
        threading.Thread(target=log_from_subprocess, args=('stress', _stress_proc), daemon=True).start()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/stress/stop', methods=['POST'])
def api_stress_stop():
    global _stress_proc
    if _stress_proc and _stress_proc.poll() is None:
        if sys.platform == 'win32':
            subprocess.run(f'taskkill /F /T /PID {_stress_proc.pid}', shell=True, capture_output=True)
        else:
            _stress_proc.terminate()
        _broadcast_log('stress', 'Stopped by user', 'info')
    return jsonify({'success': True})


# ── API: Unit Tests ─────────────────────────────────────────────
_unit_proc: subprocess.Popen | None = None


@app.route('/api/unittest/run', methods=['POST'])
def api_unittest_run():
    global _unit_proc
    data = request.json

    cmd = [sys.executable, '-m', 'unittest', 'mqtt_stress_test.py', '-v']
    _broadcast_log('unittest', 'Running: all suites', 'info')
    try:
        _unit_proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', cwd=BASE_DIR
        )
        threading.Thread(target=log_from_subprocess, args=('unittest', _unit_proc), daemon=True).start()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


# ── API: Resilience Demo ────────────────────────────────────────
_resilience_proc: subprocess.Popen | None = None


def _kill_resilience():
    global _resilience_proc
    if _resilience_proc and _resilience_proc.poll() is None:
        if sys.platform == 'win32':
            subprocess.run(f'taskkill /F /T /PID {_resilience_proc.pid}', shell=True, capture_output=True)
        else:
            _resilience_proc.terminate()
            try:
                _resilience_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                _resilience_proc.kill()
        _broadcast_log('resilience', 'Previous demo stopped', 'info')
    _resilience_proc = None


@app.route('/api/resilience/run', methods=['POST'])
def api_resilience_run():
    global _resilience_proc
    with _process_lock:
        _kill_resilience()
        _broadcast_log('resilience', 'Starting resilience demo', 'info')
        try:
            proc = subprocess.Popen(
                [sys.executable, 'resilience_demo.py'],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding='utf-8', errors='replace', cwd=BASE_DIR
            )
            _resilience_proc = proc
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)}), 500
    threading.Thread(target=log_from_subprocess, args=('resilience', _resilience_proc), daemon=True).start()
    return jsonify({'success': True})


@app.route('/api/resilience/stop', methods=['POST'])
def api_resilience_stop():
    with _process_lock:
        _kill_resilience()
    return jsonify({'success': True})


@app.route('/api/resilience/trigger', methods=['POST'])
def api_resilience_trigger():
    trigger_path = os.path.join(BASE_DIR, '.resilience_trigger')
    with open(trigger_path, 'w') as f:
        f.write('disconnect')
    _broadcast_log('resilience', 'Trigger signal sent', 'info')
    return jsonify({'success': True})


# ── API: Presets ────────────────────────────────────────────────
SCENE_DIR = os.path.join(BASE_DIR, 'scene_cues')


@app.route('/api/presets/list')
def api_presets_list():
    presets = []
    if os.path.isdir(SCENE_DIR):
        for fname in sorted(os.listdir(SCENE_DIR)):
            if fname.endswith('.json'):
                fpath = os.path.join(SCENE_DIR, fname)
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    zones = data.get('zone_states', {})
                    first = next(iter(zones.values()), {})
                    presets.append({
                        'filename': fname,
                        'name': data.get('name', fname.replace('.json', '')),
                        'mode': first.get('mode', 'Solid'),
                        'rate': first.get('rate', 0),
                        'color': first.get('color', '#000000'),
                        'zones': zones
                    })
                except Exception:
                    presets.append({'filename': fname, 'name': fname, 'mode': '?', 'rate': 0,
                                    'color': '#000000', 'zones': {}})
    return jsonify({'presets': presets})


@app.route('/api/presets/save', methods=['POST'])
def api_presets_save():
    data = request.json
    # Use explicit filename if provided, else derive from name
    fname = data.get('filename', '')
    if not fname:
        name = data.get('name', 'untitled').replace('.json', '')
        name = name.replace('\\', '').replace('/', '')
        fname = f'{name}.json'
    fpath = os.path.join(SCENE_DIR, fname)
    if os.path.realpath(fpath) != os.path.realpath(os.path.join(SCENE_DIR, os.path.basename(fname))):
        return jsonify({'success': False, 'message': 'Invalid filename'}), 400
    os.makedirs(SCENE_DIR, exist_ok=True)

    payload = {
        'zone_states': data.get('zones', {}),
        'current_sub_mode': data.get('current_sub_mode', 0),
        'rate': data.get('rate', 8),
        'secondary_color': data.get('secondary_color', '#0000FF')
    }
    with open(fpath, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2)
    _broadcast_log('presets', f'Saved: {fname}', 'success')
    return jsonify({'success': True, 'filename': fname})


@app.route('/api/presets/load', methods=['POST'])
def api_presets_load():
    import paho.mqtt.client as mqtt
    from payload_encoder6 import encode_payload

    data = request.json
    fname = data.get('filename', '')
    fpath = os.path.join(SCENE_DIR, fname)
    if os.path.realpath(fpath) != os.path.realpath(os.path.join(SCENE_DIR, os.path.basename(fname))):
        return jsonify({'success': False, 'message': 'Invalid filename'}), 400
    if not os.path.isfile(fpath):
        return jsonify({'success': False, 'message': 'Preset not found'}), 404

    with open(fpath, 'r', encoding='utf-8') as f:
        preset = json.load(f)

    client = mqtt.Client(client_id='web_preset_loader')
    try:
        client.connect('127.0.0.1', 1883, 60)
        client.loop_start()
        time.sleep(0.2)
        for zone, params in preset.get('zone_states', {}).items():
            mode = params.get('mode', 'Solid')
            color = params.get('color', '#000000')
            rate = params.get('rate', 0)
            sub_mode = params.get('sub_mode', 0)
            payload = encode_payload(mode, color, rate, sub_mode)
            client.publish(f'live/show/{zone}/control', payload, qos=0)
            _broadcast_log('presets', f'Published to {zone}: mode={mode} color={color} rate={rate}', 'success')
        client.loop_stop()
        client.disconnect()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/presets/<fname>', methods=['DELETE'])
def api_presets_delete(fname):
    fpath = os.path.join(SCENE_DIR, fname)
    if os.path.realpath(fpath) != os.path.realpath(os.path.join(SCENE_DIR, os.path.basename(fname))):
        return jsonify({'success': False, 'message': 'Invalid filename'}), 400
    if os.path.isfile(fpath):
        os.remove(fpath)
        _broadcast_log('presets', f'Deleted: {fname}', 'info')
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Not found'}), 404


# ── Frontend Serving ────────────────────────────────────────────

@app.route('/')
def index():
    html_path = os.path.join(BASE_DIR, 'control_center2.html')
    if os.path.isfile(html_path):
        with open(html_path, 'r', encoding='utf-8') as f:
            return f.read()
    return '''<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><title>Control Center</title></head>
<body style="background:#0b0f19;color:#e2e8f0;font-family:sans-serif;padding:40px;">
<h1>Glowstick Control Center</h1>
<p>Backend is running. Place <code>control_center2.html</code> in the project root.</p>
</body></html>'''


if __name__ == '__main__':
    print('[Control Center] Starting on http://localhost:5000')
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
