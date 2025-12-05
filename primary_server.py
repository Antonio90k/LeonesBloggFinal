from flask import Flask, request, redirect, render_template, session, url_for, jsonify
import json
import requests
import os
from datetime import datetime, timedelta
from collections import defaultdict
from markupsafe import Markup, escape
import re
from flask import Flask, request, redirect, render_template, session, url_for, jsonify, abort
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import secrets
from datetime import datetime, timezone


from db_utils import get_connection, init_db
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta, UTC


app = Flask(__name__)

# 👉 usa variable de entorno y por defecto “Lenovo”
app.secret_key = os.environ.get("SECRET_KEY", "Lenovo")

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "LeonesBlogg@gmail.com")
SMTP_PASS = os.environ.get("SMTP_PASS", "zspbehuhmbatucol")
FROM_EMAIL = SMTP_USER
BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:5000")
# en producción pones tu dominio
def generate_token(n=32):
    """Token seguro para links (también lo puedes usar para verificación)."""
    return secrets.token_urlsafe(n)


def send_password_reset_email(to_email, username, token):
    """Envía el correo con el link para cambiar contraseña."""
    reset_link = f"{BASE_URL}/reset-password/{token}"

    subject = "Recuperación de contraseña - LeonesBlogg"

    text_body = f"""
Hola {username},

Has solicitado restablecer tu contraseña en LeonesBlogg.

Para cambiarla, entra al siguiente enlace:
{reset_link}

Si tú no solicitaste este cambio, puedes ignorar este correo.

Saludos,
LeonesBlogg
""".strip()

    html_body = f"""
<p>Hola <strong>{username}</strong>,</p>
<p>Has solicitado restablecer tu contraseña en <strong>LeonesBlogg</strong>.</p>
<p>Para cambiarla, haz clic en este enlace:</p>
<p><a href="{reset_link}" target="_blank">{reset_link}</a></p>
<p>Si tú no solicitaste este cambio, puedes ignorar este correo.</p>
<p>Saludos,<br>LeonesBlogg</p>
"""

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = FROM_EMAIL
        msg["To"] = to_email

        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(FROM_EMAIL, [to_email], msg.as_string())

        print(f"[MAIL] Reset enviado a: {to_email}")

    except Exception as e:
        print("[MAIL] Error enviando reset:", e)


# Rutas base
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Base de datos local (SQLite)
DB_DIR = os.path.join(BASE_DIR, "db")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "primary.db")

# Carpetas para archivos subidos
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
AVATAR_FOLDER = os.path.join(BASE_DIR, "static", "avatars")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(AVATAR_FOLDER, exist_ok=True)

# Réplicas (si las usas)
REPLICAS = [
    "http://localhost:5001",
    "http://localhost:5002",
]

# IPs desde las que se permite usar funciones de administrador
ADMIN_IPS = {
    "10.60.1.211",  # tu IP de admin (WiFi actual)
    "127.0.0.1",    # localhost
}

# Avatar por defecto
DEFAULT_AVATAR_URL = "https://i.pinimg.com/236x/d4/74/1c/d4741cb779ddec6509ca1ae0cb137a7d.jpg"

conn = get_connection(DB_PATH)
init_db(conn)

# ================== CONFIG / HELPERS BÁSICOS ==================

last_action_times = defaultdict(dict)  # last_action_times[user_id][action_name] = datetime

# Archivos permitidos
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}
ALLOWED_VIDEO_EXTENSIONS = {"mp4", "webm", "ogg"}
ALLOWED_UPLOAD_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS



def allowed_image(filename):
    """Solo para avatares (imágenes)."""
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_IMAGE_EXTENSIONS


def allowed_upload(filename):
    """Para posts: imágenes o videos."""
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_UPLOAD_EXTENSIONS


def current_user():
    if "user_id" not in session:
        return None
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],))
    row = cur.fetchone()
    return dict(row) if row else None

def send_verification_email(to_email, token):
    verify_link = f"{BASE_URL}/verify_email/{token}"
    subject = "Confirma tu correo en LeonesBlogg"
    body = f"""
Hola,

Para activar tu cuenta en LeonesBlogg, haz clic en el siguiente enlace:

{verify_link}

Si tú no solicitaste esta cuenta, ignora este mensaje.

Saludos,
LeonesBlogg
"""

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = FROM_EMAIL
    msg["To"] = to_email

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        print("[MAIL] Correo de verificación enviado a", to_email)
    except Exception as e:
        print("[MAIL] Error enviando correo:", e)

def is_admin_allowed():
    """
    Devuelve True si el usuario logueado tiene rol 'admin'.
    Ya no depende de la IP, para que tu panel y botones de admin
    funcionen desde cualquier red.
    """
    user = current_user()
    return bool(user and user.get("role") == "admin")



def is_restricted(user):
    if not user:
        return False
    ru = user.get("restricted_until")
    if not ru:
        return False
    try:
        until = datetime.fromisoformat(ru)
    except Exception:
        return False
    return datetime.utcnow() < until


def enforce_rate_limit(user_id, action_name, min_interval_seconds=1):
    now = datetime.utcnow()
    user_times = last_action_times[user_id]
    last = user_times.get(action_name)
    if last and (now - last).total_seconds() < min_interval_seconds:
        return False
    user_times[action_name] = now
    return True


def log_event(event_type, payload_dict):
    cur = conn.cursor()
    payload_json = json.dumps(payload_dict)
    cur.execute(
        "INSERT INTO events_log (event_type, payload) VALUES (?, ?)",
        (event_type, payload_json)
    )
    conn.commit()
    event_id = cur.lastrowid
    return event_id, payload_json


def replicate_event(event_id, event_type, payload_json):
    body = {
        "event_id": event_id,
        "event_type": event_type,
        "payload": json.loads(payload_json),
    }
    for replica in REPLICAS:
        try:
            url = f"{replica}/replicate"
            requests.post(url, json=body, timeout=1)
        except Exception:
            # si la réplica no responde, se ignora (eventual consistency)
            pass


def extract_hashtags(text):
    return re.findall(r"#(\w+)", text or "")


def update_post_tags(post_id, content):
    tags = extract_hashtags(content)
    cur = conn.cursor()
    cur.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
    for t in tags:
        cur.execute(
            "INSERT OR IGNORE INTO post_tags (post_id, tag) VALUES (?, ?)",
            (post_id, t.lower())
        )
    conn.commit()


def create_notification(user_id, ntype, data_dict):
    if not user_id:
        return
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO notifications (user_id, type, data) VALUES (?, ?, ?)",
        (user_id, ntype, json.dumps(data_dict))
    )
    conn.commit()


def linkify_mentions(text):
    if not text:
        return ""

    def _repl(match):
        username = match.group(1)
        url = url_for("profile", username=username)
        return f'@<a href="{escape(url)}">{escape(username)}</a>'

    escaped = escape(text)
    pattern = re.compile(r"@(\w+)")
    result = pattern.sub(lambda m: Markup(_repl(m)), escaped)
    return Markup(result)


app.jinja_env.filters["linkify_mentions"] = linkify_mentions


@app.context_processor
def inject_globals():
    user = current_user()
    notif_count = 0
    if user:
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read = 0",
            (user["id"],)
        )
        notif_count = cur.fetchone()[0]
    return {
        "notifications_count": notif_count,
        "DEFAULT_AVATAR_URL": DEFAULT_AVATAR_URL
    }


# ================== ADMIN POR DEFECTO ==================

def ensure_default_admin():
    """Crea o asegura el usuario admin / admin123."""
    cur = conn.cursor()
    cur.execute("SELECT id, username, role FROM users WHERE username = ?", ("admin",))
    row = cur.fetchone()

    if row:
        if row["role"] != "admin":
            cur.execute(
                "UPDATE users SET role = 'admin' WHERE id = ?",
                (row["id"],)
            )
            conn.commit()
            print(f"[INFO] Usuario existente '{row['username']}' promovido a admin.")
        else:
            print(f"[INFO] Usuario admin existente: {row['username']}")
        return

    password = "admin123"
    cur.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'admin')",
        ("admin", generate_password_hash(password))
    )
    conn.commit()
    print("[INFO] Usuario administrador creado:")
    print("   usuario: admin")
    print("   contraseña: admin123")


ensure_default_admin()

# ================== RUTAS PRINCIPALES ==================


@app.route("/")
def index():
    cur = conn.cursor()
    cur.execute("""
        SELECT p.id, p.title, p.content, p.image_filename, p.created_at,
               u.username, u.profile_image AS user_profile_image
        FROM posts p
        JOIN users u ON p.user_id = u.id
        ORDER BY p.created_at DESC
    """)
    posts = [dict(row) for row in cur.fetchall()]

    # reacciones y comentarios por post
    for p in posts:
        cur.execute(
            "SELECT reaction_type, COUNT(*) AS c FROM reactions WHERE post_id = ? GROUP BY reaction_type",
            (p["id"],)
        )
        reactions = {r["reaction_type"]: r["c"] for r in cur.fetchall()}
        p["reactions_by_type"] = reactions

        cur.execute(
            "SELECT c.id, c.content, c.created_at, c.parent_comment_id, "
            "u.username, u.profile_image AS user_profile_image "
            "FROM comments c "
            "JOIN users u ON c.user_id = u.id "
            "WHERE c.post_id = ? "
            "ORDER BY c.created_at ASC",
            (p["id"],)
        )
        p["comments"] = [dict(row) for row in cur.fetchall()]

    cur.execute("SELECT MAX(id) FROM events_log")
    row = cur.fetchone()
    last_event_id = row[0] if row and row[0] is not None else 0

    user = current_user()
    return render_template(
        "index.html",
        posts=posts,
        user=user,
        admin_allowed=is_admin_allowed(),
        restricted=is_restricted(user),
        last_event_id=last_event_id
    )


@app.route("/posts/<int:post_id>", methods=["GET"])
def view_post(post_id):
    cur = conn.cursor()
    cur.execute("""
        SELECT p.id, p.title, p.content, p.image_filename, p.created_at,
               u.username, u.profile_image AS user_profile_image
        FROM posts p
        JOIN users u ON p.user_id = u.id
        WHERE p.id = ?
    """, (post_id,))
    row = cur.fetchone()
    if not row:
        # mini vista de "post no encontrado"
        return render_template("post_not_found.html", post_id=post_id), 404

    post = dict(row)

    cur.execute(
        "SELECT reaction_type, COUNT(*) AS c FROM reactions WHERE post_id = ? GROUP BY reaction_type",
        (post_id,)
    )
    post["reactions_by_type"] = {r["reaction_type"]: r["c"] for r in cur.fetchall()}

    cur.execute(
        "SELECT c.id, c.content, c.created_at, c.parent_comment_id, "
        "u.username, u.profile_image AS user_profile_image "
        "FROM comments c "
        "JOIN users u ON c.user_id = u.id "
        "WHERE c.post_id = ? "
        "ORDER BY c.created_at ASC",
        (post_id,)
    )
    post["comments"] = [dict(r) for r in cur.fetchall()]

    cur.execute("SELECT MAX(id) FROM events_log")
    row_ev = cur.fetchone()
    last_event_id = row_ev[0] if row_ev and row_ev[0] is not None else 0

    user = current_user()
    return render_template(
        "index.html",
        posts=[post],
        user=user,
        admin_allowed=is_admin_allowed(),
        restricted=is_restricted(user),
        last_event_id=last_event_id
    )

# ================== AUTH ==================


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html", user=current_user())

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not username or not email or not password:
        return render_template(
            "register.html",
            error="Todos los campos son obligatorios.",
            user=current_user(),
        )

    cur = conn.cursor()

    # ¿Usuario ya existe?
    cur.execute("SELECT 1 FROM users WHERE username = ? OR email = ?", (username, email))
    if cur.fetchone():
        return render_template(
            "register.html",
            error="Ese usuario o correo ya está registrado.",
            user=current_user(),
        )

    pw_hash = generate_password_hash(password)

    # token de verificación
    token = secrets.token_urlsafe(32)
    now_iso = datetime.now(timezone.utc).isoformat()

    cur.execute(
        """
        INSERT INTO users (username, email, password_hash,
                           email_verified, email_token, email_token_created_at)
        VALUES (?, ?, ?, 0, ?, ?)
        """,
        (username, email, pw_hash, token, now_iso),
    )
    conn.commit()

    # enviar correo
    send_verification_email(email, token)

    return render_template(
        "register_pending.html",  # haz un template simple: "Revisa tu correo..."
        email=email,
        user=None,
    )

@app.get("/verify_email/<token>")
def verify_email(token):
    cur = conn.cursor()
    cur.execute(
        "SELECT id, email_verified FROM users WHERE email_token = ?",
        (token,),
    )
    row = cur.fetchone()
    if not row:
        return "Token inválido o ya usado.", 400

    if row["email_verified"]:
        return "Tu correo ya estaba verificado. Ya puedes iniciar sesión.", 200

    cur.execute(
        "UPDATE users SET email_verified = 1, email_token = NULL WHERE id = ?",
        (row["id"],),
    )
    conn.commit()

    # Puedes incluso crear una notificación de "verificación OK" si quieres
    return render_template("verify_success.html", user=current_user())


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html", user=current_user())

    username_or_email = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    cur = conn.cursor()
    cur.execute(
        "SELECT * FROM users WHERE username = ? OR email = ?",
        (username_or_email, username_or_email),
    )
    row = cur.fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        return render_template(
            "login.html",
            error="Usuario o contraseña incorrectos.",
            user=current_user(),
        )

    # ⛔ si no ha verificado correo
    if not row["email_verified"]:
        return render_template(
            "login.html",
            error="Debes verificar tu correo antes de iniciar sesión.",
            user=current_user(),
        )

    # aquí ya haces tu login normal
    session["user_id"] = row["id"]
    return redirect(url_for("index"))

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    u = current_user()
    if request.method == "GET":
        return render_template("forgot_password.html", user=u)

    email = request.form.get("email", "").strip().lower()

    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE email = ?", (email,))
    row = cur.fetchone()

    if row:
        user_row = dict(row)
        token = generate_token(32)

        # Borro tokens anteriores de este usuario
        cur.execute("DELETE FROM password_resets WHERE user_id = ?", (user_row["id"],))
        cur.execute(
            "INSERT INTO password_resets (user_id, token) VALUES (?, ?)",
            (user_row["id"], token),
        )
        conn.commit()

        # Enviar correo
        send_password_reset_email(user_row["email"], user_row["username"], token)

    # Siempre mostramos el mismo mensaje (aunque el correo no exista)
    msg = "Si el correo está registrado, te enviamos un enlace para restablecer la contraseña."
    return render_template("forgot_password.html", user=u, message=msg)

@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    u = current_user()
    cur = conn.cursor()
    cur.execute("SELECT * FROM password_resets WHERE token = ?", (token,))
    reset_row = cur.fetchone()

    if not reset_row:
        return "Link no válido o ya usado. Pide otro enlace de recuperación.", 400

    reset_row = dict(reset_row)

    # Validar caducidad (1 hora)
    created_at = datetime.strptime(reset_row["created_at"], "%Y-%m-%d %H:%M:%S")
    if datetime.utcnow() - created_at > timedelta(hours=1):
        cur.execute("DELETE FROM password_resets WHERE id = ?", (reset_row["id"],))
        conn.commit()
        return "El enlace ha expirado. Vuelve a solicitar la recuperación.", 400

    if request.method == "GET":
        return render_template("reset_password.html", user=u, token=token)

    # POST: cambiar contraseña
    pwd1 = request.form.get("password", "")
    pwd2 = request.form.get("password2", "")

    if not pwd1 or pwd1 != pwd2:
        error = "Las contraseñas no coinciden o están vacías."
        return render_template("reset_password.html", user=u, token=token, error=error)

    hashed = generate_password_hash(pwd1)
    cur.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hashed, reset_row["user_id"]))
    cur.execute("DELETE FROM password_resets WHERE user_id = ?", (reset_row["user_id"],))
    conn.commit()

    return redirect(url_for("login"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# ================== POSTS / REACCIONES / COMENTARIOS ==================
@app.route("/posts", methods=["POST"])
def create_post():
    u = current_user()
    if not u:
        return redirect(url_for("login"))

    # 🚫 BAN
    if u.get("status") == "banned":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "restricted", "type": "ban", "until": u.get("ban_until")}), 403
        return "Estás baneado hasta: {}".format(u.get("ban_until") or "nuevo aviso"), 403

    # 🤐 MUTE (no puede comentar/publicar/reaccionar)
    if u.get("status") == "muted":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "restricted", "type": "mute", "until": u.get("mute_until")}), 403
        return "Estás silenciado hasta: {}".format(u.get("mute_until") or "nuevo aviso"), 403

    # --- aquí sigue tu lógica normal ---
    ...


    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if is_restricted(user):
        return "Estás restringido, no puedes publicar por ahora.", 403

    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()

    # Rate limit
    if not enforce_rate_limit(user["id"], "create_post", min_interval_seconds=5):
        return "Estás publicando demasiado rápido, intenta de nuevo en unos segundos.", 429

    # === múltiples archivos ===
    uploaded_files = request.files.getlist("image")  # name="image"
    filenames = []

    for f in uploaded_files:
        if not f or not f.filename:
            continue
        if not allowed_upload(f.filename):
            continue
        safe_name = secure_filename(f.filename)
        path = os.path.join(UPLOAD_FOLDER, safe_name)
        f.save(path)
        filenames.append(safe_name)

    # Guardamos todos los nombres en un solo campo separados por "||"
    media_field = "||".join(filenames) if filenames else None

    # Si NO hay texto NI archivos, no publicamos nada
    if not title and not content and not media_field:
        return redirect(url_for("index"))

    cur = conn.cursor()
    cur.execute(
        "INSERT INTO posts (user_id, title, content, image_filename) VALUES (?, ?, ?, ?)",
        (user["id"], title, content, media_field)
    )
    conn.commit()
    post_id = cur.lastrowid

    update_post_tags(post_id, content)

    event_id, payload_json = log_event("CREATE_POST", {
        "post_id": post_id,
        "user_id": user["id"],
        "title": title,
        "content": content,
        "image_filename": media_field,
    })
    replicate_event(event_id, "CREATE_POST", payload_json)

    return redirect(url_for("index"))


@app.route("/posts/<int:post_id>/react", methods=["POST"])
def react_post(post_id):
    user = current_user()
    if not user:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "login required"}), 401
        return redirect(url_for("login"))

    # 🔒 Verificar ban / mute por status
    status = user.get("status")

    if status == "banned":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "ok": False,
                "error": "restricted",
                "type": "ban",
                "until": user.get("ban_until")
            }), 403
        return "Estás baneado hasta: {}".format(user.get("ban_until") or "nuevo aviso"), 403

    if status == "muted":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "ok": False,
                "error": "restricted",
                "type": "mute",
                "until": user.get("mute_until")
            }), 403
        return "Estás silenciado hasta: {}".format(user.get("mute_until") or "nuevo aviso"), 403

    # 🔐 Restricción original (restricted_until)
    if is_restricted(user):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "restricted", "until": user.get("restricted_until")}), 403
        return "Estás restringido, no puedes reaccionar.", 403

    reaction_type = request.form.get("reaction_type", "like").strip() or "like"

    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO reactions (user_id, post_id, reaction_type)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id, post_id) DO UPDATE SET reaction_type = excluded.reaction_type
        """,
        (user["id"], post_id, reaction_type)
    )
    conn.commit()

    cur.execute("SELECT user_id FROM posts WHERE id = ?", (post_id,))
    post_row = cur.fetchone()
    if post_row:
        post_owner_id = post_row["user_id"]
        if post_owner_id != user["id"]:
            create_notification(post_owner_id, "reaction", {
                "from_user": user["username"],
                "post_id": post_id,
                "reaction_type": reaction_type
            })

    event_id, payload_json = log_event("REACT_POST", {
        "post_id": post_id,
        "user_id": user["id"],
        "reaction_type": reaction_type,
    })
    replicate_event(event_id, "REACT_POST", payload_json)

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        cur.execute(
            "SELECT reaction_type, COUNT(*) AS c FROM reactions WHERE post_id = ? GROUP BY reaction_type",
            (post_id,)
        )
        reactions = {r["reaction_type"]: r["c"] for r in cur.fetchall()}
        cur.execute("SELECT COUNT(*) FROM comments WHERE post_id = ?", (post_id,))
        comments_count = cur.fetchone()[0]
        return jsonify({
            "ok": True,
            "post_id": post_id,
            "reactions": reactions,
            "comments_count": comments_count
        })

    return redirect(url_for("index"))



@app.route("/posts/<int:post_id>/comment", methods=["POST"])
def comment_post(post_id):
    user = current_user()
    if not user:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "login required"}), 401
        return redirect(url_for("login"))

    # 🔒 Verificar ban / mute por status (si existen esas columnas)
    status = user.get("status")

    if status == "banned":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "ok": False,
                "error": "restricted",
                "type": "ban",
                "until": user.get("ban_until")
            }), 403
        return "Estás baneado hasta: {}".format(user.get("ban_until") or "nuevo aviso"), 403

    if status == "muted":
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({
                "ok": False,
                "error": "restricted",
                "type": "mute",
                "until": user.get("mute_until")
            }), 403
        return "Estás silenciado hasta: {}".format(user.get("mute_until") or "nuevo aviso"), 403

    # 🔐 Restricción actual que ya tenías (restricted_until)
    if is_restricted(user):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "restricted", "until": user.get("restricted_until")}), 403
        return "Estás restringido, no puedes comentar.", 403

    content = request.form["content"].strip()
    parent_comment_id_raw = request.form.get("parent_comment_id", "").strip()
    parent_comment_id = int(parent_comment_id_raw) if parent_comment_id_raw else None

    if not content:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "empty"}), 400
        return redirect(url_for("index"))

    if not enforce_rate_limit(user["id"], "comment", min_interval_seconds=1):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": False, "error": "too_fast"}), 429
        return "Comentas demasiado rápido, intenta de nuevo en unos segundos.", 429

    cur = conn.cursor()
    cur.execute(
        "INSERT INTO comments (user_id, post_id, content, parent_comment_id) VALUES (?, ?, ?, ?)",
        (user["id"], post_id, content, parent_comment_id)
    )
    conn.commit()
    comment_id = cur.lastrowid

    cur.execute("SELECT user_id FROM posts WHERE id = ?", (post_id,))
    post_row = cur.fetchone()
    post_owner_id = post_row["user_id"] if post_row else None

    if parent_comment_id:
        cur.execute("SELECT user_id FROM comments WHERE id = ?", (parent_comment_id,))
        parent_row = cur.fetchone()
        parent_owner_id = parent_row["user_id"] if parent_row else None
    else:
        parent_owner_id = None

    if parent_owner_id and parent_owner_id != user["id"]:
        create_notification(parent_owner_id, "reply", {
            "from_user": user["username"],
            "post_id": post_id,
            "comment_id": comment_id,
            "excerpt": content[:80]
        })
    elif post_owner_id and post_owner_id != user["id"]:
        create_notification(post_owner_id, "comment", {
            "from_user": user["username"],
            "post_id": post_id,
            "comment_id": comment_id,
            "excerpt": content[:80]
        })

    event_id, payload_json = log_event("COMMENT_POST", {
        "comment_id": comment_id,
        "post_id": post_id,
        "user_id": user["id"],
        "content": content,
        "parent_comment_id": parent_comment_id,
    })
    replicate_event(event_id, "COMMENT_POST", payload_json)

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        cur.execute(
            "SELECT c.content, c.created_at, c.parent_comment_id, "
            "u.username, u.profile_image "
            "FROM comments c JOIN users u ON c.user_id = u.id "
            "WHERE c.id = ?",
            (comment_id,)
        )
        row = cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM comments WHERE post_id = ?", (post_id,))
        comments_count = cur.fetchone()[0]
        return jsonify({
            "ok": True,
            "post_id": post_id,
            "comment": {
                "id": comment_id,
                "username": row["username"],
                "content": row["content"],
                "created_at": row["created_at"],
                "parent_comment_id": row["parent_comment_id"],
                "profile_image": row["profile_image"]
            },
            "comments_count": comments_count
        })

    return redirect(url_for("index"))



@app.route("/api/comments/<int:comment_id>")
def get_comment(comment_id):
    cur = conn.cursor()
    cur.execute(
        "SELECT c.id, c.user_id, c.post_id, c.content, c.parent_comment_id, c.created_at, "
        "u.username, u.profile_image "
        "FROM comments c JOIN users u ON c.user_id = u.id "
        "WHERE c.id = ?",
        (comment_id,)
    )
    row = cur.fetchone()
    if not row:
        return jsonify({"ok": False, "error": "not_found"}), 404

    c = dict(row)
    return jsonify({
        "ok": True,
        "comment": {
            "id": c["id"],
            "user_id": c["user_id"],
            "post_id": c["post_id"],
            "content": c["content"],
            "parent_comment_id": c["parent_comment_id"],
            "created_at": c["created_at"],
            "username": c["username"],
            "profile_image": c["profile_image"]
        }
    })


@app.route("/admin/posts/<int:post_id>/delete", methods=["POST"])
def delete_post(post_id):
    if not is_admin_allowed():
        return "No autorizado (fuera de la red permitida o no eres admin)", 403

    cur = conn.cursor()
    cur.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    cur.execute("DELETE FROM reactions WHERE post_id = ?", (post_id,))
    cur.execute("DELETE FROM comments WHERE post_id = ?", (post_id,))
    conn.commit()

    event_id, payload_json = log_event("DELETE_POST", {"post_id": post_id})
    replicate_event(event_id, "DELETE_POST", payload_json)
    return redirect(url_for("index"))


@app.route("/user/posts/<int:post_id>/edit", methods=["GET", "POST"])
def edit_own_post(post_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    cur = conn.cursor()
    cur.execute("SELECT * FROM posts WHERE id = ?", (post_id,))
    row = cur.fetchone()
    if not row:
        return "Post no encontrado", 404

    post = dict(row)
    if post["user_id"] != user["id"]:
        return "No autorizado", 403

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()

        if not enforce_rate_limit(user["id"], "edit_post", min_interval_seconds=3):
            return "Editas demasiado rápido, intenta de nuevo en unos segundos.", 429

        # Nuevos archivos (multi)
        uploaded_files = request.files.getlist("image")
        filenames = []

        for f in uploaded_files:
            if not f or not f.filename:
                continue
            if not allowed_upload(f.filename):
                continue
            safe_name = secure_filename(f.filename)
            path = os.path.join(UPLOAD_FOLDER, safe_name)
            f.save(path)
            filenames.append(safe_name)

        if filenames:
            media_field = "||".join(filenames)
        else:
            # conservar lo que ya tenía
            media_field = post["image_filename"]

        # evitar dejar todo vacío
        if not title and not content and not media_field:
            return render_template(
                "edit_post.html",
                post=post,
                error="No puedes dejar la publicación completamente vacía.",
                user=user,
                admin_allowed=is_admin_allowed()
            )

        cur.execute(
            "UPDATE posts SET title = ?, content = ?, image_filename = ? WHERE id = ?",
            (title, content, media_field, post_id)
        )
        conn.commit()

        update_post_tags(post_id, content)

        event_id, payload_json = log_event("UPDATE_POST", {
            "post_id": post_id,
            "title": title,
            "content": content,
            "image_filename": media_field,
        })
        replicate_event(event_id, "UPDATE_POST", payload_json)

        return redirect(url_for("profile", username=user["username"]))

    # GET
    return render_template(
        "edit_post.html",
        post=post,
        user=user,
        admin_allowed=is_admin_allowed()
    )

@app.route("/user/posts/<int:post_id>/delete", methods=["POST"])
def delete_own_post(post_id):
    """
    Borrado de posts desde el perfil del propio usuario.
    """
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    cur = conn.cursor()
    cur.execute("SELECT user_id FROM posts WHERE id = ?", (post_id,))
    row = cur.fetchone()
    if not row:
        return "Post no encontrado", 404

    if row["user_id"] != user["id"]:
        return "No autorizado", 403

    cur.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    cur.execute("DELETE FROM reactions WHERE post_id = ?", (post_id,))
    cur.execute("DELETE FROM comments WHERE post_id = ?", (post_id,))
    conn.commit()

    event_id, payload_json = log_event("DELETE_POST", {"post_id": post_id})
    replicate_event(event_id, "DELETE_POST", payload_json)

    return redirect(url_for("profile", username=user["username"]))

# ================== PERFIL ==================


@app.route("/profile/<username>")
def profile(username):
    # Usuario logueado (si hay)
    user = current_user()

    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = ?", (username,))
    user_row = cur.fetchone()
    if not user_row:
        return "Usuario no encontrado", 404

    profile_user = dict(user_row)

    # ================== POSTS DEL USUARIO ==================
    cur.execute("""
        SELECT p.id, p.title, p.content, p.image_filename, p.created_at,
               u.username, u.profile_image AS user_profile_image
        FROM posts p
        JOIN users u ON p.user_id = u.id
        WHERE p.user_id = ?
        ORDER BY p.created_at DESC
    """, (profile_user["id"],))
    posts = [dict(row) for row in cur.fetchall()]

    # Reacciones y comentarios por post
    for p in posts:
        # Reacciones
        cur.execute(
            "SELECT reaction_type, COUNT(*) AS c "
            "FROM reactions WHERE post_id = ? GROUP BY reaction_type",
            (p["id"],)
        )
        p["reactions_by_type"] = {
            r["reaction_type"]: r["c"] for r in cur.fetchall()
        }

        # Comentarios
        cur.execute(
            "SELECT c.id, c.content, c.created_at, c.parent_comment_id, "
            "u.username, u.profile_image AS user_profile_image "
            "FROM comments c "
            "JOIN users u ON c.user_id = u.id "
            "WHERE c.post_id = ? "
            "ORDER BY c.created_at ASC",
            (p["id"],)
        )
        p["comments"] = [dict(row) for row in cur.fetchall()]

    # ================== POSTS GUARDADOS (solo si es su propio perfil) ==================
    saved_posts = []
    if user and user["id"] == profile_user["id"]:
        cur.execute("""
            SELECT p.id, p.title, p.content, p.image_filename, p.created_at,
                   u.username, u.profile_image AS user_profile_image
            FROM saved_posts s
            JOIN posts p ON s.post_id = p.id
            JOIN users u ON p.user_id = u.id
            WHERE s.user_id = ?
            ORDER BY s.created_at DESC
        """, (user["id"],))
        saved_posts = [dict(row) for row in cur.fetchall()]

    # ================== FLAGS PARA LA VISTA ==================
    admin_allowed = bool(user and user.get("role") == "admin")
    restricted = is_restricted(user) if user else False

    return render_template(
        "profile.html",
        profile_user=profile_user,
        posts=posts,
        saved_posts=saved_posts,
        user=user,
        admin_allowed=admin_allowed,
        restricted=restricted,
    )



@app.route("/profile/edit", methods=["GET", "POST"])
def edit_profile():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if request.method == "POST":
        bio = request.form.get("bio", "").strip()
        link = request.form.get("link", "").strip()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET bio = ?, link = ? WHERE id = ?",
            (bio, link, user["id"])
        )
        conn.commit()
        return redirect(url_for("profile", username=user["username"]))

    return render_template("edit_profile.html", user=user, admin_allowed=is_admin_allowed())


@app.route("/profile/upload_avatar", methods=["POST"])
def upload_avatar():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    file = request.files.get("avatar")
    if file and file.filename:
        if not allowed_image(file.filename):
            return "Formato de imagen no permitido.", 400
        filename = secure_filename(f"user{user['id']}_{file.filename}")
        path = os.path.join(AVATAR_FOLDER, filename)
        file.save(path)
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET profile_image = ? WHERE id = ?",
            (filename, user["id"])
        )
        conn.commit()
    return redirect(url_for("profile", username=user["username"]))

# ================== GUARDADOS ==================


@app.route("/posts/<int:post_id>/save", methods=["POST"])
def toggle_save_post(post_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    cur = conn.cursor()
    cur.execute(
        "SELECT 1 FROM saved_posts WHERE user_id = ? AND post_id = ?",
        (user["id"], post_id)
    )
    exists = cur.fetchone() is not None

    if exists:
        cur.execute("DELETE FROM saved_posts WHERE user_id = ? AND post_id = ?", (user["id"], post_id))
    else:
        cur.execute(
            "INSERT OR IGNORE INTO saved_posts (user_id, post_id) VALUES (?, ?)",
            (user["id"], post_id)
        )
    conn.commit()

    return redirect(request.referrer or url_for("index"))

# ================== BUSCADOR ==================


@app.route("/search")
def search():
    q = request.args.get("q", "").strip()
    username_filter = request.args.get("username", "").strip()
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()

    cur = conn.cursor()
    posts = []

    # Si q es @usuario y no hay más filtros, redirigimos al perfil
    if q.startswith("@") and not username_filter and not date_from and not date_to:
        username = q[1:]
        cur.execute("SELECT username FROM users WHERE username = ?", (username,))
        row = cur.fetchone()
        if row:
            return redirect(url_for("profile", username=row["username"]))

    # Si solo viene username_filter exacto, mandamos al perfil
    if username_filter and not q and not date_from and not date_to:
        cur.execute("SELECT username FROM users WHERE username = ?", (username_filter,))
        row = cur.fetchone()
        if row:
            return redirect(url_for("profile", username=row["username"]))

    where_clauses = []
    params = []

    if q:
        if q.startswith("#"):
            tag = q[1:].lower()
            where_clauses.append("t.tag = ?")
            params.append(tag)
        else:
            like_pattern = f"%{q}%"
            where_clauses.append(
                "(p.title LIKE ? OR p.content LIKE ? OR u.username LIKE ? OR c.content LIKE ?)"
            )
            params.extend([like_pattern, like_pattern, like_pattern, like_pattern])

    if username_filter:
        where_clauses.append("u.username LIKE ?")
        params.append(f"%{username_filter}%")

    if date_from:
        where_clauses.append("DATE(p.created_at) >= ?")
        params.append(date_from)

    if date_to:
        where_clauses.append("DATE(p.created_at) <= ?")
        params.append(date_to)

    sql = """
        SELECT DISTINCT p.id, p.title, p.content, p.image_filename, p.created_at,
               u.username, u.profile_image AS user_profile_image
        FROM posts p
        JOIN users u ON p.user_id = u.id
        LEFT JOIN comments c ON c.post_id = p.id
        LEFT JOIN post_tags t ON t.post_id = p.id
    """
    if where_clauses:
        sql += " WHERE " + " AND ".join(where_clauses)
    sql += " ORDER BY p.created_at DESC"

    if where_clauses:
        cur.execute(sql, tuple(params))
        posts = [dict(row) for row in cur.fetchall()]
    else:
        posts = []

    for p in posts:
        cur.execute(
            "SELECT reaction_type, COUNT(*) AS c FROM reactions WHERE post_id = ? GROUP BY reaction_type",
            (p["id"],)
        )
        p["reactions_by_type"] = {r["reaction_type"]: r["c"] for r in cur.fetchall()}

        cur.execute("SELECT COUNT(*) FROM comments WHERE post_id = ?", (p["id"],))
        p["comments_count"] = cur.fetchone()[0]

    user = current_user()
    return render_template(
        "search.html",
        q=q,
        username_filter=username_filter,
        date_from=date_from,
        date_to=date_to,
        posts=posts,
        user=user,
        admin_allowed=is_admin_allowed(),
        restricted=is_restricted(user)
    )


@app.route("/tag/<tag>")
def posts_by_tag(tag):
    cur = conn.cursor()
    cur.execute("""
        SELECT p.id, p.title, p.content, p.image_filename, p.created_at,
               u.username, u.profile_image AS user_profile_image
        FROM post_tags t
        JOIN posts p ON t.post_id = p.id
        JOIN users u ON p.user_id = u.id
        WHERE t.tag = ?
        ORDER BY p.created_at DESC
    """, (tag.lower(),))
    posts = [dict(row) for row in cur.fetchall()]

    user = current_user()
    return render_template(
        "search.html",
        q="#" + tag,
        username_filter="",
        date_from="",
        date_to="",
        posts=posts,
        user=user,
        admin_allowed=is_admin_allowed(),
        restricted=is_restricted(user)
    )

# ================== REPORTES / ADMIN / NOTIFICACIONES / SYNC ==================


@app.route("/reports/post/<int:post_id>", methods=["POST"])
def report_post(post_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    reason = request.form.get("reason", "").strip() or "Sin motivo"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO reports (reporter_user_id, post_id, comment_id, reason) VALUES (?, ?, NULL, ?)",
        (user["id"], post_id, reason)
    )
    conn.commit()
    return redirect(request.referrer or url_for("index"))


@app.route("/reports/comment/<int:comment_id>", methods=["POST"])
def report_comment(comment_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    reason = request.form.get("reason", "").strip() or "Sin motivo"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO reports (reporter_user_id, post_id, comment_id, reason) VALUES (?, NULL, ?, ?)",
        (user["id"], comment_id, reason)
    )
    conn.commit()
    return redirect(request.referrer or url_for("index"))


@app.route("/admin/dashboard")
def admin_dashboard():
    if not is_admin_allowed():
        return "No autorizado", 403

    cur = conn.cursor()

    # Contadores
    cur.execute("SELECT COUNT(*) FROM users")
    users_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM posts")
    posts_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM comments")
    comments_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM reports")
    reports_count = cur.fetchone()[0]

    # Reportes recientes + checar si el post/comentario todavía existen
    cur.execute("""
        SELECT 
            r.id,
            r.reason,
            r.created_at,
            r.post_id,
            r.comment_id,
            u.username AS reporter_username,
            (SELECT COUNT(*) FROM posts  p WHERE p.id = r.post_id)     AS post_exists,
            (SELECT COUNT(*) FROM comments c WHERE c.id = r.comment_id) AS comment_exists
        FROM reports r
        LEFT JOIN users u ON u.id = r.reporter_user_id
        ORDER BY r.created_at DESC
        LIMIT 20
    """)
    reports = [dict(row) for row in cur.fetchall()]

    return render_template(
        "admin_dashboard.html",
        users_count=users_count,
        posts_count=posts_count,
        comments_count=comments_count,
        reports_count=reports_count,
        reports=reports,
        user=current_user(),
        admin_allowed=True
    )


from flask import abort  # si aún no lo tienes arriba

@app.post("/admin/reports/clear")
def admin_clear_reports():
    user = current_user()
    if not user or not is_admin_allowed():
        abort(403)

    cur = conn.cursor()
    cur.execute("DELETE FROM reports")
    conn.commit()

    return redirect(url_for("admin_dashboard"))

import json

def require_admin(user):
    return user and user.get("role") == "admin"  # adapta a tu sistema

@app.post("/admin/users/<int:user_id>/punish")
def admin_punish_user(user_id):
    admin = current_user()
    if not admin or admin.get("role") != "admin":
        abort(403)

    action = request.form.get("action")
    reason = (request.form.get("reason") or "").strip() or "Incumplimiento de reglas"
    minutes_raw = (request.form.get("minutes") or "").strip()
    minutes = int(minutes_raw) if minutes_raw.isdigit() else 0

    now = datetime.now(UTC)
    until = None
    if minutes > 0:
        until = (now + timedelta(minutes=minutes)).isoformat()

    cur = conn.cursor()

    # Obtenemos username para redirigir luego al perfil
    cur.execute("SELECT username FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    username = row["username"] if row else None

    # ---- aplicar castigo según acción ----
    if action == "mute":
        cur.execute(
            "UPDATE users SET status='muted', mute_until=?, last_strike_reason=? WHERE id=?",
            (until, reason, user_id)
        )
        create_notification(user_id, "punish_mute", {
            "by_admin": admin["username"],
            "reason": reason,
            "until": until
        })

    elif action == "ban":
        cur.execute(
            "UPDATE users SET status='banned', ban_until=?, last_strike_reason=? WHERE id=?",
            (until, reason, user_id)
        )
        create_notification(user_id, "punish_ban", {
            "by_admin": admin["username"],
            "reason": reason,
            "until": until
        })

    elif action == "strike":
        cur.execute(
            """
            UPDATE users
            SET strike_count = COALESCE(strike_count, 0) + 1,
                last_strike_reason = ?
            WHERE id = ?
            """,
            (reason, user_id)
        )
        create_notification(user_id, "punish_strike", {
            "by_admin": admin["username"],
            "reason": reason
        })

    elif action == "clear":
        cur.execute(
            """
            UPDATE users
            SET status='normal',
                mute_until=NULL,
                ban_until=NULL,
                last_strike_reason=NULL
            WHERE id=?
            """,
            (user_id,)
        )

    conn.commit()

    # Redirigimos al perfil del usuario castigado
    if username:
        return redirect(url_for("profile", username=username))
    return redirect(url_for("admin_dashboard"))




@app.route("/api/notifications/new")
def notifications_new_api():
    """Devuelve notificaciones nuevas para toasts y las marca como leídas."""
    user = current_user()
    if not user:
        return jsonify([])

    cur = conn.cursor()
    cur.execute("""
        SELECT id, type, data, created_at
        FROM notifications
        WHERE user_id = ? AND read = 0
        ORDER BY created_at DESC
        LIMIT 5
    """, (user["id"],))
    rows = cur.fetchall()

    items = []
    for r in rows:
        try:
            data = json.loads(r["data"] or "{}")
        except Exception:
            data = {}
        items.append({
            "id": r["id"],
            "type": r["type"],
            "data": data,
            "created_at": r["created_at"]
        })

    # marcamos como leídas las que acabamos de mandar
    cur.execute("UPDATE notifications SET read = 1 WHERE user_id = ? AND read = 0", (user["id"],))
    conn.commit()

    return jsonify(items)


@app.route("/admin/users/<int:user_id>/restrict", methods=["POST"])
def restrict_user(user_id):
    if not is_admin_allowed():
        return "No autorizado", 403

    minutes_str = request.form.get("minutes", "0").strip()
    try:
        minutes = int(minutes_str)
    except ValueError:
        minutes = 0

    cur = conn.cursor()
    cur.execute("SELECT username FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        return "Usuario no encontrado", 404
    username = row["username"]

    if minutes <= 0:
        cur.execute("UPDATE users SET restricted_until = NULL WHERE id = ?", (user_id,))
    else:
        until = datetime.utcnow() + timedelta(minutes=minutes)
        cur.execute("UPDATE users SET restricted_until = ? WHERE id = ?", (until.isoformat(), user_id))
    conn.commit()

    return redirect(url_for("profile", username=username))


@app.route("/sync")
def sync_events():
    last_id = int(request.args.get("last_event_id", 0))
    cur = conn.cursor()
    cur.execute(
        "SELECT id, event_type, payload FROM events_log WHERE id > ? ORDER BY id ASC",
        (last_id,)
    )
    rows = cur.fetchall()
    events = []
    for r in rows:
        events.append({
            "id": r["id"],
            "event_type": r["event_type"],
            "payload": json.loads(r["payload"]),
        })
    return jsonify(events)


@app.route("/api/reactions_summary")
def reactions_summary():
    cur = conn.cursor()
    cur.execute("SELECT id FROM posts")
    post_ids = [row["id"] for row in cur.fetchall()]

    result = []
    for pid in post_ids:
        cur.execute(
            "SELECT reaction_type, COUNT(*) AS c FROM reactions WHERE post_id = ? GROUP BY reaction_type",
            (pid,)
        )
        reactions = {r["reaction_type"]: r["c"] for r in cur.fetchall()}
        cur.execute("SELECT COUNT(*) FROM comments WHERE post_id = ?", (pid,))
        comments_count = cur.fetchone()[0]
        result.append({
            "post_id": pid,
            "reactions": reactions,
            "comments_count": comments_count
        })
    return jsonify(result)


@app.get("/notifications")
def notifications_view():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, user_id, type, data, created_at, read
        FROM notifications
        WHERE user_id = ?
        ORDER BY created_at DESC
        """,
        (user["id"],),
    )
    rows = cur.fetchall()

    notifications = []
    for r in rows:
        raw = r["data"]
        try:
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {}

        notifications.append(
            {
                "id": r["id"],
                "user_id": r["user_id"],
                "type": r["type"],
                "data": data,
                "created_at": r["created_at"],
                "read": r["read"],
            }
        )

    return render_template(
        "notifications.html",
        notifications=notifications,
        user=user,
        admin_allowed=is_admin_allowed(),
        restricted=is_restricted(user),
    )
@app.post("/notifications/delete/<int:notif_id>")
def delete_notification(notif_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    cur = conn.cursor()
    cur.execute(
        "DELETE FROM notifications WHERE id = ? AND user_id = ?",
        (notif_id, user["id"])
    )
    conn.commit()

    return redirect(url_for("notifications_view"))

# ================== MAIN ==================

if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
