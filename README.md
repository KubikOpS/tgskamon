# tgskamon v2

Private admin dashboard for logging Telegram Bot API updates from groups/channels where the bot is intentionally present.

## What it does
- Private owner login (password stored only in hosting environment).
- Stores messages/posts and bot membership updates that Telegram sends to the bot.
- Shows a searchable-style event log dashboard and JSON API.
- Optional Telegram notifications to the owner's own chat.
- Render deployment blueprint included.

## What it cannot do
Telegram Bot API does not provide global online/offline status for arbitrary usernames, hidden last-seen status, private conversations between other people, or a list of who privately messages a target. This app does not bypass those limits. A username is not a permission grant. Use only in groups/channels where participants are informed and collection is appropriate.

## Deploy to Render
1. Push this repository to a **private** GitHub repository. Do not commit `.env`.
2. In Render choose **New +** -> **Blueprint**, connect the repo, and apply `render.yaml`.
3. Set `BOT_TOKEN`, `WEBHOOK_SECRET`, and `ADMIN_PASSWORD` in the Render Environment page.
4. Use a new strong admin password (16+ characters); do not reuse a password shared in chat.
5. The generated `SESSION_SECRET` is set by Render.
6. Deploy. Visit `/login`.

Free instances may sleep. The SQLite database on the ephemeral filesystem may be lost on redeploy/restart. Add a supported persistent database/storage before relying on long-term history.

## Set webhook
After deployment, set a public HTTPS webhook URL:
```bash
curl -X POST "https://api.telegram.org/bot<NEW_BOT_TOKEN>/setWebhook" \
  -d "url=https://YOUR-APP.onrender.com/telegram/webhook" \
  -d "secret_token=<WEBHOOK_SECRET>"
```
Keep the bot in groups/channels only with appropriate permission and participant notice. Group privacy mode and channel admin access affect which updates the bot receives.
