import sys
import os
import uuid
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

from fetcher import collect_data
from chunker import build_thread_chunks
from digest import generate_digest, generate_chat_reply

app = Flask(__name__, static_folder="frontend")
CORS(app)

# In-memory storage for thread context to support follow-up chat
# session_id -> {"chunks": list[str], "query": str}
SESSION_CACHE = {}

# Force unbuffered output so print statements go directly to console without delay
if sys.stdout.encoding != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')

@app.route("/")
def serve_index():
    return send_from_directory(app.static_folder, "index.html")

@app.route("/<path:path>")
def serve_static(path):
    if os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    return "Not Found", 404

@app.route("/api/analyze", methods=["POST"])
def analyze_endpoint():
    data = request.json
    if not data or "query" not in data:
        return jsonify({"error": "No query provided"}), 400
    
    query = data["query"]
    print(f"\n🔍 API Request received for query: {query}", flush=True)
    
    try:
        # Run exactly what main.py runs
        comments, audit = collect_data(query)
        chunks = build_thread_chunks(comments)
        digest = generate_digest(query, chunks)
        
        # Create a session for follow-up chat
        session_id = str(uuid.uuid4())
        SESSION_CACHE[session_id] = {
            "chunks": chunks,
            "query": query
        }
        
        print(f"✅ Finished processing query. Session: {session_id}", flush=True)
        return jsonify({
            "status": "success",
            "session_id": session_id,
            "audit": audit,
            "digest": digest
        })
        
    except Exception as e:
        print(f"❌ Error processing query '{query}': {e}", flush=True)
        return jsonify({"error": str(e)}), 500

@app.route("/api/chat", methods=["POST"])
def chat_endpoint():
    data = request.json
    session_id = data.get("session_id")
    messages = data.get("messages", []) # List of {"role": "user/assistant", "content": "..."}
    
    if not session_id or session_id not in SESSION_CACHE:
        return jsonify({"error": "Invalid or expired session. Please start a new analysis."}), 400
    
    session = SESSION_CACHE[session_id]
    
    try:
        reply = generate_chat_reply(session["query"], session["chunks"], messages)
        return jsonify({
            "status": "success",
            "reply": reply
        })
    except Exception as e:
        print(f"❌ Chat Error: {e}", flush=True)
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    print("🚀 Starting Server on http://localhost:5000", flush=True)
    app.run(host="0.0.0.0", port=5000, debug=True)
