/* ===================================================
   PiScanner 3D — Frontend Logic
   Socket.IO + Scan Control + UI Updates
   =================================================== */

// ============ Socket.IO Connection ============
const socket = io();
let isScanning = false;
let laserState = true; // true = ON (relay OFF)

socket.on('connect', () => {
    addLog('Socket.IO terhubung', 'success');
});

socket.on('disconnect', () => {
    addLog('Socket.IO terputus', 'error');
    updateBadge('Disconnected', 'error');
});

// ============ Scan Events ============
socket.on('scan_status', (data) => {
    const status = data.status;
    const message = data.message || '';

    if (status === 'started') {
        setScanning(true);
        addLog(`🔬 ${message}`, 'info');
        updateBadge('Scanning...', 'scanning');
    } else if (status === 'completed') {
        setScanning(false);
        addLog(`✅ ${message}`, 'success');
        updateBadge('Scan Complete', '');
        document.getElementById('scanStatusText').textContent = 'Complete';
        document.getElementById('scanStatusText').style.color = 'var(--success)';
    } else if (status === 'cancelled') {
        setScanning(false);
        addLog(`⛔ ${message}`, 'warning');
        updateBadge('Cancelled', 'error');
        document.getElementById('scanStatusText').textContent = 'Cancelled';
        document.getElementById('scanStatusText').style.color = 'var(--warning)';
    } else if (status === 'error') {
        setScanning(false);
        addLog(`❌ ${message}`, 'error');
        updateBadge('Error', 'error');
        document.getElementById('scanStatusText').textContent = 'Error';
        document.getElementById('scanStatusText').style.color = 'var(--danger)';
    }
});

socket.on('scan_progress', (data) => {
    const pct = data.progress || 0;
    const current = data.current_step || 0;
    const total = data.total_steps || 360;
    const frames = data.frames_captured || 0;
    const angle = data.angle || 0;

    // Update progress bar
    const progressFill = document.getElementById('scanProgress');
    progressFill.style.width = pct.toFixed(1) + '%';
    progressFill.classList.add('active');

    // Update stats
    document.getElementById('progressPercent').textContent = Math.round(pct) + '%';
    document.getElementById('currentAngle').textContent = angle.toFixed(1) + '°';
    document.getElementById('frameCount').textContent = frames;
    document.getElementById('progressDetail').textContent = `${current} / ${total}`;
    document.getElementById('scanStatusText').textContent = 'Scanning';
    document.getElementById('scanStatusText').style.color = 'var(--accent-hover)';
});


// ============ Scan Control Functions ============
function startScan() {
    if (isScanning) return;

    addLog('Mengirim perintah scan...', 'info');

    fetch('/api/scan/start', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                addLog('Scan dimulai!', 'success');
            } else {
                addLog(`Gagal: ${data.error}`, 'error');
            }
        })
        .catch(err => {
            addLog(`Error: ${err.message}`, 'error');
        });
}

function stopScan() {
    addLog('Menghentikan scan...', 'warning');

    fetch('/api/scan/stop', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            addLog('Perintah stop terkirim', 'warning');
        })
        .catch(err => {
            addLog(`Error: ${err.message}`, 'error');
        });
}

function setScanning(state) {
    isScanning = state;

    const btnStart = document.getElementById('btnStartScan');
    const btnStop = document.getElementById('btnStopScan');
    const scanCard = btnStart.closest('.card');

    btnStart.disabled = state;
    btnStop.disabled = !state;

    if (state) {
        scanCard.classList.add('scanning-active');
    } else {
        scanCard.classList.remove('scanning-active');
        document.getElementById('scanProgress').classList.remove('active');
    }
}


// ============ Quick Controls ============
function homeMotor() {
    addLog('Homing motor...', 'info');
    fetch('/api/motor/home', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            if (data.success) addLog('Homing dimulai', 'success');
            else addLog(`Error: ${data.error}`, 'error');
        })
        .catch(err => addLog(`Error: ${err.message}`, 'error'));
}

function testMotor() {
    addLog('Testing motor...', 'info');
    fetch('/api/motor/test', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            if (data.success) addLog('Motor test dimulai', 'success');
            else addLog(`Error: ${data.error}`, 'error');
        })
        .catch(err => addLog(`Error: ${err.message}`, 'error'));
}

function toggleLaser() {
    const btn = document.getElementById('btnLaser');

    if (laserState) {
        // Turn laser OFF (relay ON)
        fetch('/api/relay/on', { method: 'POST' })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    laserState = false;
                    btn.textContent = '⚫ Laser OFF';
                    addLog('Laser dimatikan', 'info');
                }
            })
            .catch(err => addLog(`Error: ${err.message}`, 'error'));
    } else {
        // Turn laser ON (relay OFF)
        fetch('/api/relay/off', { method: 'POST' })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    laserState = true;
                    btn.textContent = '🔴 Laser ON';
                    addLog('Laser dinyalakan', 'success');
                }
            })
            .catch(err => addLog(`Error: ${err.message}`, 'error'));
    }
}


// ============ UI Helpers ============
function updateBadge(text, type) {
    const badge = document.getElementById('statusBadge');
    badge.className = 'badge';
    if (type) badge.classList.add(type);
    badge.innerHTML = `<span class="pulse-dot"></span>${text}`;
}

function addLog(message, type = 'info') {
    const container = document.getElementById('logContainer');
    const entry = document.createElement('div');
    const time = new Date().toLocaleTimeString('id-ID', { hour12: false });

    entry.className = `log-entry log-${type}`;
    entry.textContent = `[${time}] ${message}`;

    container.appendChild(entry);
    container.scrollTop = container.scrollHeight;

    // Limit log entries to last 100
    while (container.children.length > 100) {
        container.removeChild(container.firstChild);
    }
}

function clearLog() {
    const container = document.getElementById('logContainer');
    container.innerHTML = '<div class="log-entry log-info">Log cleared.</div>';
}


// ============ Status Polling ============
function pollStatus() {
    fetch('/api/status')
        .then(res => res.json())
        .then(data => {
            // Update camera status badge
            const camBadge = document.getElementById('cameraStatus');
            if (data.camera_active) {
                camBadge.textContent = 'Live';
                camBadge.style.color = 'var(--success)';
            } else {
                camBadge.textContent = 'Offline';
                camBadge.style.color = 'var(--danger)';
            }
        })
        .catch(() => {});
}

// Poll every 5 seconds
setInterval(pollStatus, 5000);


// ============ Camera Error Handling ============
const cameraFeed = document.getElementById('cameraFeed');
const videoOverlay = document.getElementById('videoOverlay');

cameraFeed.onerror = () => {
    videoOverlay.classList.add('active');
};

cameraFeed.onload = () => {
    videoOverlay.classList.remove('active');
};


// ============ Init ============
addLog('PiScanner 3D initialized', 'success');
pollStatus();
