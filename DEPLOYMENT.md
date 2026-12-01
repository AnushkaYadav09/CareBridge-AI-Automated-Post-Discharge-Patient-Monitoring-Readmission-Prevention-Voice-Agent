# CareBridge Deployment & GitHub Guide

## 1. Pre-Push GitHub Checklist
1. Never commit `.env` or WhatsApp QR session files (`auth_info/`) — both are ignored in `.gitignore`.
2. Verify `.env.example` contains only placeholder keys.
3. Push to GitHub:
   ```bash
   git add .
   git commit -m "Complete CareBridge full-stack, customer portal, auth, and prod readiness"
   git push -u origin main
   ```

## 2. Production Environment Variables (`.env`)
Set real secrets before deploying publicly:
- `JWT_SECRET_KEY`: 32+ char random string
- `INTERNAL_API_KEY`: 32+ char random string shared across `db_agent`, `brain_agent`, `communication_agent`, `scheduler`
- `IOT_DEVICE_KEY`: random device API key
- `CORS_ORIGINS`: comma-separated frontend URLs (e.g. `https://carebridge.vercel.app`)
- `DEMO_MODE=false`, `SANDBOX_MODE=false` (for real Twilio calls/SMS; keep `SANDBOX_MODE=true` if only using Normal WhatsApp QR + web portal)
- `ANTHROPIC_API_KEY`: your Claude API key (optional — falls back to deterministic clinical scoring if unset)

## 3. Option A — Deploy Full Stack on Any Cloud VM (AWS EC2, DigitalOcean, Azure VM, Render Docker)
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```
This automatically provisions **PostgreSQL 16**, **Redis**, **RabbitMQ**, all 4 FastAPI agents (`8001`–`8004`), **WhatsApp Gateway (`8005`)**, and the **Next.js Frontend (`3000`)**.

Put Nginx / Caddy / Cloudflare in front with HTTPS and set build-time `NEXT_PUBLIC_*` URLs pointing to your HTTPS backend domain.

## 4. Option B — Deploy Frontend on Vercel + Backend on Railway / Render
1. **Backend (`db_agent`, `brain_agent`, `communication_agent`, `scheduler`, `whatsapp_gateway` + managed PostgreSQL, Redis, RabbitMQ):**
   - Deploy each Docker service using `infra/Dockerfile` (with `SERVICE_MODULE` and `SERVICE_PORT` build args) and `services/whatsapp_gateway/Dockerfile`.
   - Set `DATABASE_URL=postgresql+asyncpg://...` on `db_agent`.
   - Set `CORS_ORIGINS=https://your-app.vercel.app`.
2. **Frontend (`frontend/nextjs-dashboard` on Vercel):**
   - Set Root Directory to `frontend/nextjs-dashboard`.
   - Set Environment Variables in Vercel:
     - `NEXT_PUBLIC_DB_AGENT_URL`
     - `NEXT_PUBLIC_BRAIN_AGENT_URL`
     - `NEXT_PUBLIC_COMM_AGENT_URL`
     - `NEXT_PUBLIC_SCHEDULER_URL`
