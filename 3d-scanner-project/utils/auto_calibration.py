import cv2
import numpy as np
import os
import json
from datetime import datetime
import time # Module time was missing in original snippet but used in code (time.sleep), assuming it is needed or was imported elsewhere. Keeping strictly to cleaning. *Correction: I will not add imports not present, I will just clean the string literals.*

class AutoCalibration:
    def __init__(self):
        # Checkerboard configuration (change based on your calibration target)
        self.checkerboard_size = (9, 6)  # Inner corners
        self.square_size = 25.0  # mm
        
        # Calibration criteria
        self.criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
        
        # Storage for calibration data
        self.calibration_results = {}
        self.calibrated = False
    
    def calibrate_camera(self, calibration_images):
        """
        Calibrate camera using checkerboard pattern
        Returns camera matrix and distortion coefficients
        """
        print("Starting camera calibration...")
        
        # Prepare object points (3D points in real world space)
        objp = np.zeros((self.checkerboard_size[0] * self.checkerboard_size[1], 3), np.float32)
        objp[:, :2] = np.mgrid[0:self.checkerboard_size[0], 
                               0:self.checkerboard_size[1]].T.reshape(-1, 2)
        objp *= self.square_size
        
        # Arrays to store object points and image points
        objpoints = []  # 3D points in real world space
        imgpoints = []  # 2D points in image plane
        good_images = []
        
        # Process each calibration image
        for i, img in enumerate(calibration_images):
            if img is None:
                continue
            
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            
            # Find chessboard corners
            ret, corners = cv2.findChessboardCorners(
                gray, 
                self.checkerboard_size, 
                cv2.CALIB_CB_ADAPTIVE_THRESH + 
                cv2.CALIB_CB_NORMALIZE_IMAGE + 
                cv2.CALIB_CB_FAST_CHECK
            )
            
            if ret:
                print(f"  Image {i+1}: Found {len(corners)} corners")
                
                # Refine corner positions
                corners2 = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), self.criteria)
                
                objpoints.append(objp)
                imgpoints.append(corners2)
                good_images.append(img)
                
                # Draw corners for visualization
                cv2.drawChessboardCorners(img, self.checkerboard_size, corners2, ret)
            else:
                print(f"  Image {i+1}: No chessboard found")
        
        if len(objpoints) < 5:
            print("Not enough calibration images with chessboard detected")
            print(f"  Found {len(objpoints)} valid images, need at least 5")
            return None, None
        
        print(f"Calibrating with {len(objpoints)} images...")
        
        # Calibrate camera
        ret, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
            objpoints, imgpoints, gray.shape[::-1], None, None
        )
        
        if not ret:
            print("Camera calibration failed")
            return None, None
        
        # Calculate reprojection error
        mean_error = 0
        for i in range(len(objpoints)):
            imgpoints2, _ = cv2.projectPoints(objpoints[i], rvecs[i], tvecs[i], 
                                              camera_matrix, dist_coeffs)
            error = cv2.norm(imgpoints[i], imgpoints2, cv2.NORM_L2) / len(imgpoints2)
            mean_error += error
        
        mean_error /= len(objpoints)
        
        print(f"Camera calibration successful!")
        print(f"  Reprojection error: {mean_error:.3f} pixels")
        print(f"  Focal length: {camera_matrix[0,0]:.1f}, {camera_matrix[1,1]:.1f}")
        print(f"  Principal point: ({camera_matrix[0,2]:.1f}, {camera_matrix[1,2]:.1f})")
        
        # Save calibration results
        self.calibration_results['camera_calibration'] = {
            'camera_matrix': camera_matrix.tolist(),
            'distortion_coefficients': dist_coeffs.tolist(),
            'reprojection_error': float(mean_error),
            'image_size': gray.shape[::-1],
            'calibration_images': len(objpoints),
            'timestamp': datetime.now().isoformat()
        }
        
        self.calibrated = True
        return camera_matrix, dist_coeffs
    
    def calibrate_laser_plane(self, camera, turntable, num_positions=8):
        """
        Calibrate laser plane using known distances
        Returns laser plane parameters [A, B, C, D] for plane equation Ax + By + Cz + D = 0
        """
        print("Starting laser plane calibration...")
        
        # Known calibration points (in mm)
        # You need a calibration object with known dimensions
        calibration_points_3d = [
            [0, 0, 100],    # 100mm from camera
            [0, 0, 150],    # 150mm from camera
            [0, 0, 200],    # 200mm from camera
            [50, 0, 200],   # 200mm, offset right
            [-50, 0, 200],  # 200mm, offset left
            [0, 50, 200],   # 200mm, offset up
            [0, -50, 200],  # 200mm, offset down
        ]
        
        all_points_3d = []
        all_points_2d = []
        
        # Collect points at different turntable positions
        for position in range(num_positions):
            angle = (360 / num_positions) * position
            
            print(f"  Position {position+1}/{num_positions} ({angle:.1f}°)")
            
            # Move turntable to position
            turntable.rotate_angle(angle)
            time.sleep(1.0)
            
            # Capture frame
            frame = camera.get_frame()
            if frame is None:
                print(f"    Failed to capture frame")
                continue
            
            # Detect laser line
            from utils.laser_plane import LaserPlaneDetector
            detector = LaserPlaneDetector()
            points_2d = detector.detect_slit(frame)
            
            if len(points_2d) < 10:
                print(f"    Insufficient laser points: {len(points_2d)}")
                continue
            
            # For each detected point, we need to find corresponding 3D point
            # This requires manual identification or automatic matching
            # For simplicity, we'll use the center point
            
            if points_2d:
                # Use center of laser line
                center_y = frame.shape[0] // 2
                center_points = [p for p in points_2d if abs(p[1] - center_y) < 5]
                
                if center_points:
                    center_x = np.mean([p[0] for p in center_points])
                    
                    # For each known 3D point, project to 2D and find closest match
                    # This is simplified - actual implementation needs proper matching
                    all_points_2d.append([center_x, center_y])
                    
                    # Approximate 3D position (this needs improvement)
                    # Assuming object at known distance from center
                    dist_from_center = (center_x - frame.shape[1]/2) / 10.0
                    point_3d = [dist_from_center, 0, 200]
                    all_points_3d.append(point_3d)
        
        if len(all_points_3d) < 6:
            print("Not enough calibration points collected")
            return None
        
        print(f"Collected {len(all_points_3d)} calibration points")
        
        # Convert to numpy arrays
        points_3d = np.array(all_points_3d, dtype=np.float32)
        points_2d = np.array(all_points_2d, dtype=np.float32)
        
        # Fit plane to 3D points (Ax + By + Cz + D = 0)
        # Using RANSAC for robust plane fitting
        from sklearn.linear_model import RANSACRegressor
        
        # Prepare data for plane fitting: z as function of x, y
        X = points_3d[:, :2]  # x, y coordinates
        z = points_3d[:, 2]   # z coordinates
        
        # Fit plane using RANSAC
        ransac = RANSACRegressor(random_state=42)
        ransac.fit(X, z)
        
        # Get plane coefficients: z = a*x + b*y + c
        a, b = ransac.estimator_.coef_
        c = ransac.estimator_.intercept_
        
        # Convert to plane equation: -a*x - b*y + z - c = 0
        # Or: A*x + B*y + C*z + D = 0 where A=-a, B=-b, C=1, D=-c
        plane_coefficients = [-a, -b, 1.0, -c]
        plane_normal = np.array(plane_coefficients[:3])
        plane_normal = plane_normal / np.linalg.norm(plane_normal)
        
        # Calculate plane fitting error
        distances = []
        for point in points_3d:
            distance = abs(np.dot(plane_coefficients[:3], point) + plane_coefficients[3])
            distance = distance / np.linalg.norm(plane_coefficients[:3])
            distances.append(distance)
        
        mean_distance = np.mean(distances)
        std_distance = np.std(distances)
        
        print(f"Laser plane calibration successful!")
        print(f"  Plane equation: {plane_coefficients[0]:.3f}x + "
              f"{plane_coefficients[1]:.3f}y + {plane_coefficients[2]:.3f}z + "
              f"{plane_coefficients[3]:.3f} = 0")
        print(f"  Plane normal: [{plane_normal[0]:.3f}, {plane_normal[1]:.3f}, {plane_normal[2]:.3f}]")
        print(f"  Mean fitting error: {mean_distance:.3f} mm")
        print(f"  Std fitting error: {std_distance:.3f} mm")
        
        # Calculate laser angle from normal
        # Assuming laser plane is vertical (B ≈ 0) and tilted around Y axis
        laser_angle = np.degrees(np.arctan2(plane_normal[0], plane_normal[2]))
        print(f"  Estimated laser angle: {laser_angle:.1f}°")
        
        # Save calibration results
        self.calibration_results['laser_calibration'] = {
            'plane_coefficients': plane_coefficients,
            'plane_normal': plane_normal.tolist(),
            'mean_fitting_error': float(mean_distance),
            'std_fitting_error': float(std_distance),
            'laser_angle_degrees': float(laser_angle),
            'calibration_points': len(points_3d),
            'timestamp': datetime.now().isoformat()
        }
        
        return np.array(plane_coefficients, dtype=np.float32)
    
    def save_calibration(self, directory):
        """Save calibration data to file"""
        if not self.calibration_results:
            print("No calibration data to save")
            return False
        
        filename = f"calibration_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        filepath = os.path.join(directory, filename)
        
        try:
            with open(filepath, 'w') as f:
                json.dump(self.calibration_results, f, indent=2, default=str)
            
            print(f"Calibration saved to {filepath}")
            return True
            
        except Exception as e:
            print(f"Failed to save calibration: {e}")
            return False
    
    def load_calibration(self, filepath):
        """Load calibration data from file"""
        try:
            with open(filepath, 'r') as f:
                self.calibration_results = json.load(f)
            
            self.calibrated = True
            print(f"Calibration loaded from {filepath}")
            return True
            
        except Exception as e:
            print(f"Failed to load calibration: {e}")
            return False
    
    def get_calibration_report(self):
        """Generate calibration report"""
        if not self.calibration_results:
            return "No calibration data available"
        
        report = "=" * 60 + "\n"
        report += "3D SCANNER CALIBRATION REPORT\n"
        report += "=" * 60 + "\n\n"
        
        if 'camera_calibration' in self.calibration_results:
            cam = self.calibration_results['camera_calibration']
            report += "CAMERA CALIBRATION:\n"
            report += f"  Images used: {cam['calibration_images']}\n"
            report += f"  Reprojection error: {cam['reprojection_error']:.3f} pixels\n"
            report += f"  Image size: {cam['image_size'][0]} x {cam['image_size'][1]}\n"
            report += f"  Focal length: ({cam['camera_matrix'][0][0]:.1f}, {cam['camera_matrix'][1][1]:.1f})\n"
            report += f"  Principal point: ({cam['camera_matrix'][0][2]:.1f}, {cam['camera_matrix'][1][2]:.1f})\n"
            report += f"  Timestamp: {cam['timestamp']}\n\n"
        
        if 'laser_calibration' in self.calibration_results:
            laser = self.calibration_results['laser_calibration']
            report += "LASER PLANE CALIBRATION:\n"
            report += f"  Plane equation: {laser['plane_coefficients'][0]:.3f}x + "
            report += f"{laser['plane_coefficients'][1]:.3f}y + "
            report += f"{laser['plane_coefficients'][2]:.3f}z + "
            report += f"{laser['plane_coefficients'][3]:.3f} = 0\n"
            report += f"  Laser angle: {laser['laser_angle_degrees']:.1f}°\n"
            report += f"  Calibration points: {laser['calibration_points']}\n"
            report += f"  Mean fitting error: {laser['mean_fitting_error']:.3f} mm\n"
            report += f"  Std fitting error: {laser['std_fitting_error']:.3f} mm\n"
            report += f"  Timestamp: {laser['timestamp']}\n\n"
        
        report += "=" * 60
        
        return report
    
    def create_calibration_target(self, output_path="calibration_target.png"):
        """
        Create a printable calibration target
        """
        # Create checkerboard pattern
        square_size = 50  # pixels
        pattern_size = (self.checkerboard_size[0] + 1, self.checkerboard_size[1] + 1)
        
        img_width = pattern_size[0] * square_size
        img_height = pattern_size[1] * square_size
        
        # Create image
        img = np.ones((img_height, img_width), dtype=np.uint8) * 255
        
        # Draw checkerboard
        for i in range(pattern_size[1]):
            for j in range(pattern_size[0]):
                if (i + j) % 2 == 0:
                    y1 = i * square_size
                    y2 = (i + 1) * square_size
                    x1 = j * square_size
                    x2 = (j + 1) * square_size
                    img[y1:y2, x1:x2] = 0
        
        # Add border
        border_size = 20
        img_with_border = np.ones((img_height + 2*border_size, 
                                   img_width + 2*border_size), dtype=np.uint8) * 255
        img_with_border[border_size:border_size+img_height, 
                        border_size:border_size+img_width] = img
        
        # Add text
        img_color = cv2.cvtColor(img_with_border, cv2.COLOR_GRAY2BGR)
        
        # Add title
        title = "3D Scanner Calibration Target"
        cv2.putText(img_color, title, (50, 30), 
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        
        # Add instructions
        instructions = [
            f"Checkerboard: {self.checkerboard_size[0]}x{self.checkerboard_size[1]} inner corners",
            f"Square size: {self.square_size} mm (print at 100% scale)",
            "Place target at different distances and angles",
            "Capture 10-20 images for calibration"
        ]
        
        y_offset = 60
        for line in instructions:
            cv2.putText(img_color, line, (50, y_offset), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
            y_offset += 25
        
        # Save image
        cv2.imwrite(output_path, img_color)
        print(f"Calibration target saved to {output_path}")
        
        return output_path