#Supervisor Web UI for handling requests

from flask import Flask, render_template, request, jsonify, redirect
import sqlite3
from datetime import datetime, timedelta
import threading
import time
import logging
import requests
from database import Database

app = Flask(__name__)
db = Database()

# Webhook configuration
WEBHOOK_URL = "http://localhost:8001/webhook/supervisor-response"

# Background task to handle timeouts
def check_timeouts():
    while True:
        try:
            conn = sqlite3.connect("salon_agent.db")
            cursor = conn.cursor()
            
            timeout_threshold = (datetime.now() - timedelta(hours=1)).isoformat()
            cursor.execute('''
                SELECT id FROM help_requests 
                WHERE status = 'pending' AND created_at < ?
            ''', (timeout_threshold,))
            
            old_requests = cursor.fetchall()
            for req_id in old_requests:
                db.mark_request_unresolved(req_id[0])
                logging.info(f"Auto-timeout request: {req_id[0]}")
            
            conn.close()
        except Exception as e:
            logging.error(f"Timeout check error: {e}")
        
        time.sleep(300)  # Check every 5 minutes

# Start timeout thread
timeout_thread = threading.Thread(target=check_timeouts, daemon=True)
timeout_thread.start()

@app.route('/')
def index():
    return redirect('/supervisor')

@app.route('/supervisor')
def supervisor_dashboard():
    pending_requests = db.get_pending_requests()
    kb_entries = db.get_knowledge_base_entries()
    
    return render_template('supervisor.html', 
                         pending_requests=pending_requests,
                         kb_entries=kb_entries)

@app.route('/api/requests/pending')
def get_pending_requests():
    requests = db.get_pending_requests()
    return jsonify([{
        'id': req['id'],
        'customer_phone': req['customer_phone'],
        'original_question': req['original_question'],
        'created_at': req['created_at'],
        'time_ago': _get_time_ago(datetime.fromisoformat(req['created_at']))
    } for req in requests])

@app.route('/api/requests/resolve', methods=['POST'])
def resolve_request():
    data = request.json
    request_id = data.get('request_id')
    answer = data.get('answer')
    
    if not request_id or not answer:
        return jsonify({'error': 'Missing request_id or answer'}), 400
    
    # Get customer info before resolving
    conn = sqlite3.connect("salon_agent.db")
    cursor = conn.cursor()
    cursor.execute('SELECT customer_phone FROM help_requests WHERE id = ?', (request_id,))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        return jsonify({'error': 'Request not found'}), 404
    
    customer_phone = result[0]
    
    # Resolve in database
    success = db.resolve_request(request_id, answer)
    
    if success:
        # Trigger webhook to notify agent
        _trigger_webhook(request_id, answer, customer_phone)
        # Also simulate customer callback for logging
        _simulate_customer_callback(request_id, answer)
        return jsonify({'success': True})
    else:
        return jsonify({'error': 'Failed to resolve request'}), 500

@app.route('/api/requests/unresolved', methods=['POST'])
def mark_unresolved():
    data = request.json
    request_id = data.get('request_id')
    
    if not request_id:
        return jsonify({'error': 'Missing request_id'}), 400
    
    success = db.mark_request_unresolved(request_id)
    return jsonify({'success': success})

@app.route('/api/knowledge')
def get_knowledge_base():
    entries = db.get_knowledge_base_entries()
    return jsonify([{
        'id': entry['id'],
        'question': entry['question'],
        'answer': entry['answer'],
        'created_at': datetime.fromisoformat(entry['created_at']).strftime('%Y-%m-%d %H:%M'),
        'usage_count': entry['usage_count']
    } for entry in entries])

def _get_time_ago(dt):
    now = datetime.now()
    diff = now - dt
    
    if diff.days > 0:
        return f"{diff.days}d ago"
    elif diff.seconds > 3600:
        return f"{diff.seconds // 3600}h ago"
    elif diff.seconds > 60:
        return f"{diff.seconds // 60}m ago"
    else:
        return "Just now"

def _trigger_webhook(request_id, answer, customer_phone):
    """Trigger webhook to notify voice agent"""
    try:
        payload = {
            'request_id': request_id,
            'answer': answer,
            'customer_phone': customer_phone
        }
        
        response = requests.post(WEBHOOK_URL, json=payload, timeout=5)
        
        if response.status_code == 200:
            logging.info(f"✅ Webhook triggered successfully for {request_id}")
            print(f"\n🔔 WEBHOOK SENT TO AGENT 🔔")
            print(f"Request ID: {request_id}")
            print(f"Answer: {answer}")
            print("Agent will deliver to customer immediately\n")
        else:
            logging.error(f"Webhook failed with status {response.status_code}")
            
    except requests.exceptions.ConnectionError:
        logging.warning(f"⚠️ Webhook server not running at {WEBHOOK_URL}")
        print(f"\n⚠️ WARNING: Voice agent webhook server not responding")
        print(f"Make sure agent is running to receive supervisor responses\n")
    except Exception as e:
        logging.error(f"Webhook error: {e}")

def _simulate_customer_callback(request_id, answer):
    """Simulate customer callback for logging"""
    print(f"\n📞 CUSTOMER CALLBACK SIMULATION 📞")
    print(f"Calling customer back for request: {request_id}")
    print(f"Delivering answer: {answer}")
    print("--- Call completed ---\n")

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)