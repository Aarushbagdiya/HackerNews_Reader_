document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('search-form');
    const queryInput = document.getElementById('query-input');
    const searchButton = document.getElementById('search-button');
    const loadingState = document.getElementById('loading-state');
    const resultsContainer = document.getElementById('results-container');
    const errorContainer = document.getElementById('error-container');
    const errorMessage = document.getElementById('error-message');

    // Audit DOM elements
    const statStories = document.getElementById('stat-stories');
    const statRaw = document.getElementById('stat-raw');
    const statKept = document.getElementById('stat-kept');
    const statDiscarded = document.getElementById('stat-discarded');
    const reasonsList = document.getElementById('reasons-list');
    
    // Markdown container
    const markdownContent = document.getElementById('markdown-content');

    // Chat DOM elements
    const chatContainer = document.getElementById('chat-container');
    const chatMessages = document.getElementById('chat-messages');
    const chatForm = document.getElementById('chat-form');
    const chatQuery = document.getElementById('chat-query');
    const chatSubmit = document.getElementById('chat-submit');

    // Chat State
    let currentSessionId = null;
    let chatHistory = []; // list of {role: "user/assistant", content: "..."}

    // Configure marked.js to allow GitHub Flavored Markdown (tables, etc.)
    marked.setOptions({
        gfm: true,
        breaks: true
    });

    // Suggestion pills handler
    const suggestionPills = document.querySelectorAll('.suggestion-pill');
    suggestionPills.forEach(pill => {
        pill.addEventListener('click', () => {
            queryInput.value = pill.getAttribute('data-query');
            // Trigger the form submit event manually
            form.dispatchEvent(new Event('submit'));
        });
    });

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const query = queryInput.value.trim();
        if (!query) return;

        // Hide welcome placeholder if it exists
        const welcomeState = document.getElementById('welcome-state');
        if (welcomeState) welcomeState.classList.add('hidden');

        // Reset UI State
        resultsContainer.classList.add('hidden');
        chatContainer.classList.add('hidden'); // Hide chat when starting new analysis
        errorContainer.classList.add('hidden');
        loadingState.classList.remove('hidden');
        searchButton.classList.add('loading');
        queryInput.disabled = true;

        try {
            const response = await fetch('/api/analyze', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ query })
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || 'Failed to analyze Hacker News data.');
            }

            // Populate Audit Stats
            statStories.textContent = data.audit.stories_fetched;
            statRaw.textContent = data.audit.raw_comments;
            statKept.textContent = data.audit.kept_comments;
            statDiscarded.textContent = data.audit.thrown_away;

            // Populate Discard Reasons
            reasonsList.innerHTML = '';
            for (const [reason, count] of Object.entries(data.audit.reasons)) {
                if (count > 0) {
                    const li = document.createElement('li');
                    li.innerHTML = `${reason.replace(/_/g, ' ')} <span>${count}</span>`;
                    reasonsList.appendChild(li);
                }
            }
            if (reasonsList.children.length === 0) {
                reasonsList.innerHTML = '<li>None</li>';
            }

            // Set Title dynamically
            const titleDisplay = document.getElementById('post-title-display');
            if (titleDisplay) titleDisplay.textContent = `Analysis Digest: ${query}`;

            // Render Markdown
            markdownContent.innerHTML = marked.parse(data.digest);

            // Show results
            resultsContainer.classList.remove('hidden');
            
            // Set session and reset chat
            currentSessionId = data.session_id;
            chatHistory = [];
            chatMessages.innerHTML = `
                <div class="message bot-message">
                    Analysis complete! Ask me any follow-up questions about these discussions. I'm grounded only in the fetched HN threads.
                </div>
            `;
            chatContainer.classList.remove('hidden');
            
            // Re-trigger animations
            const slideUps = document.querySelectorAll('.slide-up');
            slideUps.forEach(el => {
                el.style.animation = 'none';
                el.offsetHeight; /* trigger reflow */
                el.style.animation = null; 
            });

        } catch (error) {
            console.error('Analysis error:', error);
            errorMessage.textContent = error.message;
            errorContainer.classList.remove('hidden');
        } finally {
            // Restore search UI
            loadingState.classList.add('hidden');
            searchButton.classList.remove('loading');
            queryInput.disabled = false;
        }
    });

    // Chat Form Handler
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const text = chatQuery.value.trim();
        if (!text || !currentSessionId) return;

        // 1. Add User Message to UI & State
        appendMessage('user', text);
        chatHistory.push({ role: 'user', content: text });
        chatQuery.value = '';
        
        // 2. Add Typing Indicator
        const typingId = 'typing-' + Date.now();
        const typingEl = document.createElement('div');
        typingEl.id = typingId;
        typingEl.className = 'message bot-message typing';
        typingEl.innerHTML = '<span></span><span></span><span></span>';
        chatMessages.appendChild(typingEl);
        scrollToBottom();

        // 3. Lock controls
        chatSubmit.disabled = true;
        chatQuery.disabled = true;

        try {
            const response = await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    session_id: currentSessionId,
                    messages: chatHistory
                })
            });

            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Chat failed');

            // 4. Remove Typing and add Bot Message
            document.getElementById(typingId).remove();
            appendMessage('bot', data.reply);
            chatHistory.push({ role: 'assistant', content: data.reply });

        } catch (error) {
            console.error('Chat error:', error);
            if (document.getElementById(typingId)) document.getElementById(typingId).remove();
            appendMessage('bot', `Error: ${error.message}`);
        } finally {
            chatSubmit.disabled = false;
            chatQuery.disabled = false;
            chatQuery.focus();
        }
    });

    function appendMessage(role, text) {
        const msg = document.createElement('div');
        msg.className = `message ${role === 'user' ? 'user-message' : 'bot-message'}`;
        
        if (role === 'bot') {
            // Render markdown for bot responses
            msg.innerHTML = marked.parse(text);
        } else {
            msg.textContent = text;
        }
        
        chatMessages.appendChild(msg);
        scrollToBottom();
    }

    function scrollToBottom() {
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }
});
