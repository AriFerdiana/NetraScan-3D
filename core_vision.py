import cv2
import numpy as np
import os
import glob
import math

# --- CHARUCO PARAMETERS ---
CHARUCO_SQUARES_X = 6
CHARUCO_SQUARES_Y = 6
SQUARE_LENGTH = 15.0  # mm
MARKER_LENGTH = 11.0  # mm
DICTIONARY_ID = cv2.aruco.DICT_6X6_250

def get_charuco_board():
    """Returns the CharucoBoard and Dictionary handling different OpenCV versions"""
    try:
        # OpenCV >= 4.7
        dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARY_ID)
        board = cv2.aruco.CharucoBoard((CHARUCO_SQUARES_X, CHARUCO_SQUARES_Y), SQUARE_LENGTH, MARKER_LENGTH, dictionary)
        detector_params = cv2.aruco.DetectorParameters()
        detector = cv2.aruco.ArucoDetector(dictionary, detector_params)
        return board, dictionary, detector
    except AttributeError:
        # OpenCV < 4.7 (Legacy)
        dictionary = cv2.aruco.Dictionary_get(DICTIONARY_ID)
        board = cv2.aruco.CharucoBoard_create(CHARUCO_SQUARES_X, CHARUCO_SQUARES_Y, SQUARE_LENGTH, MARKER_LENGTH, dictionary)
        return board, dictionary, None

def calibrate_camera(image_folder, output_filepath="intrinsic.npz"):
    """
    Kamera Intrinsic Calibration menggunakan sekumpulan foto Charuco Board
    """
    board, dictionary, detector = get_charuco_board()
    
    all_charuco_corners = []
    all_charuco_ids = []
    image_size = None

    images = glob.glob(os.path.join(image_folder, '*.jpg'))
    if not images:
        return {"success": False, "error": f"No images found in {image_folder}"}

    for fname in images:
        img = cv2.imread(fname)
        if img is None: continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if image_size is None:
            image_size = gray.shape[::-1]

        # Detect markers
        if detector is not None:
            corners, ids, rejected = detector.detectMarkers(gray)
        else:
            detector_params = cv2.aruco.DetectorParameters_create()
            corners, ids, rejected = cv2.aruco.detectMarkers(gray, dictionary, parameters=detector_params)

        if ids is not None and len(ids) > 4:
            # Interpolate corners
            if detector is not None:
                ret, charuco_corners, charuco_ids = cv2.aruco.interpolateCornersCharuco(corners, ids, gray, board)
            else:
                ret, charuco_corners, charuco_ids = cv2.aruco.interpolateCornersCharuco(corners, ids, gray, board)

            if charuco_corners is not None and charuco_ids is not None and len(charuco_corners) > 3:
                all_charuco_corners.append(charuco_corners)
                all_charuco_ids.append(charuco_ids)

    if not all_charuco_corners:
        return {"success": False, "error": "Not enough corners detected in images."}

    # Calibrate
    try:
        if detector is not None:
            ret, mtx, dist, rvecs, tvecs = cv2.aruco.calibrateCameraCharuco(
                all_charuco_corners, all_charuco_ids, board, image_size, None, None
            )
        else:
            ret, mtx, dist, rvecs, tvecs = cv2.aruco.calibrateCameraCharuco(
                all_charuco_corners, all_charuco_ids, board, image_size, None, None
            )
            
        # Save results
        np.savez(output_filepath, mtx=mtx, dist=dist)
        
        return {
            "success": True, 
            "rms": ret, 
            "mtx": mtx.tolist(), 
            "dist": dist.tolist(),
            "images_used": len(all_charuco_corners)
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

def extract_laser_points(gray_on, gray_off, threshold=30):
    """
    Gunakan Difference Image (ON - OFF) untuk mendapatkan piksel laser.
    Mencari sub-pixel peak per baris (row).
    """
    diff = cv2.subtract(gray_on, gray_off)
    ret, mask = cv2.threshold(diff, threshold, 255, cv2.THRESH_TOZERO)
    
    points_2d = []
    
    # Process column by column (since camera usually sees vertical line scanning horizontally, or vice versa)
    # Assuming standard orientation: laser line is mostly vertical, we search row by row:
    h, w = diff.shape
    for y in range(h):
        row = mask[y, :]
        max_val = np.max(row)
        if max_val > threshold: # Threshold check
            x_max = np.argmax(row)
            
            # Simple Sub-pixel interpolation
            if 0 < x_max < w - 1:
                p_left = float(row[x_max - 1])
                p_center = float(row[x_max])
                p_right = float(row[x_max + 1])
                
                # Parabola fitting
                denom = 2.0 * (p_left - 2.0 * p_center + p_right)
                if denom != 0:
                    delta_x = (p_left - p_right) / denom
                    x_sub = x_max + delta_x
                    points_2d.append([x_sub, float(y)])
                else:
                    points_2d.append([float(x_max), float(y)])
            else:
                points_2d.append([float(x_max), float(y)])
                
    return np.array(points_2d, dtype=np.float32)

def calibrate_laser_plane(image_folder, intrinsic_file="intrinsic.npz", output_file="laser_plane.npz"):
    """
    Ekstrak koordinat 3D laser dari foto Checkerboard (laser on vs laser off).
    """
    if not os.path.exists(intrinsic_file):
        return {"success": False, "error": "Camera intrinsic calibration required first."}
        
    data = np.load(intrinsic_file)
    mtx, dist = data['mtx'], data['dist']
    
    board, dictionary, detector = get_charuco_board()
    
    files_on = sorted(glob.glob(os.path.join(image_folder, '*_on.jpg')))
    files_off = sorted(glob.glob(os.path.join(image_folder, '*_off.jpg')))
    
    if not files_on or not files_off or len(files_on) != len(files_off):
        return {"success": False, "error": "Mismatch or missing _on.jpg / _off.jpg image pairs."}
        
    all_3d_laser_points = []
    
    for fon, foff in zip(files_on, files_off):
        img_on = cv2.imread(fon, cv2.IMREAD_GRAYSCALE)
        img_off = cv2.imread(foff, cv2.IMREAD_GRAYSCALE)
        if img_on is None or img_off is None: continue
        
        # 1. Temukan pose papan dari gambar OFF
        if detector is not None:
            corners, ids, rejected = detector.detectMarkers(img_off)
        else:
            detector_params = cv2.aruco.DetectorParameters_create()
            corners, ids, rejected = cv2.aruco.detectMarkers(img_off, dictionary, parameters=detector_params)
            
        if ids is None or len(ids) < 4: continue
        
        ret, charuco_corners, charuco_ids = cv2.aruco.interpolateCornersCharuco(corners, ids, img_off, board)
        if not ret or charuco_corners is None or len(charuco_corners) < 4: continue
        
        # Estimasi Pose Board
        retval, rvec, tvec = cv2.aruco.estimatePoseCharucoBoard(charuco_corners, charuco_ids, board, mtx, dist, None, None)
        if not retval: continue
        
        R, _ = cv2.Rodrigues(rvec)
        # Bidang board (Z=0 di lokal), jadi normal = R[:, 2] dan point = tvec
        board_normal = R[:, 2].flatten()
        board_point = tvec.flatten()
        
        # 2. Ekstrak laser pixels (2D)
        pts_2d = extract_laser_points(img_on, img_off, threshold=40)
        if len(pts_2d) < 10: continue
        
        # 3. Ray-Plane Intersection untuk mendapatkan 3D points
        # Undistort 2D points to rays
        pts_2d_reshaped = pts_2d.reshape(-1, 1, 2)
        rays_norm = cv2.undistortPoints(pts_2d_reshaped, mtx, dist) # z=1 coord system
        
        for ray in rays_norm:
            vx, vy = ray[0,0], ray[0,1]
            ray_dir = np.array([vx, vy, 1.0])
            ray_dir = ray_dir / np.linalg.norm(ray_dir)
            
            # Intersection point P = c * ray_dir
            # (P - board_point) dot board_normal = 0
            # c * (ray_dir dot board_normal) = board_point dot board_normal
            denom = np.dot(ray_dir, board_normal)
            if abs(denom) > 1e-6:
                c = np.dot(board_point, board_normal) / denom
                if c > 0: # Point must be in front of camera
                    p3d = c * ray_dir
                    all_3d_laser_points.append(p3d)
                    
    if len(all_3d_laser_points) < 50:
        return {"success": False, "error": "Not enough 3D laser points extracted for fitting plane."}
        
    pts_3d = np.array(all_3d_laser_points)
    
    # Fit Plane (SVD)
    centroid = np.mean(pts_3d, axis=0)
    centered = pts_3d - centroid
    u, s, vh = np.linalg.svd(centered)
    
    laser_normal = vh[2, :] # Smallest singular value vector
    # Ensure normal points towards camera
    if laser_normal[2] < 0:
        laser_normal = -laser_normal
        
    d = -np.dot(laser_normal, centroid)
    
    np.savez(output_file, normal=laser_normal, d=d, centroid=centroid)
    return {
        "success": True, 
        "points_fitted": len(pts_3d),
        "normal": laser_normal.tolist(),
        "centroid": centroid.tolist()
    }

def calibrate_turntable(image_folder, intrinsic_file="intrinsic.npz", output_file="turntable_axis.npz"):
    """
    Estimasi axis of rotation berdasarkan deretan rotasi charuco board.
    Fit a 3D circle through the tvecs of the charuco board across rotation steps.
    """
    if not os.path.exists(intrinsic_file):
        return {"success": False, "error": "Camera intrinsic required."}
        
    data = np.load(intrinsic_file)
    mtx, dist = data['mtx'], data['dist']
    board, dictionary, detector = get_charuco_board()
    
    images = sorted(glob.glob(os.path.join(image_folder, '*.jpg')))
    if len(images) < 4:
        return {"success": False, "error": "Need at least 4 turntable images."}
        
    tvecs = []
    
    for fname in images:
        img = cv2.imread(fname, cv2.IMREAD_GRAYSCALE)
        if img is None: continue
        
        if detector is not None:
            corners, ids, rejected = detector.detectMarkers(img)
        else:
            detector_params = cv2.aruco.DetectorParameters_create()
            corners, ids, rejected = cv2.aruco.detectMarkers(img, dictionary, parameters=detector_params)
            
        if ids is not None and len(ids) >= 4:
            ret, charuco_corners, charuco_ids = cv2.aruco.interpolateCornersCharuco(corners, ids, img, board)
            if ret and charuco_corners is not None and len(charuco_corners) >= 4:
                retval, rvec, tvec = cv2.aruco.estimatePoseCharucoBoard(charuco_corners, charuco_ids, board, mtx, dist, None, None)
                if retval:
                    tvecs.append(tvec.flatten())
                    
    if len(tvecs) < 4:
        return {"success": False, "error": f"Only detected {len(tvecs)} poses. Need at least 4."}
        
    tvecs = np.array(tvecs)
    
    # 1. Fit plane to tvecs to find axis of rotation (normal)
    centroid = np.mean(tvecs, axis=0)
    centered = tvecs - centroid
    u, s, vh = np.linalg.svd(centered)
    axis_normal = vh[2, :] # normal vector of the table plane
    
    # Ensure axis points 'up' relative to camera Y-axis for standard conventions
    if axis_normal[1] > 0:
        axis_normal = -axis_normal
        
    # 2. Project points to the 2D plane defined by the axis normal to fit a 2D circle
    # Create local basis (u, v, n)
    v1 = vh[0, :]
    v2 = vh[1, :]
    
    pts_2d = np.array([[np.dot(p, v1), np.dot(p, v2)] for p in centered])
    
    # Fit circle to 2D points (x_c, y_c, r)
    def cirq_error(c, x, y):
        xc, yc, r = c
        return (x-xc)**2 + (y-yc)**2 - r**2
        
    from scipy.optimize import least_squares
    x_m, y_m = np.mean(pts_2d[:,0]), np.mean(pts_2d[:,1])
    est_r = np.mean(np.sqrt((pts_2d[:,0]-x_m)**2 + (pts_2d[:,1]-y_m)**2))
    
    res = least_squares(cirq_error, [0.0, 0.0, est_r], args=(pts_2d[:,0], pts_2d[:,1]))
    xc, yc, radius = res.x
    
    # 3. Elevate 2D center back to 3D center
    axis_point = centroid + xc * v1 + yc * v2
    
    np.savez(output_file, axis_direction=axis_normal, axis_point=axis_point, radius=radius)
    return {
        "success": True,
        "axis_direction": axis_normal.tolist(),
        "axis_point": axis_point.tolist(),
        "radius": radius
    }

def reconstruct_3d(laser_on_dir, laser_off_dir, intrinsic_file="intrinsic.npz", 
                   laser_file="laser_plane.npz", axis_file="turntable_axis.npz",
                   output_ply="scan_result.ply"):
    """
    Proses Utama: Iterasi seluruh foto laser_on dan laser_off.
    Lakukan Triangulation Ray-Plane Intersection, Putar ke Local Frame, Ekstrak Point Cloud.
    """
    if not os.path.exists(intrinsic_file) or not os.path.exists(laser_file) or not os.path.exists(axis_file):
        return {"success": False, "error": "Missing calibration files."}
        
    mtx, dist = np.load(intrinsic_file)['mtx'], np.load(intrinsic_file)['dist']
    laser_normal, laser_d = np.load(laser_file)['normal'], np.load(laser_file)['d']
    # Equation: x*nx + y*ny + z*nz + d = 0 => Ray dot n = -d (if point is C*Ray)
    
    axis_dir, axis_pt = np.load(axis_file)['axis_direction'], np.load(axis_file)['axis_point']
    
    # normalize axis direction
    axis_dir = axis_dir / np.linalg.norm(axis_dir)
    
    files_on = sorted(glob.glob(os.path.join(laser_on_dir, '*.jpg')))
    files_off = sorted(glob.glob(os.path.join(laser_off_dir, '*.jpg')))
    
    if len(files_on) == 0 or len(files_on) != len(files_off):
        return {"success": False, "error": f"Found mismatches or zero files. ON: {len(files_on)}, OFF: {len(files_off)}"}
        
    # Asumsikan rotasi merata 360 derajat sejumlah frame
    num_frames = len(files_on)
    step_angle = 360.0 / num_frames
    
    import cv2.aruco # just making sure it stays loaded
    from scipy.spatial.transform import Rotation as R
    
    all_3d_points = []
    
    for i, (fon, foff) in enumerate(zip(files_on, files_off)):
        img_on = cv2.imread(fon, cv2.IMREAD_GRAYSCALE)
        img_off = cv2.imread(foff, cv2.IMREAD_GRAYSCALE)
        if img_on is None or img_off is None: continue
        
        # 1. Image differencing
        pts_2d = extract_laser_points(img_on, img_off, threshold=30)
        if len(pts_2d) == 0: continue
        
        # 2. Undistort / Ray generation
        pts_2d_reshaped = pts_2d.reshape(-1, 1, 2)
        rays_norm = cv2.undistortPoints(pts_2d_reshaped, mtx, dist)
        
        # 3. Ray vs Laser Plane intersection
        # Plane: np.dot(P, laser_normal) + laser_d = 0
        # Ray: P = c * ray_dir
        # c * np.dot(ray_dir, laser_normal) = -laser_d
        frame_points = []
        for ray in rays_norm:
            vx, vy = ray[0,0], ray[0,1]
            ray_dir = np.array([vx, vy, 1.0])
            ray_dir = ray_dir / np.linalg.norm(ray_dir)
            
            denom = np.dot(ray_dir, laser_normal)
            if abs(denom) > 1e-6:
                c = -laser_d / denom
                if c > 0: # Ensure point is in front of camera
                    p3d = c * ray_dir
                    frame_points.append(p3d)
                    
        if not frame_points: continue
        
        frame_points_np = np.array(frame_points)
        
        # 4. Rotation Inverse around Turntable Axis
        # Current angle relative to start
        current_angle_deg = - (i * step_angle) # inverse rotate
        rot_vec = axis_dir * np.radians(current_angle_deg)
        rot_matrix = R.from_rotvec(rot_vec).as_matrix()
        
        # translate to center, rotate, translate back (or treat center as origin)
        # We store the point cloud relative to the turntable center
        centered_pts = frame_points_np - axis_pt
        rotated_pts = np.dot(centered_pts, rot_matrix.T)
        
        all_3d_points.extend(rotated_pts)

    if len(all_3d_points) == 0:
        return {"success": False, "error": "No valid 3D points could be triangulated."}
        
    all_3d_points = np.array(all_3d_points)
    
    # Save as .PLY
    header = f"""ply
format ascii 1.0
element vertex {len(all_3d_points)}
property float x
property float y
property float z
end_header
"""
    with open(output_ply, 'w') as f:
        f.write(header)
        for p in all_3d_points:
            f.write(f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}\n")
            
    return {"success": True, "points": len(all_3d_points), "file": output_ply}
