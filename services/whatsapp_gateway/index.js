import fs from "node:fs";
import express from "express";
import pino from "pino";
import QRCode from "qrcode";
import makeWASocket, {
  Browsers,
  DisconnectReason,
  fetchLatestBaileysVersion,
  fetchLatestWaWebVersion,
  useMultiFileAuthState,
} from "@whiskeysockets/baileys";

const PORT = Number(process.env.PORT || 8005);
const COMM_AGENT_URL = (process.env.COMM_AGENT_URL || "http://communication_agent:8002").replace(/\/+$/, "");
const AUTH_DIR = process.env.WA_AUTH_DIR || "/app/auth_info";

const app = express();
app.use(express.json());
app.use((req, res, next) => {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "GET,POST,OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");
  if (req.method === "OPTIONS") return res.sendStatus(204);
  next();
});

let sock = null;
let isConnected = false;
let connectedPhone = null;
let currentQrDataUrl = null;
let lastError = null;
let connecting = false;
let reconnectTimer = null;

function normalizeDigits(phone) {
  return String(phone || "").replace(/[^0-9]/g, "");
}

function toJid(phone) {
  return `${normalizeDigits(phone)}@s.whatsapp.net`;
}

function extractText(msg) {
  const m = msg?.message;
  if (!m) return "";
  return (
    m.conversation ||
    m.extendedTextMessage?.text ||
    m.imageMessage?.caption ||
    m.videoMessage?.caption ||
    ""
  ).trim();
}

async function resolveWaVersion() {
  try {
    const waLatest = await fetchLatestWaWebVersion();
    if (waLatest?.version) return waLatest.version;
  } catch {}
  try {
    const latest = await fetchLatestBaileysVersion();
    if (latest?.version) return latest.version;
  } catch {}
  return [2, 3000, 1056658690];
}

async function startSocket() {
  if (connecting) return;
  connecting = true;
  lastError = null;

  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true });
    const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
    const version = await resolveWaVersion();
    console.log("[whatsapp_gateway] using WA version:", version);

    sock = makeWASocket({
      version,
      auth: state,
      logger: pino({ level: "silent" }),
      printQRInTerminal: false,
      browser: Browsers.macOS("Chrome"),
    });

    sock.ev.on("creds.update", saveCreds);

    sock.ev.on("connection.update", async (update) => {
      const { connection, lastDisconnect, qr } = update;

      if (qr) {
        try {
          currentQrDataUrl = await QRCode.toDataURL(qr, { width: 280, margin: 2 });
        } catch (err) {
          lastError = String(err);
        }
        isConnected = false;
      }

      if (connection === "open") {
        isConnected = true;
        currentQrDataUrl = null;
        lastError = null;
        const jid = sock?.user?.id || "";
        const digits = jid.split(":")[0].split("@")[0];
        connectedPhone = digits ? `+${digits}` : "Linked";
        console.log("[whatsapp_gateway] connected as", connectedPhone);
      }

      if (connection === "close") {
        isConnected = false;
        connectedPhone = null;
        const statusCode = lastDisconnect?.error?.output?.statusCode;
        const reason = lastDisconnect?.error?.message || "Connection closed";
        lastError = reason;
        console.log("[whatsapp_gateway] closed:", statusCode, reason);

        if (statusCode === DisconnectReason.loggedOut) {
          fs.rmSync(AUTH_DIR, { recursive: true, force: true });
          currentQrDataUrl = null;
        }
        if (reconnectTimer) clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(() => {
          connecting = false;
          void startSocket();
        }, 3000);
      }
    });

    sock.ev.on("messages.upsert", async ({ messages, type }) => {
      if (type !== "notify") return;
      for (const msg of messages) {
        if (!msg.message || msg.key.fromMe) continue;
        const remoteJid = msg.key.remoteJid || "";
        if (remoteJid.endsWith("@g.us") || remoteJid === "status@broadcast") continue;
        const text = extractText(msg);
        if (!text) continue;

        let phoneJid = remoteJid;
        if (remoteJid.endsWith("@lid")) {
          const alt = msg.key.remoteJidAlt || msg.key.participant || "";
          if (alt.endsWith("@s.whatsapp.net")) {
            phoneJid = alt;
          } else if (sock?.signalRepository?.lidMapping?.getPNForLID) {
            try {
              const pn = await sock.signalRepository.lidMapping.getPNForLID(remoteJid);
              if (pn) phoneJid = pn;
            } catch {}
          }
        }

        const digits = phoneJid.split(":")[0].split("@")[0].replace(/[^0-9]/g, "");
        if (!digits) continue;
        const fromPhone = `+${digits}`;
        console.log(`[whatsapp_gateway] inbound from ${fromPhone} (${remoteJid}): ${text}`);

        try {
          const resp = await fetch(`${COMM_AGENT_URL}/webhooks/messaging/inbound`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ From: fromPhone, Body: text }),
          });
          if (resp.ok) {
            const data = await resp.json();
            if (data.reply && sock && isConnected) {
              await sock.sendMessage(remoteJid, { text: data.reply });
            }
          }
        } catch (err) {
          console.error("[whatsapp_gateway] forward error:", err);
        }
      }
    });
  } catch (err) {
    lastError = String(err);
    console.error("[whatsapp_gateway] start error:", err);
  } finally {
    connecting = false;
  }
}

app.get("/health", (_req, res) => {
  res.json({ status: "ok", connected: isConnected, phone: connectedPhone });
});

app.get("/status", (_req, res) => {
  res.json({
    connected: isConnected,
    phone: connectedPhone,
    has_qr: Boolean(currentQrDataUrl),
    qr_data_url: currentQrDataUrl,
    last_error: lastError,
  });
});

app.post("/connect", async (_req, res) => {
  if (!isConnected) {
    await startSocket();
  }
  res.json({
    connected: isConnected,
    phone: connectedPhone,
    has_qr: Boolean(currentQrDataUrl),
    qr_data_url: currentQrDataUrl,
    last_error: lastError,
  });
});

app.post("/logout", async (_req, res) => {
  try {
    if (sock) await sock.logout();
  } catch {}
  isConnected = false;
  connectedPhone = null;
  currentQrDataUrl = null;
  fs.rmSync(AUTH_DIR, { recursive: true, force: true });
  setTimeout(() => void startSocket(), 500);
  res.json({ ok: true });
});

app.post("/send", async (req, res) => {
  const { to, message } = req.body || {};
  if (!to || !message) {
    return res.status(400).json({ detail: "Both 'to' and 'message' are required." });
  }
  if (!isConnected || !sock) {
    return res.status(503).json({
      detail: "Normal WhatsApp is not linked yet. Scan the QR code in Check-in Lab first.",
    });
  }
  const digits = normalizeDigits(to);
  if (digits.length < 8) {
    return res.status(400).json({ detail: "Invalid phone number." });
  }
  try {
    const jid = toJid(to);
    const result = await sock.sendMessage(jid, { text: String(message) });
    res.json({
      status: "sent",
      message_id: result?.key?.id || `WAWEB-${Date.now()}`,
      to: `+${digits}`,
      from: connectedPhone,
    });
  } catch (err) {
    res.status(502).json({ detail: String(err) });
  }
});

app.listen(PORT, "0.0.0.0", () => {
  console.log(`[whatsapp_gateway] listening on :${PORT}`);
  void startSocket();
});
