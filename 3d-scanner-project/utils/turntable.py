import requests
import time
import threading
import json
from urllib.parse import urlencode

class TurntableController:
    def __init__(self, ip_address="192.168.1.202"):
        self.ip = ip_address
        self.base_url = f"http://{self.ip}"
        self.connected = False
        self.current_steps = 0
        self.is_moving = False
        self.lock = threading.Lock()
        
        # Stepper motor configuration - MUST MATCH ESP32
        self.steps_per_revolution = 1600  # 200 steps * 8 microstepping
        
        # Connection retry settings
        self.max_retries = 3
        self.retry_delay = 1
        
        # Timeout settings
        self.default_timeout = 60  # 60 seconds default
        
        # Initialize connection
        self._initialize_connection()
    
    def _initialize_connection(self):
        """Initialize connection to ESP32"""
        for attempt in range(self.max_retries):
            try:
                print(f"🔌 Connecting to ESP32 at {self.ip} (attempt {attempt + 1})...")
                response = requests.get(f"{self.base_url}/", timeout=5)
                
                if response.status_code == 200:
                    self.connected = True
                    print(f"✅ Connected to ESP32")
                    
                    # Get initial status
                    try:
                        status = self.get_status()
                        if isinstance(status, dict) and 'current_position' in status:
                            self.current_steps = status['current_position']
                            print(f"   Current position: {self.current_steps} steps")
                    except:
                        pass
                    
                    return True
                else:
                    print(f"⚠️ ESP32 responded with status {response.status_code}")
            
            except requests.exceptions.Timeout:
                print(f"⏱️ Timeout connecting to ESP32")
            
            except requests.exceptions.ConnectionError:
                print(f"🔌 Connection refused - check ESP32 power and network")
            
            except Exception as e:
                print(f"❌ Connection error: {e}")
            
            # Wait before retry
            if attempt < self.max_retries - 1:
                time.sleep(self.retry_delay)
        
        print("❌ Failed to connect to ESP32")
        self.connected = False
        return False
    
    def _send_command(self, endpoint, params=None, timeout=None):
        """Send command to ESP32 with improved error handling"""
        if timeout is None:
            timeout = self.default_timeout
        
        # Ensure connection
        if not self.connected:
            if not self._initialize_connection():
                return {"error": "connection", "message": "ESP32 not connected"}
        
        url = f"{self.base_url}/{endpoint}"
        if params:
            url += "?" + urlencode(params)
        
        try:
            response = requests.get(
                url, 
                timeout=timeout,
                headers={
                    'Connection': 'close',
                    'Accept': 'application/json',
                    'User-Agent': '3D-Scanner/1.0'
                }
            )
            
            # Handle response
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:
                    # Try to extract JSON from text response
                    text = response.text.strip()
                    if text.startswith('{') and text.endswith('}'):
                        try:
                            return json.loads(text)
                        except:
                            return {"status": "ok", "raw": text}
                    else:
                        return {"status": "ok", "raw": text}
            
            elif response.status_code == 408:
                return {"error": "timeout", "message": "ESP32 movement timeout"}
            
            elif response.status_code == 409:
                return {"error": "busy", "message": "Motor is already moving"}
            
            else:
                print(f"⚠️ ESP32 command failed: HTTP {response.status_code}")
                return {"error": "http", "code": response.status_code}
        
        except requests.exceptions.Timeout:
            print(f"⏱️ Command timeout after {timeout}s")
            return {"error": "timeout", "message": f"Command timeout ({timeout}s)"}
        
        except requests.exceptions.ConnectionError:
            print(f"🔌 Connection lost during command")
            self.connected = False
            return {"error": "connection", "message": "Connection lost"}
        
        except Exception as e:
            print(f"❌ Command error: {e}")
            return {"error": "unknown", "message": str(e)}
    
    def rotate(self, steps, speed_profile=0):
        """
        Rotate turntable by specified number of steps
        Positive = clockwise, Negative = counter-clockwise
        """
        if steps == 0:
            return True
        
        direction = "clockwise" if steps > 0 else "counter-clockwise"
        print(f"🔄 Rotating {abs(steps)} steps {direction} (profile: {speed_profile})...")
        
        # Calculate timeout based on steps
        estimated_time = abs(steps) / 1000 + 5  # Rough estimate
        timeout = min(max(estimated_time, 10), 120)  # Between 10-120 seconds
        
        # Prepare parameters
        params = {
            'step': int(steps),
            'speed': speed_profile
        }
        
        # Send command
        result = self._send_command('rotate', params, timeout=timeout)
        
        # Handle response
        if result is None:
            print("❌ No response from ESP32")
            return False
        
        if isinstance(result, dict):
            if 'error' in result:
                error_type = result.get('error')
                error_msg = result.get('message', 'Unknown error')
                
                print(f"❌ ESP32 error: {error_msg}")
                
                # Special handling for timeout during large movements
                if error_type == 'timeout' and abs(steps) > 1000:
                    print("⚠️ Large movement timeout, checking status...")
                    
                    # Check if motor actually moved
                    time.sleep(2)
                    status = self.get_status()
                    if isinstance(status, dict):
                        new_pos = status.get('current_position', self.current_steps)
                        actual_movement = new_pos - self.current_steps
                        
                        if abs(actual_movement) > 0:
                            print(f"⚠️ Motor moved {actual_movement} steps before timeout")
                            self.current_steps = new_pos
                            return True
                
                return False
            
            if result.get('status') == 'ok':
                # Update position from response
                position = result.get('position', self.current_steps + steps)
                self.current_steps = position
                print(f"✅ Rotation complete. New position: {position} steps")
                return True
        
        # Fallback for unexpected response
        print(f"⚠️ Unexpected response: {result}")
        
        # Assume success if we get here (motor might have moved)
        self.current_steps += steps
        print(f"⚠️ Assuming success. New position: {self.current_steps} steps")
        return True
    
    def rotate_angle(self, angle_degrees, speed_profile=0):
        """Rotate by specified angle in degrees"""
        steps = int((angle_degrees / 360.0) * self.steps_per_revolution)
        return self.rotate(steps, speed_profile)
    
    def move_to(self, target_steps, speed_profile=0):
        """Move to absolute step position"""
        steps_needed = target_steps - self.current_steps
        
        if steps_needed == 0:
            return True
        
        print(f"🎯 Moving to position {target_steps} (need {steps_needed} steps)...")
        return self.rotate(steps_needed, speed_profile)
    
    def move_to_angle(self, angle_degrees, speed_profile=0):
        """Move to absolute angle position"""
        target_steps = int((angle_degrees / 360.0) * self.steps_per_revolution)
        return self.move_to(target_steps, speed_profile)
    
    def home(self, speed_profile=5):  # Use homing profile (index 5)
        """Move to home position (0 steps)"""
        print("🏠 Moving to home position...")
        
        # Calculate steps needed to reach home
        steps_needed = -self.current_steps
        
        if steps_needed == 0:
            print("✅ Already at home position")
            return True
        
        # Use rotate with homing profile
        success = self.rotate(steps_needed, speed_profile)
        
        if success:
            self.current_steps = 0
            print("✅ Homing complete")
        
        return success
    
    def disable_motor(self):
        """Disable motor to prevent overheating"""
        print("💤 Disabling stepper motor...")
        result = self._send_command('disable', timeout=5)
        
        if result and isinstance(result, dict) and result.get('status') == 'ok':
            print("✅ Motor disabled")
            return True
        
        print("⚠️ Motor disable may have failed")
        return False
    
    def enable_motor(self):
        """Enable motor"""
        print("⚡ Enabling stepper motor...")
        result = self._send_command('enable', timeout=5)
        
        if result and isinstance(result, dict) and result.get('status') == 'ok':
            print("✅ Motor enabled")
            return True
        
        print("⚠️ Motor enable may have failed")
        return False
    
    def get_status(self):
        """Get current turntable status"""
        result = self._send_command('status', timeout=10)
        
        if isinstance(result, dict):
            # Handle connection errors
            if 'error' in result:
                self.connected = False
                return {
                    "connected": False,
                    "current_position": self.current_steps,
                    "current_angle": (self.current_steps / self.steps_per_revolution) * 360,
                    "is_moving": False,
                    "ip_address": self.ip,
                    "error": result.get('message', 'Unknown error')
                }
            
            # Update connection status
            self.connected = True
            
            # Update current position if available
            if 'current_position' in result:
                self.current_steps = result['current_position']
            
            # Add derived fields
            result['connected'] = True
            result['current_angle'] = (self.current_steps / self.steps_per_revolution) * 360
            result['ip_address'] = self.ip
            
            return result
        
        # Fallback for non-dict responses
        return {
            "connected": self.connected,
            "current_position": self.current_steps,
            "current_angle": (self.current_steps / self.steps_per_revolution) * 360,
            "is_moving": False,
            "ip_address": self.ip,
            "raw_response": str(result)
        }
    
    def check_connection(self):
        """Check if ESP32 is still connected"""
        try:
            result = self._send_command('', timeout=3)
            if isinstance(result, dict) and 'error' not in result:
                self.connected = True
                return True
            else:
                self.connected = False
                return False
        except:
            self.connected = False
            return False
    
    def emergency_stop(self):
        """Emergency stop - immediately halt all movement"""
        print("🛑 EMERGENCY STOP!")
        result = self._send_command('estop', timeout=2)
        
        if result and isinstance(result, dict) and result.get('status') == 'ok':
            print("✅ Emergency stop executed")
            return True
        
        print("⚠️ Emergency stop may have failed")
        return False
    
    def calibrate(self):
        """Run calibration routine"""
        print("🔧 Starting calibration...")
        result = self._send_command('calibrate', timeout=90)  # Longer timeout for calibration
        
        if result and isinstance(result, dict) and result.get('status') == 'ok':
            self.current_steps = 0
            print("✅ Calibration complete")
            return True
        
        print("❌ Calibration failed")
        return False
    
    def test_connection(self):
        """Test connection and get detailed info"""
        print(f"🔍 Testing connection to {self.ip}...")
        
        try:
            # Try to get info endpoint
            result = self._send_command('info', timeout=5)
            
            if isinstance(result, dict) and 'status' in result:
                print("✅ Connection test successful")
                print(f"   Firmware: {result.get('firmware_version', 'Unknown')}")
                print(f"   Steps/Rev: {result.get('steps_per_rev', 'Unknown')}")
                print(f"   Free Heap: {result.get('free_heap', 0)} bytes")
                return True
            else:
                print("⚠️ Got unexpected response format")
                return False
                
        except Exception as e:
            print(f"❌ Connection test failed: {e}")
            return False