# 🍊 Orange Pi 5 — Local Market Scheduler

Local cron scheduler that triggers GitHub Actions workflows at **precise market times**, bypassing the unreliable GitHub Actions cron queue (which can delay jobs 5–40+ minutes).

## How It Works

```
Orange Pi 5 crontab (precise to the second)
  → dispatch.sh calls GitHub API (repository_dispatch)
    → GitHub Actions workflow starts immediately (no cron queue)
      → Recap generated and sent within ~5–8 min of market event
```

## Schedule (Italian Local Time — Europe/Rome)

All cron entries are scheduled directly in Italian local time (`Europe/Rome` - CET/CEST), matching real market opening and community hours. Wall Street sessions include dual slots and are guarded in `dispatch.sh` by live New York exchange time to automatically handle daylight saving transitions without manual adjustments.

| Session | Cron Trigger (ITA) | Real Market Time | Description |
|---|---|---|---|
| **EU Open** | Mon–Fri 09:20 | 09:00 Milan/Frankfurt, 08:00 London (+20m feed delay) | European market open recap |
| **Dividend Post** | Thu 09:45 | — | Dividend announcements check (1x/week) |
| **Event Monitor** | Mon–Fri 10:00 & 15:15/16:15 | — / 10:15 New York | Corporate earnings (prior-day AMC morning & BMO post-US open) + consolidated dividend pay days |
| **Educational Series** | Wed 11:00 | — | Weekly "Investing Mastery" episode (1.5h before poll) |
| **Stock News** | Mon–Fri 11:30, 19:30 | — | Catalyst follow-ups under single-stock focus posts (2x/day, dedup + 24h cooldown) |
| **Community Poll** | Mon, Fri 12:30 | — | Interactive community sentiment poll (Mon Macro, Fri Top 3) |
| **Copy Trading** | Thu 13:00 / Sat 12:00 | — | Educational copy trading post (2x/week, top historical days) |
| **Stock Focus** | Tue, Fri 14:00 | — | Single-equity deep-dive anchored on fresh news (ETFs excluded) |
| **US Open** | Mon–Fri 14:32 / 15:32 | 09:32 New York | Wall Street opening moves (guarded by ET) |
| **Referral Promo** | Daily 17:00 (publishes every 3 days) | — | Alternating Pulsar Money & Nomadz evergreen promo threads with visual cards on X and Bluesky |
| **Crypto Recap** | Wed, Sat 18:00 | — | Crypto card, fear & greed, altcoins (2x/week) |
| **US Close** | Mon–Fri 21:02 / 22:02 | 16:02 New York | Daily wrap-up & benchmark charts (guarded by ET) |
| **Monthly Recap** | Month end 21:02 / 22:02 | 16:02 New York | Full month recap (replaces US close on final day; last-day check is in `dispatch.sh`, since `%` is not allowed in crontab) |
| **Weekly (Sun)** | Sun 20:00 | — | Consolidated weekly recap & week-ahead preview (replaces Sat+Sun split) |
| **Dashboard Sync** | Daily 02:00 | — | Nightly metrics & track record sync |
| **Comment Responder** | Daily 08:15, 11:15, 14:15, 17:15, 20:15, 23:15 | — | AI community comment & sub-thread replies |

## Setup

### 1. Copy files to the Orange Pi

```bash
sudo mkdir -p /opt/portfolio-dispatch
sudo chown $USER:$USER /opt/portfolio-dispatch
cp dispatch.sh /opt/portfolio-dispatch/
cp crontab.txt /opt/portfolio-dispatch/
cp .env.example /opt/portfolio-dispatch/.env
chmod +x /opt/portfolio-dispatch/dispatch.sh
chmod 600 /opt/portfolio-dispatch/.env
```

### 2. Configure the GitHub token

Create a **Personal Access Token** with `repo` scope:
1. Go to https://github.com/settings/tokens/new?scopes=repo
2. Give it a name like `orangepi-portfolio-dispatch`
3. Set expiration (recommended: no expiration or 1 year)
4. Copy the token

Edit `/opt/portfolio-dispatch/.env`:
```bash
GITHUB_TOKEN=ghp_your_actual_token
GITHUB_REPO=giga89/portfolio-daily-recap
```

### 3. Set timezone to Europe/Rome

```bash
sudo timedatectl set-timezone Europe/Rome
```

### 4. Install the crontab

```bash
crontab /opt/portfolio-dispatch/crontab.txt
# Verify:
crontab -l
```

### 5. Test manually

```bash
# Dry run (check if the script works)
/opt/portfolio-dispatch/dispatch.sh eu_open

# Check logs
cat /opt/portfolio-dispatch/logs/dispatch.log
```

## Files

| File | Description |
|---|---|
| `dispatch.sh` | Main script — calls GitHub API to trigger workflows |
| `crontab.txt` | Crontab configuration with all market schedules |
| `.env.example` | Template for environment variables |

## Logs

All logs are in `/opt/portfolio-dispatch/logs/`:
- `dispatch.log` — Main dispatch log (auto-rotated to last 1000 lines)
- `cron.log` — Raw cron output
- `dispatched_YYYY-MM-DD.txt` — Daily dedup tracking (auto-cleaned after 7 days)

## Features

- ✅ **Precise timing** — cron fires at exact market times (no GitHub queue delay)
- ✅ **DST handling** — dual entries cover both summer/winter; dedup prevents double sends
- ✅ **Weekend skip** — market sessions auto-skip on Saturday/Sunday
- ✅ **Deduplication** — uses canonical market trading-day dates (`America/New_York` for US/Monthly, `Europe/Rome` for EU/general) so cross-midnight UTC runs never poison next-day dispatches
- ✅ **Logging** — full audit trail with auto-rotation
- ✅ **Fallback** — GitHub cron schedules still exist as backup if Orange Pi is offline, protected by a strict stale-cron window guard (`src/schedule_guard.py`) so delayed fallback crons skip cleanly without publishing or poisoning next-day dedup
