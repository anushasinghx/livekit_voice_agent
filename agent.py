#LiveKit Voice Agent

import os
import asyncio
import logging
from datetime import datetime
from dotenv import load_dotenv
from aiohttp import web

from livekit import rtc
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    AgentSession,
    RunContext,
)
from livekit.agents.llm import function_tool
from livekit.agents.voice import Agent
from livekit.plugins import openai, deepgram, silero, groq

from database import Database

load_dotenv()
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not DEEPGRAM_API_KEY:
    raise ValueError("Please set DEEPGRAM_API_KEY in .env")
if not GROQ_API_KEY:
    raise ValueError("Please set GROQ_API_KEY in .env")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

db = Database()

active_sessions = {} 

SALON_CONTEXT = """You are a friendly receptionist for 'Cuts Salon'.

SERVICES & PRICING:
- Haircuts: Starting Rupees 500
- Styling: Starting Rupees 450
- Hair Coloring: Rupees 2000 for highlights, ranging to Rupees 8000 for global hair colouring.
- Manicures: Rupees 400-600
- Pedicures: Rupees 500-700
- Spa Treatments: Starting from Rupees 1500

HOURS:
- Monday-Saturday: 9:00 AM - 7:00 PM
- Sunday: 10:00 AM - 5:00 PM

LOCATION: 123 Main Road, Delhi

BOOKING: Call us at +91 987789 or visit our website

You speak warmly and professionally. Keep responses conversational and brief.

CRITICAL: When you use the request_help function to escalate to your supervisor:
1. NEVER make up or guess the answer
2. NEVER say "my supervisor got back to me" unless you actually received the answer
3. After calling request_help, ONLY say that you've escalated it and the supervisor will respond
4. Do NOT continue the conversation about that topic until the supervisor provides the actual answer

If you don't know the answer to a specific question, use the request_help function to escalate to your supervisor.

IMPORTANT: Before calling request_help, always check if we have standard information:
- Hours, services, prices, location are all known
- Only escalate truly unusual questions like specific stylist availability, special requests, or policy questions
"""


class SalonAssistant(Agent):
    """Voice agent for Cuts Salon"""
    
    def __init__(self, customer_phone: str = "voice_caller"):
        llm_model = groq.LLM(model="llama-3.3-70b-versatile")
        logger.info("🆓 Using Groq LLM (llama-3.3-70b-versatile)")
        tts_model = deepgram.TTS(model="aura-asteria-en")
        logger.info("🎤 Using Deepgram TTS (aura-asteria-en)")
        
        self.customer_phone = customer_phone
        self.pending_requests = {}  
        
        super().__init__(
            instructions=SALON_CONTEXT,
            stt=deepgram.STT(),
            llm=llm_model,
            tts=tts_model,
            vad=silero.VAD.load(),
        )
    
    @function_tool
    async def check_knowledge_base(
        self,
        context: RunContext,
        question: str,
    ) -> str:
        """
        Check if this question has been answered before.
        Use this BEFORE requesting help.
        
        Args:
            question: The customer's question to look up
        """
        entries = db.get_knowledge_base_entries()
        
        question_lower = question.lower()
        for entry in entries:
            if question_lower in entry['question'].lower() or entry['question'].lower() in question_lower:
                logger.info(f"✅ Found KB match for: {question}")
                db.increment_kb_usage(entry['id'])
                return f"Found answer: {entry['answer']}"
        
        return "No matching answer found in knowledge base."
    
    @function_tool
    async def check_supervisor_response(
        self,
        context: RunContext,
        request_id: str,
    ) -> str:
        """
        Check if the supervisor has responded to a help request.
        Use this when the customer asks for an update on their question.
        
        Args:
            request_id: The ID of the help request to check
        """
        # db resolved status chk
        resolved_request = db.get_resolved_request(request_id)
        
        if resolved_request:
            answer = resolved_request['supervisor_answer']
            if request_id in self.pending_requests:
                del self.pending_requests[request_id]
            return f"Yes! My supervisor responded: {answer}"
        else:
            return "My supervisor hasn't responded yet. Let me check with them again."
    
    @function_tool
    async def request_help(
        self,
        context: RunContext,
        customer_question: str,
    ) -> str:
        """
        Escalate to human supervisor for questions you cannot answer.
        This should only be used after checking the knowledge base.
        
        Args:
            customer_question: The exact question the customer asked
        """
        request_id = db.create_help_request(
            customer_phone=self.customer_phone,
            question=customer_question
        )
        
        self.pending_requests[request_id] = customer_question
        logger.info(f"📋 Tracking pending request: {request_id}")
        logger.info(f"📋 All pending requests: {list(self.pending_requests.keys())}")
        
        print("\n" + "="*60)
        print("🚨 SUPERVISOR HELP NEEDED 🚨")
        print(f"Request ID: {request_id}")
        print(f"Question: {customer_question}")
        print(f"View dashboard at: http://localhost:8000")
        print("="*60 + "\n")
        
        return "I've escalated your question to my supervisor. They will get back to you with the answer soon. Please hold on for a moment."
    
    async def deliver_supervisor_response(self, request_id: str, answer: str):
        """Called when supervisor resolves a request"""
        logger.info(f"🔔 deliver_supervisor_response called for request: {request_id}")
        logger.info(f"📝 Answer to deliver: {answer}")
        logger.info(f"📋 Pending requests: {list(self.pending_requests.keys())}")
        logger.info(f"🎤 Session available: {self.session is not None}")
        
        if request_id in self.pending_requests:
            original_question = self.pending_requests[request_id]
            logger.info(f"✅ Match found! Delivering answer for: {original_question}")
            message = f"Good news! My supervisor got back to me about your question. {answer}"
            
           
            if self.session:
                try:
                    await self.session.say(message, allow_interruptions=True)
                    logger.info(f"✅ Successfully called session.say()")
                except Exception as e:
                    logger.error(f"❌ Error calling session.say(): {e}")
            else:
                logger.error(f"❌ No session available to deliver response!")
            
           
            del self.pending_requests[request_id]
        else:
            logger.warning(f"⚠️ Received answer for unknown request: {request_id}")
            logger.warning(f"⚠️ Known pending requests: {list(self.pending_requests.keys())}")
    
    async def on_enter(self):
        """Called when agent enters the session - send greeting"""
        self.session.generate_reply()

#webhook
async def webhook_handler(request):
    """Handle incoming supervisor responses"""
    try:
        data = await request.json()
        request_id = data.get('request_id')
        answer = data.get('answer')
        customer_phone = data.get('customer_phone')
        
        logger.info(f"🔔 Webhook received!")
        logger.info(f"   Request ID: {request_id}")
        logger.info(f"   Answer: {answer}")
        logger.info(f"   Customer: {customer_phone}")
        logger.info(f"   Active sessions: {list(active_sessions.keys())}")
        
        #finding active session for cust
        if customer_phone in active_sessions:
            agent = active_sessions[customer_phone]
            logger.info(f"✅ Found active session for {customer_phone}")
            await agent.deliver_supervisor_response(request_id, answer)
            return web.json_response({'status': 'delivered'})
        else:
            logger.warning(f"⚠️ No active session for customer: {customer_phone}")
            logger.warning(f"⚠️ Available sessions: {list(active_sessions.keys())}")
            return web.json_response({'status': 'no_active_session'}, status=404)
            
    except Exception as e:
        logger.error(f"❌ Webhook error: {e}", exc_info=True)
        return web.json_response({'error': str(e)}, status=500)

async def start_webhook_server():
    """Start the webhook server on port 8001"""
    app = web.Application()
    app.router.add_post('/webhook/supervisor-response', webhook_handler)
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, 'localhost', 8001)
    await site.start()
    
    logger.info("🌐 Webhook server running on http://localhost:8001")

#livekit entrypt
async def entrypoint(ctx: JobContext):
    """Main entrypoint for LiveKit voice agent"""
    

    logger.info("🌐 Starting webhook server in worker process...")
    asyncio.create_task(start_webhook_server())
    
    await asyncio.sleep(0.5)
    
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    logger.info(f"✅ Connected to room: {ctx.room.name}")
    
    customer_phone = "voice_caller"
    agent = SalonAssistant(customer_phone=customer_phone)
    
    active_sessions[customer_phone] = agent
    logger.info(f"✅ Registered session for: {customer_phone}")
    logger.info(f"✅ Active sessions: {list(active_sessions.keys())}")
    
    session = AgentSession()
    
    await session.start(
        agent=agent,
        room=ctx.room,
    )
    
    logger.info("✅ Voice agent is running and ready!")


def prewarm(proc):
    """Preload models for faster startup"""
    try:
        proc.userdata["vad"] = silero.VAD.load()
        logger.info("✅ VAD model preloaded")
    except Exception as e:
        logger.warning(f"Could not preload VAD: {e}")

#main cli
if __name__ == "__main__":

    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
        )
    )