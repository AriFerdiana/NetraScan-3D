"""
===============================================================
  PiScanner — 3D Scanner Raspberry Pi Zero
  Stepper Motor + USB Camera (IMX378) + Relay (Laser)
  Version: 1.0
===============================================================
  PIN CONFIG (BCM):
    DIR   = 14   (Stepper Direction)
    STEP  = 15   (Stepper Pulse)
    EN    = 18   (Stepper Enable)
    RELAY = 17   (Relay Module — Laser Control)

  ALGORITHM:
    Setiap posisi turntable:
      1. Relay OFF → Laser NYALA → Capture Frame (laser_on)
      2. Relay ON  → Laser MATI  → Capture Frame (laser_off)
      3. Putar turntable ke posisi berikutnya
===============================================================
"""

import time
import threading
import os
import json
import datetime

try:
    import RPi.GPIO as GPIO
    PI_AVAILABLE = True
except ImportError:
    PI_AVAILABLE = False
    print("⚠️  RPi.GPIO not found — running in SIMULATION mode")

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    print("⚠️  OpenCV not found — camera disabled")

from flask import Flask, render_template, Response, jsonify, request
from flask_socketio import SocketIO

# ================= FLASK APP =================
app = Flask(__name__)
app.config['SECRET_KEY'] = 'piscanner-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# ================= KONFIGURASI PIN (BCM) =================
DIR_PIN   = 14
STEP_PIN  = 15
EN_PIN    = 18
RELAY_PIN = 17

# ================= KONFIGURASI STEPPER =================
MICROSTEPS    = 8       # 1/8 microstepping
FULL_STEPS    = 200     # Steps per revolution (NEMA 17)
STEPS_PER_REV = FULL_STEPS * MICROSTEPS  # 1600 steps/rev stepper

# Gear ratio: Turntable gear 20cm / Stepper gear 7cm = 20/7
GEAR_RATIO = 20.0 / 7.0
TURNTABLE_STEPS_PER_REV = int(STEPS_PER_REV * GEAR_RATIO)  # ~4571 steps/rev turntable

# ================= KONFIGURASI SCAN =================
SCAN_STEPS_TOTAL   = 360    # Jumlah posisi per putaran (1 derajat per langkah)
SCAN_SETTLE_TIME   = 0.3    # Detik — jeda setelah relay switch sebelum capture
MOTOR_SETTLE_TIME  = 0.5    # Detik — jeda setelah motor berhenti sebelum capture
SCAN_DATA_DIR      = "scan_data"

# ================= PROFIL KECEPATAN =================
SPEED_PROFILES = [
    {"index": 0, "name": "Scan Fast",    "speed": 4000.0, "accel": 2000.0, "timeout": 15000},
    {"index": 1, "name": "Scan Medium",  "speed": 2000.0, "accel": 1000.0, "timeout": 20000},
    {"index": 2, "name": "Scan Slow",    "speed": 1000.0, "accel":  500.0, "timeout": 30000},
    {"index": 3, "name": "Jog Fast",     "speed": 3000.0, "accel": 1500.0, "timeout": 10000},
    {"index": 4, "name": "Jog Slow",     "speed": 1500.0, "accel":  750.0, "timeout": 15000},
    {"index": 5, "name": "Homing",       "speed":  500.0, "accel":  250.0, "timeout": 40000},
]
DEFAULT_PROFILE = 1  # Scan Medium — safe default

# ================= STATE VARIABLES =================
motor_enabled        = False
is_moving            = False
current_position     = 0
target_position      = 0
current_profile_idx  = DEFAULT_PROFILE
max_speed            = SPEED_PROFILES[DEFAULT_PROFILE]["speed"]
current_move_timeout = SPEED_PROFILES[DEFAULT_PROFILE]["timeout"]

# Scan state
is_scanning     = False
scan_cancelled  = False
scan_progress   = 0
scan_total      = 0
frames_captured = 0

# Camera state
camera_buffer  = None
camera_running = False
camera_cap     = None

# Locks
stepper_lock = threading.Lock()
camera_lock  = threading.Lock()
scan_lock    = threading.Lock()


# ================= LOGGING =================
def log(message):
    ts = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{ts}] {message}")


# ================= GPIO SETUP =================
def setup_gpio():
    if not PI_AVAILABLE:
        log("[GPIO] Simulation mode — no GPIO setup")
        return

    log("[GPIO] Setting up BCM pins...")
    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)

    # Stepper pins
    GPIO.setup(DIR_PIN,   GPIO.OUT)
    GPIO.setup(STEP_PIN,  GPIO.OUT)
    GPIO.setup(EN_PIN,    GPIO.OUT)

    # Relay pin
    GPIO.setup(RELAY_PIN, GPIO.OUT)

    # Initial state
    disable_motor()
    relay_off()  # Relay OFF = laser NYALA (default)

    log(f"[GPIO] Pins configured: DIR={DIR_PIN}, STEP={STEP_PIN}, EN={EN_PIN}, RELAY={RELAY_PIN}")
    log(f"[GPIO] Turntable steps/rev: {TURNTABLE_STEPS_PER_REV} (gear ratio {GEAR_RATIO:.3f})")


# ================= RELAY CONTROL =================
def relay_on():
    """Relay ON → circuit PUTUS → Laser MATI"""
    if PI_AVAILABLE:
        GPIO.output(RELAY_PIN, GPIO.HIGH)
    log("[RELAY] ON → Laser OFF")


def relay_off():
    """Relay OFF → circuit SAMBUNG → Laser NYALA"""
    if PI_AVAILABLE:
        GPIO.output(RELAY_PIN, GPIO.LOW)
    log("[RELAY] OFF → Laser ON")


# ================= MOTOR CONTROL =================
def enable_motor(force=False):
    global motor_enabled
    if not motor_enabled or force:
        if PI_AVAILABLE:
            GPIO.output(EN_PIN, GPIO.LOW)  # LOW = enable (A4988/TMC2209)
        motor_enabled = True
        log("[MOTOR] Enabled")


def disable_motor():
    global motor_enabled, is_moving
    if PI_AVAILABLE:
        GPIO.output(EN_PIN, GPIO.HIGH)  # HIGH = disable
    motor_enabled = False
    is_moving = False
    log("[MOTOR] Disabled")


def update_speed_profile(profile_index):
    global current_profile_idx, max_speed, current_move_timeout

    if profile_index < 0 or profile_index >= len(SPEED_PROFILES):
        profile_index = DEFAULT_PROFILE

    current_profile_idx  = profile_index
    max_speed            = SPEED_PROFILES[profile_index]["speed"]
    current_move_timeout = SPEED_PROFILES[profile_index]["timeout"]
    log(f"[MOTOR] Speed profile: {SPEED_PROFILES[profile_index]['name']} ({max_speed} steps/s)")


def _step_motor(steps):
    """Eksekusi gerakan motor — blocking"""
    global current_position, is_moving

    if steps == 0:
        return

    direction = 1 if steps > 0 else -1
    abs_steps = abs(steps)
    delay_sec = 1.0 / max_speed

    if PI_AVAILABLE:
        GPIO.output(DIR_PIN, GPIO.HIGH if direction > 0 else GPIO.LOW)

    is_moving  = True
    start_ms   = time.time() * 1000
    steps_done = 0

    for _ in range(abs_steps):
        if not is_moving:  # Emergency stop
            break

        if (time.time() * 1000) - start_ms > current_move_timeout:
            log("[MOTOR] Movement timeout!")
            break

        if PI_AVAILABLE:
            GPIO.output(STEP_PIN, GPIO.HIGH)
            time.sleep(delay_sec / 2.0)
            GPIO.output(STEP_PIN, GPIO.LOW)
            time.sleep(delay_sec / 2.0)
        else:
            time.sleep(delay_sec)  # Simulation

        current_position += direction
        steps_done += 1

    is_moving = False
    elapsed = (time.time() * 1000) - start_ms
    log(f"[MOTOR] Done. Pos: {current_position} | Steps: {steps_done} | {int(elapsed)}ms")


def move_relative(steps):
    global target_position

    if steps == 0:
        return

    if not motor_enabled:
        enable_motor()
        time.sleep(0.05)

    target_position = current_position + steps
    log(f"[MOTOR] Moving {steps} steps → target {target_position}")
    _step_motor(steps)


def stop_motor():
    global is_moving
    is_moving = False
    log(f"[MOTOR] STOP at position {current_position}")


# ================= CAMERA =================
def start_camera():
    """Start background camera capture thread"""
    global camera_buffer, camera_running, camera_cap

    if not CV2_AVAILABLE:
        log("[CAMERA] OpenCV not available — camera disabled")
        return

    log("[CAMERA] Starting USB camera (IMX378)...")
    camera_running = True

    # Try multiple camera indices
    cap = None
    for idx in [0, 1, 2]:
        log(f"[CAMERA] Trying /dev/video{idx}...")
        cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                log(f"[CAMERA] Found camera at index {idx}")
                break
            cap.release()
            cap = None
        else:
            cap.release()
            cap = None

    if cap is None:
        log("[CAMERA] ❌ No camera found!")
        camera_running = False
        return

    # Configure camera
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    cap.set(cv2.CAP_PROP_FPS, 30)

    camera_cap = cap

    actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    log(f"[CAMERA] Resolution: {actual_w}x{actual_h}")

    # Capture loop
    frame_count = 0
    while camera_running:
        try:
            ret, frame = cap.read()
            if ret and frame is not None:
                with camera_lock:
                    camera_buffer = frame.copy()
                frame_count += 1
                if frame_count % 100 == 0:
                    log(f"[CAMERA] Frame #{frame_count} captured")
            else:
                time.sleep(0.1)
        except Exception as e:
            log(f"[CAMERA] Error: {e}")
            time.sleep(0.5)

        time.sleep(0.01)  # ~60fps max

    cap.release()
    log("[CAMERA] Stopped")


def get_frame():
    """Get latest frame from camera buffer"""
    with camera_lock:
        if camera_buffer is not None:
            return camera_buffer.copy()
    return None


def capture_and_save(filepath):
    """Capture current frame and save to disk"""
    frame = get_frame()
    if frame is not None:
        cv2.imwrite(filepath, frame)
        return True
    return False


# ================= MJPEG STREAMING =================
def generate_mjpeg():
    """Generator for MJPEG video stream"""
    while True:
        frame = get_frame()
        if frame is not None:
            ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ret:
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
        else:
            # Send placeholder if no camera
            time.sleep(0.1)


# ================= SCAN ALGORITHM =================
def run_scan():
    """
    Main scan routine:
    1. Home turntable
    2. For each scan position:
       a. Relay OFF → laser ON → capture frame_laser_on
       b. Relay ON  → laser OFF → capture frame_laser_off
       c. Rotate turntable
    3. Home turntable
    """
    global is_scanning, scan_cancelled, scan_progress, scan_total, frames_captured
    global current_position

    is_scanning    = True
    scan_cancelled = False
    scan_progress  = 0
    scan_total     = SCAN_STEPS_TOTAL
    frames_captured = 0

    # Create output directory with timestamp
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = os.path.join(SCAN_DATA_DIR, f"scan_{timestamp}")
    laser_on_dir  = os.path.join(output_dir, "laser_on")
    laser_off_dir = os.path.join(output_dir, "laser_off")
    os.makedirs(laser_on_dir, exist_ok=True)
    os.makedirs(laser_off_dir, exist_ok=True)

    log(f"[SCAN] ═══════════════════════════════════════")
    log(f"[SCAN] Starting scan: {SCAN_STEPS_TOTAL} positions")
    log(f"[SCAN] Output: {output_dir}")
    log(f"[SCAN] Steps per position: {TURNTABLE_STEPS_PER_REV // SCAN_STEPS_TOTAL}")
    log(f"[SCAN] ═══════════════════════════════════════")

    socketio.emit('scan_status', {
        'status': 'started',
        'message': 'Scan dimulai...',
        'total': SCAN_STEPS_TOTAL
    })

    # Calculate steps per scan position
    steps_per_position = TURNTABLE_STEPS_PER_REV // SCAN_STEPS_TOTAL

    # Set scan speed profile
    update_speed_profile(1)  # Scan Medium

    # Enable motor
    enable_motor(True)
    time.sleep(0.2)

    try:
        for i in range(SCAN_STEPS_TOTAL):
            if scan_cancelled:
                log("[SCAN] ❌ Cancelled by user")
                socketio.emit('scan_status', {
                    'status': 'cancelled',
                    'message': 'Scan dibatalkan',
                    'progress': i,
                    'total': SCAN_STEPS_TOTAL
                })
                break

            angle = (i / SCAN_STEPS_TOTAL) * 360.0
            log(f"[SCAN] Position {i+1}/{SCAN_STEPS_TOTAL} ({angle:.1f}°)")

            # --- Wait for motor to settle ---
            time.sleep(MOTOR_SETTLE_TIME)

            # --- Step A: Laser ON (Relay OFF) → Capture ---
            relay_off()  # Laser NYALA
            time.sleep(SCAN_SETTLE_TIME)

            frame_on = get_frame()
            if frame_on is not None:
                filepath = os.path.join(laser_on_dir, f"frame_{i:04d}.jpg")
                cv2.imwrite(filepath, frame_on)
                frames_captured += 1

            # --- Step B: Laser OFF (Relay ON) → Capture ---
            relay_on()  # Laser MATI
            time.sleep(SCAN_SETTLE_TIME)

            frame_off = get_frame()
            if frame_off is not None:
                filepath = os.path.join(laser_off_dir, f"frame_{i:04d}.jpg")
                cv2.imwrite(filepath, frame_off)
                frames_captured += 1

            # --- Step C: Rotate turntable to next position ---
            move_relative(steps_per_position)

            # Update progress
            scan_progress = i + 1
            socketio.emit('scan_progress', {
                'progress': ((i + 1) / SCAN_STEPS_TOTAL) * 100,
                'current_step': i + 1,
                'total_steps': SCAN_STEPS_TOTAL,
                'frames_captured': frames_captured,
                'angle': angle
            })

        # --- Scan Complete ---
        if not scan_cancelled:
            log(f"[SCAN] ✅ Complete! {frames_captured} frames captured")
            log(f"[SCAN] Data saved to: {output_dir}")

            # Return to home
            relay_off()  # Laser ON (default state)
            log("[SCAN] Homing turntable...")
            update_speed_profile(5)  # Homing speed
            steps_to_home = -current_position
            move_relative(steps_to_home)

            socketio.emit('scan_status', {
                'status': 'completed',
                'message': f'Scan selesai! {frames_captured} frame tersimpan.',
                'frames_captured': frames_captured,
                'output_dir': output_dir
            })

    except Exception as e:
        log(f"[SCAN] ❌ Error: {e}")
        socketio.emit('scan_status', {
            'status': 'error',
            'message': f'Error: {str(e)}'
        })

    finally:
        is_scanning = False
        relay_off()  # Restore: laser ON
        disable_motor()
        log("[SCAN] Scan thread finished")


# ================= WEB ROUTES =================
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/video_feed')
def video_feed():
    """MJPEG camera stream"""
    return Response(generate_mjpeg(),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


@app.route('/api/scan/start', methods=['POST'])
def api_scan_start():
    global is_scanning
    if is_scanning:
        return jsonify({"success": False, "error": "Scan sedang berjalan"}), 409

    threading.Thread(target=run_scan, daemon=True).start()
    return jsonify({"success": True, "message": "Scan dimulai"})


@app.route('/api/scan/stop', methods=['POST'])
def api_scan_stop():
    global scan_cancelled
    scan_cancelled = True
    stop_motor()
    return jsonify({"success": True, "message": "Scan dihentikan"})


@app.route('/api/status')
def api_status():
    return jsonify({
        "motor_enabled": motor_enabled,
        "is_moving": is_moving,
        "is_scanning": is_scanning,
        "current_position": current_position,
        "scan_progress": scan_progress,
        "scan_total": scan_total,
        "frames_captured": frames_captured,
        "camera_active": camera_running and camera_buffer is not None,
        "speed_profile": SPEED_PROFILES[current_profile_idx]["name"],
    })


@app.route('/api/relay/on', methods=['POST'])
def api_relay_on():
    relay_on()
    return jsonify({"success": True, "relay": "on", "laser": "off"})


@app.route('/api/relay/off', methods=['POST'])
def api_relay_off():
    relay_off()
    return jsonify({"success": True, "relay": "off", "laser": "on"})


@app.route('/api/motor/home', methods=['POST'])
def api_motor_home():
    if is_moving or is_scanning:
        return jsonify({"success": False, "error": "Motor busy"}), 409

    def do_home():
        update_speed_profile(5)
        steps_to_home = -current_position
        move_relative(steps_to_home)

    threading.Thread(target=do_home, daemon=True).start()
    return jsonify({"success": True, "message": "Homing..."})


@app.route('/api/motor/test', methods=['POST'])
def api_motor_test():
    """Quick test: rotate 100 steps forward and back"""
    if is_moving or is_scanning:
        return jsonify({"success": False, "error": "Motor busy"}), 409

    def do_test():
        update_speed_profile(1)
        enable_motor(True)
        move_relative(100)
        time.sleep(0.5)
        move_relative(-100)
        disable_motor()

    threading.Thread(target=do_test, daemon=True).start()
    return jsonify({"success": True, "message": "Testing motor..."})


# ================= MAIN =================
if __name__ == "__main__":
    try:
        print("=" * 50)
        print("    PiScanner — 3D Scanner Controller v1.0")
        print("    Stepper + Camera (IMX378) + Relay (Laser)")
        print("=" * 50)

        # Create scan data directory
        os.makedirs(SCAN_DATA_DIR, exist_ok=True)

        # Setup GPIO
        setup_gpio()

        # Start camera thread
        cam_thread = threading.Thread(target=start_camera, daemon=True)
        cam_thread.start()
        time.sleep(2)  # Wait for camera init

        log("[SERVER] Starting Flask+SocketIO on 0.0.0.0:5000...")
        socketio.run(app, host='0.0.0.0', port=5000, debug=False, use_reloader=False)

    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down...")
    finally:
        camera_running = False
        is_scanning = False
        if PI_AVAILABLE:
            disable_motor()
            relay_off()
            GPIO.cleanup()
        print("[SERVER] Cleanup complete. Goodbye!")
