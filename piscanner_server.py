"""
===============================================================
  PiScanner Server — Laptop UI Controller
  Hosts the Web Dashboard and commands the Pi Agent.
===============================================================
"""

import time
import os
import requests
from flask import Flask, render_template, jsonify, request
from flask_socketio import SocketIO

app = Flask(__name__)
app.config['SECRET_KEY'] = 'piscanner-laptop-secret'
socketio = SocketIO(app, cors_allowed_origins="*", ping_timeout=60, ping_interval=25, async_mode='threading')

# ================= CONFIGURATION =================
RASPI_IP = "192.168.1.19"
RASPI_URL = f"http://{RASPI_IP}:5000"
SCAN_DATA_DIR = "scan_data"

# Scan State
is_scanning = False
scan_cancelled = False

@app.route('/')
def index():
    return render_template('index.html', raspi_ip=RASPI_IP)

def run_scan_loop():
    global is_scanning, scan_cancelled
    is_scanning = True
    scan_cancelled = False
    
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    output_dir = os.path.join(SCAN_DATA_DIR, f"scan_{timestamp}")
    os.makedirs(os.path.join(output_dir, "laser_on"), exist_ok=True)
    os.makedirs(os.path.join(output_dir, "laser_off"), exist_ok=True)
    
    # Ambil total steps dari agent untuk kalibrasi yang akurat
    try:
        status_resp = requests.get(f"{RASPI_URL}/api/status", timeout=2).json()
        total_steps_rev = status_resp.get('turntable_steps_per_rev', 9142)
    except:
        total_steps_rev = 9142 # Fallback
        
    steps_per_pos = 18  # 1.4 derajat per langkah
    steps_total = total_steps_rev // steps_per_pos
    
    socketio.emit('scan_status', {'status': 'started', 'message': 'Scan dimulai...', 'total': steps_total})
    
    try:
        for i in range(steps_total):
            if scan_cancelled: break
            
            # 1. Laser ON (Relay OFF) -> Capture
            requests.post(f"{RASPI_URL}/api/relay/off", timeout=2)
            time.sleep(0.3) # Settle time (Cukup 0.3s)
            
            resp_on = requests.get(f"{RASPI_URL}/api/camera/capture", timeout=5)
            if resp_on.status_code == 200:
                with open(os.path.join(output_dir, "laser_on", f"frame_{i:04d}.jpg"), "wb") as f:
                    f.write(resp_on.content)
            
            # 2. Laser OFF (Relay ON) -> Capture
            requests.post(f"{RASPI_URL}/api/relay/on", timeout=2)
            time.sleep(0.3) # Settle time
            
            resp_off = requests.get(f"{RASPI_URL}/api/camera/capture", timeout=5)
            if resp_off.status_code == 200:
                with open(os.path.join(output_dir, "laser_off", f"frame_{i:04d}.jpg"), "wb") as f:
                    f.write(resp_off.content)
            
            # 3. Move Motor
            requests.post(f"{RASPI_URL}/api/motor/move", json={"steps": steps_per_pos}, timeout=2)
            
            socketio.emit('scan_progress', {
                'progress': ((i + 1) / steps_total) * 100,
                'current_step': i + 1,
                'total_steps': steps_total,
                'angle': i
            })
            
        socketio.emit('scan_status', {'status': 'completed', 'message': 'Scan Selesai!'})
    except Exception as e:
        socketio.emit('scan_status', {'status': 'error', 'message': f"Scan Error: {str(e)}"})
    finally:
        is_scanning = False

@app.route('/api/scan/start', methods=['POST'])
def start_scan():
    global is_scanning
    if is_scanning: 
        return jsonify({"success": False, "error": "Scan sudah berjalan"})
    import threading
    threading.Thread(target=run_scan_loop, daemon=True).start()
    return jsonify({"success": True})

@app.route('/api/scan/stop', methods=['POST'])
def stop_scan():
    global scan_cancelled
    scan_cancelled = True
    return jsonify({"success": True})

# Additional API Proxies for Home/Test
@app.route('/api/motor/home', methods=['POST'])
def motor_home():
    try:
        requests.post(f"{RASPI_URL}/api/motor/move", json={"steps": -1000}, timeout=2)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/motor/test', methods=['POST'])
def motor_test():
    try:
        requests.post(f"{RASPI_URL}/api/motor/move", json={"steps": 100}, timeout=2)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/relay/<state>', methods=['POST'])
def control_relay(state):
    try:
        resp = requests.post(f"{RASPI_URL}/api/relay/{state}", timeout=2)
        return jsonify(resp.json())
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/status')
def get_status():
    try:
        # Merging laptop state with Raspi state
        resp = requests.get(f"{RASPI_URL}/api/status", timeout=0.8).json()
        resp['is_scanning'] = is_scanning
        return jsonify(resp)
    except:
        return jsonify({"is_scanning": is_scanning, "camera_active": False, "error": "Connection to Pi lost"})

if __name__ == "__main__":
    if not os.path.exists(SCAN_DATA_DIR): os.makedirs(SCAN_DATA_DIR)
    print(f"[*] PiScanner Server starting on http://localhost:5001")
    socketio.run(app, host='0.0.0.0', port=5001, debug=False)
