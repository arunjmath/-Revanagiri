# Revanagiri Computer & Security Systems — Website (Production / Single-App Version)

This is the **merged, production-ready version** of the site: one Flask app, one process,
one port — instead of the 5 separate microservices from the earlier version. Same features,
same look, simpler to run and deploy.

- Public site: Home, Products catalog, Blog, Contact/Enquiry form
- "Call Now" popup showing **9535059254** (plus a floating call button on mobile)
- Admin panel: add/edit/delete products, write/edit/delete blog posts, view & manage enquiries
- Admin login: `revanagiricomputers@gmail.com` / `123456`

---

## 1. Project Structure

```
revanagiri-production/
│
├── app.py                  ← The ENTIRE backend. One file, one Flask app.
├── requirements.txt        ← All dependencies (Flask, PyMongo, gunicorn, etc.)
├── Procfile                 ← Used by hosting platforms (Render/Railway) to start the app
├── .env                      ← Your secrets (Mongo URI, admin password, etc.)
├── .env.example               ← Template version (safe to share/commit)
├── install.bat                ← Double-click to install everything (Windows)
├── start.bat                   ← Double-click to launch the site (Windows)
│
└── frontend/
    ├── templates/            ← All HTML pages (Jinja2 templates) — unchanged from before
    │   ├── base.html, index.html, products.html, blog.html, contact.html, ...
    │   └── admin/             ← Admin panel pages
    └── static/
        ├── css/style.css     ← All styling
        ├── js/main.js        ← Call popup, nav menu, enquiry form logic
        └── uploads/          ← Product & blog images get saved here
```

**What changed from the microservices version:** the old `auth-service`, `catalog-service`,
`blog-service`, `enquiry-service`, and `gateway` folders are gone. Everything they did is now
inside `app.py` as plain Python functions talking directly to MongoDB — no internal HTTP calls,
no multiple ports, no juggling 5 terminal windows. The HTML templates and CSS/JS are **identical**
to before, so the site looks and behaves the same.

---

## 2. Requirements

- **Python 3.10+** — https://www.python.org/downloads/ (check "Add Python to PATH" during install)
- A **MongoDB Atlas** account (your connection string is already filled into `.env`)
- Internet connection

---

## 3. MongoDB Atlas — Required Setup Step

1. Go to https://cloud.mongodb.com and log in
2. Open your cluster → **Network Access**
3. Click **Add IP Address** → **Allow Access from Anywhere** (for now) → Confirm

> 🔐 **Security reminder:** your DB password lives in `.env`. Don't commit or share this file.
> If you ever paste your `.env` contents somewhere public, go rotate the MongoDB password in
> Atlas (Database Access → Edit user → Edit Password) right after.

---

## 4. Running Locally on Windows

1. Unzip the project anywhere, e.g. `C:\Users\YourName\Desktop\revanagiri-production`
2. Double-click **`install.bat`** (first time only) — creates `venv`, installs packages
3. Double-click **`start.bat`** — starts the app and opens your browser to `http://localhost:5000`
4. To stop, close the command window (or press `Ctrl+C` inside it)

That's the whole thing now — **one window**, not five.

### Running manually instead of using the .bat files
```
venv\Scripts\activate
python app.py
```

---

## 5. Using the Site

- **http://localhost:5000/** — Home
- **http://localhost:5000/products** — Catalog with category filter & search
- **http://localhost:5000/blog** — Blog
- **http://localhost:5000/contact** — Enquiry form
- **http://localhost:5000/admin/login** — Admin panel
  - Email: `revanagiricomputers@gmail.com`
  - Password: `123456`
  - Manage Products, Blog posts, and Enquiries from here

> ⚠️ Change `ADMIN_PASSWORD` in `.env` before this goes live anywhere public.

---

## 6. Deploying to Production (Real Hosting)

This app is now a single, standard Flask app, which makes it deployable almost anywhere that
runs Python. A few common options:

### Option A — Render / Railway (easiest, free tier available)
1. Push this project to a GitHub repo (`.env` is excluded automatically via `.gitignore` —
   you'll set environment variables in the platform's dashboard instead)
2. Create a new **Web Service** from your repo
3. Set the **Build Command**: `pip install -r requirements.txt`
4. Set the **Start Command**: `gunicorn -w 4 -b 0.0.0.0:$PORT app:app` (this is what the
   included `Procfile` already specifies — most platforms detect it automatically)
5. Add your environment variables (`MONGO_URI`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`,
   `SHOP_PHONE`, etc. — copy them from your `.env`) in the platform's dashboard
6. Deploy. Your site will get a public URL like `https://revanagiri.onrender.com`
7. Point your own domain at it later if you buy one (e.g. `revanagiricomputers.in`)

### Option B — Your own VPS (DigitalOcean, AWS EC2, Hostinger VPS, etc.)
```bash
git clone <your-repo-url>
cd revanagiri-production
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then edit .env with real values
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```
For a real production setup on a VPS, put **nginx** in front of gunicorn as a reverse proxy,
and use a process manager like **systemd** or **supervisor** to keep it running and auto-restart
on crash/reboot. (Ask me if you'd like the exact nginx config and systemd service file for this —
happy to generate them once you've picked a server.)

### Important production checklist
- [ ] Change `ADMIN_PASSWORD` to something strong
- [ ] Change `JWT_SECRET` to a long random string
- [ ] Set `FLASK_DEBUG=false` in your environment variables
- [ ] Restrict MongoDB Atlas Network Access to your server's actual IP (not "Allow Anywhere")
- [ ] Never run `python app.py` directly in production — always use `gunicorn` (the dev server
      Flask ships with is explicitly not meant for production traffic)
- [ ] Set up HTTPS (most hosting platforms like Render do this automatically; on your own VPS,
      use Let's Encrypt via Certbot with nginx)

---

## 7. Email Notifications (Enquiry Form)

When someone submits the "Send an Enquiry" form on the Contact page, the app sends two emails:

1. **To the shop** (`revanagiricomputers@gmail.com`) — full enquiry details, so you can call back
2. **To the customer** (only if they entered their email) — an auto-reply confirming you received it

This uses Gmail's SMTP server with an **App Password** (already filled into `.env`):
```
MAIL_USERNAME=revanagiricomputers@gmail.com
MAIL_PASSWORD=epuutetsledcwshv
MAIL_TO=revanagiricomputers@gmail.com
```

> 🔐 An App Password is different from your normal Gmail password — it only works for this one
> app and can be revoked separately. If emails ever stop sending, generate a fresh one at
> https://myaccount.google.com/apppasswords (requires 2-Step Verification turned on for the
> Gmail account) and update `MAIL_PASSWORD` in `.env`.

**Email sending never blocks or breaks the enquiry form** — even if Gmail is temporarily
unreachable or the App Password expires, the customer's enquiry is still saved to the database
and they still see "Thank you!" immediately. The email is sent in the background; if it fails,
the error is only logged to the terminal/server logs, not shown to the customer.

**To test it's working:** submit the enquiry form on `/contact` with your own email address —
you should get the shop notification at `revanagiricomputers@gmail.com` and an auto-reply at
the email you entered, usually within a few seconds.

---

## 8. Changing Shop Details

Edit `.env`:
```
SHOP_PHONE=9535059254
SHOP_EMAIL=revanagiricomputers@gmail.com
SHOP_GSTIN=29BKQPV3231D1ZV
SHOP_ADDRESS=Jawali Complex, Super Market, Kalaburagi - 585101, Karnataka
```
Restart the app (close and re-run `start.bat`, or restart your gunicorn process in production)
for changes to take effect.

---

## 9. Troubleshooting

**"python is not recognized..."**
→ Python isn't on PATH. Reinstall Python with "Add Python to PATH" checked.

**Site loads but no products/blog show up**
→ Check MongoDB Atlas Network Access (Section 3). Check the terminal window for red error text.

**Port already in use**
→ Something else is using port 5000. Close other Python/Flask apps, or change `PORT` in `.env`.

**Images not showing after upload**
→ Make sure `frontend/static/uploads` exists and isn't blocked by antivirus/permissions.

**"This site can't be reached" after deploying**
→ Make sure your start command uses `gunicorn`, not `python app.py` — and that the platform's
environment variables match your `.env` values exactly.

**Enquiry form submits fine but no email arrives**
→ Check the terminal/server logs for a line starting with `ERROR in app: Failed to send email`.
Common causes: the Gmail App Password expired or was revoked (generate a new one at
https://myaccount.google.com/apppasswords), 2-Step Verification got turned off on the Gmail
account (App Passwords require it), or `MAIL_PASSWORD` in `.env` has a typo/extra space.
The enquiry itself will still be saved and visible in the admin panel either way.
