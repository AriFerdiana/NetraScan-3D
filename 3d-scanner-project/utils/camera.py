import cv2
import threading
import time
import numpy as np

class Camera:
    def __init__(self, index=4):  # DEFAULT INDEX 4
        self.lock = threading.Lock()
        self.frame_buffer = None
        self.is_running = True
        self.frame_count = 0
        self.fps = 0
        self.last_time = time.time()
        self.camera_index = index
        
        print(f"🔍 Trying to open camera index {index}...")
        
        # Try different camera backends
        backends = [
            cv2.CAP_DSHOW,  # Windows DirectShow
            cv2.CAP_MSMF,   # Windows Media Foundation
            cv2.CAP_ANY     # Auto-detect
        ]
        
        self.cap = None
        for backend in backends:
            try:
                print(f"  Testing backend {backend}...")
                self.cap = cv2.VideoCapture(index, backend)
                if self.cap.isOpened():
                    print(f"✅ Camera opened with backend {backend}")
                    break
                else:
                    self.cap.release()
            except Exception as e:
                print(f"  Backend {backend} failed: {e}")
                continue
        
        if self.cap is None or not self.cap.isOpened():
            print(f"❌ ERROR: Cannot open camera index {index}")
            print("   Trying default backend...")
            self.cap = cv2.VideoCapture(index)
            
            if not self.cap.isOpened():
                raise RuntimeError(f"❌ Cannot open camera index {index}")
            else:
                print("✅ Camera opened with default backend")
        
        # Configure camera
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)  # Disable autofocus
        self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 1)  # Manual exposure
        self.cap.set(cv2.CAP_PROP_EXPOSURE, -4)  # Adjust exposure
        
        # Get actual resolution
        width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = int(self.cap.get(cv2.CAP_PROP_FPS))
        
        print(f"📷 Camera initialized:")
        print(f"   Resolution: {width}x{height}")
        print(f"   FPS: {fps}")
        print(f"   Index: {index}")
        
        # Start frame capture thread
        self.capture_thread = threading.Thread(target=self._capture_frames, daemon=True)
        self.capture_thread.start()
        
        # Wait for first frame
        print("🔄 Waiting for first frame...")
        start_time = time.time()
        while self.frame_buffer is None and time.time() - start_time < 5:
            time.sleep(0.1)
        
        if self.frame_buffer is None:
            print("⚠️ Warning: No frames received from camera")
        else:
            print("✅ Camera stream ready")
    
    def _capture_frames(self):
        """Background thread to continuously capture frames"""
        consecutive_failures = 0
        max_failures = 10
        
        while self.is_running:
            try:
                with self.lock:
                    if self.cap.isOpened():
                        success, frame = self.cap.read()
                        if success:
                            self.frame_buffer = frame.copy()
                            self.frame_count += 1
                            consecutive_failures = 0
                            
                            # Calculate FPS
                            current_time = time.time()
                            if current_time - self.last_time >= 1.0:
                                self.fps = self.frame_count
                                self.frame_count = 0
                                self.last_time = current_time
                        else:
                            consecutive_failures += 1
                            if consecutive_failures >= max_failures:
                                print("⚠️ Multiple frame capture failures")
                                self._reinitialize_camera()
                                consecutive_failures = 0
                    else:
                        self._reinitialize_camera()
            
            except Exception as e:
                print(f"Capture thread error: {e}")
                consecutive_failures += 1
            
            time.sleep(0.001)  # Small delay
    
    def _reinitialize_camera(self):
        """Try to reinitialize camera"""
        print("🔄 Attempting to reinitialize camera...")
        
        # Release old capture
        if self.cap:
            self.cap.release()
            time.sleep(1)
        
        # Try to reopen
        try:
            self.cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            if self.cap.isOpened():
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                print("✅ Camera reinitialized")
                return True
        except Exception as e:
            print(f"❌ Camera reinitialization failed: {e}")
        
        return False
    
    def get_frame(self):
        """Get the latest frame from buffer"""
        with self.lock:
            if self.frame_buffer is not None:
                return self.frame_buffer.copy()
        return None
    
    def generate_stream(self):
        """Generate MJPEG stream for web interface"""
        while True:
            frame = self.get_frame()
            if frame is not None:
                # Add FPS overlay
                if self.fps > 0:
                    fps_text = f"FPS: {self.fps}"
                    cv2.putText(frame, fps_text, (10, 30), 
                               cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
                
                # Encode as JPEG
                ret, buffer = cv2.imencode('.jpg', frame, 
                                          [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ret:
                    frame_bytes = buffer.tobytes()
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + 
                           frame_bytes + b'\r\n')
            else:
                # Send black frame if no camera
                black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(black_frame, "Camera Offline", (50, 240), 
                           cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
                ret, buffer = cv2.imencode('.jpg', black_frame)
                if ret:
                    frame_bytes = buffer.tobytes()
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + 
                           frame_bytes + b'\r\n')
            
            time.sleep(0.033)  # ~30 FPS
    
    def get_resolution(self):
        """Get current camera resolution"""
        if self.cap and self.cap.isOpened():
            width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            return f"{width}x{height}"
        return "Unknown"
    
    def set_exposure(self, value):
        """Set camera exposure (-10 to 10)"""
        if self.cap and self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_EXPOSURE, value)
            return True
        return False
    
    def get_camera_info(self):
        """Get camera information"""
        info = {
            "resolution": self.get_resolution(),
            "fps": self.fps,
            "index": self.camera_index,
            "is_opened": self.cap.isOpened() if self.cap else False,
            "backend": "DirectShow"
        }
        return info
    
    def release(self):
        """Release camera resources"""
        self.is_running = False
        
        if self.capture_thread.is_alive():
            self.capture_thread.join(timeout=2)
        
        if self.cap and self.cap.isOpened():
            self.cap.release()
            print("📷 Camera released")