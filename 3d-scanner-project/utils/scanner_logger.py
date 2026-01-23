import logging
import os
from datetime import datetime
import json

class ScannerLogger:
    def __init__(self, log_dir="logs"):
        self.log_dir = log_dir
        self.setup_logging()
        
        # Statistics
        self.scan_count = 0
        self.error_count = 0
        self.total_points = 0
        self.total_scan_time = 0
        
    def setup_logging(self):
        """Setup logging configuration"""
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir)
        
        # Create log filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d")
        log_file = os.path.join(self.log_dir, f"scanner_{timestamp}.log")
        
        # Configure logging
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file, encoding='utf-8'),
                logging.StreamHandler()  # Also print to console
            ]
        )
        
        self.logger = logging.getLogger('3DScanner')
        self.logger.info("=" * 60)
        self.logger.info("3D Scanner Logging Initialized")
        self.logger.info("=" * 60)
    
    def log_info(self, message):
        """Log informational message"""
        self.logger.info(message)
    
    def log_warning(self, message):
        """Log warning message"""
        self.logger.warning(message)
    
    def log_error(self, message):
        """Log error message"""
        self.error_count += 1
        self.logger.error(message)
    
    def log_scan(self, angle, points_count, duration, status="completed"):
        """Log scan information"""
        self.scan_count += 1
        self.total_points += points_count
        self.total_scan_time += duration
        
        log_entry = {
            "scan_id": self.scan_count,
            "timestamp": datetime.now().isoformat(),
            "step_angle": angle,
            "points_count": points_count,
            "duration_seconds": duration,
            "status": status,
            "points_per_second": points_count / max(duration, 0.001)
        }
        
        self.logger.info(f"Scan #{self.scan_count}: {points_count} points in {duration}s "
                        f"({points_count/max(duration, 0.001):.1f} pts/sec)")
        
        # Save to JSON log file
        self._save_scan_log(log_entry)
    
    def log_calibration(self, calibration_type, parameters, success=True):
        """Log calibration event"""
        log_entry = {
            "type": calibration_type,
            "timestamp": datetime.now().isoformat(),
            "parameters": parameters,
            "success": success
        }
        
        if success:
            self.logger.info(f"Calibration {calibration_type} successful")
        else:
            self.logger.error(f"Calibration {calibration_type} failed")
        
        self._save_calibration_log(log_entry)
    
    def _save_scan_log(self, log_entry):
        """Save scan log to JSON file"""
        scan_log_file = os.path.join(self.log_dir, "scan_history.json")
        
        try:
            # Load existing logs
            logs = []
            if os.path.exists(scan_log_file):
                with open(scan_log_file, 'r') as f:
                    logs = json.load(f)
            
            # Add new log entry
            logs.append(log_entry)
            
            # Keep only last 100 scans
            if len(logs) > 100:
                logs = logs[-100:]
            
            # Save to file
            with open(scan_log_file, 'w') as f:
                json.dump(logs, f, indent=2)
                
        except Exception as e:
            self.logger.error(f"Failed to save scan log: {e}")
    
    def _save_calibration_log(self, log_entry):
        """Save calibration log to JSON file"""
        calib_log_file = os.path.join(self.log_dir, "calibration_history.json")
        
        try:
            # Load existing logs
            logs = []
            if os.path.exists(calib_log_file):
                with open(calib_log_file, 'r') as f:
                    logs = json.load(f)
            
            # Add new log entry
            logs.append(log_entry)
            
            # Keep only last 50 calibrations
            if len(logs) > 50:
                logs = logs[-50:]
            
            # Save to file
            with open(calib_log_file, 'w') as f:
                json.dump(logs, f, indent=2)
                
        except Exception as e:
            self.logger.error(f"Failed to save calibration log: {e}")
    
    def get_statistics(self):
        """Get scanner statistics"""
        avg_points_per_scan = 0
        avg_scan_time = 0
        
        if self.scan_count > 0:
            avg_points_per_scan = self.total_points / self.scan_count
            avg_scan_time = self.total_scan_time / self.scan_count
        
        return {
            "total_scans": self.scan_count,
            "total_points": self.total_points,
            "total_scan_time": self.total_scan_time,
            "average_points_per_scan": avg_points_per_scan,
            "average_scan_time": avg_scan_time,
            "error_count": self.error_count,
            "success_rate": 1 - (self.error_count / max(self.scan_count * 10, 1)),
            "log_directory": os.path.abspath(self.log_dir)
        }
    
    def generate_report(self):
        """Generate scanner performance report"""
        stats = self.get_statistics()
        
        report = "=" * 60 + "\n"
        report += "3D SCANNER PERFORMANCE REPORT\n"
        report += "=" * 60 + "\n\n"
        
        report += f"Total Scans: {stats['total_scans']}\n"
        report += f"Total Points: {stats['total_points']:,}\n"
        report += f"Total Scan Time: {stats['total_scan_time']:.1f} seconds\n"
        report += f"Average Points/Scan: {stats['average_points_per_scan']:,.0f}\n"
        report += f"Average Scan Time: {stats['average_scan_time']:.1f} seconds\n"
        report += f"Error Count: {stats['error_count']}\n"
        report += f"Success Rate: {stats['success_rate']*100:.1f}%\n"
        report += f"Log Directory: {stats['log_directory']}\n\n"
        
        if stats['total_scans'] > 0:
            efficiency = stats['total_points'] / max(stats['total_scan_time'], 0.001)
            report += f"Overall Efficiency: {efficiency:.1f} points/second\n"
        
        report += "=" * 60
        
        return report
    
    def clear_logs(self, days_old=30):
        """Clear log files older than specified days"""
        import time
        from pathlib import Path
        
        current_time = time.time()
        deleted_count = 0
        
        for log_file in Path(self.log_dir).glob("*.log"):
            if log_file.is_file():
                file_age = current_time - log_file.stat().st_mtime
                
                if file_age > (days_old * 24 * 3600):
                    try:
                        log_file.unlink()
                        deleted_count += 1
                        self.logger.info(f"Deleted old log file: {log_file.name}")
                    except Exception as e:
                        self.logger.error(f"Failed to delete {log_file.name}: {e}")
        
        return deleted_count