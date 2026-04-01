# 🍡 Mochi — Daily Knowledge App (100% Free)

A free Nibble alternative powered by **Puter.js + Gemini AI**.
No API key. No credit card. No token limits. Just deploy and use.

---

## How it's free

Mochi uses **Puter.js** — an open-source cloud platform that provides free AI access.
- Users sign in with a free Puter account (takes 10 seconds, just like Google Sign-In)
- Each user gets their own free AI quota — so your app scales for free too!
- No API key needed in your code at all

---

## Deploy in 3 steps

### Step 1 — Push to GitHub
```bash
git init
git add .
git commit -m "🍡 mochi launch"
git remote add origin https://github.com/YOUR_USERNAME/mochi-app.git
git push -u origin main
```

### Step 2 — Deploy to Vercel (free)
1. Go to https://vercel.com → sign up with GitHub
2. Click **Add New Project** → import your repo
3. Click **Deploy** — that's it, no environment variables needed!

Your app will be live at `https://mochi-app.vercel.app`

### Step 3 — Share!
Send the URL to your friends. When they open it, they'll be prompted to sign in
with their free Puter account. After that, they can use it unlimited.

---

## Project structure
```
mochi-app/
├── public/
│   └── index.html    ← entire app (HTML + CSS + JS)
└── vercel.json       ← simple routing config
```

That's it — just 2 files! No backend, no database, no API keys.

---

## Customise
- **Add explore regions**: find the `explore-grid` section in index.html
- **Change accent color**: edit `--accent: #E06B8B` in the CSS variables  
- **Change AI model**: edit `AI_MODEL = 'gemini-2.5-flash'` — other free options:
  - `'gemini-3-flash-preview'` (newer, still free via Puter)
  - `'gpt-4o-mini'` (OpenAI, also free via Puter)
  - `'claude-sonnet-4-5'` (Anthropic, also free via Puter)
- **More cards per day**: change `Generate 3` to `Generate 5` in the prompt

---

## Cost: $0.00 forever
- Hosting on Vercel: free
- AI via Puter.js: free
- No hidden costs
