import numpy as np
import json
import os
import cv2

class CalibrationManager:
    def __init__(self):
        # Default parameters (will be updated during calibration)
        self.camera_matrix = np.array([
            [1000, 0, 640],
            [0, 1000, 360],
            [0, 0, 1]
        ], dtype=np.float32)
        
        self.dist_coeffs = np.zeros((5, 1), dtype=np.float32)
        
        # Laser plane parameters (ax + by + cz + d = 0)
        self.laser_plane = np.array([0, -1, 0, 60], dtype=np.float32)
        
        # Turntable center offset (mm)
        self.center_offset = np.array([0, 0, 200], dtype=np.float32)
        
        self.calibrated = False
    
    def set_calibration_data(self, camera_matrix, dist_coeffs, laser_params):
        """Set calibration data from auto-calibration"""
        self.camera_matrix = camera_matrix
        self.dist_coeffs = dist_coeffs
        self.laser_plane = laser_params
        self.calibrated = True
        print("✅ Calibration data updated")
    
    def set_parameters(self, focal_length, baseline, laser_angle):
        """Manually set calibration parameters"""
        self.camera_matrix[0, 0] = focal_length
        self.camera_matrix[1, 1] = focal_length
        self.laser_plane[3] = baseline
        
        # Convert laser angle to plane normal
        angle_rad = np.radians(laser_angle)
        self.laser_plane[0] = np.sin(angle_rad)
        self.laser_plane[2] = np.cos(angle_rad)
        
        print(f"📐 Manual calibration: f={focal_length}, b={baseline}, θ={laser_angle}°")
    
    def triangulate(self, points_2d, turntable_angle_deg):
        """
        Convert 2D pixel coordinates to 3D world coordinates
        using camera calibration and laser plane information
        """
        if not points_2d:
            return []
        
        points_3d = []
        theta = np.radians(turntable_angle_deg)
        
        # Undistort points
        points_2d_np = np.array(points_2d, dtype=np.float32).reshape(-1, 1, 2)
        undistorted_points = cv2.undistortPoints(
            points_2d_np, 
            self.camera_matrix, 
            self.dist_coeffs,
            P=self.camera_matrix
        )
        
        # For each point, compute ray and intersect with laser plane
        for pt in undistorted_points:
            x, y = pt[0]
            
            # Create ray in camera coordinates (z=1)
            ray_cam = np.array([x, y, 1.0])
            
            # Transform ray to world coordinates
            ray_world = np.linalg.inv(self.camera_matrix) @ ray_cam
            ray_world = ray_world / np.linalg.norm(ray_world)
            
            # Intersect ray with laser plane
            n = self.laser_plane[:3]  # Plane normal
            d = self.laser_plane[3]   # Plane distance
            
            denom = np.dot(n, ray_world)
            if abs(denom) > 1e-6:
                t = -d / denom
                point_cam = ray_world * t
                
                # Transform to turntable coordinate system
                # Rotate around Y-axis (turntable rotation)
                R = np.array([
                    [np.cos(theta), 0, np.sin(theta)],
                    [0, 1, 0],
                    [-np.sin(theta), 0, np.cos(theta)]
                ])
                
                point_world = R @ point_cam + self.center_offset
                
                # Convert to millimeters and apply scaling
                point_world *= 1000  # Convert meters to mm
                
                # Filter invalid points (behind camera, too far, etc.)
                if (point_world[2] > 0 and point_world[2] < 2000 and
                    abs(point_world[0]) < 500 and abs(point_world[1]) < 500):
                    points_3d.append(point_world.tolist())
        
        return points_3d
    
    def save_calibration(self, directory):
        """Save calibration data to JSON file"""
        data = {
            "camera_matrix": self.camera_matrix.tolist(),
            "dist_coeffs": self.dist_coeffs.tolist(),
            "laser_plane": self.laser_plane.tolist(),
            "center_offset": self.center_offset.tolist(),
            "calibrated": self.calibrated,
            "timestamp": np.datetime64('now').astype(str)
        }
        
        filepath = os.path.join(directory, "calibration.json")
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)
        
        print(f"💾 Calibration saved to {filepath}")
        return filepath
    
    def load_calibration(self, directory):
        """Load calibration data from JSON file"""
        filepath = os.path.join(directory, "calibration.json")
        
        if os.path.exists(filepath):
            with open(filepath, 'r') as f:
                data = json.load(f)
            
            self.camera_matrix = np.array(data["camera_matrix"], dtype=np.float32)
            self.dist_coeffs = np.array(data["dist_coeffs"], dtype=np.float32)
            self.laser_plane = np.array(data["laser_plane"], dtype=np.float32)
            self.center_offset = np.array(data["center_offset"], dtype=np.float32)
            self.calibrated = data["calibrated"]
            
            print(f"📂 Calibration loaded from {filepath}")
            return True
        
        return False
    
    def get_parameters(self):
        """Get current calibration parameters"""
        focal_length = self.camera_matrix[0, 0]
        baseline = abs(self.laser_plane[3])
        
        # Calculate laser angle from plane normal
        n = self.laser_plane[:3]
        if np.linalg.norm(n) > 0:
            n = n / np.linalg.norm(n)
            laser_angle = np.degrees(np.arctan2(n[0], n[2]))
        else:
            laser_angle = 30.0  # Default
        
        return {
            "focal_length_px": float(focal_length),
            "baseline_mm": float(baseline),
            "laser_angle_deg": float(laser_angle),
            "center_offset": self.center_offset.tolist(),
            "calibrated": self.calibrated,
            "image_center": [float(self.camera_matrix[0, 2]), 
                           float(self.camera_matrix[1, 2])]
        }
    
    def compute_reprojection_error(self, test_points_3d, test_points_2d):
        """Compute reprojection error to validate calibration"""
        if not test_points_3d or not test_points_2d:
            return None
        
        # Project 3D points back to 2D
        points_3d_np = np.array(test_points_3d, dtype=np.float32)
        rvec = np.zeros((3, 1), dtype=np.float32)
        tvec = np.zeros((3, 1), dtype=np.float32)
        
        projected_points, _ = cv2.projectPoints(
            points_3d_np, rvec, tvec, 
            self.camera_matrix, self.dist_coeffs
        )
        
        # Compute RMSE
        projected_points = projected_points.reshape(-1, 2)
        test_points_2d_np = np.array(test_points_2d, dtype=np.float32)
        
        errors = np.linalg.norm(projected_points - test_points_2d_np, axis=1)
        rmse = np.sqrt(np.mean(errors**2))
        
        return {
            "rmse_pixels": float(rmse),
            "max_error": float(np.max(errors)),
            "min_error": float(np.min(errors)),
            "mean_error": float(np.mean(errors))
        }