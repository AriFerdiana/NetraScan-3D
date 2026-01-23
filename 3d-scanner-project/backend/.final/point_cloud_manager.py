import os
import time
import json
import numpy as np
from datetime import datetime

class PointCloudManager:
    def __init__(self, folder="scans"):
        self.folder = folder
        if not os.path.exists(folder):
            os.makedirs(folder)
    
    def save_scan(self, points_3d, scan_name=None):
        """
        Save point cloud to PLY format with optional colors
        """
        if not points_3d:
            return None
        
        if scan_name is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            scan_name = f"scan_{timestamp}"
        
        filename = f"{scan_name}.ply"
        filepath = os.path.join(self.folder, filename)
        
        try:
            # Convert to numpy array for easier processing
            points_array = np.array(points_3d, dtype=np.float32)
            
            # Calculate bounding box and center
            bbox_min = np.min(points_array, axis=0)
            bbox_max = np.max(points_array, axis=0)
            bbox_center = (bbox_min + bbox_max) / 2
            
            # Center the point cloud
            centered_points = points_array - bbox_center
            
            # Calculate colors based on height (Y coordinate)
            y_min = np.min(centered_points[:, 1])
            y_max = np.max(centered_points[:, 1])
            y_range = y_max - y_min if y_max > y_min else 1
            
            colors = []
            for point in centered_points:
                # Height-based coloring (blue to red gradient)
                normalized_y = (point[1] - y_min) / y_range
                
                # Blue (low) to Red (high) gradient
                r = int(255 * normalized_y)
                g = 0
                b = int(255 * (1 - normalized_y))
                
                colors.append([r, g, b])
            
            colors_array = np.array(colors, dtype=np.uint8)
            
            # Save as PLY with colors
            with open(filepath, 'w') as f:
                f.write("ply\n")
                f.write("format ascii 1.0\n")
                f.write(f"element vertex {len(centered_points)}\n")
                f.write("property float x\n")
                f.write("property float y\n")
                f.write("property float z\n")
                f.write("property uchar red\n")
                f.write("property uchar green\n")
                f.write("property uchar blue\n")
                f.write("end_header\n")
                
                for i in range(len(centered_points)):
                    point = centered_points[i]
                    color = colors_array[i]
                    f.write(f"{point[0]:.4f} {point[1]:.4f} {point[2]:.4f} "
                           f"{color[0]} {color[1]} {color[2]}\n")
            
            print(f"✅ Point cloud saved: {filename} ({len(points_3d)} points)")
            
            # Also save as NPZ for faster loading
            npz_path = os.path.join(self.folder, f"{scan_name}.npz")
            np.savez_compressed(npz_path, 
                               points=centered_points, 
                               colors=colors_array,
                               bbox_min=bbox_min,
                               bbox_max=bbox_max,
                               bbox_center=bbox_center)
            
            return filename
            
        except Exception as e:
            print(f"❌ Failed to save point cloud: {e}")
            return None
    
    def load_scan(self, filename, max_points=None):
        """
        Load point cloud from file
        """
        filepath = os.path.join(self.folder, filename)
        
        if not os.path.exists(filepath):
            print(f"❌ File not found: {filepath}")
            return []
        
        try:
            if filename.endswith('.npz'):
                # Load from NPZ format
                data = np.load(filepath)
                points = data['points']
                colors = data['colors']
                
                # Combine points and colors
                result = []
                for i in range(len(points)):
                    point = points[i].tolist()
                    color = colors[i].tolist()
                    result.append(point + color)  # [x, y, z, r, g, b]
                
            elif filename.endswith('.ply'):
                # Parse PLY file
                result = []
                with open(filepath, 'r') as f:
                    lines = f.readlines()
                
                # Find header end
                header_end = 0
                vertex_count = 0
                for i, line in enumerate(lines):
                    if 'element vertex' in line:
                        vertex_count = int(line.split()[-1])
                    if 'end_header' in line:
                        header_end = i + 1
                        break
                
                # Parse vertices
                for i in range(header_end, header_end + vertex_count):
                    if i >= len(lines):
                        break
                    
                    parts = lines[i].strip().split()
                    if len(parts) >= 3:
                        x = float(parts[0])
                        y = float(parts[1])
                        z = float(parts[2])
                        
                        if len(parts) >= 6:
                            r = int(parts[3])
                            g = int(parts[4])
                            b = int(parts[5])
                            result.append([x, y, z, r, g, b])
                        else:
                            result.append([x, y, z, 255, 0, 0])  # Default red
            
            # Limit number of points if requested
            if max_points and len(result) > max_points:
                step = len(result) // max_points
                result = result[::step]
            
            return result
            
        except Exception as e:
            print(f"❌ Failed to load point cloud: {e}")
            return []
    
    def get_scan_info(self, filename):
        """Get information about a scan file"""
        filepath = os.path.join(self.folder, filename)
        
        if not os.path.exists(filepath):
            return None
        
        try:
            stats = os.stat(filepath)
            
            if filename.endswith('.npz'):
                data = np.load(filepath)
                point_count = len(data['points'])
                bbox_min = data['bbox_min'].tolist()
                bbox_max = data['bbox_max'].tolist()
            elif filename.endswith('.ply'):
                # Count vertices in PLY file
                with open(filepath, 'r') as f:
                    lines = f.readlines()
                
                point_count = 0
                for line in lines:
                    if 'element vertex' in line:
                        point_count = int(line.split()[-1])
                        break
                
                bbox_min = None
                bbox_max = None
            
            return {
                "filename": filename,
                "file_size": stats.st_size,
                "point_count": point_count,
                "created": datetime.fromtimestamp(stats.st_ctime).isoformat(),
                "modified": datetime.fromtimestamp(stats.st_mtime).isoformat(),
                "bbox_min": bbox_min,
                "bbox_max": bbox_max
            }
            
        except Exception as e:
            print(f"❌ Failed to get scan info: {e}")
            return None
    
    def export_to_obj(self, ply_filename, obj_filename=None):
        """
        Convert PLY file to OBJ format for compatibility
        """
        ply_path = os.path.join(self.folder, ply_filename)
        
        if not os.path.exists(ply_path):
            return None
        
        if obj_filename is None:
            obj_filename = ply_filename.replace('.ply', '.obj')
        
        obj_path = os.path.join(self.folder, obj_filename)
        
        try:
            points = self.load_scan(ply_filename)
            
            with open(obj_path, 'w') as f:
                f.write("# 3D Scanner Point Cloud Export\n")
                f.write("# Generated by DIY 3D Scanner\n\n")
                
                # Write vertices
                for point in points:
                    f.write(f"v {point[0]:.6f} {point[1]:.6f} {point[2]:.6f}\n")
                
                # Write vertex colors (as comment)
                f.write("\n# Vertex colors\n")
                for i, point in enumerate(points, 1):
                    if len(point) >= 6:
                        r, g, b = point[3:6]
                        f.write(f"# vc {i} {r} {g} {b}\n")
            
            print(f"✅ Exported to OBJ: {obj_filename}")
            return obj_filename
            
        except Exception as e:
            print(f"❌ Failed to export to OBJ: {e}")
            return None
    
    def filter_point_cloud(self, points, method='statistical', params=None):
        """
        Apply filters to point cloud
        """
        if not points:
            return points
        
        points_array = np.array([p[:3] for p in points], dtype=np.float32)
        
        if method == 'statistical':
            # Statistical outlier removal
            if params is None:
                params = {'k': 20, 'std_ratio': 2.0}
            
            from scipy import spatial
            kdtree = spatial.KDTree(points_array)
            distances = []
            
            for i in range(len(points_array)):
                dists, _ = kdtree.query(points_array[i], params['k'])
                distances.append(np.mean(dists))
            
            distances = np.array(distances)
            mean_dist = np.mean(distances)
            std_dist = np.std(distances)
            
            # Filter points
            mask = distances < mean_dist + params['std_ratio'] * std_dist
            filtered_points = points_array[mask]
            
            # Convert back to list with colors
            result = []
            for i, keep in enumerate(mask):
                if keep and i < len(points):
                    result.append(points[i])
            
            return result
        
        elif method == 'radius':
            # Radius outlier removal
            if params is None:
                params = {'radius': 5.0, 'min_neighbors': 5}
            
            from scipy import spatial
            kdtree = spatial.KDTree(points_array)
            mask = []
            
            for i in range(len(points_array)):
                neighbors = kdtree.query_ball_point(points_array[i], params['radius'])
                if len(neighbors) >= params['min_neighbors']:
                    mask.append(True)
                else:
                    mask.append(False)
            
            # Convert back to list with colors
            result = []
            for i, keep in enumerate(mask):
                if keep and i < len(points):
                    result.append(points[i])
            
            return result
        
        return points  # Return original if method not recognized