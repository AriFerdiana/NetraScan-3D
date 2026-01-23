// 3D Point Cloud Visualizer using Three.js

class PointCloudVisualizer {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.scene = null;
        this.camera = null;
        this.renderer = null;
        this.controls = null;
        this.pointCloud = null;
        this.points = [];
        
        this.init();
    }
    
    init() {
        if (!this.container) {
            console.error('Container not found');
            return;
        }
        
        // Create scene
        this.scene = new THREE.Scene();
        this.scene.background = new THREE.Color(0x0f172a);
        
        // Create camera
        this.camera = new THREE.PerspectiveCamera(
            75,
            this.container.clientWidth / this.container.clientHeight,
            0.1,
            1000
        );
        this.camera.position.set(5, 5, 5);
        
        // Create renderer
        this.renderer = new THREE.WebGLRenderer({ 
            antialias: true,
            alpha: true
        });
        this.renderer.setSize(this.container.clientWidth, this.container.clientHeight);
        this.renderer.setPixelRatio(window.devicePixelRatio);
        this.container.appendChild(this.renderer.domElement);
        
        // Add orbit controls
        this.controls = new THREE.OrbitControls(this.camera, this.renderer.domElement);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.05;
        
        // Add lighting
        const ambientLight = new THREE.AmbientLight(0xffffff, 0.6);
        this.scene.add(ambientLight);
        
        const directionalLight = new THREE.DirectionalLight(0xffffff, 0.8);
        directionalLight.position.set(10, 10, 5);
        this.scene.add(directionalLight);
        
        // Add coordinate axes helper
        const axesHelper = new THREE.AxesHelper(5);
        this.scene.add(axesHelper);
        
        // Add grid helper
        const gridHelper = new THREE.GridHelper(10, 10, 0x444444, 0x222222);
        this.scene.add(gridHelper);
        
        // Handle window resize
        window.addEventListener('resize', () => this.onWindowResize());
        
        // Start animation loop
        this.animate();
    }
    
    updatePointCloud(points) {
        // Clear existing point cloud
        if (this.pointCloud) {
            this.scene.remove(this.pointCloud);
            this.pointCloud.geometry.dispose();
            this.pointCloud.material.dispose();
        }
        
        if (!points || points.length === 0) {
            console.log('No points to visualize');
            return;
        }
        
        this.points = points;
        
        // Prepare geometry
        const geometry = new THREE.BufferGeometry();
        const positions = new Float32Array(points.length * 3);
        const colors = new Float32Array(points.length * 3);
        
        // Find bounds for normalization
        let minX = Infinity, maxX = -Infinity;
        let minY = Infinity, maxY = -Infinity;
        let minZ = Infinity, maxZ = -Infinity;
        
        for (let i = 0; i < points.length; i++) {
            const point = points[i];
            const x = point[0] || 0;
            const y = point[1] || 0;
            const z = point[2] || 0;
            
            minX = Math.min(minX, x);
            maxX = Math.max(maxX, x);
            minY = Math.min(minY, y);
            maxY = Math.max(maxY, y);
            minZ = Math.min(minZ, z);
            maxZ = Math.max(maxZ, z);
        }
        
        // Calculate center and scale
        const centerX = (minX + maxX) / 2;
        const centerY = (minY + maxY) / 2;
        const centerZ = (minZ + maxZ) / 2;
        
        const rangeX = maxX - minX;
        const rangeY = maxY - minY;
        const rangeZ = maxZ - minZ;
        const maxRange = Math.max(rangeX, rangeY, rangeZ);
        const scale = maxRange > 0 ? 10 / maxRange : 1;
        
        // Fill buffers
        for (let i = 0; i < points.length; i++) {
            const point = points[i];
            const idx = i * 3;
            
            // Normalize positions
            positions[idx] = ((point[0] || 0) - centerX) * scale;
            positions[idx + 1] = ((point[1] || 0) - centerY) * scale;
            positions[idx + 2] = ((point[2] || 0) - centerZ) * scale;
            
            // Set colors (use provided colors or generate based on height)
            if (point.length >= 6) {
                // Use provided RGB colors
                colors[idx] = (point[3] || 255) / 255;
                colors[idx + 1] = (point[4] || 0) / 255;
                colors[idx + 2] = (point[5] || 0) / 255;
            } else {
                // Generate color based on height (blue to red gradient)
                const normalizedY = (positions[idx + 1] + 5) / 10; // Normalize to 0-1
                colors[idx] = normalizedY; // Red increases with height
                colors[idx + 1] = 0;
                colors[idx + 2] = 1 - normalizedY; // Blue decreases with height
            }
        }
        
        geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        
        // Create material
        const material = new THREE.PointsMaterial({
            size: 0.05,
            vertexColors: true,
            transparent: true,
            opacity: 0.8
        });
        
        // Create point cloud
        this.pointCloud = new THREE.Points(geometry, material);
        this.scene.add(this.pointCloud);
        
        // Update info display
        this.updateInfoDisplay(points.length);
        
        console.log(`Point cloud updated: ${points.length} points`);
    }
    
    updateInfoDisplay(pointCount) {
        const infoElement = document.getElementById('pointCloudInfo');
        if (infoElement) {
            infoElement.innerHTML = `
                <div class="info-item">
                    <i class="fas fa-cube"></i>
                    <span>Points: ${pointCount.toLocaleString()}</span>
                </div>
                <div class="info-item">
                    <i class="fas fa-arrows-alt-h"></i>
                    <span>Click and drag to rotate</span>
                </div>
                <div class="info-item">
                    <i class="fas fa-mouse-pointer"></i>
                    <span>Scroll to zoom</span>
                </div>
            `;
        }
    }
    
    onWindowResize() {
        if (!this.camera || !this.renderer) return;
        
        this.camera.aspect = this.container.clientWidth / this.container.clientHeight;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(this.container.clientWidth, this.container.clientHeight);
    }
    
    animate() {
        requestAnimationFrame(() => this.animate());
        
        if (this.controls) {
            this.controls.update();
        }
        
        if (this.renderer && this.scene && this.camera) {
            this.renderer.render(this.scene, this.camera);
        }
    }
    
    resetView() {
        if (this.controls) {
            this.controls.reset();
        }
        
        if (this.camera) {
            this.camera.position.set(5, 5, 5);
            this.camera.lookAt(0, 0, 0);
        }
    }
    
    changePointSize(size) {
        if (this.pointCloud) {
            this.pointCloud.material.size = size;
            this.pointCloud.material.needsUpdate = true;
        }
    }
    
    changeColorMode(mode) {
        if (!this.pointCloud || !this.points.length) return;
        
        const geometry = this.pointCloud.geometry;
        const colors = geometry.attributes.color.array;
        
        switch(mode) {
            case 'height':
                // Color by height (Y coordinate)
                const positions = geometry.attributes.position.array;
                for (let i = 0; i < this.points.length; i++) {
                    const idx = i * 3;
                    const y = positions[idx + 1];
                    const normalizedY = (y + 5) / 10; // Normalize to 0-1
                    
                    colors[idx] = normalizedY; // Red
                    colors[idx + 1] = 0;
                    colors[idx + 2] = 1 - normalizedY; // Blue
                }
                break;
                
            case 'distance':
                // Color by distance from center
                for (let i = 0; i < this.points.length; i++) {
                    const idx = i * 3;
                    const x = positions[idx];
                    const y = positions[idx + 1];
                    const z = positions[idx + 2];
                    
                    const distance = Math.sqrt(x*x + y*y + z*z);
                    const normalizedDist = Math.min(distance / 10, 1);
                    
                    colors[idx] = 1 - normalizedDist; // Red decreases with distance
                    colors[idx + 1] = normalizedDist; // Green increases with distance
                    colors[idx + 2] = 0;
                }
                break;
                
            case 'single':
                // Single color
                for (let i = 0; i < this.points.length; i++) {
                    const idx = i * 3;
                    colors[idx] = 1;     // Red
                    colors[idx + 1] = 0; // Green
                    colors[idx + 2] = 0; // Blue
                }
                break;
        }
        
        geometry.attributes.color.needsUpdate = true;
    }
    
    exportScreenshot() {
        if (!this.renderer) return;
        
        // Create temporary link
        const link = document.createElement('a');
        link.style.display = 'none';
        document.body.appendChild(link);
        
        // Take screenshot
        this.renderer.render(this.scene, this.camera);
        const dataURL = this.renderer.domElement.toDataURL('image/png');
        
        // Trigger download
        link.href = dataURL;
        link.download = `pointcloud_${Date.now()}.png`;
        link.click();
        
        // Clean up
        document.body.removeChild(link);
    }
    
    getStats() {
        if (!this.pointCloud) {
            return { points: 0 };
        }
        
        const positions = this.pointCloud.geometry.attributes.position.array;
        let minX = Infinity, maxX = -Infinity;
        let minY = Infinity, maxY = -Infinity;
        let minZ = Infinity, maxZ = -Infinity;
        
        for (let i = 0; i < positions.length; i += 3) {
            const x = positions[i];
            const y = positions[i + 1];
            const z = positions[i + 2];
            
            minX = Math.min(minX, x);
            maxX = Math.max(maxX, x);
            minY = Math.min(minY, y);
            maxY = Math.max(maxY, y);
            minZ = Math.min(minZ, z);
            maxZ = Math.max(maxZ, z);
        }
        
        return {
            points: positions.length / 3,
            bounds: {
                x: { min: minX, max: maxX, range: maxX - minX },
                y: { min: minY, max: maxY, range: maxY - minY },
                z: { min: minZ, max: maxZ, range: maxZ - minZ }
            },
            center: {
                x: (minX + maxX) / 2,
                y: (minY + maxY) / 2,
                z: (minZ + maxZ) / 2
            }
        };
    }
    
    destroy() {
        // Clean up Three.js resources
        if (this.pointCloud) {
            this.scene.remove(this.pointCloud);
            this.pointCloud.geometry.dispose();
            this.pointCloud.material.dispose();
        }
        
        if (this.renderer) {
            this.renderer.dispose();
            this.container.removeChild(this.renderer.domElement);
        }
        
        if (this.controls) {
            this.controls.dispose();
        }
        
        window.removeEventListener('resize', () => this.onWindowResize());
    }
}

// Export for use in main.js
if (typeof module !== 'undefined' && module.exports) {
    module.exports = PointCloudVisualizer;
}