"""
===============================================================
  PiScanner Server — Laptop UI Controller
  Hosts the Web Dashboard and commands the Pi Agent.
===============================================================
"""

import time
import os
import requests
import threading
import cv2
from flask import Flask, render_template, jsonify, request, Response
from flask_socketio import SocketIO
import core_vision

app = Flask(__name__)
app.config['SECRET_KEY'] = 'piscanner-laptop-secret'
socketio = SocketIO(app, cors_allowed_origins="*", ping_timeout=60, ping_interval=25, async_mode='threading')

# ================= CONFIGURATION =================
# Ubah IP ini ke IP ESP32 Anda nanti
ESP32_IP = "10.130.146.101"
ESP32_URL = f"http://{ESP32_IP}"
SCAN_DATA_DIR = "scan_data"

# Scan State
is_scanning = False
scan_cancelled = False

# Camera State
camera_preview = None
camera_active = False

def start_camera():
    global camera_preview, camera_active
    try:
        # Mencari kamera di beberapa index (USB re-plug dapat mengubah index di Windows)
        cap = None
        for i in [1, 0, 2, 3]:
            cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
            if cap.isOpened():
                print(f"[CAMERA] ✅ Ditemukan di Index {i}")
                break
            cap.release()
            
        if cap is None or not cap.isOpened():
            print("[!] Gagal membuka USB Kamera di Index manapun.")
            return
        
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera_active = True
        print("[CAMERA] ✅ Running on Laptop Server")
        
        while camera_active:
            ret, frame = cap.read()
            if ret:
                camera_preview = frame
            time.sleep(0.03)
            
        cap.release()
    except Exception as e:
        print(f"[!] Camera Error: {e}")

threading.Thread(target=start_camera, daemon=True).start()

def generate_frames():
    global camera_preview
    while True:
        if camera_preview is not None:
            ret, buffer = cv2.imencode('.jpg', camera_preview, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ret:
                frame_bytes = buffer.tobytes()
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        else:
            time.sleep(0.1)

@app.route('/video_feed')
def video_feed():
    return Response(generate_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route('/')
def index():
    return render_template('index.html', raspi_ip=ESP32_IP)

def run_scan_loop(resolution_angle=5.0):
    global is_scanning, scan_cancelled
    is_scanning = True
    scan_cancelled = False
    
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    output_dir = os.path.join(SCAN_DATA_DIR, f"scan_{timestamp}")
    os.makedirs(os.path.join(output_dir, "laser_on"), exist_ok=True)
    os.makedirs(os.path.join(output_dir, "laser_off"), exist_ok=True)
    
    # Ambil total steps dari ESP32 (jika tersedia endpoint status)
    try:
        status_resp = requests.get(f"{ESP32_URL}/api/status", timeout=2).json()
        total_steps_rev = status_resp.get('turntable_steps_per_rev', 9142)
    except:
        total_steps_rev = 9142 # Fallback
        
    # Konversi sudut (derajat) ke jumlah langkah (steps)
    # Misal 360 derajat = 9142 steps, maka 5 derajat = 127 steps
    steps_per_pos = int((resolution_angle / 360.0) * total_steps_rev)
    if steps_per_pos < 1: steps_per_pos = 1
    
    steps_total = total_steps_rev // steps_per_pos
    
    socketio.emit('scan_status', {'status': 'started', 'message': f'Scan dimulai ({resolution_angle}° per frame)...', 'total': steps_total})
    
    start_time = time.time()
    try:
        for i in range(steps_total):
            if scan_cancelled: break
            
            # 1. Laser ON -> Capture Locally
            requests.post(f"{ESP32_URL}/api/laser/on", timeout=2)
            time.sleep(0.4)  # Memberi waktu 400ms agar auto-exposure webcam menangkap garis paling merah
            if camera_preview is not None:
                cv2.imwrite(os.path.join(output_dir, "laser_on", f"frame_{i:04d}.jpg"), camera_preview)
            
            # 2. Laser OFF -> Capture Locally
            requests.post(f"{ESP32_URL}/api/laser/off", timeout=2)
            time.sleep(0.4)  # Memberi waktu auto-exposure meredup kembali
            if camera_preview is not None:
                cv2.imwrite(os.path.join(output_dir, "laser_off", f"frame_{i:04d}.jpg"), camera_preview)
            
            # 3. Move Motor on ESP32
            print(f"[*] Sudut {i}: Memutar stepper {steps_per_pos} steps...")
            try:
                resp = requests.post(f"{ESP32_URL}/api/motor/move", json={"steps": steps_per_pos}, timeout=4)
                print(f"    -> Response: {resp.status_code} {resp.text}")
            except Exception as motor_e:
                print(f"    -> [!] Error menggerakkan motor: {motor_e}")
            
            # Update frontend with correct event name and payload parameters
            time_elapsed_secs = int(time.time() - start_time)
            socketio.emit('scan_update', {
                'progress': ((i + 1) / steps_total) * 100,
                'current_step': i + 1,
                'total_steps': steps_total,
                'angle': i * resolution_angle,
                'points_count': 0, # Points are calculated after reconstruction
                'time_elapsed': time_elapsed_secs
            })
            
        # Emit scan complete with matching fields expected by main.js
        if scan_cancelled:
            socketio.emit('scan_status', {'status': 'cancelled', 'message': 'Scan Dibatalkan!'})
        else:
            duration = int(time.time() - start_time)
            socketio.emit('scan_complete', {
                'status': 'completed',
                'filename': f"scan_{timestamp}.ply",
                'total_points': 0,
                'duration': duration,
                'scan_name': f"scan_{timestamp}"
            })
    except Exception as e:
        socketio.emit('scan_status', {'status': 'error', 'message': f"Scan Error: {str(e)}"})
    finally:
        is_scanning = False

@app.route('/api/scan/start', methods=['POST'])
def start_scan():
    global is_scanning
    if is_scanning: 
        return jsonify({"success": False, "error": "Scan sudah berjalan"})
    
    data = request.json or {}
    
    # Safely get resolution (step_angle), handling None or missing keys
    resolution_val = data.get('step_angle')
    if resolution_val is None:
        resolution = 5.0
    else:
        try:
            resolution = float(resolution_val)
        except ValueError:
            resolution = 5.0
            
    import threading
    threading.Thread(target=run_scan_loop, args=(resolution,), daemon=True).start()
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
        url = f"{ESP32_URL}/api/motor/move"
        resp = requests.post(url, json={"steps": -1000}, timeout=2)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/motor/test', methods=['POST'])
def motor_test():
    try:
        url = f"{ESP32_URL}/api/motor/move"
        resp = requests.post(url, json={"steps": 100}, timeout=2)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/control', methods=['POST'])
def manual_control():
    try:
        data = request.json or {}
        action = data.get('action')
        
        # Calculate steps for ESP32
        steps = 0
        if action == 'home':
            steps = -1000
        elif action == 'left':
            steps = -int(data.get('steps', 20))
        elif action == 'right':
            steps = int(data.get('steps', 20))
            
        if steps != 0:
            resp = requests.post(f"{ESP32_URL}/api/motor/move", json={"steps": steps}, timeout=3)
            return jsonify(resp.json())
        else:
            return jsonify({"success": True})  # If no action, just return success
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/laser/<state>', methods=['POST'])
def control_laser(state):
    try:
        resp = requests.post(f"{ESP32_URL}/api/laser/{state}", timeout=2)
        return jsonify(resp.json())
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/calibrate/<step>', methods=['POST'])
def run_calibration(step):
    try:
        if step == 'intrinsic':
            res = core_vision.calibrate_camera(os.path.join(SCAN_DATA_DIR, "calibration", "intrinsic"))
        elif step == 'laser_plane':
            res = core_vision.calibrate_laser_plane(os.path.join(SCAN_DATA_DIR, "calibration", "laser_plane"))
        elif step == 'turntable':
            res = core_vision.calibrate_turntable(os.path.join(SCAN_DATA_DIR, "calibration", "turntable"))
        else:
            return jsonify({"success": False, "error": "Unknown calibration step"})
            
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/scan/reconstruct', methods=['POST'])
def api_reconstruct():
    try:
        data = request.json or {}
        scan_folder = data.get('folder_name', None)
        
        if not scan_folder:
            # Cari folder scan terbaru
            scans = sorted([d for d in os.listdir(SCAN_DATA_DIR) if d.startswith("scan_")])
            if not scans: 
                return jsonify({"success": False, "error": "Tidak ada data scan ditemukan"})
            scan_folder = scans[-1]
            
        full_dir = os.path.join(SCAN_DATA_DIR, scan_folder)
        on_dir = os.path.join(full_dir, "laser_on")
        off_dir = os.path.join(full_dir, "laser_off")
        ply_path = os.path.join(full_dir, "scan_result.ply")
        
        res = core_vision.reconstruct_3d(on_dir, off_dir, output_ply=ply_path)
        return jsonify(res)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/status')
def get_status():
    try:
        # Check if ESP32 is online
        resp = requests.get(f"{ESP32_URL}/api/status", timeout=0.8).json()
        resp['is_scanning'] = is_scanning
        resp['camera_active'] = camera_active
        return jsonify(resp)
    except:
        return jsonify({
            "is_scanning": is_scanning, 
            "camera_active": camera_active, 
            "error": "Connection to ESP32 lost"
        })

@socketio.on('request_point_cloud')
def handle_request_point_cloud(data):
    scan_name = data.get('scan_name')
    if not scan_name: return
    
    ply_path = os.path.join(SCAN_DATA_DIR, scan_name, 'scan_result.ply')
    if not os.path.exists(ply_path):
        socketio.emit('scan_error', {'message': 'Point cloud file not found. Have you reconstructed it?'})
        return
        
    points = []
    try:
        with open(ply_path, 'r') as f:
            lines = f.readlines()
            in_vertex = False
            for line in lines:
                if line.startswith('end_header'):
                    in_vertex = True
                    continue
                if in_vertex:
                    parts = line.strip().split()
                    if len(parts) >= 3:
                        points.append([float(parts[0]), float(parts[1]), float(parts[2])])
    except Exception as e:
        print(f"Error reading ply: {e}")
        return
        
    socketio.emit('pointcloud_data', {'points': points})


if __name__ == "__main__":
    if not os.path.exists(SCAN_DATA_DIR): os.makedirs(SCAN_DATA_DIR)
    print(f"[*] PiScanner Server starting on http://localhost:5000")
    socketio.run(app, host='0.0.0.0', port=5000, debug=False)
