# LiveKit Salon Voice Agent

A human-in-the-loop voice AI system for salon customer service. The agent handles customer inquiries, escalates complex questions to supervisors, and builds a knowledge base from resolved requests.

## Architecture Overview

**Three main components:**

1. **Voice Agent** (`agent.py`) - LiveKit voice interface using Groq LLM + Deepgram STT/TTS
2. **Supervisor Dashboard** (`supervisor_ui.py` + `supervisor.html`) - Web UI for supervisors to answer escalated questions
3. **Database** (`database.py`) - SQLite backend storing help requests and knowledge base

**Flow:**
- Customer calls → Agent answers from knowledge base or escalates
- Supervisor receives request → Answers via web dashboard
- Webhook notifies agent → Agent tells customer the answer
- Answer automatically added to knowledge base for future use

---

## Setup

### Prerequisites
- Python 3.9+
- LiveKit account (free at livekit.cloud)
- API keys for: Deepgram, Groq

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Environment Variables
Create `.env` file:
```
DEEPGRAM_API_KEY=your_key_here
GROQ_API_KEY=your_key_here
LIVEKIT_URL=ws://your-livekit-server
LIVEKIT_API_KEY=your_key
LIVEKIT_API_SECRET=your_secret
```

### 3. Run the System

**Terminal 1 - Start Voice Agent:**
```bash
python agent.py dev
```

**Terminal 2 - Start Web Dashboard:**
```bash
python app.py
```

Then open: `http://localhost:8000`

---

