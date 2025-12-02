import streamlit as st
import pandas as pd
import sqlite3
import time
import base64
import os
from datetime import datetime
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# --- CONFIGURATION ---
DB_PATH = 'devchat.db'
PAGE_TITLE = "DevChat v2.0"
PAGE_ICON = "🛡️"

# --- CUSTOM CSS ---
def load_css():
    st.markdown("""
    <style>
        .chat-container {
            display: flex;
            flex-direction: column;
            margin-bottom: 10px;
        }
        .user-bubble {
            background-color: #0078FF;
            color: white;
            padding: 10px 15px;
            border-radius: 15px 15px 0px 15px;
            align-self: flex-end;
            max-width: 70%;
            text-align: right;
            margin-left: auto;
            box-shadow: 0 2px 5px rgba(0,0,0,0.2);
        }
        .other-bubble {
            background-color: #262730;
            color: #E0E0E0;
            border: 1px solid #444;
            padding: 10px 15px;
            border-radius: 15px 15px 15px 0px;
            align-self: flex-start;
            max-width: 70%;
            text-align: left;
            margin-right: auto;
            box-shadow: 0 2px 5px rgba(0,0,0,0.2);
        }
        .meta-info {
            font-size: 0.75rem;
            color: #aaa;
            margin-top: 5px;
        }
        .footer {
            margin-top: 50px;
            text-align: center;
            font-size: 0.8rem;
            color: #666;
        }
    </style>
    """, unsafe_allow_html=True)

# --- CRYPTO HANDLER ---
class CryptoHandler:
    STATIC_SALT = b'devchat_secure_salt_2024' 

    @staticmethod
    def generate_key():
        """Generates a random Fernet key."""
        return Fernet.generate_key().decode()

    @staticmethod
    def derive_key_from_password(password: str) -> str:
        """Derives a secure key from a human password."""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=CryptoHandler.STATIC_SALT,
            iterations=480000,
        )
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return key.decode()

    @staticmethod
    def validate_key(key):
        try:
            Fernet(key.encode())
            return True
        except Exception:
            return False

    @staticmethod
    def encrypt(message, key):
        f = Fernet(key.encode())
        return f.encrypt(message.encode()).decode()

    @staticmethod
    def decrypt(ciphertext, key):
        try:
            f = Fernet(key.encode())
            return f.decrypt(ciphertext.encode()).decode()
        except Exception:
            return None

# --- STORAGE MANAGER (SQLite) ---
class StorageManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute('''
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                channel TEXT,
                username TEXT,
                ciphertext TEXT
            )
        ''')
        conn.commit()
        conn.close()

    def load_messages(self, channel_filter):
        conn = sqlite3.connect(self.db_path)
        query = "SELECT timestamp, username, ciphertext FROM messages WHERE channel = ? ORDER BY id ASC"
        df = pd.read_sql_query(query, conn, params=(channel_filter,))
        conn.close()
        return df

    def add_message(self, channel, username, ciphertext):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        ts = datetime.now().strftime("%H:%M")
        c.execute("INSERT INTO messages (timestamp, channel, username, ciphertext) VALUES (?, ?, ?, ?)",
                  (ts, channel, username, ciphertext))
        conn.commit()
        conn.close()

    def clear_history(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("DELETE FROM messages")
        conn.commit()
        conn.close()

# --- MESSAGE RENDERER (FRAGMENT) ---
# This runs separately from the main loop to allow auto-refreshing
@st.fragment(run_every=2)
def render_messages(storage, channel, room_key, username, debug_mode):
    df = storage.load_messages(channel)
    
    # Container for messages
    with st.container(height=500, border=False):
        if df.empty:
            st.caption("Channel empty. Start the conversation.")
        
        for index, row in df.iterrows():
            msg_user = row['username']
            cipher = row['ciphertext']
            ts = row['timestamp']
            
            # Decrypt
            decrypted = CryptoHandler.decrypt(cipher, room_key)
            
            if decrypted:
                align = "user-bubble" if msg_user == username else "other-bubble"
                
                st.markdown(f"""
                <div class="chat-container">
                    <div class="{align}">
                        <strong>{msg_user}</strong>: {decrypted}
                        <div class="meta-info">{ts}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
                if debug_mode:
                    st.code(f"RAW: {cipher}", language='text')
            else:
                # Failed Decryption
                st.markdown(f"""
                <div class="chat-container">
                    <div class="other-bubble" style="border: 1px solid #ff4b4b; color: #ff4b4b;">
                        🔒 <strong>Encrypted</strong> (Key Mismatch)
                        <div class="meta-info">{ts} • {msg_user}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

# --- MAIN APP ---
def main():
    st.set_page_config(page_title=PAGE_TITLE, page_icon=PAGE_ICON, layout="wide")
    load_css()
    
    storage = StorageManager(DB_PATH)

    # --- SIDEBAR ---
    with st.sidebar:
        st.title(f"{PAGE_ICON} {PAGE_TITLE}")
        
        # 1. Profile
        st.subheader("👤 Profile")
        username = st.text_input("Username", value="Anon")
        
        st.markdown("---")
        
        # 2. Channel
        st.subheader("📡 Channel")
        channel = st.selectbox("Frequency", ["General", "Ops", "Random", "Top Secret"])
        
        st.markdown("---")

        # 3. Security
        st.subheader("🔑 Security")
        
        # Choice: Manual Key or Password
        auth_method = st.radio("Key Method", ["Password Phrase", "Manual Key"], horizontal=True)

        room_key = None
        if auth_method == "Password Phrase":
            pwd = st.text_input("Room Password", type="password", help="Enter a shared password.")
            if pwd:
                room_key = CryptoHandler.derive_key_from_password(pwd)
        else:
            # Manual Key Generation Logic
            if 'gen_key' not in st.session_state:
                st.session_state.gen_key = ''
            
            if st.button("Generate Random Key"):
                st.session_state.gen_key = CryptoHandler.generate_key()
            
            room_key = st.text_input("Fernet Key", value=st.session_state.gen_key, type="password")

        # 4. Actions
        col1, col2 = st.columns(2)
        with col1:
            debug_mode = st.toggle("Debug", value=False)
        with col2:
            if st.button("Clear Chat", type="primary"):
                storage.clear_history()
                st.rerun()

        # 5. Validation Logic
        valid_key = False
        if room_key and CryptoHandler.validate_key(room_key):
            st.success("Connection Secure")
            valid_key = True
        elif room_key:
            st.error("Invalid Key Format")

        # --- FOOTER ---
        st.markdown("---")
        st.markdown('<div class="footer">Made by Jann Elijah Limpiado</div>', unsafe_allow_html=True)

    # --- MAIN CONTENT ---
    st.header(f"Channel: #{channel}")

    if not valid_key:
        st.info("👈 Set a Password or Enter a Key in the sidebar to join.")
        st.stop()

    # Call the Auto-Refreshing Fragment
    render_messages(storage, channel, room_key, username, debug_mode)

    # Input Form (Stays static at bottom)
    with st.form(key="chat_input", clear_on_submit=True):
        col1, col2 = st.columns([8, 1])
        with col1:
            user_msg = st.text_input("Message", placeholder="Type message...", label_visibility="collapsed")
        with col2:
            sent = st.form_submit_button("➤")
        
        if sent and user_msg:
            encrypted = CryptoHandler.encrypt(user_msg, room_key)
            storage.add_message(channel, username, encrypted)
            st.rerun() # Force immediate update

    # Audit Export (Optional)
    if debug_mode:
        df = storage.load_messages(channel)
        if not df.empty:
            st.divider()
            st.caption("Admin: Export Decrypted Logs")
            export_data = []
            for _, row in df.iterrows():
                decrypted = CryptoHandler.decrypt(row['ciphertext'], room_key)
                if decrypted:
                    export_data.append(f"[{row['timestamp']}] {row['username']}: {decrypted}")
            
            b64 = base64.b64encode("\n".join(export_data).encode()).decode()
            href = f'<a href="data:file/txt;base64,{b64}" download="chat_log.txt">Download Log</a>'
            st.markdown(href, unsafe_allow_html=True)

if __name__ == "__main__":
    main()