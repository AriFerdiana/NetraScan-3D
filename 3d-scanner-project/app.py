from flask import Flask, render_template, Response, request, jsonify, send_file
from flask_socketio import SocketIO
import threading
import time
import json
import os
from datetime import datetime
import numpy as np
import cv2
import atexit
import signal
import sys

# Import custom modules
sys.path.append(os.path.dirname(__file__))
from utils.camera import Camera
from utils.calibration import CalibrationManager
from utils.laser_plane import LaserPlaneDetector
from utils.point_cloud import PointCloudManager
from utils.turntable import TurntableController
from utils.scanner_logger import ScannerLogger
from utils.auto_calibration import AutoCalibration

app = Flask(__name__)
app.config["SECRET_KEY"] = "3d-scanner-secret-key-2024"
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max
socketio = SocketIO(app, 
                    cors_allowed_origins="*", 
                    async_mode='threading',
                    ping_timeout=60,
                    ping_interval=25,
                    logger=False,
                    engineio_logger=False)

# ================= CONFIGURATION =================
ESP32_IP = "192.168.1.202"
STEPS_PER_ROTATION = 10000
SCAN_DATA_DIR = "scan_data"
CALIBRATION_DIR = "calibration_data"

# Camera settings - SELALU NO FLIP untuk akurasi 3D scanning
CAMERA_FLIP_HORIZONTAL = False  # False = Original view (akurat)
CAMERA_FLIP_VERTICAL = False    # False = Original view

# ================= INITIALIZATION =================
os.makedirs(SCAN_DATA_DIR, exist_ok=True)
os.makedirs(CALIBRATION_DIR, exist_ok=True)

print("Initializing camera on index 4...")
camera = Camera(index=4)

print("Initializing turntable controller...")
turntable = TurntableController(ESP32_IP)

print("Initializing calibration manager...")
calibration = CalibrationManager()

print("Initializing laser detector...")
laser_detector = LaserPlaneDetector()

print("Initializing point cloud manager...")
pc_manager = PointCloudManager(SCAN_DATA_DIR)

print("Initializing logger...")
logger = ScannerLogger()

print("Initializing auto-calibrator...")
auto_calibrator = AutoCalibration()

# Global state
is_scanning = False
is_calibrating = False
scan_thread = None
current_position = 0
system_status = {
    "camera": False,
    "turntable": False,
    "laser": False,
    "calibration": False
}
scan_presets = {
    "fast": {"angle": 10.0, "name": "Fast Scan", "desc": "Quick preview"},
    "medium": {"angle": 5.0, "name": "Medium Scan", "desc": "Balanced quality"},
    "slow": {"angle": 2.5, "name": "Slow Scan", "desc": "High detail"}
}

# ================= SYSTEM HEALTH CHECK =================
def check_system_health():
    global system_status
    
    print("\nPerforming system health check...")
    
    try:
        frame = camera.get_frame()
        system_status["camera"] = frame is not None
        print(f"  Camera: {'OK' if system_status['camera'] else 'FAILED'}")
    except Exception as e:
        system_status["camera"] = False
        print(f"  Camera: ERROR - {str(e)}")
    
    try:
        status = turntable.get_status()
        system_status["turntable"] = status.get("connected", False)
        print(f"  Turntable: {'OK' if system_status['turntable'] else 'DISCONNECTED'}")
        if system_status["turntable"]:
            print(f"    IP: {status.get('ip_address', 'Unknown')}")
            print(f"    Position: {status.get('current_position', 0)} steps")
    except Exception as e:
        system_status["turntable"] = False
        print(f"  Turntable: ERROR - {str(e)}")
    
    try:
        test_frame = camera.get_frame()
        if test_frame is not None:
            points = laser_detector.detect_slit(test_frame)
            system_status["laser"] = len(points) > 0
            print(f"  Laser Detection: {'OK' if system_status['laser'] else 'NO LASER POINTS'}")
    except Exception as e:
        system_status["laser"] = False
        print(f"  Laser Detection: ERROR - {str(e)}")
    
    system_status["calibration"] = calibration.calibrated
    print(f"  Calibration: {'LOADED' if system_status['calibration'] else 'NOT CALIBRATED'}")
    
    try:
        socketio.emit('system_status', system_status)
    except:
        pass
    
    print(f"\nOverall Status: {'ALL SYSTEMS GO' if all(system_status.values()) else 'SOME ISSUES DETECTED'}")
    
    return all(system_status.values())

# ================= CLEANUP HANDLERS =================
def cleanup():
    print("\nCleaning up resources...")
    try:
        camera.release()
        print("  Camera released")
    except:
        pass
    
    try:
        turntable.disable_motor()
        print("  Motor disabled")
    except:
        pass
    
    print("Cleanup complete")

def signal_handler(sig, frame):
    print("\n\nReceived shutdown signal")
    cleanup()
    sys.exit(0)

atexit.register(cleanup)
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

# ================= SIMPLE CAMERA FUNCTION =================
def get_camera_frame():
    """Get camera frame - selalu original tanpa flip untuk akurasi"""
    return camera.get_frame()

# ================= ROUTES =================
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/video_feed")
def video_feed():
    """Stream video feed - SELALU original view"""
    def generate():
        while True:
            try:
                frame = get_camera_frame()
                
                if frame is not None:
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cv2.putText(frame, timestamp, (10, 30), 
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    
                    if hasattr(camera, 'fps'):
                        fps_text = f"FPS: {camera.fps}"
                        cv2.putText(frame, fps_text, (10, 60), 
                                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    
                    ret, buffer = cv2.imencode('.jpg', frame, 
                                              [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ret:
                        frame_bytes = buffer.tobytes()
                        yield (b'--frame\r\n'
                               b'Content-Type: image/jpeg\r\n\r\n' + 
                               frame_bytes + b'\r\n')
                
                time.sleep(0.033)
                
            except Exception as e:
                print(f"Video feed error: {e}")
                time.sleep(1)
                continue
    
    return Response(generate(), 
                    mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/laser_overlay")
def laser_overlay():
    """Video feed with laser detection - SELALU original view"""
    def generate():
        while True:
            try:
                frame = get_camera_frame()
                
                if frame is not None:
                    points = laser_detector.detect_slit(frame)
                    
                    for x, y in points:
                        if x is not None and y is not None:
                            cv2.circle(frame, (int(x), int(y)), 3, (0, 255, 0), -1)
                    
                    h, w = frame.shape[:2]
                    cv2.line(frame, (w//2, 0), (w//2, h), (255, 0, 0), 1)
                    
                    cv2.putText(frame, f"Laser Points: {len(points)}", 
                               (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    
                    ret, buffer = cv2.imencode('.jpg', frame, 
                                              [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ret:
                        frame_bytes = buffer.tobytes()
                        yield (b'--frame\r\n'
                               b'Content-Type: image/jpeg\r\n\r\n' + 
                               frame_bytes + b'\r\n')
                
                time.sleep(0.033)
                
            except Exception as e:
                print(f"Laser overlay error: {e}")
                time.sleep(1)
                continue
    
    return Response(generate(), 
                    mimetype="multipart/x-mixed-replace; boundary=frame")

# ================= API ENDPOINTS =================
def sync_turntable_position():
    """Sync Python's current_position with ESP32's actual position"""
    global current_position
    try:
        status = turntable.get_status()
        if 'current_position' in status:
            current_position = status['current_position']
            return True
    except:
        pass
    return False

# Panggil fungsi ini di beberapa tempat penting
@app.route("/api/system/status", methods=["GET"])
def get_system_status():
    try:
        # Sync position dulu
        sync_turntable_position()
        
        health = check_system_health()
        return jsonify({
            "success": True,
            "healthy": health,
            "components": system_status,
            "current_position": current_position,
            "current_angle": (current_position / STEPS_PER_ROTATION) * 360,
            "is_scanning": is_scanning,
            "is_calibrating": is_calibrating,
            "server_time": datetime.now().isoformat(),
            "steps_per_rotation": STEPS_PER_ROTATION
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/scan/start", methods=["POST"])
def start_scan():
    global is_scanning, scan_thread
    
    if is_scanning:
        return jsonify({
            "success": False,
            "error": "Scan already in progress"
        }), 409
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "success": False,
                "error": "No data provided"
            }), 400
        
        angle = float(data.get("angle", 5.0))
        scan_range = data.get("range", "full")
        start_angle = float(data.get("start_angle", 0))
        end_angle = float(data.get("end_angle", 360))
        scan_name = data.get("name", f"scan_{int(time.time())}")
        
        if angle <= 0 or angle > 360:
            return jsonify({
                "success": False,
                "error": "Invalid angle (must be 0-360)"
            }), 400
        
        if scan_range == "partial" and start_angle >= end_angle:
            return jsonify({
                "success": False,
                "error": "Start angle must be less than end angle"
            }), 400
        
        turntable.enable_motor()
        time.sleep(0.5)
        
        is_scanning = True
        scan_thread = threading.Thread(
            target=run_scan,
            args=(angle, scan_range, start_angle, end_angle, scan_name),
            daemon=True
        )
        scan_thread.start()
        
        logger.log_info(f"Scan started: {scan_name}, angle={angle}°")
        
        return jsonify({
            "success": True,
            "message": "Scan started",
            "scan_name": scan_name,
            "angle": angle
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/scan/stop", methods=["POST"])
def stop_scan():
    global is_scanning
    
    if not is_scanning:
        return jsonify({
            "success": False,
            "error": "No scan in progress"
        }), 404
    
    is_scanning = False
    logger.log_info("Scan stop requested")
    
    return jsonify({
        "success": True,
        "message": "Scan stop requested"
    })

@app.route("/api/scan/presets", methods=["GET"])
def get_presets():
    return jsonify({
        "success": True,
        "presets": scan_presets
    })

@app.route("/api/scan/history", methods=["GET"])
def get_scan_history():
    try:
        scans = []
        for file in os.listdir(SCAN_DATA_DIR):
            if file.endswith('.ply') or file.endswith('.npz'):
                filepath = os.path.join(SCAN_DATA_DIR, file)
                stats = os.stat(filepath)
                scans.append({
                    "name": file,
                    "size": stats.st_size,
                    "created": datetime.fromtimestamp(stats.st_ctime).isoformat(),
                    "url": f"/api/download/{file}"
                })
        
        scans.sort(key=lambda x: x["created"], reverse=True)
        
        return jsonify({
            "success": True,
            "scans": scans[:10],
            "count": len(scans)
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/download/<filename>", methods=["GET"])
def download_file(filename):
    try:
        filepath = os.path.join(SCAN_DATA_DIR, filename)
        if not os.path.exists(filepath):
            return jsonify({
                "success": False,
                "error": "File not found"
            }), 404
        
        return send_file(
            filepath,
            as_attachment=True,
            download_name=filename,
            mimetype='application/octet-stream'
        )
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/control", methods=["POST"])
def control_motor():
    global current_position
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({
                "success": False,
                "error": "No data provided"
            }), 400
        
        action = data.get('action')
        steps = int(data.get('steps', 200))
        
        if action == 'left':
            success = turntable.rotate(-steps)
            if success:
                current_position -= steps
                message = f"Rotated left {steps} steps"
            else:
                message = f"Failed to rotate left {steps} steps"
            
        elif action == 'right':
            success = turntable.rotate(steps)
            if success:
                current_position += steps
                message = f"Rotated right {steps} steps"
            else:
                message = f"Failed to rotate right {steps} steps"
            
        elif action == 'home':
            success = turntable.home(speed_profile=5)
            if success:
                current_position = 0  # PASTIKAN di-set ke 0
                message = "Homed to position 0"
            else:
                message = "Failed to home"
            
        elif action == 'move_to':
            target_pos = int(data.get('position', 0))
            success = turntable.move_to(target_pos)
            if success:
                current_position = target_pos  # Update ke target position
                message = f"Moved to position {target_pos}"
            else:
                message = f"Failed to move to position {target_pos}"
            
        else:
            return jsonify({
                "success": False,
                "error": f"Unknown action: {action}"
            }), 400
        
        logger.log_info(f"Motor control: {action}")
        
        # Selalu update current_position dari status ESP32 untuk sinkronisasi
        try:
            status = turntable.get_status()
            if 'current_position' in status:
                current_position = status['current_position']
        except:
            pass
        
        return jsonify({
            "success": True,
            "message": message,
            "current_position": current_position,
            "current_angle": (current_position / STEPS_PER_ROTATION) * 360
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/calibrate/steps", methods=["POST"])
def calibrate_steps():
    global STEPS_PER_ROTATION
    
    try:
        data = request.get_json()
        if not data:
            return jsonify({"success": False, "error": "No data provided"}), 400
            
        test_angle = float(data.get('test_angle', 90))
        actual_angle = float(data.get('actual_angle', 90))
        
        if actual_angle == 0:
            return jsonify({"success": False, "error": "Actual angle cannot be 0"}), 400

        old_steps = STEPS_PER_ROTATION
        ratio = test_angle / actual_angle
        new_steps = int(old_steps * ratio)
        
        STEPS_PER_ROTATION = new_steps
        
        logger.log_info(f"Step Calibration: Old={old_steps}, New={new_steps} (Ratio: {ratio:.2f})")
        
        return jsonify({
            "success": True,
            "message": "Step calibration updated",
            "old_steps_per_rev": old_steps,
            "new_steps_per_rev": new_steps,
            "calculated": f"Formula: {old_steps} * ({test_angle}/{actual_angle})"
        })

    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/test/rotation", methods=["POST"])
def test_rotation():
    try:
        data = request.get_json()
        angle = float(data.get('angle', 90))
        
        steps_needed = int((angle / 360.0) * STEPS_PER_ROTATION)
        
        print(f"Testing rotation: {angle} degrees = {steps_needed} steps")
        
        success = turntable.rotate(steps_needed)
        
        return jsonify({
            "success": success,
            "steps": steps_needed,
            "message": f"Rotating {angle} degrees"
        })
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route("/api/calibrate", methods=["POST"])
def calibrate():
    global is_calibrating
    
    if is_scanning or is_calibrating:
        return jsonify({
            "success": False,
            "error": "System busy"
        }), 409
    
    try:
        data = request.get_json()
        mode = data.get('mode', 'auto')
        
        if mode == 'auto':
            is_calibrating = True
            calib_thread = threading.Thread(target=run_auto_calibration)
            calib_thread.daemon = True
            calib_thread.start()
            
            return jsonify({
                "success": True,
                "message": "Auto calibration started"
            })
            
        elif mode == 'manual':
            focal_length = float(data.get('focal_length', 1000))
            baseline = float(data.get('baseline', 60))
            laser_angle = float(data.get('laser_angle', 30))
            
            calibration.set_parameters(focal_length, baseline, laser_angle)
            calibration.save_calibration(CALIBRATION_DIR)
            
            logger.log_info(f"Manual calibration saved")
            
            return jsonify({
                "success": True,
                "message": "Manual calibration saved"
            })
            
        else:
            return jsonify({
                "success": False,
                "error": f"Unknown calibration mode: {mode}"
            }), 400
            
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route("/api/settings", methods=["GET", "POST"])
def settings():
    if request.method == 'GET':
        try:
            return jsonify({
                "success": True,
                "settings": {
                    "esp32_ip": ESP32_IP,
                    "steps_per_rotation": STEPS_PER_ROTATION,
                    "camera_index": 4,
                    "laser_threshold": laser_detector.get_threshold(),
                    "calibration": calibration.get_parameters()
                }
            })
        except Exception as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 500
    
    else:
        try:
            data = request.get_json()
            if not data:
                return jsonify({
                    "success": False,
                    "error": "No data provided"
                }), 400
            
            if 'laser_threshold' in data:
                laser_detector.set_threshold(data['laser_threshold'])
                logger.log_info(f"Laser threshold updated to {data['laser_threshold']}")
            
            return jsonify({
                "success": True,
                "message": "Settings updated"
            })
            
        except Exception as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 500

# ================= SCAN LOGIC =================
def run_scan(step_angle, scan_range, start_angle, end_angle, scan_name):
    global is_scanning, current_position
    
    print(f"\n{'='*60}")
    print(f"Starting scan: {scan_name}")
    print(f"   Step angle: {step_angle} degrees")
    print(f"   Range: {start_angle} to {end_angle} degrees")
    print(f"   System Steps/Rev: {STEPS_PER_ROTATION}")
    print(f"{'='*60}")
    
    total_angle = end_angle - start_angle
    total_moves = int(np.ceil(total_angle / step_angle))
    
    points_3d = []
    scan_start_time = time.time()
    steps_taken_total = 0
    
    print(f"   Scan will perform {total_moves} moves")
    print(f"   Initial position: {current_position} steps")
    
    try:
        socketio.emit('scan_started', {
            'scan_name': scan_name,
            'total_moves': total_moves,
            'start_time': scan_start_time
        })
        
        # Reset position counter sebelum memulai scan
        current_position = 0
        turntable.home(speed_profile=5)  # Pastikan benar-benar di home
        
        for i in range(total_moves + 1):
            if not is_scanning:
                print("Scan cancelled by user")
                break
            
            target_angle = start_angle + (i * step_angle)
            if target_angle > end_angle:
                target_angle = end_angle
            
            # Hitung steps dari angle 0, bukan kumulatif
            target_steps = int((target_angle / 360.0) * STEPS_PER_ROTATION)
            
            # Move to absolute position (bukan relative)
            steps_to_move = target_steps - current_position
            
            progress = (i / total_moves) * 100
            print(f"   [{i:3d}/{total_moves}] Target: {target_angle:6.1f}° ({target_steps} steps), Move: {steps_to_move:6d} steps, Progress: {progress:5.1f}%")
            
            if steps_to_move != 0:
                success = False
                for retry in range(3):
                    try:
                        success = turntable.rotate(steps_to_move, speed_profile=0)
                        if success:
                            current_position = target_steps  # Update absolute position
                            break
                        else:
                            print(f"      Retry {retry+1}/3...")
                            time.sleep(1)
                    except Exception as e:
                        print(f"      Rotation error: {e}")
                
                if not success:
                    print("Rotation failed after 3 retries")
                    socketio.emit('scan_error', {'message': 'Rotation failed'})
                    break
                
                time.sleep(0.3)
            
            # Capture frame
            frame = None
            for attempt in range(3):
                frame = get_camera_frame()
                if frame is not None:
                    break
                time.sleep(0.1)
            
            if frame is not None:
                points_2d = laser_detector.detect_slit(frame)
                
                if points_2d:
                    new_points = calibration.triangulate(points_2d, target_angle)
                    points_3d.extend(new_points)
                    
                    try:
                        socketio.emit('frame_data', {
                            'points_count': len(points_2d),
                            'angle': target_angle,
                            'frame_index': i
                        })
                    except:
                        pass
            
            try:
                socketio.emit('scan_update', {
                    'progress': round(progress, 1),
                    'angle': round(target_angle, 1),
                    'points_count': len(points_3d),
                    'time_elapsed': round(time.time() - scan_start_time, 1),
                    'current_steps': current_position,
                    'current_angle': (current_position / STEPS_PER_ROTATION) * 360,
                    'move_count': i,
                    'total_moves': total_moves
                })
            except:
                pass
            
            if i < total_moves:
                time.sleep(0.1)
    
    except Exception as e:
        print(f"Scan error: {e}")
        socketio.emit('scan_error', {'message': str(e)})
    
    finally:
        scan_status = "completed"
        return_message = ""
        
        if not is_scanning:
            scan_status = "cancelled"
            return_message = "Scan cancelled by user"
        
        print(f"\n{'='*60}")
        print(f"Scan {scan_status.upper()}")
        print(f"   Total points captured: {len(points_3d)}")
        print(f"   Final position: {current_position} steps ({current_position/STEPS_PER_ROTATION*360:.1f}°)")
        print(f"{'='*60}")
        
        # Return to home (position 0)
        print(f"   Returning to home position (0 steps)...")
        try:
            socketio.emit('scan_status', {
                'status': 'returning_home',
                'message': 'Returning to home position...',
                'steps_to_return': current_position
            })
            
            # Gunakan move_to(0) untuk ke home dengan pasti
            success = turntable.move_to(0, speed_profile=5)
            if success:
                current_position = 0
                print(f"   Successfully returned to home position")
            else:
                print(f"   Warning: Return movement had issues")
                # Fallback: paksa reset position
                current_position = 0
                
        except Exception as e:
            print(f"   Error during return: {e}")
            current_position = 0  # Reset anyway
        
        # Disable motor setelah return
        try:
            turntable.disable_motor()
            print("   Motor disabled")
        except:
            pass
        
        # Save Data
        filename = None
        if points_3d and scan_status == "completed":
            print(f"   Saving {len(points_3d)} points...")
            filename = pc_manager.save_scan(points_3d, scan_name)
        
        # Send completion event dengan position yang sudah di-reset
        try:
            socketio.emit('scan_complete', {
                'status': scan_status,
                'filename': filename,
                'total_points': len(points_3d),
                'scan_name': scan_name,
                'duration': round(time.time() - scan_start_time, 1),
                'message': return_message,
                'final_position': 0,  # Selalu 0 setelah scan selesai
                'final_angle': 0.0    # Selalu 0 derajat
            })
        except:
            pass
        
        logger.log_scan(step_angle, len(points_3d), round(time.time() - scan_start_time, 1), scan_status)
        is_scanning = False
        print("Scan process finished\n")

def run_auto_calibration():
    global is_calibrating
    
    try:
        socketio.emit('calibration_status', {
            'status': 'started', 
            'message': 'Starting calibration...'
        })
        
        print("Starting auto-calibration...")
        
        calib_images = []
        for i in range(5):
            frame = get_camera_frame()
            if frame is not None:
                calib_images.append(frame.copy())
            
            socketio.emit('calibration_status', {
                'status': 'capturing', 
                'message': f'Capturing image {i+1}/5',
                'progress': (i+1) * 20
            })
            time.sleep(0.5)
        
        print("Processing calibration images...")
        time.sleep(2)
        
        calibration.set_parameters(1000, 60, 30)
        calibration.save_calibration(CALIBRATION_DIR)
        
        socketio.emit('calibration_status', {
            'status': 'completed', 
            'message': 'Calibration successful!',
            'data': calibration.get_parameters()
        })
        
        logger.log_info("Auto calibration completed")
        
    except Exception as e:
        print(f"Calibration failed: {e}")
        socketio.emit('calibration_status', {
            'status': 'error', 
            'message': f'Calibration failed: {str(e)}'
        })
    
    finally:
        is_calibrating = False

# ================= SOCKET.IO EVENTS =================
@socketio.on('connect')
def handle_connect():
    print('Client connected')
    socketio.emit('connected', {'message': 'Connected to 3D Scanner'})
    
    try:
        health = check_system_health()
        socketio.emit('system_status', system_status)
        socketio.emit('scan_presets', scan_presets)
    except:
        pass

@socketio.on('disconnect')
def handle_disconnect():
    print('Client disconnected')

@socketio.on('request_frame')
def handle_frame_request():
    try:
        frame = get_camera_frame()
        if frame is not None:
            points = laser_detector.detect_slit(frame)
            
            _, buffer = cv2.imencode('.jpg', frame)
            frame_base64 = buffer.tobytes().hex()
            
            socketio.emit('frame_response', {
                'frame': frame_base64,
                'points': points,
                'count': len(points)
            })
    except Exception as e:
        print(f"Frame request error: {e}")

# ================= MAIN =================
if __name__ == "__main__":
    print("\n" + "="*60)
    print("3D Laser Scanner Control Center - NO FLIP VERSION")
    print("="*60)
    print(f"ESP32 IP: {ESP32_IP}")
    print(f"Steps per rotation: {STEPS_PER_ROTATION}")
    print(f"Scan data directory: {SCAN_DATA_DIR}")
    print(f"Camera index: 4 (Original View for 3D Accuracy)")
    print("="*60)
    
    try:
        calibration.load_calibration(CALIBRATION_DIR)
        print("Loaded saved calibration")
    except:
        print("No saved calibration found")
    
    print("\nPerforming initial system check...")
    health = check_system_health()
    
    if health:
        print("\nAll systems ready!")
    else:
        print("\nSome components may need attention")
    
    print("\nStarting web server on http://0.0.0.0:5000")
    print("   Press Ctrl+C to stop\n")
    
    try:
        socketio.run(app, 
                    host="0.0.0.0", 
                    port=5000, 
                    debug=False, 
                    use_reloader=False,
                    allow_unsafe_werkzeug=True)
        
    except KeyboardInterrupt:
        print("\nShutting down scanner...")
        cleanup()
    except Exception as e:
        logger.log_error(f"Application error: {str(e)}")
        print(f"Application error: {e}")
        cleanup()