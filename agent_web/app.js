// --- Antigravity UI App Script ---

document.addEventListener("DOMContentLoaded", () => {
    // DOM Elements
    const authScreen = document.getElementById("auth-screen");
    const chatScreen = document.getElementById("chat-screen");
    const loginForm = document.getElementById("login-form");
    const passwordInput = document.getElementById("password-input");
    const authErrorMsg = document.getElementById("auth-error-msg");
    const chatMessages = document.getElementById("chat-messages-container");
    const chatForm = document.getElementById("chat-form");
    const chatInput = document.getElementById("chat-input");
    const sendBtn = document.getElementById("send-btn");
    const resetBtn = document.getElementById("reset-btn");
    const logoutBtn = document.getElementById("logout-btn");
    const statusDot = document.getElementById("status-indicator");
    const serverStatusText = document.getElementById("server-status-text");

    // Media upload elements
    const fileUploadInput = document.getElementById("file-upload-input");
    const imagePreviewContainer = document.getElementById("image-preview-container");
    let currentAttachedImageBase64 = null;

    // Local IP cache
    let serverIp = "localhost";

    // Track which Forge proposal cards are already rendered (dedupe across polling)
    const renderedPcoiIds = new Set();

    // ── Jarvis toggle ────────────────────────────────────────────────────────
    let jarvisState = "offline";
    let jarvisToken = null;

    function updateJarvisUI(state) {
        jarvisState = state;
        const btn   = document.getElementById("jarvis-btn");
        const icon  = document.getElementById("jarvis-icon");
        const label = document.getElementById("jarvis-label");
        if (!btn) return;
        if (state === "active") {
            btn.style.background = "#1a6e2e";
            btn.style.color      = "#7fff9a";
            icon.textContent     = "🟢";
            label.textContent    = "Jarvis: On";
        } else if (state === "standby") {
            btn.style.background = "";
            btn.style.color      = "";
            icon.textContent     = "🤖";
            label.textContent    = "Jarvis: Off";
        } else {
            btn.style.background = "#333";
            btn.style.color      = "#666";
            icon.textContent     = "⚫";
            label.textContent    = "Jarvis: –";
        }
    }

    async function pollJarvisStatus() {
        try {
            const r = await fetch("/api/jarvis");
            if (r.ok) {
                const d = await r.json();
                updateJarvisUI(d.state || "offline");
            }
        } catch (e) {
            updateJarvisUI("offline");
        }
    }

    window.toggleJarvis = async function() {
        const action = jarvisState === "active" ? "deactivate" : "activate";
        try {
            const r = await fetch("/api/jarvis", {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-Access-Token": jarvisToken || "" },
                body: JSON.stringify({ action })
            });
            if (r.ok) {
                const d = await r.json();
                updateJarvisUI(d.state || jarvisState);
            }
        } catch (e) {
            console.error("Jarvis toggle failed:", e);
        }
    };

    // Textarea Auto-resizer
    chatInput.addEventListener("input", function() {
        this.style.height = "auto";
        this.style.height = (this.scrollHeight - 4) + "px";
    });

    // Helper: Escapes HTML strings to prevent XSS
    function escapeHtml(text) {
        return text
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    // Helper: Simple Markdown Parser for beautiful text bubble markup
    function parseMarkdown(text) {
        let html = escapeHtml(text);
        
        // Code blocks: ```code```
        html = html.replace(/```(?:[a-zA-Z0-9]+)?\n([\s\S]+?)\n```/g, '<pre><code>$1</code></pre>');
        
        // Inline code: `code`
        html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
        
        // Bold: **text**
        html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        
        // Markdown links: [text](url) -> Clickable absolute links or text
        html = html.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (match, text, url) => {
            // Check if it's a file URI
            if (url.startsWith('file:///')) {
                return `<span class="file-link" title="${url}">${text}</span>`;
            }
            return `<a href="${url}" target="_blank" rel="noopener noreferrer">${text}</a>`;
        });
        
        return html;
    }

    // Helper: Scroll Chat Container to bottom
    function scrollToBottom() {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    // Helper: Add Message Bubble
    function appendMessage(sender, text, isMarkdown = true, imageB64 = null) {
        const messageDiv = document.createElement("div");
        messageDiv.className = `message ${sender}`;
        
        const contentDiv = document.createElement("div");
        contentDiv.className = "message-content";
        
        if (isMarkdown) {
            contentDiv.innerHTML = parseMarkdown(text);
        } else {
            contentDiv.innerText = text;
        }
        
        if (imageB64) {
            const imgEl = document.createElement("img");
            imgEl.src = imageB64;
            imgEl.style.maxWidth = "240px";
            imgEl.style.borderRadius = "8px";
            imgEl.style.marginTop = "8px";
            imgEl.style.display = "block";
            contentDiv.appendChild(imgEl);
        }
        
        messageDiv.appendChild(contentDiv);
        chatMessages.appendChild(messageDiv);
        scrollToBottom();
        return messageDiv;
    }

    // Helper: Show/Hide Thinking Bubble
    let thinkingBubbleEl = null;
    function showThinkingIndicator() {
        if (thinkingBubbleEl) return;
        
        statusDot.className = "status-indicator-dot thinking";
        serverStatusText.innerText = "Server: Running task...";
        
        const bubble = document.createElement("div");
        bubble.className = "message agent thinking-bubble-container";
        
        const content = document.createElement("div");
        content.className = "message-content thinking-bubble";
        content.innerHTML = `
            <div class="thinking-dot"></div>
            <div class="thinking-dot"></div>
            <div class="thinking-dot"></div>
        `;
        
        bubble.appendChild(content);
        chatMessages.appendChild(bubble);
        thinkingBubbleEl = bubble;
        scrollToBottom();
    }

    function removeThinkingIndicator() {
        if (thinkingBubbleEl) {
            thinkingBubbleEl.remove();
            thinkingBubbleEl = null;
        }
        statusDot.className = "status-indicator-dot online";
        serverStatusText.innerText = `Server: Online (${serverIp})`;
    }

    // ── Forge proposal cards ──────────────────────────────────────────
    function renderForgeCard(req) {
        if (!req || !req.id || renderedPcoiIds.has(req.id)) return;
        renderedPcoiIds.add(req.id);

        const proposalText = (req.proposal && req.proposal.text) ? req.proposal.text : "(no proposal text)";
        const channel = req.channel || "cli";

        const card = document.createElement("div");
        card.className = "message agent forge-card";
        card.dataset.forgeId = req.id;

        card.innerHTML = `
            <div class="message-content forge-content">
                <div class="forge-header">🔧 Forge Proposal <span class="forge-channel">${escapeHtml(channel)}</span></div>
                <div class="forge-request-text">"${escapeHtml(req.request_text || "")}"</div>
                <div class="forge-proposal-text">${parseMarkdown(proposalText)}</div>
                <div class="forge-actions">
                    <button type="button" class="btn btn-primary forge-approve-btn">Approve</button>
                    <button type="button" class="btn btn-danger forge-deny-btn">Deny</button>
                </div>
                <div class="forge-id">${escapeHtml(req.id)}</div>
            </div>
        `;

        card.querySelector(".forge-approve-btn").addEventListener("click", () => resolveForge(req.id, "approve", card));
        card.querySelector(".forge-deny-btn").addEventListener("click", () => resolveForge(req.id, "deny", card));

        chatMessages.appendChild(card);
        scrollToBottom();
    }

    async function resolveForge(id, action, card) {
        const actionsDiv = card.querySelector(".forge-actions");
        actionsDiv.querySelectorAll("button").forEach(b => b.disabled = true);
        actionsDiv.innerHTML = action === "approve" ? "⏳ Executing…" : "⏳ Denying…";

        const endpoint = action === "approve" ? "/api/forge/approve" : "/api/forge/deny";
        const payload = action === "approve" ? { id } : { id, reason: "denied via web UI" };
        const res = await makeApiRequest(endpoint, payload);

        if (!res) {
            actionsDiv.innerHTML = `⚠️ ${action} request failed — try again`;
            actionsDiv.querySelectorAll("button").forEach(b => b.disabled = false);
            return;
        }

        // "approve" success = exit_code 0. "deny" intentionally exits 1 on success too
        // (see cli.py cmd_deny), so success there means no unhandled traceback in stderr.
        const ok = action === "approve"
            ? res.exit_code === 0
            : !(res.stderr && res.stderr.includes("Traceback"));

        card.classList.add("resolved");
        if (ok) {
            actionsDiv.innerHTML = action === "approve" ? "✅ Approved &amp; executed" : "🚫 Denied";
        } else {
            actionsDiv.innerHTML = `❌ ${action} failed`;
        }
        const resultText = ((res.stdout || "") + "\n" + (res.stderr || "")).trim();
        if (resultText) {
            appendMessage("agent", resultText);
        }
    }

    async function pollForgePending() {
        const token = localStorage.getItem("ag_access_token") || "";
        try {
            const r = await fetch("/api/forge/pending", { headers: { "X-Access-Token": token } });
            if (r.ok) {
                const d = await r.json();
                (d.requests || []).forEach(renderForgeCard);
            }
        } catch (e) {
            // silent - polling, not a user-initiated action
        }
    }

    // API Calls
    async function makeApiRequest(endpoint, payload = {}) {
        const token = localStorage.getItem("ag_access_token") || "";
        try {
            const response = await fetch(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Access-Token": token
                },
                body: JSON.stringify(payload)
            });
            
            if (response.status === 401) {
                // Auth failed - kick back to login screen
                handleLogout();
                showError("Session expired or invalid password.");
                return null;
            }
            
            if (!response.ok) {
                const errData = await response.json().catch(() => ({}));
                throw new Error(errData.error || `HTTP error ${response.status}`);
            }
            
            return await response.json();
        } catch (error) {
            console.error("API error:", error);
            appendMessage("system-message", `❌ Connection Error: ${error.message}`, false);
            return null;
        }
    }

    // Status Polling
    async function updateServerStatus() {
        try {
            const response = await fetch("/api/status");
            if (response.ok) {
                const data = await response.json();
                serverIp = data.local_ip || "localhost";

                // Tailscale is the preferred stable remote URL; tunnel is fallback
                let remoteInfo = "";
                if (data.tailscale_url) {
                    remoteInfo = ` | Tailscale: ${data.tailscale_url}`;
                } else if (data.public_url) {
                    remoteInfo = ` | Tunnel: ${data.public_url}`;
                } else {
                    remoteInfo = " | Tunneling...";
                }

                // Parse ADB status
                let adbInfo = "";
                let adbState = data.adb ? data.adb.state : "no_device";

                if (adbState === "connected") {
                    adbInfo = " | USB: Connected";
                } else if (adbState === "unauthorized") {
                    adbInfo = " | USB: Unauthorized (check screen)";
                } else if (adbState === "error") {
                    adbInfo = "";
                } else {
                    adbInfo = "";
                }

                if (thinkingBubbleEl === null) {
                    if (adbState === "unauthorized") {
                        statusDot.className = "status-indicator-dot warning";
                    } else {
                        statusDot.className = "status-indicator-dot online";
                    }
                    serverStatusText.innerText = `Server: Online (${serverIp})${remoteInfo}${adbInfo}`;
                }
            } else {
                statusDot.className = "status-indicator-dot offline";
                serverStatusText.innerText = "Server: Disconnected";
            }
        } catch (error) {
            statusDot.className = "status-indicator-dot offline";
            serverStatusText.innerText = "Server: Offline";
        }
    }

    // Login Handler
    function handleLogin(password) {
        localStorage.setItem("ag_access_token", password);
        jarvisToken = password;
        authScreen.classList.remove("active");
        chatScreen.classList.add("active");

        // Fetch server details
        updateServerStatus();

        // Start Jarvis status polling
        pollJarvisStatus();
        setInterval(pollJarvisStatus, 5000);

        // Start Forge pending-proposal polling (catches requests made via termly/gdrive too)
        pollForgePending();
        setInterval(pollForgePending, 8000);

        // Focus input
        setTimeout(() => chatInput.focus(), 100);
    }

    // Logout Handler
    function handleLogout() {
        localStorage.removeItem("ag_access_token");
        chatScreen.classList.remove("active");
        authScreen.classList.add("active");
        passwordInput.value = "";
        passwordInput.focus();
    }

    function showError(msg) {
        authErrorMsg.innerText = msg;
        authErrorMsg.classList.remove("hidden");
    }

    function hideError() {
        authErrorMsg.classList.add("hidden");
    }

    // Setup Event Listeners
    loginForm.addEventListener("submit", async () => {
        const password = passwordInput.value;
        if (!password) return;
        
        // Test auth by hitting status and simulating a dry run or just saving it
        // We'll save it and check if it validates on the server
        localStorage.setItem("ag_access_token", password);
        
        // Send a test ping using api request (we can query the status endpoint, but it's public.
        // Let's verify by checking if status requires auth? No, we can just transition, and if the first request fails, handle it then.
        // To be extra user-friendly, let's do a status check:
        handleLogin(password);
    });

    // Image Upload & Paste Handlers
    if (fileUploadInput) {
        fileUploadInput.addEventListener("change", (e) => {
            const file = e.target.files[0];
            if (file) {
                const reader = new FileReader();
                reader.onload = function(evt) {
                    currentAttachedImageBase64 = evt.target.result;
                    displayImagePreview(currentAttachedImageBase64);
                };
                reader.readAsDataURL(file);
            }
        });
    }

    if (chatInput) {
        chatInput.addEventListener("paste", (e) => {
            const items = (e.clipboardData || e.originalEvent.clipboardData).items;
            for (const item of items) {
                if (item.type.indexOf("image") === 0) {
                    const file = item.getAsFile();
                    const reader = new FileReader();
                    reader.onload = function(evt) {
                        currentAttachedImageBase64 = evt.target.result;
                        displayImagePreview(currentAttachedImageBase64);
                    };
                    reader.readAsDataURL(file);
                    e.preventDefault(); // Prevent text area paste
                    break;
                }
            }
        });
    }

    function displayImagePreview(base64Data) {
        if (!imagePreviewContainer) return;
        imagePreviewContainer.innerHTML = `
            <div class="image-preview-item">
                <img src="${base64Data}" alt="Preview">
                <button type="button" class="remove-btn" onclick="clearImagePreview()">×</button>
            </div>
        `;
        imagePreviewContainer.classList.remove("hidden");
    }

    window.clearImagePreview = function() {
        currentAttachedImageBase64 = null;
        if (fileUploadInput) fileUploadInput.value = "";
        if (imagePreviewContainer) {
            imagePreviewContainer.innerHTML = "";
            imagePreviewContainer.classList.add("hidden");
        }
    };

    chatForm.addEventListener("submit", async () => {
        const prompt = chatInput.value.trim();
        if (!prompt && !currentAttachedImageBase64) return;
        
        const attachedImg = currentAttachedImageBase64;
        
        // Clear input field and reset height
        chatInput.value = "";
        chatInput.style.height = "auto";
        
        // Display user bubble (with attached image thumbnail if present)
        appendMessage("user", prompt || "Attached image:", false, attachedImg);
        
        // Clear preview immediately so user knows it's sent
        clearImagePreview();
        
        // Show thinking indicator
        showThinkingIndicator();
        
        // Make the API request with optional image payload
        const res = await makeApiRequest("/api/chat", { prompt, image: attachedImg });
        
        removeThinkingIndicator();
        
        if (res) {
            if (res.exit_code === 0) {
                appendMessage("agent", res.stdout);
            } else {
                let errorText = `❌ **Error (Exit Code ${res.exit_code})**:\n`;
                if (res.stderr && res.stderr.trim()) {
                    errorText += `\`\`\`\n${res.stderr.trim()}\n\`\`\``;
                } else if (res.stdout && res.stdout.trim()) {
                    errorText += `\`\`\`\n${res.stdout.trim()}\n\`\`\``;
                } else {
                    errorText += "Command failed with empty output.";
                }
                appendMessage("agent", errorText);
            }
            (res.forge_pending || []).forEach(renderForgeCard);
        }
    });

    // Handle shift+enter for newlines, enter for send
    chatInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            chatForm.requestSubmit();
        }
    });

    resetBtn.addEventListener("click", async () => {
        if (!confirm("Are you sure you want to reset the conversation context? This starts a fresh session.")) {
            return;
        }
        
        showThinkingIndicator();
        const res = await makeApiRequest("/api/reset");
        removeThinkingIndicator();
        
        if (res) {
            // Clear existing conversation elements except welcome
            const messages = chatMessages.querySelectorAll(".message:not(.system-message)");
            messages.forEach(m => m.remove());
            
            appendMessage("system-message", "🔄 Context has been reset. Started a new session.");
            if (res.stdout) {
                appendMessage("agent", res.stdout);
            }
        }
    });

    logoutBtn.addEventListener("click", handleLogout);

    // Initial check: if token exists, auto-login
    if (localStorage.getItem("ag_access_token")) {
        handleLogin(localStorage.getItem("ag_access_token"));
    } else {
        passwordInput.focus();
    }

    // Set up status polling every 3 seconds for fast detection
    updateServerStatus();
    setInterval(updateServerStatus, 3000);
});
