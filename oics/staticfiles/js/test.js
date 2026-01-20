// ==================== GLOBAL VARIABLES ====================
let CONFIG = {};
let sockets = {
    classroom: null,
    teacher: null,
    whiteboard: null,
    screenShare: null,
    breakout: null
};

let realtimeData = {
    pollResults: {},
    quizResults: {},
    chatMessages: [],
    activeUsers: new Set(),
    messageCount: 0,
    voteCount: 0,
    startTime: Date.now(),
    testResults: {},
    whiteboardData: []
};

let pollChart = null;
let analyticsChart = null;

// Whiteboard variables
let whiteboardTool = 'pen';
let whiteboardColor = '#000000';
let brushSize = 3;
let isDrawing = false;
let lastX = 0;
let lastY = 0;
let canvas = null;
let ctx = null;

// ==================== LOGGING SYSTEM ====================
function log(message, type = 'info', details = null) {
    const timestamp = new Date().toLocaleTimeString();
    const logEntry = document.createElement('div');
    logEntry.className = `log-entry log-${type}`;
    
    let logMessage = `<strong>[${timestamp}]</strong> ${message}`;
    if (details) {
        logMessage += `<br><small style="opacity: 0.7;">${JSON.stringify(details)}</small>`;
    }
    
    logEntry.innerHTML = logMessage;
    const logOutput = document.getElementById('logOutput');
    if (logOutput) {
        logOutput.appendChild(logEntry);
        logOutput.scrollTop = logOutput.scrollHeight;
    }
    
    console.log(`[${type.toUpperCase()}] ${message}`, details || '');
}

function clearLogs() {
    const logOutput = document.getElementById('logOutput');
    if (logOutput) {
        logOutput.innerHTML = '';
    }
    log('Logs cleared', 'warning');
}

// ==================== CONNECTION MANAGEMENT ====================
function updateConnectionStatus(type, connected, details = '') {
    const statusElement = document.getElementById(`${type}Status`);
    if (!statusElement) return;
    
    const dot = statusElement.querySelector('.status-dot');
    const text = statusElement.querySelector('small');
    
    if (connected) {
        dot.className = 'status-dot connected';
        statusElement.style.background = 'linear-gradient(to right, #d4edda, #c3e6cb)';
        if (text) text.textContent = details || 'Connected';
    } else {
        dot.className = 'status-dot disconnected';
        statusElement.style.background = '#f8f9fa';
        if (text) text.textContent = details || 'Disconnected';
    }
}

function connectWebSocket(type, url, handlers = {}) {
    return new Promise((resolve, reject) => {
        if (sockets[type] && sockets[type].readyState === WebSocket.OPEN) {
            resolve(sockets[type]);
            return;
        }

        log(`Connecting to ${type} WebSocket...`, 'info', { url });
        updateConnectionStatus(type, false, 'Connecting...');

        sockets[type] = new WebSocket(url);
        sockets[type].type = type;

        // Default handlers
        const defaultHandlers = {
            onopen: () => {
                log(`✅ ${type} WebSocket connected`, 'success');
                updateConnectionStatus(type, true, 'Connected');
                resolve(sockets[type]);
            },
            onmessage: (event) => {
                try {
                    const data = JSON.parse(event.data);
                    handleWebSocketMessage(type, data);
                } catch (e) {
                    log(`❌ Invalid JSON from ${type}: ${event.data}`, 'error');
                }
            },
            onclose: (event) => {
                log(`🔌 ${type} WebSocket disconnected: ${event.code}`, 'warning');
                updateConnectionStatus(type, false, 'Disconnected');
            },
            onerror: (error) => {
                log(`💥 ${type} WebSocket error`, 'error', error);
                updateConnectionStatus(type, false, 'Error');
                reject(error);
            }
        };

        // Apply handlers
        Object.assign(sockets[type], { ...defaultHandlers, ...handlers });
    });
}

// ==================== MAIN CONNECTIONS ====================
async function connectAllSockets() {
    log('=== CONNECTING ALL WEB SOCKETS ===', 'info');
    
    try {
        // Connect to classroom WebSocket
        await connectWebSocket('classroom', 
            `${CONFIG.wsBaseUrl}/ws/classroom/${CONFIG.classroomId}/`);
        
        // Connect to teacher WebSocket if user is teacher
        if (CONFIG.userType === 'teacher') {
            await connectWebSocket('teacher',
                `${CONFIG.wsBaseUrl}/ws/teacher/${CONFIG.classroomId}/`);
        }
        
        // Connect to whiteboard if whiteboard ID exists
        if (CONFIG.testData.whiteboard_id) {
            await connectWebSocket('whiteboard',
                `${CONFIG.wsBaseUrl}/ws/whiteboard/${CONFIG.testData.whiteboard_id}/`);
        }
        
        log('All WebSockets connected successfully!', 'success');
    } catch (error) {
        log('Failed to connect all WebSockets', 'error', error);
    }
}

function disconnectAllSockets() {
    Object.keys(sockets).forEach(type => {
        if (sockets[type]) {
            sockets[type].close();
            sockets[type] = null;
            updateConnectionStatus(type, false, 'Disconnected');
        }
    });
    log('All WebSockets disconnected', 'warning');
}

// ==================== WEB SOCKET MESSAGE HANDLER ====================
function handleWebSocketMessage(type, data) {
    log(`📨 ${type} received: ${data.type}`, 'info', data);
    
    switch (data.type) {
        case 'connection_established':
            log(`Connected as ${data.user}`, 'success');
            break;
            
        case 'chat_message':
            displayChatMessage(data);
            realtimeData.messageCount++;
            updateAnalytics();
            break;
            
        case 'poll_started':
            log(`📊 New poll started: ${data.poll.title}`, 'success');
            displayPoll(data.poll);
            break;
            
        case 'poll_ended':
            log(`📊 Poll ended with ${data.total_votes} votes`, 'info');
            displayPollResults(data.results);
            break;
            
        case 'poll_update':
            updatePollResults(data);
            break;
            
        case 'quiz_started':
            log(`📝 Quiz started: ${data.quiz_id}`, 'success');
            break;
            
        case 'quiz_result':
            displayQuizResults(data);
            break;
            
        case 'whiteboard_update':
            updateWhiteboard(data);
            break;
            
        case 'announcement':
            showAnnouncement(data);
            break;
            
        case 'user_joined':
            realtimeData.activeUsers.add(data.user);
            updateAnalytics();
            log(`👋 ${data.user} joined`, 'info');
            break;
            
        case 'user_left':
            realtimeData.activeUsers.delete(data.user);
            updateAnalytics();
            log(`👋 ${data.user} left`, 'info');
            break;
            
        case 'typing_indicator':
            log(`⌨️ ${data.user} is ${data.is_typing ? 'typing...' : 'not typing'}`, 'debug');
            break;
            
        case 'raise_hand':
            log(`✋ ${data.user} ${data.is_raised ? 'raised' : 'lowered'} hand`, 'info');
            break;
            
        case 'reaction_update':
            log(`❤️ ${data.user} ${data.action} reaction ${data.emoji}`, 'debug');
            break;
            
        default:
            log(`Unknown message type: ${data.type}`, 'warning', data);
    }
}

// ==================== POLL FUNCTIONS ====================
function displayPoll(pollData) {
    const pollResults = document.getElementById('pollResults');
    if (!pollResults) return;
    
    pollResults.innerHTML = '';
    
    pollData.options.forEach((option, index) => {
        const optionDiv = document.createElement('div');
        optionDiv.className = 'poll-option';
        optionDiv.innerHTML = `
            <strong>${option}</strong>
            <div class="progress-bar">
                <div class="progress-fill" id="pollProgress${index}" style="width: 0%"></div>
            </div>
            <small id="pollCount${index}">0 votes (0%)</small>
        `;
        pollResults.appendChild(optionDiv);
    });
    
    initializePollChart(pollData.options);
}

function votePoll(optionIndex) {
    if (!sockets.classroom || sockets.classroom.readyState !== WebSocket.OPEN) {
        log('Classroom WebSocket not connected', 'error');
        return;
    }
    
    const voteData = {
        type: 'poll_vote',
        poll_id: CONFIG.testData.poll_id,
        option_ids: [optionIndex],
        timestamp: new Date().toISOString()
    };
    
    sockets.classroom.send(JSON.stringify(voteData));
    log(`Voted for option ${optionIndex}`, 'success');
    realtimeData.voteCount++;
    updateAnalytics();
}

function updatePollResults(data) {
    if (data.results) {
        realtimeData.pollResults = data.results;
        updatePollChart();
    }
}

function initializePollChart(options) {
    const ctx = document.getElementById('pollChart');
    if (!ctx) return;
    
    pollChart = new Chart(ctx.getContext('2d'), {
        type: 'bar',
        data: {
            labels: options,
            datasets: [{
                label: 'Votes',
                data: options.map(() => 0),
                backgroundColor: [
                    '#4a6fa5', '#28a745', '#ffc107', '#dc3545', '#17a2b8', '#6c757d'
                ],
                borderWidth: 1
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: {
                        stepSize: 1
                    }
                }
            }
        }
    });
}

function updatePollChart() {
    if (!pollChart) return;
    
    const votes = Object.values(realtimeData.pollResults);
    pollChart.data.datasets[0].data = votes;
    pollChart.update();
    
    votes.forEach((vote, index) => {
        const total = votes.reduce((a, b) => a + b, 0);
        const percentage = total > 0 ? (vote / total * 100) : 0;
        
        const progressBar = document.getElementById(`pollProgress${index}`);
        const countText = document.getElementById(`pollCount${index}`);
        
        if (progressBar) {
            progressBar.style.width = `${percentage}%`;
        }
        if (countText) {
            countText.textContent = `${vote} votes (${percentage.toFixed(1)}%)`;
        }
    });
}

// ==================== CHAT FUNCTIONS ====================
function sendChatMessage() {
    const messageInput = document.getElementById('chatMessage');
    if (!messageInput) return;
    
    const message = messageInput.value.trim();
    
    if (!message) {
        alert('Please enter a message');
        return;
    }
    
    if (!sockets.classroom || sockets.classroom.readyState !== WebSocket.OPEN) {
        log('Classroom WebSocket not connected', 'error');
        return;
    }
    
    const chatData = {
        type: 'chat_message',
        message: message,
        message_type: 'text',
        timestamp: new Date().toISOString()
    };
    
    sockets.classroom.send(JSON.stringify(chatData));
    messageInput.value = '';
    log(`Sent chat message: ${message}`, 'success');
}

function displayChatMessage(data) {
    const chatDisplay = document.getElementById('chatDisplay');
    if (!chatDisplay) return;
    
    const messageDiv = document.createElement('div');
    messageDiv.style.marginBottom = '10px';
    messageDiv.style.padding = '10px';
    messageDiv.style.background = '#fff';
    messageDiv.style.borderRadius = '8px';
    messageDiv.style.borderLeft = '4px solid #4a6fa5';
    
    const time = new Date(data.timestamp).toLocaleTimeString();
    messageDiv.innerHTML = `
        <strong>${data.user}</strong> <small>${time}</small><br>
        ${data.message}
    `;
    
    chatDisplay.appendChild(messageDiv);
    chatDisplay.scrollTop = chatDisplay.scrollHeight;
    realtimeData.chatMessages.push(data);
}

// ==================== TEACHER COMMANDS ====================
function startRealPoll() {
    if (CONFIG.userType !== 'teacher') {
        log('Teacher permission required', 'error');
        return;
    }
    
    if (!sockets.teacher || sockets.teacher.readyState !== WebSocket.OPEN) {
        log('Teacher WebSocket not connected', 'error');
        return;
    }
    
    const pollData = {
        command: 'start_poll',
        poll: {
            title: 'Live Test Poll - Created ' + new Date().toLocaleTimeString(),
            description: 'This is a REAL poll created during testing',
            options: ['Option A', 'Option B', 'Option C', 'Option D', 'Option E'],
            duration: 300,
            is_anonymous: true,
            allow_multiple: false,
            show_results_immediately: true
        }
    };
    
    sockets.teacher.send(JSON.stringify(pollData));
    log('Started new poll via teacher command', 'success');
}

function endRealPoll() {
    if (CONFIG.userType !== 'teacher') {
        log('Teacher permission required', 'error');
        return;
    }
    
    if (!sockets.teacher || sockets.teacher.readyState !== WebSocket.OPEN) {
        log('Teacher WebSocket not connected', 'error');
        return;
    }
    
    const pollData = {
        command: 'end_poll',
        poll_id: CONFIG.testData.poll_id
    };
    
    sockets.teacher.send(JSON.stringify(pollData));
    log('Ended current poll via teacher command', 'success');
}

function sendRealAnnouncement() {
    if (CONFIG.userType !== 'teacher') {
        log('Teacher permission required', 'error');
        return;
    }
    
    if (!sockets.teacher || sockets.teacher.readyState !== WebSocket.OPEN) {
        log('Teacher WebSocket not connected', 'error');
        return;
    }
    
    const announcementData = {
        command: 'send_announcement',
        announcement: {
            title: 'Test Announcement - ' + new Date().toLocaleTimeString(),
            message: 'This is a REAL announcement sent during WebSocket testing',
            priority: 'high'
        }
    };
    
    sockets.teacher.send(JSON.stringify(announcementData));
    log('Sent announcement via teacher command', 'success');
}

function muteAllStudents() {
    if (CONFIG.userType !== 'teacher') return;
    if (!sockets.teacher) return;
    
    sockets.teacher.send(JSON.stringify({ command: 'mute_all' }));
    log('Muted all students', 'warning');
}

function unmuteAllStudents() {
    if (CONFIG.userType !== 'teacher') return;
    if (!sockets.teacher) return;
    
    sockets.teacher.send(JSON.stringify({ command: 'unmute_all' }));
    log('Unmuted all students', 'success');
}

function startRealQuiz() {
    if (CONFIG.userType !== 'teacher') return;
    if (!sockets.teacher) return;
    
    sockets.teacher.send(JSON.stringify({ 
        command: 'start_quiz',
        quiz_id: CONFIG.testData.quiz_id
    }));
    log('Started quiz', 'success');
}

// ==================== WHITEBOARD FUNCTIONS ====================
function setTool(tool, event) {
    whiteboardTool = tool;
    document.querySelectorAll('.whiteboard-tool').forEach(el => {
        el.classList.remove('active');
    });
    if (event && event.target) {
        event.target.classList.add('active');
    }
}

function setColor(color) {
    whiteboardColor = color;
}

function setBrushSize(size) {
    brushSize = parseInt(size);
}

function startDrawing(e) {
    isDrawing = true;
    [lastX, lastY] = [e.offsetX, e.offsetY];
}

function draw(e) {
    if (!isDrawing) return;
    
    ctx.strokeStyle = whiteboardColor;
    ctx.lineWidth = brushSize;
    
    ctx.beginPath();
    ctx.moveTo(lastX, lastY);
    ctx.lineTo(e.offsetX, e.offsetY);
    ctx.stroke();
    
    [lastX, lastY] = [e.offsetX, e.offsetY];
    
    // Send drawing data to WebSocket
    if (sockets.whiteboard && sockets.whiteboard.readyState === WebSocket.OPEN) {
        const drawingData = {
            action: 'draw',
            data: {
                type: whiteboardTool,
                color: whiteboardColor,
                size: brushSize,
                points: [[lastX, lastY], [e.offsetX, e.offsetY]]
            }
        };
        sockets.whiteboard.send(JSON.stringify(drawingData));
    }
}

function stopDrawing() {
    isDrawing = false;
}

function clearWhiteboard() {
    if (ctx) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        
        if (sockets.whiteboard && sockets.whiteboard.readyState === WebSocket.OPEN) {
            sockets.whiteboard.send(JSON.stringify({ action: 'clear' }));
        }
    }
}

function updateWhiteboard(data) {
    if (!ctx) return;
    
    if (data.action === 'draw' && data.data) {
        const d = data.data;
        ctx.strokeStyle = d.color || '#000000';
        ctx.lineWidth = d.size || 3;
        
        ctx.beginPath();
        if (d.points && d.points.length >= 2) {
            ctx.moveTo(d.points[0][0], d.points[0][1]);
            for (let i = 1; i < d.points.length; i++) {
                ctx.lineTo(d.points[i][0], d.points[i][1]);
            }
        }
        ctx.stroke();
    } else if (data.action === 'clear') {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }
}

function connectWhiteboard() {
    if (!CONFIG.testData.whiteboard_id) {
        log('No whiteboard ID available', 'error');
        return;
    }
    
    connectWebSocket('whiteboard',
        `${CONFIG.wsBaseUrl}/ws/whiteboard/${CONFIG.testData.whiteboard_id}/`)
        .then(() => {
            log('Connected to whiteboard', 'success');
            if (!canvas) {
                initializeWhiteboard();
            }
        })
        .catch(error => {
            log('Failed to connect to whiteboard', 'error', error);
        });
}

function disconnectWhiteboard() {
    if (sockets.whiteboard) {
        sockets.whiteboard.close();
        sockets.whiteboard = null;
        updateConnectionStatus('whiteboard', false);
        log('Disconnected from whiteboard', 'warning');
    }
}

function initializeWhiteboard() {
    const canvasElement = document.getElementById('whiteboardCanvas');
    if (!canvasElement) return;
    
    canvas = document.createElement('canvas');
    canvas.width = canvasElement.clientWidth;
    canvas.height = canvasElement.clientHeight;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvasElement.appendChild(canvas);
    
    ctx = canvas.getContext('2d');
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    
    // Event listeners for drawing
    canvas.addEventListener('mousedown', startDrawing);
    canvas.addEventListener('mousemove', draw);
    canvas.addEventListener('mouseup', stopDrawing);
    canvas.addEventListener('mouseout', stopDrawing);
}

// ==================== TEST SUITE ====================
async function runCompleteTestSuite() {
    log('=== STARTING COMPLETE TEST SUITE ===', 'info');
    
    const tests = [
        { name: 'Classroom Connection', fn: testClassroomConnection },
        { name: 'Chat Message', fn: testChatMessage },
        { name: 'Poll Voting', fn: testPollVoting },
        { name: 'Teacher Commands', fn: testTeacherCommands },
        { name: 'Whiteboard', fn: testWhiteboard },
        { name: 'Real-time Updates', fn: testRealtimeUpdates }
    ];
    
    let passed = 0;
    let failed = 0;
    
    for (const test of tests) {
        log(`Running test: ${test.name}`, 'info');
        try {
            await test.fn();
            log(`✅ ${test.name}: PASSED`, 'success');
            passed++;
        } catch (error) {
            log(`❌ ${test.name}: FAILED - ${error.message}`, 'error');
            failed++;
        }
        await new Promise(resolve => setTimeout(resolve, 1000));
    }
    
    log(`=== TEST SUITE COMPLETED ===`, 'info');
    log(`Results: ${passed} passed, ${failed} failed`, 
        failed === 0 ? 'success' : 'error');
    
    // Update UI
    const totalTestsElem = document.getElementById('totalTests');
    const passedTestsElem = document.getElementById('passedTests');
    const failedTestsElem = document.getElementById('failedTests');
    
    if (totalTestsElem) totalTestsElem.textContent = tests.length;
    if (passedTestsElem) passedTestsElem.textContent = `${passed} passed`;
    if (failedTestsElem) failedTestsElem.textContent = `${failed} failed`;
}

// ==================== UTILITY FUNCTIONS ====================
function showAnnouncement(data) {
    const announcement = document.createElement('div');
    announcement.style.position = 'fixed';
    announcement.style.top = '20px';
    announcement.style.right = '20px';
    announcement.style.background = data.priority === 'high' ? '#dc3545' : '#ffc107';
    announcement.style.color = 'white';
    announcement.style.padding = '20px';
    announcement.style.borderRadius = '10px';
    announcement.style.zIndex = '1000';
    announcement.style.boxShadow = '0 5px 15px rgba(0,0,0,0.3)';
    announcement.innerHTML = `
        <h4 style="margin: 0 0 10px 0;">📢 ${data.title}</h4>
        <p style="margin: 0;">${data.message}</p>
    `;
    
    document.body.appendChild(announcement);
    
    setTimeout(() => {
        announcement.remove();
    }, 5000);
    
    log(`📢 Announcement: ${data.title}`, 'warning');
}

function checkConnections() {
    Object.keys(sockets).forEach(type => {
        if (sockets[type]) {
            updateConnectionStatus(type, 
                sockets[type].readyState === WebSocket.OPEN,
                sockets[type].readyState === WebSocket.OPEN ? 'Connected' : 'Disconnected'
            );
        }
    });
    log('Connection status refreshed', 'info');
}

function exportResults() {
    const results = {
        timestamp: new Date().toISOString(),
        user: CONFIG.username,
        userType: CONFIG.userType,
        classroom: CONFIG.classroomId,
        testData: CONFIG.testData,
        statistics: {
            messagesSent: realtimeData.messageCount,
            totalVotes: realtimeData.voteCount,
            activeUsers: Array.from(realtimeData.activeUsers),
            uptime: Math.floor((Date.now() - realtimeData.startTime) / 1000)
        },
        testResults: realtimeData.testResults
    };
    
    const blob = new Blob([JSON.stringify(results, null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `websocket-test-results-${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    
    log('Test results exported', 'success');
}

// ==================== INITIALIZATION ====================
function initializeApp() {
    // Set CONFIG from window variables (set in HTML)
    CONFIG = window.WEBSOCKET_CONFIG || {};
    CONFIG.wsBaseUrl = window.location.origin.replace('http', 'ws');
    
    log('REAL WebSocket Test Suite initialized', 'success');
    log(`User: ${CONFIG.username} (${CONFIG.userType})`, 'info');
    log(`Classroom: ${CONFIG.classroomId}`, 'info');
    
    if (CONFIG.testData) {
        log(`Test Data Loaded`, 'success');
    }
    
    // Auto-connect after 2 seconds
    setTimeout(() => {
        connectAllSockets();
        if (document.getElementById('whiteboardCanvas')) {
            initializeWhiteboard();
        }
    }, 2000);
    
    // Start analytics updates
    setInterval(updateAnalytics, 1000);
}

// Make functions available globally
window.connectAllSockets = connectAllSockets;
window.disconnectAllSockets = disconnectAllSockets;
window.checkConnections = checkConnections;
window.endRealPoll = endRealPoll;
window.startRealPoll = startRealPoll;
window.sendRealAnnouncement = sendRealAnnouncement;
window.muteAllStudents = muteAllStudents;
window.unmuteAllStudents = unmuteAllStudents;
window.startRealQuiz = startRealQuiz;
window.runCompleteTestSuite = runCompleteTestSuite;
window.clearLogs = clearLogs;
window.exportResults = exportResults;
window.connectWhiteboard = connectWhiteboard;
window.disconnectWhiteboard = disconnectWhiteboard;
window.votePoll = votePoll;
window.sendChatMessage = sendChatMessage;
window.setTool = setTool;
window.setColor = setColor;
window.setBrushSize = setBrushSize;
window.clearWhiteboard = clearWhiteboard;

// Initialize when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initializeApp);
} else {
    initializeApp();
}