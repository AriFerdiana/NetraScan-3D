import cv2
import numpy as np

class LaserPlaneDetector:
    def __init__(self):
        # Laser detection parameters
        self.threshold_value = 200
        self.min_laser_width = 3
        self.max_laser_width = 50
        self.noise_filter_size = 3
        
        # HSV ranges for red laser (adjust based on your laser)
        self.lower_red1 = np.array([0, 120, 70])
        self.upper_red1 = np.array([10, 255, 255])
        self.lower_red2 = np.array([170, 120, 70])
        self.upper_red2 = np.array([180, 255, 255])
        
        # Processing flags
        self.use_hsv = True
        self.use_morphology = True
        self.subpixel_accuracy = True
        
        # Statistics
        self.last_detection_count = 0
        self.detection_history = []
    
    def detect_slit(self, frame):
        """
        Detect laser line in the frame and return list of (x, y) coordinates
        with sub-pixel accuracy
        """
        if frame is None:
            return []
        
        # Convert to appropriate color space
        if self.use_hsv:
            points = self._detect_hsv(frame)
        else:
            points = self._detect_grayscale(frame)
        
        # Filter and refine points
        if points and self.subpixel_accuracy:
            points = self._refine_subpixel(frame, points)
        
        # Update statistics
        self.last_detection_count = len(points)
        self.detection_history.append(len(points))
        if len(self.detection_history) > 100:
            self.detection_history.pop(0)
        
        return points
    
    def _detect_hsv(self, frame):
        """Detect laser using HSV color space"""
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        
        # Create mask for red laser
        mask1 = cv2.inRange(hsv, self.lower_red1, self.upper_red1)
        mask2 = cv2.inRange(hsv, self.lower_red2, self.upper_red2)
        mask = cv2.bitwise_or(mask1, mask2)
        
        # Apply morphological operations to clean up
        if self.use_morphology:
            kernel = np.ones((self.noise_filter_size, self.noise_filter_size), np.uint8)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        
        # Extract centerline
        points = self._extract_centerline(mask)
        return points
    
    def _detect_grayscale(self, frame):
        """Detect laser using grayscale intensity"""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        
        # Apply Gaussian blur to reduce noise
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        
        # Threshold to isolate laser
        _, binary = cv2.threshold(blurred, self.threshold_value, 255, cv2.THRESH_BINARY)
        
        # Apply morphological operations
        if self.use_morphology:
            kernel = np.ones((self.noise_filter_size, self.noise_filter_size), np.uint8)
            binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
            binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        
        # Extract centerline
        points = self._extract_centerline(binary)
        return points
    
    def _extract_centerline(self, binary_image):
        """Extract centerline from binary image"""
        height, width = binary_image.shape
        points = []
        
        # Scan each row
        for y in range(0, height, 2):  # Step of 2 for performance
            row = binary_image[y, :]
            
            # Find connected components in this row
            nonzero = np.where(row > 128)[0]
            
            if len(nonzero) >= self.min_laser_width:
                # Group connected pixels
                groups = []
                current_group = [nonzero[0]]
                
                for i in range(1, len(nonzero)):
                    if nonzero[i] - nonzero[i-1] <= 2:  # Connected
                        current_group.append(nonzero[i])
                    else:
                        if len(current_group) >= self.min_laser_width:
                            groups.append(current_group)
                        current_group = [nonzero[i]]
                
                if len(current_group) >= self.min_laser_width:
                    groups.append(current_group)
                
                # Process each laser stripe in this row
                for group in groups:
                    if self.min_laser_width <= len(group) <= self.max_laser_width:
                        # Calculate center using intensity-weighted average
                        intensities = row[group]
                        weighted_sum = np.sum(group * intensities)
                        total_intensity = np.sum(intensities)
                        
                        if total_intensity > 0:
                            center_x = weighted_sum / total_intensity
                            points.append((center_x, y))
        
        return points
    
    def _refine_subpixel(self, frame, points):
        """Refine point positions using sub-pixel accuracy"""
        if not points:
            return []
        
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        refined_points = []
        
        for x, y in points:
            ix, iy = int(x), int(y)
            
            # Ensure we're within image bounds
            if 1 <= ix < gray.shape[1]-1 and 1 <= iy < gray.shape[0]-1:
                # Extract 3x3 patch
                patch = gray[iy-1:iy+2, ix-1:ix+2].astype(np.float32)
                
                # Compute gradients
                dx = (patch[1, 2] - patch[1, 0]) / 2.0
                dy = (patch[2, 1] - patch[0, 1]) / 2.0
                dxx = patch[1, 2] - 2*patch[1, 1] + patch[1, 0]
                dyy = patch[2, 1] - 2*patch[1, 1] + patch[0, 1]
                dxy = (patch[2, 2] - patch[2, 0] - patch[0, 2] + patch[0, 0]) / 4.0
                
                # Solve for sub-pixel offset
                A = np.array([[dxx, dxy], [dxy, dyy]], dtype=np.float32)
                b = np.array([-dx, -dy], dtype=np.float32)
                
                if np.linalg.matrix_rank(A) == 2:
                    offset = np.linalg.solve(A, b)
                    
                    # Apply offset with constraints
                    offset_x = max(-0.5, min(0.5, offset[0]))
                    offset_y = max(-0.5, min(0.5, offset[1]))
                    
                    refined_x = x + offset_x
                    refined_y = y + offset_y
                    
                    # Validate refined point
                    if 0 <= refined_x < gray.shape[1] and 0 <= refined_y < gray.shape[0]:
                        refined_points.append((refined_x, refined_y))
                    else:
                        refined_points.append((x, y))
                else:
                    refined_points.append((x, y))
            else:
                refined_points.append((x, y))
        
        return refined_points
    
    def visualize_detection(self, frame, points=None):
        """Create visualization of laser detection"""
        if frame is None:
            return None
        
        vis = frame.copy()
        
        if points is None:
            points = self.detect_slit(frame)
        
        # Draw detected points
        for x, y in points:
            cv2.circle(vis, (int(x), int(y)), 2, (0, 255, 0), -1)
        
        # Draw statistics
        cv2.putText(vis, f"Points: {len(points)}", (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        
        # Draw center line
        h, w = vis.shape[:2]
        cv2.line(vis, (w//2, 0), (w//2, h), (255, 0, 0), 1)
        
        return vis
    
    def set_threshold(self, value):
        """Set threshold value for grayscale detection"""
        self.threshold_value = max(0, min(255, value))
    
    def get_threshold(self):
        """Get current threshold value"""
        return self.threshold_value
    
    def get_statistics(self):
        """Get detection statistics"""
        if not self.detection_history:
            avg_points = 0
        else:
            avg_points = np.mean(self.detection_history)
        
        return {
            "last_detection": self.last_detection_count,
            "average_points": float(avg_points),
            "history_length": len(self.detection_history),
            "parameters": {
                "threshold": self.threshold_value,
                "min_width": self.min_laser_width,
                "max_width": self.max_laser_width,
                "use_hsv": self.use_hsv,
                "subpixel_accuracy": self.subpixel_accuracy
            }
        }
    
    def auto_adjust_threshold(self, frame):
        """Automatically adjust threshold based on image statistics"""
        if frame is None:
            return False
        
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean_intensity = np.mean(gray)
        std_intensity = np.std(gray)
        
        # Set threshold to mean + 2*std (adaptive to lighting)
        new_threshold = min(250, mean_intensity + 2 * std_intensity)
        new_threshold = max(150, new_threshold)  # Minimum threshold
        
        self.threshold_value = int(new_threshold)
        return True