// OICS Frontend Application
class OICSApp {
    constructor() {
        this.apiBase = '/api/v1/';
        this.socket = null;
        this.currentUser = null;
        this.currentClassroom = null;
        
        this.init();
    }
    
    async init() {
        // Check authentication
        await this.checkAuth();
        
        // Setup event listeners
        this.setupEventListeners();
        
        // Load initial data
        await this.loadInitialData();
    }
    
    async checkAuth() {
        const token = localStorage.getItem('access_token');
        
        if (!token) {
            this.showLogin();
            return;
        }
        
        try {
            const response = await fetch(`${this.apiBase}users/me/`, {
                headers: {
                    'Authorization': `Bearer ${token}`
                }
            });
            
            if (response.ok) {
                this.currentUser = await response.json();
                this.showDashboard();
            } else {
                this.showLogin();
            }
        } catch (error) {
            console.error('Auth check failed:', error);
            this.showLogin();
        }
    }
    
    async login(username, password) {
        try {
            const response = await fetch(`${this.apiBase}auth/login/`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ username, password })
            });
            
            if (response.ok) {
                const data = await response.json();
                
                // Save tokens
                localStorage.setItem('access_token', data.access);
                localStorage.setItem('refresh_token', data.refresh);
                
                this.currentUser = data.user;
                this.showDashboard();
                
                return { success: true };
            } else {
                const error = await response.json();
                return { success: false, error: error.error.message };
            }
        } catch (error) {
            return { success: false, error: 'Network error' };
        }
    }
    
    async loadClassrooms() {
        try {
            const response = await fetch(`${this.apiBase}classrooms/`, {
                headers: this.getAuthHeaders()
            });
            
            if (response.ok) {
                return await response.json();
            }
            return [];
        } catch (error) {
            console.error('Failed to load classrooms:', error);
            return [];
        }
    }
    
    async joinClassroom(classroomId, code) {
        try {
            const response = await fetch(`${this.apiBase}classrooms/${classroomId}/join/`, {
                method: 'POST',
                headers: this.getAuthHeaders(),
                body: JSON.stringify({ code })
            });
            
            if (response.ok) {
                return { success: true };
            } else {
                const error = await response.json();
                return { success: false, error: error.error.message };
            }
        } catch (error) {
            return { success: false, error: 'Network error' };
        }
    }
    
    connectWebSocket(classroomId) {
        if (this.socket) {
            this.socket.close();
        }
        
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/ws/classroom/${classroomId}/`;
        
        this.socket = new WebSocket(wsUrl);
        
        this.socket.onopen = () => {
            console.log('WebSocket connected');
            this.socket.send(JSON.stringify({
                type: 'join',
                user: this.currentUser.username
            }));
        };
        
        this.socket.onmessage = (event) => {
            const data = JSON.parse(event.data);
            this.handleWebSocketMessage(data);
        };
        
        this.socket.onclose = () => {
            console.log('WebSocket disconnected');
        };
    }
    
    handleWebSocketMessage(data) {
        switch (data.type) {
            case 'chat_message':
                this.displayChatMessage(data);
                break;
            case 'quiz_update':
                this.updateQuiz(data);
                break;
            case 'attendance_update':
                this.updateAttendance(data);
                break;
            case 'notice':
                this.showNotice(data);
                break;
        }
    }
    
    sendChatMessage(message) {
        if (this.socket && this.socket.readyState === WebSocket.OPEN) {
            this.socket.send(JSON.stringify({
                type: 'chat_message',
                message: message,
                classroom_id: this.currentClassroom
            }));
        }
    }
    
    getAuthHeaders() {
        const token = localStorage.getItem('access_token');
        return {
            'Authorization': `Bearer ${token}`,
            'Content-Type': 'application/json'
        };
    }
    
    // UI Methods
    showLogin() {
        document.getElementById('root').innerHTML = `
            <div class="login-container">
                <div class="card">
                    <div class="card-header bg-primary text-white">
                        <h4>OICS Login</h4>
                    </div>
                    <div class="card-body">
                        <form id="loginForm">
                            <div class="mb-3">
                                <label for="username" class="form-label">Username/Email</label>
                                <input type="text" class="form-control" id="username" required>
                            </div>
                            <div class="mb-3">
                                <label for="password" class="form-label">Password</label>
                                <input type="password" class="form-control" id="password" required>
                            </div>
                            <button type="submit" class="btn btn-primary w-100">Login</button>
                        </form>
                        <div id="loginError" class="alert alert-danger mt-3 d-none"></div>
                    </div>
                </div>
            </div>
        `;
        
        document.getElementById('loginForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            
            const username = document.getElementById('username').value;
            const password = document.getElementById('password').value;
            
            const result = await this.login(username, password);
            
            if (result.success) {
                document.getElementById('loginError').classList.add('d-none');
            } else {
                const errorDiv = document.getElementById('loginError');
                errorDiv.textContent = result.error;
                errorDiv.classList.remove('d-none');
            }
        });
    }
    
    showDashboard() {
        document.getElementById('root').innerHTML = `
            <div class="app-container">
                <nav class="navbar navbar-expand-lg navbar-dark bg-primary">
                    <div class="container-fluid">
                        <a class="navbar-brand" href="#">OICS</a>
                        <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navbarNav">
                            <span class="navbar-toggler-icon"></span>
                        </button>
                        <div class="collapse navbar-collapse" id="navbarNav">
                            <ul class="navbar-nav me-auto">
                                <li class="nav-item">
                                    <a class="nav-link active" href="#" data-view="dashboard">Dashboard</a>
                                </li>
                                <li class="nav-item">
                                    <a class="nav-link" href="#" data-view="classrooms">Classrooms</a>
                                </li>
                                <li class="nav-item">
                                    <a class="nav-link" href="#" data-view="lectures">Lectures</a>
                                </li>
                                <li class="nav-item">
                                    <a class="nav-link" href="#" data-view="quizzes">Quizzes</a>
                                </li>
                            </ul>
                            <div class="navbar-text">
                                <span class="me-3">${this.currentUser.display_name}</span>
                                <button class="btn btn-outline-light btn-sm" id="logoutBtn">Logout</button>
                            </div>
                        </div>
                    </div>
                </nav>
                
                <div class="container-fluid mt-3">
                    <div id="content">
                        <!-- Content will be loaded here -->
                    </div>
                </div>
                
                <!-- WebSocket status indicator -->
                <div id="wsStatus" class="position-fixed bottom-0 end-0 m-3">
                    <div class="badge bg-danger">Offline</div>
                </div>
            </div>
        `;
        
        // Load dashboard view
        this.loadView('dashboard');
        
        // Setup navigation
        document.querySelectorAll('[data-view]').forEach(link => {
            link.addEventListener('click', (e) => {
                e.preventDefault();
                const view = e.target.dataset.view;
                this.loadView(view);
            });
        });
        
        // Logout button
        document.getElementById('logoutBtn').addEventListener('click', () => {
            localStorage.removeItem('access_token');
            localStorage.removeItem('refresh_token');
            this.currentUser = null;
            this.showLogin();
        });
    }
    
    async loadView(view) {
        const content = document.getElementById('content');
        
        switch (view) {
            case 'dashboard':
                content.innerHTML = `
                    <div class="row">
                        <div class="col-md-8">
                            <div class="card">
                                <div class="card-header">
                                    <h5>Welcome, ${this.currentUser.first_name}!</h5>
                                </div>
                                <div class="card-body">
                                    <p>You are logged in as ${this.currentUser.user_type}.</p>
                                    <!-- Dashboard content will be loaded dynamically -->
                                </div>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div class="card">
                                <div class="card-header">
                                    <h5>Quick Actions</h5>
                                </div>
                                <div class="card-body">
                                    <div class="d-grid gap-2">
                                        <button class="btn btn-primary" data-action="create-classroom">Create Classroom</button>
                                        <button class="btn btn-success" data-action="upload-lecture">Upload Lecture</button>
                                        <button class="btn btn-info" data-action="create-quiz">Create Quiz</button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                `;
                break;
                
            case 'classrooms':
                const classrooms = await this.loadClassrooms();
                
                let classroomsHtml = '<div class="row">';
                
                if (classrooms.length > 0) {
                    classrooms.forEach(classroom => {
                        classroomsHtml += `
                            <div class="col-md-4 mb-3">
                                <div class="card">
                                    <div class="card-body">
                                        <h5 class="card-title">${classroom.name}</h5>
                                        <p class="card-text">${classroom.description || 'No description'}</p>
                                        <p><small>Code: ${classroom.code}</small></p>
                                        <button class="btn btn-sm btn-primary" data-enter-classroom="${classroom.id}">Enter</button>
                                    </div>
                                </div>
                            </div>
                        `;
                    });
                } else {
                    classroomsHtml = '<div class="col-12"><p>No classrooms found.</p></div>';
                }
                
                classroomsHtml += '</div>';
                
                content.innerHTML = `
                    <div class="d-flex justify-content-between align-items-center mb-3">
                        <h4>My Classrooms</h4>
                        <button class="btn btn-primary" data-action="create-classroom">New Classroom</button>
                    </div>
                    ${classroomsHtml}
                `;
                
                // Add event listeners for classroom buttons
                document.querySelectorAll('[data-enter-classroom]').forEach(button => {
                    button.addEventListener('click', (e) => {
                        const classroomId = e.target.dataset.enterClassroom;
                        this.enterClassroom(classroomId);
                    });
                });
                break;
        }
    }
    
    setupEventListeners() {
        // Global event listeners
    }
    
    async loadInitialData() {
        // Load initial data if needed
    }
}

// Initialize app when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    window.oicsApp = new OICSApp();
});