"""
Revanagiri Computer & Security Systems — Production App
==========================================================
Single Flask application combining what was previously 5 separate
microservices (auth, catalog, blog, enquiry, gateway) into ONE process.

Why merged: simpler to deploy, one port, one set of dependencies,
one process to monitor/restart. Internal HTTP calls between services
are replaced with direct Python function/DB calls — same behavior,
less overhead, no risk of "service down" errors between internal calls.

Run locally:        python app.py
Run in production:  gunicorn -w 4 -b 0.0.0.0:5000 app:app
"""
import os
import re
import uuid
import socket
import datetime
import threading
from functools import wraps

import jwt
from flask import (
    Flask, render_template, request, jsonify,
    redirect, url_for, session
)
from flask_cors import CORS
from flask_mail import Mail, Message
from pymongo import MongoClient
from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

# ---------------------------------------------------------------------------
# APP SETUP
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

app = Flask(
    __name__,
    template_folder=os.path.join(FRONTEND_DIR, "templates"),
    static_folder=os.path.join(FRONTEND_DIR, "static"),
)
app.secret_key = os.getenv("JWT_SECRET", "dev-secret")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # correct client IP/scheme behind a reverse proxy (nginx, Render, Railway, etc.)
CORS(app)

MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "8"))
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret")
JWT_EXPIRY_HOURS = int(os.getenv("JWT_EXPIRY_HOURS", "12"))
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", "revanagiri")

UPLOAD_FOLDER = os.path.join(FRONTEND_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

CATEGORIES = [
    "CCTV Cameras", "Solar Cameras", "Laptops", "Computers", "Printers",
    "Inverters & Batteries", "Kitchen Chimneys", "WiFi Routers",
    "Biometric Devices", "Pendrives & Storage", "Other"
]

SHOP_INFO = {
    "name": "Revanagiri Computer & Security Systems",
    "phone": os.getenv("SHOP_PHONE", "9535059254"),
    "email": os.getenv("SHOP_EMAIL", "revanagiricomputers@gmail.com"),
    "gstin": os.getenv("SHOP_GSTIN", "29BKQPV3231D1ZV"),
    "address": os.getenv("SHOP_ADDRESS", "Jawali Complex, Super Market, Kalaburagi - 585101, Karnataka"),
    "owner": "Veeresha",
}

# ---------------------------------------------------------------------------
# EMAIL (Flask-Mail via Gmail SMTP)
# ---------------------------------------------------------------------------
# Uses a Gmail "App Password" (NOT the normal Gmail login password).
# Generate one at: https://myaccount.google.com/apppasswords
# (requires 2-Step Verification to be turned on for the Gmail account)
app.config["MAIL_SERVER"] = os.getenv("MAIL_SERVER", "smtp.gmail.com")
app.config["MAIL_PORT"] = int(os.getenv("MAIL_PORT", "587"))
app.config["MAIL_USE_TLS"] = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
app.config["MAIL_USE_SSL"] = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME", SHOP_INFO["email"])
app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD", "")
app.config["MAIL_DEFAULT_SENDER"] = (SHOP_INFO["name"], os.getenv("MAIL_USERNAME", SHOP_INFO["email"]))
MAIL_TO = os.getenv("MAIL_TO", SHOP_INFO["email"])  # where shop notifications land
MAIL_ENABLED = bool(app.config["MAIL_PASSWORD"])  # quietly skip sending if no password configured

mail = Mail(app)


MAIL_SEND_TIMEOUT_SECONDS = int(os.getenv("MAIL_SEND_TIMEOUT_SECONDS", "10"))


def _send_email_now(subject, recipients, body, html):
    """Actually sends the email. Runs inside app_context (needed since this
    executes on a background thread, outside the original request context)."""
    with app.app_context():
        try:
            # Bound how long the underlying socket can block, so a slow or
            # unreachable SMTP server can never hang this background thread forever.
            old_timeout = socket.getdefaulttimeout()
            socket.setdefaulttimeout(MAIL_SEND_TIMEOUT_SECONDS)
            try:
                msg = Message(subject=subject, recipients=recipients, body=body, html=html)
                mail.send(msg)
            finally:
                socket.setdefaulttimeout(old_timeout)
        except Exception as exc:  # noqa: BLE001 - must never crash the background thread
            app.logger.error("Failed to send email '%s' to %s: %s", subject, recipients, exc)


def send_email_safe(subject, recipients, body, html=None):
    """Queue an email to be sent on a background thread.
    Never blocks or raises into the calling request — if MAIL_PASSWORD isn't
    configured, or the SMTP server is slow/unreachable, the customer's request
    (e.g. submitting an enquiry) still completes immediately and successfully;
    the enquiry is always saved to the database regardless of email outcome."""
    if not MAIL_ENABLED:
        app.logger.warning("Email not sent (MAIL_PASSWORD not configured): %s", subject)
        return False
    thread = threading.Thread(
        target=_send_email_now, args=(subject, recipients, body, html), daemon=True
    )
    thread.start()
    return True

# ---------------------------------------------------------------------------
# DATABASE
# ---------------------------------------------------------------------------
client = MongoClient(MONGO_URI)
db = client[DB_NAME]
products_col = db["products"]
posts_col = db["blog_posts"]
enquiries_col = db["enquiries"]


# ---------------------------------------------------------------------------
# HELPERS — shared
# ---------------------------------------------------------------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_image(file_obj):
    """Saves an uploaded image with a random filename. Returns filename or None."""
    if file_obj and file_obj.filename and allowed_file(file_obj.filename):
        ext = file_obj.filename.rsplit(".", 1)[1].lower()
        filename = f"{uuid.uuid4().hex}.{ext}"
        file_obj.save(os.path.join(UPLOAD_FOLDER, filename))
        return filename
    return None


def delete_uploaded_image(filename):
    if filename:
        path = os.path.join(UPLOAD_FOLDER, filename)
        if os.path.exists(path):
            os.remove(path)


def serialize_doc(doc):
    doc["_id"] = str(doc["_id"])
    return doc


def slugify(title):
    slug = title.lower().strip()
    slug = re.sub(r"[^a-z0-9\s-]", "", slug)
    slug = re.sub(r"[\s-]+", "-", slug).strip("-")
    return slug or uuid.uuid4().hex[:8]


@app.template_filter("fmtdate")
def fmtdate(value, fmt="%d %b %Y"):
    """Format a datetime (now always a real datetime object in the merged app,
    but kept defensive in case a string ever ends up here)."""
    if not value:
        return ""
    if isinstance(value, datetime.datetime):
        return value.strftime(fmt)
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime(fmt)
    except (ValueError, TypeError):
        return str(value)


@app.context_processor
def inject_shop_info():
    return {"shop": SHOP_INFO}


# ---------------------------------------------------------------------------
# AUTH — JWT issuance + admin_required decorator (was auth-service)
# ---------------------------------------------------------------------------
def create_token(email):
    payload = {
        "email": email,
        "role": "admin",
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=JWT_EXPIRY_HOURS),
        "iat": datetime.datetime.utcnow(),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def admin_session_required():
    """Used by page routes (session-cookie based)."""
    return bool(session.get("admin_token"))


def admin_required(f):
    """Used to protect JSON API endpoints via Bearer token (kept for parity /
    for any external API consumers); page routes use admin_session_required instead."""
    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        token = auth_header.split(" ", 1)[1] if auth_header.startswith("Bearer ") else None
        if not token:
            return jsonify({"error": "Missing authorization token."}), 401
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
            if payload.get("role") != "admin":
                return jsonify({"error": "Admin access required."}), 403
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Token expired. Please log in again."}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token."}), 401
        return f(*args, **kwargs)
    return decorated


# ===========================================================================
# PUBLIC PAGES
# ===========================================================================

@app.route("/")
def home():
    products = list(products_col.find().sort("created_at", -1).limit(8))
    posts = list(posts_col.find({"published": True}).sort("created_at", -1).limit(3))
    return render_template("index.html",
                            products=[serialize_doc(p) for p in products],
                            posts=[serialize_doc(p) for p in posts])


@app.route("/products")
def products_page():
    category = request.args.get("category", "All")
    search = request.args.get("search", "")
    query = {}
    if category and category != "All":
        query["category"] = category
    if search:
        query["name"] = {"$regex": re.escape(search), "$options": "i"}

    products = list(products_col.find(query).sort("created_at", -1))
    return render_template("products.html",
                            products=[serialize_doc(p) for p in products],
                            categories=CATEGORIES,
                            selected_category=category,
                            search=search)


@app.route("/products/<product_id>")
def product_detail(product_id):
    try:
        product = products_col.find_one({"_id": ObjectId(product_id)})
    except InvalidId:
        return render_template("404.html"), 404
    if not product:
        return render_template("404.html"), 404
    return render_template("product_detail.html", product=serialize_doc(product))


@app.route("/blog")
def blog_page():
    posts = list(posts_col.find({"published": True}).sort("created_at", -1))
    return render_template("blog.html", posts=[serialize_doc(p) for p in posts])


@app.route("/blog/<slug>")
def blog_detail(slug):
    post = posts_col.find_one({"slug": slug})
    if not post:
        return render_template("404.html"), 404
    return render_template("blog_detail.html", post=serialize_doc(post))


@app.route("/contact")
def contact_page():
    return render_template("contact.html")


# ---------------------------------------------------------------------------
# PUBLIC API — enquiry form submission (used by main.js via fetch)
# ---------------------------------------------------------------------------
@app.route("/api/enquiries", methods=["POST"])
def api_submit_enquiry():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or "").strip()
    message = (data.get("message") or "").strip()
    product_interest = (data.get("product_interest") or "").strip()

    if not name or not phone:
        return jsonify({"error": "Name and phone number are required."}), 400

    doc = {
        "name": name,
        "phone": phone,
        "email": email,
        "message": message,
        "product_interest": product_interest,
        "status": "new",
        "created_at": datetime.datetime.utcnow(),
    }
    result = enquiries_col.insert_one(doc)
    doc["_id"] = str(result.inserted_id)

    # --- Notify the shop owner ---
    shop_body = (
        f"New enquiry received on the website:\n\n"
        f"Name: {name}\n"
        f"Phone: {phone}\n"
        f"Email: {email or '(not provided)'}\n"
        f"Product interest: {product_interest or '(not specified)'}\n"
        f"Message: {message or '(none)'}\n\n"
        f"Reply by calling the customer back on {phone}."
    )
    send_email_safe(
        subject=f"New Enquiry — {name} ({phone})",
        recipients=[MAIL_TO],
        body=shop_body,
    )

    # --- Auto-reply confirmation to the customer, only if they gave an email ---
    if email:
        customer_body = (
            f"Hi {name},\n\n"
            f"Thank you for reaching out to {SHOP_INFO['name']}. "
            f"We've received your enquiry and will call you back shortly on {phone}.\n\n"
            f"Your message: {message or '(no message provided)'}\n\n"
            f"If it's urgent, feel free to call us directly at {SHOP_INFO['phone']}.\n\n"
            f"— {SHOP_INFO['name']}\n"
            f"{SHOP_INFO['address']}"
        )
        send_email_safe(
            subject=f"We've received your enquiry — {SHOP_INFO['name']}",
            recipients=[email],
            body=customer_body,
        )

    return jsonify({"enquiry": doc, "message": "Thank you! We'll call you back shortly."}), 201


# ===========================================================================
# ADMIN — AUTH
# ===========================================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "GET":
        if session.get("admin_token"):
            return redirect(url_for("admin_dashboard"))
        return render_template("admin/login.html")

    email = (request.form.get("email", "") or "").strip().lower()
    password = request.form.get("password", "") or ""

    if not email or not password or email != ADMIN_EMAIL.strip().lower() or password != ADMIN_PASSWORD:
        return render_template("admin/login.html", error="Invalid email or password.")

    session["admin_token"] = create_token(email)
    session["admin_email"] = email
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


# ===========================================================================
# ADMIN — DASHBOARD
# ===========================================================================

@app.route("/admin")
@app.route("/admin/dashboard")
def admin_dashboard():
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    products = list(products_col.find().sort("created_at", -1))
    posts = list(posts_col.find().sort("created_at", -1))
    enquiries = list(enquiries_col.find().sort("created_at", -1))
    new_enquiry_count = sum(1 for e in enquiries if e.get("status") == "new")

    return render_template(
        "admin/dashboard.html",
        products=[serialize_doc(p) for p in products],
        posts=[serialize_doc(p) for p in posts],
        enquiries=[serialize_doc(e) for e in enquiries],
        new_enquiry_count=new_enquiry_count,
        admin_email=session.get("admin_email"),
    )


# ===========================================================================
# ADMIN — PRODUCTS  (was catalog-service)
# ===========================================================================

@app.route("/admin/products")
def admin_products():
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    products = list(products_col.find().sort("created_at", -1))
    return render_template("admin/products.html",
                            products=[serialize_doc(p) for p in products],
                            categories=CATEGORIES)


@app.route("/admin/products/new", methods=["GET", "POST"])
def admin_new_product():
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    if request.method == "GET":
        return render_template("admin/product_form.html", product=None, categories=CATEGORIES)

    name = (request.form.get("name") or "").strip()
    if not name:
        return render_template("admin/product_form.html", product=None, categories=CATEGORIES,
                                error="Product name is required.")

    doc = {
        "name": name,
        "category": (request.form.get("category") or "Other").strip(),
        "price": (request.form.get("price") or "").strip(),
        "description": (request.form.get("description") or "").strip(),
        "specs": (request.form.get("specs") or "").strip(),
        "in_stock": (request.form.get("in_stock", "true").lower() == "true"),
        "image": save_uploaded_image(request.files.get("image")),
        "created_at": datetime.datetime.utcnow(),
        "updated_at": datetime.datetime.utcnow(),
    }
    products_col.insert_one(doc)
    return redirect(url_for("admin_products"))


@app.route("/admin/products/<product_id>/edit", methods=["GET", "POST"])
def admin_edit_product(product_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    try:
        oid = ObjectId(product_id)
    except InvalidId:
        return redirect(url_for("admin_products"))

    existing = products_col.find_one({"_id": oid})
    if not existing:
        return redirect(url_for("admin_products"))

    if request.method == "GET":
        return render_template("admin/product_form.html",
                                product=serialize_doc(existing), categories=CATEGORIES)

    update_fields = {
        "name": (request.form.get("name") or existing["name"]).strip(),
        "category": (request.form.get("category") or existing.get("category", "Other")).strip(),
        "price": (request.form.get("price") or "").strip(),
        "description": (request.form.get("description") or "").strip(),
        "specs": (request.form.get("specs") or "").strip(),
        "in_stock": (request.form.get("in_stock", "true").lower() == "true"),
        "updated_at": datetime.datetime.utcnow(),
    }

    new_image_file = request.files.get("image")
    if new_image_file and new_image_file.filename:
        new_filename = save_uploaded_image(new_image_file)
        if new_filename:
            delete_uploaded_image(existing.get("image"))
            update_fields["image"] = new_filename

    products_col.update_one({"_id": oid}, {"$set": update_fields})
    return redirect(url_for("admin_products"))


@app.route("/admin/products/<product_id>/delete", methods=["POST"])
def admin_delete_product(product_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    try:
        oid = ObjectId(product_id)
    except InvalidId:
        return redirect(url_for("admin_products"))

    existing = products_col.find_one({"_id": oid})
    if existing:
        delete_uploaded_image(existing.get("image"))
        products_col.delete_one({"_id": oid})
    return redirect(url_for("admin_products"))


# ===========================================================================
# ADMIN — BLOG  (was blog-service)
# ===========================================================================

@app.route("/admin/blog")
def admin_blog():
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    posts = list(posts_col.find().sort("created_at", -1))
    return render_template("admin/blog.html", posts=[serialize_doc(p) for p in posts])


@app.route("/admin/blog/new", methods=["GET", "POST"])
def admin_new_post():
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    if request.method == "GET":
        return render_template("admin/post_form.html", post=None)

    title = (request.form.get("title") or "").strip()
    content = (request.form.get("content") or "").strip()
    if not title or not content:
        return render_template("admin/post_form.html", post=None,
                                error="Title and content are required.")

    base_slug = slugify(title)
    slug = base_slug
    counter = 1
    while posts_col.find_one({"slug": slug}):
        slug = f"{base_slug}-{counter}"
        counter += 1

    excerpt = (request.form.get("excerpt") or "").strip()
    doc = {
        "title": title,
        "slug": slug,
        "content": content,
        "excerpt": excerpt or (content[:160] + "..." if len(content) > 160 else content),
        "image": save_uploaded_image(request.files.get("image")),
        "published": (request.form.get("published", "true").lower() == "true"),
        "created_at": datetime.datetime.utcnow(),
        "updated_at": datetime.datetime.utcnow(),
    }
    posts_col.insert_one(doc)
    return redirect(url_for("admin_blog"))


@app.route("/admin/blog/<post_id>/edit", methods=["GET", "POST"])
def admin_edit_post(post_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    try:
        oid = ObjectId(post_id)
    except InvalidId:
        return redirect(url_for("admin_blog"))

    existing = posts_col.find_one({"_id": oid})
    if not existing:
        return redirect(url_for("admin_blog"))

    if request.method == "GET":
        return render_template("admin/post_form.html", post=serialize_doc(existing))

    update_fields = {
        "content": (request.form.get("content") or existing["content"]).strip(),
        "excerpt": (request.form.get("excerpt") or "").strip(),
        "published": (request.form.get("published", "true").lower() == "true"),
        "updated_at": datetime.datetime.utcnow(),
    }

    new_title = (request.form.get("title") or "").strip()
    if new_title and new_title != existing.get("title"):
        update_fields["title"] = new_title
        base_slug = slugify(new_title)
        slug = base_slug
        counter = 1
        while posts_col.find_one({"slug": slug, "_id": {"$ne": oid}}):
            slug = f"{base_slug}-{counter}"
            counter += 1
        update_fields["slug"] = slug
    elif new_title:
        update_fields["title"] = new_title

    new_image_file = request.files.get("image")
    if new_image_file and new_image_file.filename:
        new_filename = save_uploaded_image(new_image_file)
        if new_filename:
            delete_uploaded_image(existing.get("image"))
            update_fields["image"] = new_filename

    posts_col.update_one({"_id": oid}, {"$set": update_fields})
    return redirect(url_for("admin_blog"))


@app.route("/admin/blog/<post_id>/delete", methods=["POST"])
def admin_delete_post(post_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    try:
        oid = ObjectId(post_id)
    except InvalidId:
        return redirect(url_for("admin_blog"))

    existing = posts_col.find_one({"_id": oid})
    if existing:
        delete_uploaded_image(existing.get("image"))
        posts_col.delete_one({"_id": oid})
    return redirect(url_for("admin_blog"))


# ===========================================================================
# ADMIN — ENQUIRIES  (was enquiry-service)
# ===========================================================================

@app.route("/admin/enquiries")
def admin_enquiries():
    if not admin_session_required():
        return redirect(url_for("admin_login"))

    status_filter = request.args.get("status", "all")
    query = {} if status_filter == "all" else {"status": status_filter}
    enquiries = list(enquiries_col.find(query).sort("created_at", -1))
    return render_template("admin/enquiries.html",
                            enquiries=[serialize_doc(e) for e in enquiries],
                            status_filter=status_filter)


@app.route("/admin/enquiries/<enquiry_id>/status", methods=["POST"])
def admin_update_enquiry_status(enquiry_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    try:
        oid = ObjectId(enquiry_id)
    except InvalidId:
        return redirect(url_for("admin_enquiries"))

    new_status = request.form.get("status", "new")
    if new_status in ("new", "contacted", "closed"):
        enquiries_col.update_one({"_id": oid}, {"$set": {"status": new_status}})
    return redirect(url_for("admin_enquiries"))


@app.route("/admin/enquiries/<enquiry_id>/delete", methods=["POST"])
def admin_delete_enquiry(enquiry_id):
    if not admin_session_required():
        return redirect(url_for("admin_login"))
    try:
        oid = ObjectId(enquiry_id)
    except InvalidId:
        return redirect(url_for("admin_enquiries"))
    enquiries_col.delete_one({"_id": oid})
    return redirect(url_for("admin_enquiries"))


# ===========================================================================
# ERROR HANDLERS
# ===========================================================================

@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


@app.errorhandler(413)
def too_large(e):
    return jsonify({"error": f"File too large. Max upload size is {MAX_UPLOAD_MB}MB."}), 413


# ===========================================================================
# ENTRYPOINT
# ===========================================================================
if __name__ == "__main__":
    port = int(os.getenv("PORT", os.getenv("GATEWAY_PORT", 5000)))
    debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
