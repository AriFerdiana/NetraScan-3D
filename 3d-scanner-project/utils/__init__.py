# This file makes the utils directory a Python package
# It can be empty or contain package-level imports

__version__ = "1.0.0"
__author__ = "3D Scanner Project"
__description__ = "DIY 3D Laser Scanner Utilities"

# Import key classes for easier access
from .camera import Camera
from .calibration import CalibrationManager
from .laser_plane import LaserPlaneDetector
from .point_cloud import PointCloudManager
from .turntable import TurntableController
from .auto_calibration import AutoCalibration
from .scanner_logger import ScannerLogger

__all__ = [
    'Camera',
    'CalibrationManager',
    'LaserPlaneDetector',
    'PointCloudManager',
    'TurntableController',
    'AutoCalibration',
    'ScannerLogger'
]