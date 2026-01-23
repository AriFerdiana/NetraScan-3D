// Main JavaScript file for 3D Scanner Web Interface

// --- GLOBAL VARIABLES ---
let socket = null;
let pointCloudVisualizer = null;
let currentScanData = null;
let systemStatus = {
    camera: false,
    turntable: false,
    laser: false,
    calibration: false
};

// --- DOM ELEMENTS ---
// Status elements
const statusIndicator = document.getElementById('statusIndicator');
const statusText = document.getElementById('statusText');
const systemHealth = document.getElementById('systemHealth');

// Modal elements (Hanya dideklarasikan satu kali di sini)
const modal = document.getElementById('customModal');
const modalTitle = document.getElementById('modalTitle');
const modalMessage = document.getElementById('modalMessage');
const modalIcon = document.getElementById('modalIcon');
const modalOkBtn = document.getElementById('modalOkBtn');       
const modalCancelBtn = document.getElementById('modalCancelBtn');

// Scan control elements
const startScanBtn = document.getElementById('startScanBtn');
const stopScanBtn = document.getElementById('stopScanBtn');
const pauseScanBtn = document.getElementById('pauseScanBtn');
const resumeScanBtn = document.getElementById('resumeScanBtn');
const scanModeSelect = document.getElementById('scanMode');
const stepAngleSelect = document.getElementById('stepAngle');
const scanRangeDiv = document.getElementById('scanRange');
const startAngleInput = document.getElementById('startAngle');
const endAngleInput = document.getElementById('endAngle');
const scanNameInput = document.getElementById('scanName');

// Progress elements
const progressFill = document.getElementById('progressFill');
const progressValue = document.getElementById('progressValue');
const pointCount = document.getElementById('pointCount');
const currentAngle = document.getElementById('currentAngle');
const timeElapsed = document.getElementById('timeElapsed');

// Manual control elements
const jogLeftBtn = document.getElementById('jogLeft');
const jogRightBtn = document.getElementById('jogRight');
const homeBtn = document.getElementById('homeBtn');
const moveToBtn = document.getElementById('moveToBtn');
const targetAngleInput = document.getElementById('targetAngle');

// Visualization elements
const pointCloudCanvas = document.getElementById('pointCloudCanvas');
const toggleLaserOverlay = document.getElementById('toggleLaserOverlay');
const videoStream = document.getElementById('videoStream');
const laserFeed = document.getElementById('laserFeed');

// Settings elements
const laserThreshold = document.getElementById('laserThreshold');
const baselineDistance = document.getElementById('baselineDistance');
const focalLength = document.getElementById('focalLength');
const saveSettingsBtn = document.getElementById('saveSettingsBtn');
const calibrateBtn = document.getElementById('calibrateBtn');

// --- INITIALIZATION ---
document.addEventListener('DOMContentLoaded', function() {
    console.log('3D Scanner Interface Initializing...');
    
    // Initialize WebSocket connection
    initializeSocket();
    
    // Initialize event listeners
    setupEventListeners();
    
    // Initialize 3D visualizer
    if (pointCloudCanvas) {
        pointCloudVisualizer = new PointCloudVisualizer('pointCloudCanvas');
    }
    
    // Load system status
    updateSystemStatus();
    
    // Load scan history
    loadScanHistory();
    
    // Update threshold display
    updateThresholdDisplay();
});

// --- WEBSOCKET HANDLING ---
function initializeSocket() {
    // Connect to Flask-SocketIO server
    socket = io();
    
    socket.on('connect', () => {
        console.log('✅ Connected to scanner server');
        updateConnectionStatus(true, 'Connected to Scanner');
        
        // Request initial data
        socket.emit('request_system_status');
        socket.emit('request_scan_presets');
    });
    
    socket.on('disconnect', () => {
        console.log('❌ Disconnected from server');
        updateConnectionStatus(false, 'Disconnected');
    });
    
    socket.on('connected', (data) => {
        console.log('Server:', data.message);
    });
    
    socket.on('system_status', (data) => {
        systemStatus = data;
        updateSystemStatusDisplay();
    });
    
    socket.on('scan_update', (data) => {
        updateScanProgress(data);
    });
    
    socket.on('scan_status', (data) => {
        if (data.status === 'returning_home') {
            // Update UI saat sedang kembali ke home
            const motorStatus = document.getElementById('motorStatus');
            if (motorStatus) {
                motorStatus.innerHTML = `<i class="fas fa-undo fa-spin"></i> Returning to Home`;
                motorStatus.classList.add('moving');
            }
            
            // Update progress jika ada
            if (data.steps_to_return) {
                console.log(`Returning ${data.steps_to_return} steps to home...`);
            }
        }
    });
    
    socket.on('scan_complete', (data) => {
        handleScanComplete(data);
    });
    
    socket.on('scan_error', (data) => {
        showModal('Scan Error', data.message, 'error');
    });
    
    socket.on('calibration_status', (data) => {
        updateCalibrationStatus(data);
    });
    
    socket.on('frame_data', (data) => {
        updateFrameData(data);
    });
    
    socket.on('pointcloud_data', (data) => {
        if (pointCloudVisualizer) {
            pointCloudVisualizer.updatePointCloud(data.points);
        }
    });
    
    socket.on('scan_presets', (data) => {
        // Update presets jika diperlukan
        console.log('Scan presets received:', data);
    });
}

// --- EVENT LISTENERS ---
function setupEventListeners() {
    // Scan mode toggle
    if (scanModeSelect) {
        scanModeSelect.addEventListener('change', function() {
            if (this.value === 'partial') {
                scanRangeDiv.style.display = 'block';
            } else {
                scanRangeDiv.style.display = 'none';
            }
        });
    }
    
    // Start scan button
    if (startScanBtn) {
        startScanBtn.addEventListener('click', startScan);
    }
    
    // Stop scan button
    if (stopScanBtn) {
        stopScanBtn.addEventListener('click', stopScan);
    }
    
    // Pause scan button
    if (pauseScanBtn) {
        pauseScanBtn.addEventListener('click', pauseScan);
    }
    
    // Resume scan button
    if (resumeScanBtn) {
        resumeScanBtn.addEventListener('click', resumeScan);
    }
    
    // Manual control buttons
    if (jogLeftBtn) jogLeftBtn.addEventListener('click', () => sendControl('left'));
    if (jogRightBtn) jogRightBtn.addEventListener('click', () => sendControl('right'));
    if (homeBtn) homeBtn.addEventListener('click', () => sendControl('home'));
    if (moveToBtn) moveToBtn.addEventListener('click', moveToAngle);
    
    // Laser overlay toggle
    if (toggleLaserOverlay) {
        toggleLaserOverlay.addEventListener('change', function() {
            if (this.checked) {
                videoStream.style.display = 'none';
                laserFeed.style.display = 'block';
                laserFeed.src = '/laser_overlay?t=' + new Date().getTime();
            } else {
                laserFeed.style.display = 'none';
                videoStream.style.display = 'block';
                videoStream.src = '/video_feed?t=' + new Date().getTime();
            }
        });
    }
    
    // Settings save
    if (saveSettingsBtn) {
        saveSettingsBtn.addEventListener('click', saveSettings);
    }
    
    // Calibration
    if (calibrateBtn) {
        calibrateBtn.addEventListener('click', startCalibration);
    }
    
    // Laser threshold slider
    if (laserThreshold) {
        laserThreshold.addEventListener('input', updateThresholdDisplay);
    }
    
    // Update ikon dan teks untuk preset
    document.querySelectorAll('.preset-btn').forEach(btn => {
        btn.addEventListener('click', function() {
            const angle = this.getAttribute('data-angle');
            stepAngleSelect.value = angle;
            
            // Update tombol preset styling
            document.querySelectorAll('.preset-btn').forEach(b => {
                b.classList.remove('active-preset');
            });
            this.classList.add('active-preset');
            
            showModal('Preset Loaded', 
                `Loaded ${this.textContent} preset`, 
                'success');
        });
    });
    
    // Return to home button
    const returnHomeBtn = document.getElementById('returnHomeBtn');
    if (returnHomeBtn) {
        returnHomeBtn.addEventListener('click', returnToHome);
    }
}

// --- SCAN FUNCTIONS ---
function startScan() {
    // Validate inputs
    const angle = parseFloat(stepAngleSelect.value);
    const scanMode = scanModeSelect.value;
    const scanName = scanNameInput.value || `scan_${Date.now()}`;
    
    let startAngle = 0;
    let endAngle = 360;
    
    if (scanMode === 'partial') {
        startAngle = parseFloat(startAngleInput.value) || 0;
        endAngle = parseFloat(endAngleInput.value) || 360;
        
        if (startAngle >= endAngle) {
            showModal('Invalid Range', 'Start angle must be less than end angle', 'error');
            return;
        }
    }
    
    if (angle <= 0 || angle > 360) {
        showModal('Invalid Angle', 'Step angle must be between 0.1 and 360 degrees', 'error');
        return;
    }
    
    // Prepare scan data
    const scanData = {
        angle: angle,
        range: scanMode,
        start_angle: startAngle,
        end_angle: endAngle,
        name: scanName
    };
    
    console.log('Starting scan with data:', scanData);
    
    // Update UI
    startScanBtn.disabled = true;
    startScanBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Starting...';
    
    // Send request to server
    fetch('/api/scan/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(scanData)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            // Show stop and pause buttons
            startScanBtn.style.display = 'none';
            stopScanBtn.style.display = 'flex';
            pauseScanBtn.style.display = 'flex';
            resumeScanBtn.style.display = 'none';
            
            // Reset progress
            resetProgress();
            
            showModal('Scan Started', 
                `Scan "${scanData.name}" started with ${angle}° step angle`, 
                'success');
        } else {
            showModal('Scan Failed', data.error || 'Unknown error', 'error');
            startScanBtn.disabled = false;
            startScanBtn.innerHTML = '<i class="fas fa-play-circle"></i> Start 3D Scan';
        }
    })
    .catch(error => {
        console.error('Start scan error:', error);
        showModal('Connection Error', 'Failed to connect to server', 'error');
        startScanBtn.disabled = false;
        startScanBtn.innerHTML = '<i class="fas fa-play-circle"></i> Start 3D Scan';
    });
}

function stopScan() {
    showConfirm(
        'Cancel Scan', 
        'Are you sure you want to cancel the current scan?\nThe turntable will return to home position.',
        function() {
            // Logika asli dipindah ke sini (callback)
            stopScanBtn.disabled = true;
            stopScanBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Stopping...';
            
            fetch('/api/scan/stop', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showModal('Scan Cancelled', 
                        data.message || 'Scan cancelled and returning to home...', 
                        'warning');
                } else {
                    showModal('Cancel Failed', data.error || 'Unknown error', 'error');
                    stopScanBtn.disabled = false;
                    stopScanBtn.innerHTML = '<i class="fas fa-stop-circle"></i> Cancel Scan';
                }
            })
            .catch(error => {
                console.error('Stop scan error:', error);
                showModal('Error', 'Failed to stop scan', 'error');
                stopScanBtn.disabled = false;
                stopScanBtn.innerHTML = '<i class="fas fa-stop-circle"></i> Cancel Scan';
            });
        }
    );
}

function pauseScan() {
    fetch('/api/scan/pause', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            pauseScanBtn.style.display = 'none';
            resumeScanBtn.style.display = 'flex';
            showModal('Scan Paused', 'Scan paused at current position', 'info');
        } else {
            showModal('Pause Failed', data.error || 'Unknown error', 'error');
        }
    })
    .catch(error => {
        console.error('Pause error:', error);
        showModal('Error', 'Failed to pause scan', 'error');
    });
}

function resumeScan() {
    fetch('/api/scan/resume', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            resumeScanBtn.style.display = 'none';
            pauseScanBtn.style.display = 'flex';
            showModal('Scan Resumed', 'Scan resumed from current position', 'success');
        } else {
            showModal('Resume Failed', data.error || 'Unknown error', 'error');
        }
    })
    .catch(error => {
        console.error('Resume error:', error);
        showModal('Error', 'Failed to resume scan', 'error');
    });
}

function returnToHome() {
    showConfirm(
        'Return Home', 
        'Return turntable to home position (0°)?',
        function() {
            fetch('/api/scan/return_home', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showModal('Returned Home', data.message, 'success');
                    updateCurrentPosition(0);
                } else {
                    showModal('Error', data.error, 'error');
                }
            })
            .catch(error => {
                console.error('Return home error:', error);
                showModal('Error', 'Failed to return home', 'error');
            });
        }
    );
}

function resetProgress() {
    progressFill.style.width = '0%';
    progressValue.textContent = '0%';
    pointCount.textContent = '0';
    currentAngle.textContent = '0°';
    timeElapsed.textContent = '0s';
    
    // Reset motor status
    const motorStatus = document.getElementById('motorStatus');
    if (motorStatus) {
        motorStatus.innerHTML = '<i class="fas fa-sync-alt fa-spin"></i> Initializing...';
        motorStatus.classList.add('moving');
    }
}

function updateScanProgress(data) {
    // Update progress bar
    progressFill.style.width = `${data.progress}%`;
    progressValue.textContent = `${data.progress.toFixed(1)}%`;
    
    // Update statistics
    pointCount.textContent = data.points_count.toLocaleString();
    currentAngle.textContent = `${data.angle.toFixed(1)}°`;
    timeElapsed.textContent = `${data.time_elapsed}s`;

    
    // Update motor status
    const motorStatus = document.getElementById('motorStatus');
    if (motorStatus) {
        motorStatus.innerHTML = '<i class="fas fa-sync-alt fa-spin"></i> Scanning';
        motorStatus.classList.add('moving');
    }
}

function handleScanComplete(data) {
    // Reset semua tombol scan
    startScanBtn.style.display = 'flex';
    startScanBtn.disabled = false;
    startScanBtn.innerHTML = '<i class="fas fa-play-circle"></i> Start 3D Scan';
    
    stopScanBtn.style.display = 'none';
    stopScanBtn.disabled = false;
    stopScanBtn.innerHTML = '<i class="fas fa-stop-circle"></i> Cancel Scan';
    
    pauseScanBtn.style.display = 'none';
    resumeScanBtn.style.display = 'none';
    
    // Reset motor status
    const motorStatus = document.getElementById('motorStatus');
    if (motorStatus) {
        if (data.status === 'cancelled') {
            motorStatus.innerHTML = '<i class="fas fa-undo"></i> Cancelled';
            motorStatus.classList.remove('moving');
        } else {
            motorStatus.innerHTML = '<i class="fas fa-check-circle"></i> Ready';
            motorStatus.classList.remove('moving');
        }
    }
    
    // Update position display
    if (data.final_position !== undefined) {
        updateCurrentPosition((data.final_position / 1600) * 360);
    }
    
    // Show result message
    if (data.status === 'cancelled') {
        showModal('Scan Cancelled', 
            data.message || 'Scan cancelled and turntable returned to home.', 
            'warning');
    } else if (data.status === 'completed' && data.filename) {
        showModal('Scan Complete!', 
            `Successfully captured ${data.total_points.toLocaleString()} points in ${data.duration}s. ` +
            `File saved as: ${data.filename}`, 
            'success');
        
        // Show download section
        const downloadSection = document.getElementById('downloadSection');
        const filenameDisplay = document.getElementById('filenameDisplay');
        
        if (downloadSection && filenameDisplay) {
            filenameDisplay.textContent = `${data.filename} (${data.total_points.toLocaleString()} points)`;
            downloadSection.style.display = 'block';
            
            // Update download link
            const downloadLink = document.getElementById('downloadLink');
            if (downloadLink) {
                downloadLink.href = `/api/download/${data.filename}`;
                downloadLink.download = data.filename;
            }
        }
        
        // Load point cloud for visualization
        if (pointCloudVisualizer && socket) {
            socket.emit('request_point_cloud', { scan_name: data.scan_name });
        }
        
        // Refresh scan history
        loadScanHistory();
    } else if (data.status === 'completed') {
        showModal('Scan Complete', 
            'Scan completed but no points were captured.', 
            'info');
    }
}

// --- MANUAL CONTROL FUNCTIONS ---
function sendControl(action) {
    // Disable buttons during movement
    const buttons = [jogLeftBtn, jogRightBtn, homeBtn, moveToBtn];
    buttons.forEach(btn => {
        if (btn) btn.disabled = true;
    });
    
    // Update status
    const motorStatus = document.getElementById('motorStatus');
    if (motorStatus) {
        motorStatus.innerHTML = '<i class="fas fa-arrows-alt-h"></i> Moving...';
        motorStatus.classList.add('moving');
    }
    
    // Prepare data
    const data = { action: action };
    
    // Add steps for jog buttons
    if (action === 'left' || action === 'right') {
        data.steps = 200; // Default jog steps
    }
    
    // Send command
    fetch('/api/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(data => {
        console.log('Control response:', data);
        
        // Update current angle display
        if (data.current_position !== undefined) {
            updateCurrentPosition((data.current_position / 1600) * 360);
        }
        
        if (data.angle !== undefined) {
            updateCurrentPosition(data.angle);
        }
    })
    .catch(error => {
        console.error('Control error:', error);
        showModal('Control Error', 'Failed to send control command', 'error');
    })
    .finally(() => {
        // Re-enable buttons after delay
        setTimeout(() => {
            buttons.forEach(btn => {
                if (btn) btn.disabled = false;
            });
            
            if (motorStatus) {
                motorStatus.innerHTML = '<i class="fas fa-check-circle"></i> Ready';
                motorStatus.classList.remove('moving');
            }
        }, 500);
    });
}

function moveToAngle() {
    const targetAngle = parseFloat(targetAngleInput.value);
    
    if (isNaN(targetAngle) || targetAngle < 0 || targetAngle > 360) {
        showModal('Invalid Angle', 'Please enter a valid angle between 0 and 360 degrees', 'error');
        return;
    }
    
    // Calculate steps
    const steps = Math.round((targetAngle / 360) * 1600);
    
    // Send command
    fetch('/api/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
            action: 'move_to',
            position: steps 
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            updateCurrentPosition(targetAngle);
            showModal('Move Complete', `Moved to ${targetAngle}°`, 'success');
        } else {
            showModal('Move Failed', data.error || 'Unknown error', 'error');
        }
    })
    .catch(error => {
        console.error('Move error:', error);
        showModal('Error', 'Failed to move to angle', 'error');
    });
}

function updateCurrentPosition(angle) {
    const currentPosElement = document.getElementById('currentPosition');
    if (currentPosElement) {
        currentPosElement.textContent = `${angle.toFixed(1)}°`;
    }
    
    // Juga update di current angle display
    const currentAngleElement = document.getElementById('currentAngle');
    if (currentAngleElement && !document.querySelector('.scan-control').style.display !== 'none') {
        currentAngleElement.textContent = `${angle.toFixed(1)}°`;
    }
}

// --- CALIBRATION FUNCTIONS ---
function startCalibration() {
    showConfirm(
        'Start Calibration',
        'Start automatic calibration? This will take several minutes.',
        function() {
            calibrateBtn.disabled = true;
            calibrateBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Calibrating...';
            
            fetch('/api/calibrate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mode: 'auto' })
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showModal('Calibration Started', 
                        'Automatic calibration in progress. Please wait...', 
                        'info');
                } else {
                    showModal('Calibration Failed', data.error || 'Unknown error', 'error');
                    calibrateBtn.disabled = false;
                    calibrateBtn.innerHTML = '<i class="fas fa-ruler-combined"></i> Calibrate';
                }
            })
            .catch(error => {
                console.error('Calibration error:', error);
                showModal('Calibration Error', 'Failed to start calibration', 'error');
                calibrateBtn.disabled = false;
                calibrateBtn.innerHTML = '<i class="fas fa-ruler-combined"></i> Calibrate';
            });
        }
    );
}

function updateCalibrationStatus(data) {
    const calibrationStatus = document.getElementById('calibrationStatus');
    const calibrationProgress = document.getElementById('calibrationProgress');
    const calibrationProgressText = document.getElementById('calibrationProgressText');
    
    if (calibrationStatus) {
        calibrationStatus.textContent = data.message;
    }
    
    if (data.status === 'completed') {
        calibrateBtn.disabled = false;
        calibrateBtn.innerHTML = '<i class="fas fa-ruler-combined"></i> Calibrate';
        
        if (calibrationProgress) {
            calibrationProgress.style.width = '100%';
        }
        if (calibrationProgressText) {
            calibrationProgressText.textContent = '100%';
        }
        
        showModal('Calibration Complete', 
            'Calibration completed successfully!', 
            'success');
    } else if (data.status === 'error') {
        calibrateBtn.disabled = false;
        calibrateBtn.innerHTML = '<i class="fas fa-ruler-combined"></i> Calibrate';
        
        showModal('Calibration Failed', data.message, 'error');
    } else if (data.progress !== undefined) {
        if (calibrationProgress) {
            calibrationProgress.style.width = `${data.progress}%`;
        }
        if (calibrationProgressText) {
            calibrationProgressText.textContent = `${data.progress}%`;
        }
    }
}

// --- SETTINGS FUNCTIONS ---
function saveSettings() {
    const settings = {
        laser_threshold: parseInt(laserThreshold.value),
        baseline: parseFloat(baselineDistance.value),
        focal_length: parseFloat(focalLength.value)
    };
    
    fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(settings)
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            showModal('Settings Saved', 'Scanner settings updated successfully', 'success');
        } else {
            showModal('Save Failed', data.error || 'Unknown error', 'error');
        }
    })
    .catch(error => {
        console.error('Save settings error:', error);
        showModal('Save Error', 'Failed to save settings', 'error');
    });
}

function loadSettings() {
    fetch('/api/settings')
    .then(response => response.json())
    .then(data => {
        if (data.success && data.settings) {
            const settings = data.settings;
            if (settings.laser_threshold !== undefined) {
                laserThreshold.value = settings.laser_threshold;
                updateThresholdDisplay();
            }
            if (settings.baseline !== undefined) {
                baselineDistance.value = settings.baseline;
            }
            if (settings.focal_length !== undefined) {
                focalLength.value = settings.focal_length;
            }
        }
    })
    .catch(error => {
        console.error('Load settings error:', error);
    });
}

function updateThresholdDisplay() {
    const thresholdValue = document.getElementById('thresholdValue');
    if (thresholdValue && laserThreshold) {
        thresholdValue.textContent = laserThreshold.value;
    }
}

// --- SCAN HISTORY ---
function loadScanHistory() {
    fetch('/api/scan/history')
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            updateScanHistoryList(data.scans);
        }
    })
    .catch(error => {
        console.error('Load history error:', error);
    });
}

function updateScanHistoryList(scans) {
    const historyList = document.getElementById('scanHistoryList');
    if (!historyList) return;
    
    historyList.innerHTML = '';
    
    if (!scans || scans.length === 0) {
        historyList.innerHTML = '<div class="empty-state">No scans yet</div>';
        return;
    }
    
    scans.forEach(scan => {
        const scanElement = document.createElement('div');
        scanElement.className = 'scan-history-item';
        
        const date = new Date(scan.created).toLocaleString();
        const sizeMB = (scan.size / (1024 * 1024)).toFixed(2);
        
        scanElement.innerHTML = `
            <div class="scan-info">
                <div class="scan-name">${scan.name}</div>
                <div class="scan-details">
                    <span class="scan-date">${date}</span>
                    <span class="scan-size">${sizeMB} MB</span>
                </div>
            </div>
            <div class="scan-actions">
                <button class="btn-small" onclick="downloadScan('${scan.name}')">
                    <i class="fas fa-download"></i>
                </button>
                <button class="btn-small" onclick="visualizeScan('${scan.name.replace('.ply', '').replace('.npz', '')}')">
                    <i class="fas fa-eye"></i>
                </button>
            </div>
        `;
        
        historyList.appendChild(scanElement);
    });
}

function downloadScan(filename) {
    window.location.href = `/api/download/${filename}`;
}

function visualizeScan(filename) {
    if (socket) {
        socket.emit('request_point_cloud', { scan_name: filename });
    }
}

// --- SYSTEM STATUS FUNCTIONS ---
function updateSystemStatus() {
    fetch('/api/system/status')
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            systemStatus = data.components;
            updateSystemStatusDisplay();
            
            if (data.current_position !== undefined) {
                updateCurrentPosition((data.current_position / 1600) * 360);
            }
        }
    })
    .catch(error => {
        console.error('System status error:', error);
    });
}

function updateSystemStatusDisplay() {
    
    // Update component status indicators
    Object.keys(systemStatus).forEach(component => {
        const indicator = document.getElementById(`${component}Status`);
        if (indicator) {
            if (systemStatus[component]) {
                indicator.className = 'status-indicator connected';
                indicator.title = `${component}: Connected`;
            } else {
                indicator.className = 'status-indicator';
                indicator.title = `${component}: Disconnected`;
            }
        }
        
        // Update status values
        const valueElement = document.getElementById(`${component}StatusValue`);
        if (valueElement) {
            if (systemStatus[component]) {
                valueElement.textContent = 'Online';
                valueElement.className = 'status-value success';
            } else {
                valueElement.textContent = 'Offline';
                valueElement.className = 'status-value error';
            }
        }
    });
}

function updateConnectionStatus(connected, message) {
    if (statusIndicator) {
        if (connected) {
            statusIndicator.className = 'status-indicator connected';
        } else {
            statusIndicator.className = 'status-indicator';
        }
    }
    
    if (statusText) {
        statusText.textContent = message;
    }
}

function updateFrameData(data) {
    // Update laser point count
    const laserPoints = document.getElementById('laserPoints');
    if (laserPoints) {
        laserPoints.textContent = data.points_count;
    }
}

// --- MODAL FUNCTIONS ---

// Fungsi untuk Info/Error/Success (Hanya tombol OK)
function showModal(title, message, type = 'info') {
    if (!modal) return;
    
    modalTitle.textContent = title;
    modalMessage.textContent = message;
    
    // Reset tombol
    modalCancelBtn.style.display = 'none';
    modalOkBtn.innerText = 'OK';
    modalOkBtn.onclick = closeModal; // Default behavior
    modalOkBtn.className = 'modal-btn'; // Reset class
    
    // Reset icon
    modalIcon.className = 'modal-icon';
    
    // Set icon based on type
    switch(type) {
        case 'error':
            modalIcon.classList.add('error');
            modalIcon.innerHTML = '<i class="fas fa-exclamation-triangle"></i>';
            modalOkBtn.classList.add('btn-error'); // Style merah untuk error
            break;
        case 'success':
            modalIcon.classList.add('success');
            modalIcon.innerHTML = '<i class="fas fa-check-circle"></i>';
            break;
        case 'warning':
            modalIcon.classList.add('warning');
            modalIcon.innerHTML = '<i class="fas fa-exclamation-circle"></i>';
            break;
        default:
            modalIcon.innerHTML = '<i class="fas fa-info-circle"></i>';
    }
    
    modal.classList.add('show');
    
    // Auto close only for pure success messages (optional)
    if (type === 'success') {
        setTimeout(() => {
            if (modal.classList.contains('show')) {
                closeModal();
            }
        }, 3000);
    }
}

// Fungsi Baru: Konfirmasi (Yes/No) dengan Callback
function showConfirm(title, message, onConfirm, type = 'warning') {
    if (!modal) return;

    modalTitle.textContent = title;
    modalMessage.textContent = message;

    // Tampilkan tombol Cancel
    modalCancelBtn.style.display = 'block';
    modalOkBtn.innerText = 'Confirm';
    
    // Setup Icon
    modalIcon.className = 'modal-icon';
    if (type === 'warning') {
        modalIcon.classList.add('warning');
        modalIcon.innerHTML = '<i class="fas fa-question-circle"></i>';
    } else {
        modalIcon.innerHTML = '<i class="fas fa-info-circle"></i>';
    }

    // Assign fungsi callback ke tombol OK
    modalOkBtn.onclick = function() {
        closeModal();
        if (onConfirm) onConfirm();
    };

    modal.classList.add('show');
}

function closeModal() {
    if (modal) {
        modal.classList.remove('show');
    }
}

// Close modal when clicking outside
if (modal) {
    modal.addEventListener('click', (e) => {
        if (e.target === modal) {
            closeModal();
        }
    });
}

// --- UTILITY FUNCTIONS ---
function formatBytes(bytes, decimals = 2) {
    if (bytes === 0) return '0 Bytes';
    
    const k = 1024;
    const dm = decimals < 0 ? 0 : decimals;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    
    return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
}

function formatTime(seconds) {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    
    if (hours > 0) {
        return `${hours}h ${minutes}m ${secs}s`;
    } else if (minutes > 0) {
        return `${minutes}m ${secs}s`;
    } else {
        return `${secs}s`;
    }
}

// --- EXPORT FUNCTIONS FOR HTML ---
window.downloadScan = downloadScan;
window.visualizeScan = visualizeScan;
window.closeModal = closeModal;
window.returnToHome = returnToHome;
window.showConfirm = showConfirm;