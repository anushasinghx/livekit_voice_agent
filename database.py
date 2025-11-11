#DB ops for help requests and knowledge base
import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)

class Database:
    def __init__(self, db_path="salon_agent.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS help_requests (
                id TEXT PRIMARY KEY,
                customer_phone TEXT NOT NULL,
                original_question TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                supervisor_answer TEXT,
                knowledge_base_id TEXT
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS knowledge_base (
                id TEXT PRIMARY KEY,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                source_request_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                usage_count INTEGER DEFAULT 0
            )
        ''')
        
        # Create index for faster lookups
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_help_requests_status 
            ON help_requests(status, created_at)
        ''')
        
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_kb_question 
            ON knowledge_base(question)
        ''')
        
        conn.commit()
        conn.close()
        logger.info("Database initialized successfully")
    
    def create_help_request(self, customer_phone: str, question: str) -> str:
        """Create a new help request"""
        request_id = f"req_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO help_requests 
            (id, customer_phone, original_question, status, created_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (request_id, customer_phone, question, 'pending', datetime.now().isoformat()))
        conn.commit()
        conn.close()
        
        logger.info(f"Created help request: {request_id}")
        return request_id
    
    def get_pending_requests(self) -> List[dict]:
        """Get all pending help requests"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM help_requests 
            WHERE status = 'pending' 
            ORDER BY created_at DESC
        ''')
        rows = cursor.fetchall()
        conn.close()
        
        requests = []
        for row in rows:
            requests.append({
                'id': row[0],
                'customer_phone': row[1],
                'original_question': row[2],
                'status': row[3],
                'created_at': row[4],
                'resolved_at': row[5],
                'supervisor_answer': row[6],
                'knowledge_base_id': row[7]
            })
        return requests
    
    def get_all_requests(self) -> List[dict]:
        """Get all help requests (for history view)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM help_requests 
            ORDER BY created_at DESC
        ''')
        rows = cursor.fetchall()
        conn.close()
        
        requests = []
        for row in rows:
            requests.append({
                'id': row[0],
                'customer_phone': row[1],
                'original_question': row[2],
                'status': row[3],
                'created_at': row[4],
                'resolved_at': row[5],
                'supervisor_answer': row[6],
                'knowledge_base_id': row[7]
            })
        return requests
    
    def get_resolved_request(self, request_id: str) -> Optional[dict]:
        """Get a resolved help request"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT * FROM help_requests 
            WHERE id = ? AND status = 'resolved'
        ''', (request_id,))
        
        result = cursor.fetchone()
        conn.close()
        
        if result:
            return dict(result)
        return None
    
    def resolve_request(self, request_id: str, answer: str) -> bool:
        """Resolve a help request and add to knowledge base"""
        kb_entry_id = f"kb_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Get the question first
        cursor.execute('SELECT original_question FROM help_requests WHERE id = ?', (request_id,))
        question_row = cursor.fetchone()
        if not question_row:
            conn.close()
            logger.error(f"Request not found: {request_id}")
            return False
            
        question = question_row[0]
        
        # Update help request
        cursor.execute('''
            UPDATE help_requests 
            SET status = 'resolved', 
                resolved_at = ?, 
                supervisor_answer = ?, 
                knowledge_base_id = ?
            WHERE id = ?
        ''', (datetime.now().isoformat(), answer, kb_entry_id, request_id))
        
        # Add to knowledge base
        cursor.execute('''
            INSERT INTO knowledge_base (id, question, answer, source_request_id, created_at, usage_count)
            VALUES (?, ?, ?, ?, ?, 0)
        ''', (kb_entry_id, question, answer, request_id, datetime.now().isoformat()))
        
        conn.commit()
        conn.close()
        
        logger.info(f"Resolved request {request_id} and added to knowledge base as {kb_entry_id}")
        return True
    
    def mark_request_unresolved(self, request_id: str) -> bool:
        """Mark a request as unresolved (timeout or cannot answer)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE help_requests 
            SET status = 'unresolved', 
                resolved_at = ?
            WHERE id = ?
        ''', (datetime.now().isoformat(), request_id))
        affected = cursor.rowcount
        conn.commit()
        conn.close()
        
        if affected > 0:
            logger.info(f"Marked request as unresolved: {request_id}")
        return affected > 0
    
    def get_knowledge_base_entries(self) -> List[dict]:
        """Get all knowledge base entries"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM knowledge_base 
            ORDER BY created_at DESC
        ''')
        rows = cursor.fetchall()
        conn.close()
        
        entries = []
        for row in rows:
            entries.append({
                'id': row[0],
                'question': row[1],
                'answer': row[2],
                'source_request_id': row[3],
                'created_at': row[4],
                'usage_count': row[5]
            })
        return entries
    
    def increment_kb_usage(self, kb_id: str) -> bool:
        """Increment usage count when KB entry is used"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE knowledge_base 
            SET usage_count = usage_count + 1
            WHERE id = ?
        ''', (kb_id,))
        affected = cursor.rowcount
        conn.commit()
        conn.close()
        
        if affected > 0:
            logger.info(f"Incremented usage count for KB entry: {kb_id}")
        return affected > 0
    
    def lookup_knowledge(self, question: str) -> Optional[str]:
        """Simple lookup in knowledge base by question text"""
        entries = self.get_knowledge_base_entries()
        question_lower = question.lower().strip()
        
        for entry in entries:
            if question_lower == entry['question'].lower().strip():
                self.increment_kb_usage(entry['id'])
                return entry['answer']
        
        return None