import sqlite3
import os

def get_connection(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn):
    cur = conn.cursor()

    # =============== USERS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users  (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            profile_image TEXT,
            bio TEXT DEFAULT '',
            link TEXT DEFAULT '',
            restricted_until TEXT,
            status TEXT DEFAULT 'normal',
            mute_until TEXT,
            ban_until TEXT,
            strike_count INTEGER DEFAULT 0,
            last_strike_reason TEXT,
            email_verified INTEGER DEFAULT 0,
            email_token TEXT,
            email_token_created_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # columnas extra para castigos/estado
    extra_columns = [
        ("status", "TEXT DEFAULT 'normal'"),   # 'normal', 'muted', 'banned'
        ("mute_until", "TEXT"),
        ("ban_until", "TEXT"),
        ("strike_count", "INTEGER DEFAULT 0"),
        ("last_strike_reason", "TEXT"),
    ]

    for name, definition in extra_columns:
        try:
            cur.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
        except sqlite3.OperationalError:
            # si ya existe la columna, ignoramos el error
            pass

    # =============== POSTS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            image_filename TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =============== COMMENTS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            parent_comment_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =============== REACTIONS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reactions (
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            reaction_type TEXT NOT NULL,
            PRIMARY KEY (user_id, post_id)
        )
    """)

    # =============== EVENTS LOG ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS events_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =============== TAGS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS post_tags (
            post_id INTEGER NOT NULL,
            tag TEXT NOT NULL,
            PRIMARY KEY (post_id, tag)
        )
    """)

    # =============== SAVED POSTS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS saved_posts (
            user_id INTEGER NOT NULL,
            post_id INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, post_id)
        )
    """)

    # =============== REPORTS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reporter_user_id INTEGER,
            post_id INTEGER,
            comment_id INTEGER,
            reason TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # =============== NOTIFICATIONS ===============
    cur.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            data TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            read INTEGER DEFAULT 0
        )
    """)
        # ================= PASSWORD RESETS =================
    cur.execute("""
        CREATE TABLE IF NOT EXISTS password_resets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            token TEXT UNIQUE NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)


    conn.commit()
