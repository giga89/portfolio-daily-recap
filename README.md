# 📊 Portfolio Daily Recap & Social Syndication Engine

[![Daily Portfolio Recap](https://github.com/giga89/portfolio-daily-recap/actions/workflows/daily-recap.yml/badge.svg)](https://github.com/giga89/portfolio-daily-recap/actions/workflows/daily-recap.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![eToro Popular Investor](https://img.shields.io/badge/eToro-AndreaRavalli-00C853.svg?logo=etoro&logoColor=white)](https://www.etoro.com/people/andrearavalli)
[![Orange Pi 5](https://img.shields.io/badge/Scheduler-Orange_Pi_5-FF6F00.svg?logo=linux&logoColor=white)](scripts/orangepi-scheduler/README.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

An institutional-grade, fully automated portfolio analytics, AI financial journalism, visual infographic generation, and multi-platform social syndication engine.

Built specifically for **Andrea Ravalli**'s Popular Investor portfolio on **eToro**, it tracks live holdings, benchmark comparisons, stock deep-dives, and cryptocurrency sentiment across 7 daily/weekly market sessions.

---

## 🌟 Key Capabilities

* 📈 **Live Portfolio Intelligence**: Real-time position weighting, daily/weekly/monthly/YTD performance, and 5-year cumulative historical track record vs. 4 major benchmarks (**S&P 500**, **Nasdaq 100**, **MSCI World**, **Euro Stoxx 50**).
* 🐂 **Native eToro Social Feed Integration**: Formats and automatically posts updates directly to Andrea's official eToro Social Feed with cashtag resolution, image uploads, and automated 3-comment cross-linking sequences.
* 🪙 **Daily Crypto Pulse & Sentiment**: Live 16:9 card generator featuring the **Crypto Fear & Greed Index**, spot prices, 24h volumes, $TRX portfolio highlight, and a dynamic 4th altcoin selected from **30 pre-cached official crypto logos**.
* 🔍 **Stock Focus Deep-Dive & Niche Coverage**: 1:1 ultra-premium infographics with bull/bear catalysts, investment theses, live certified weights, and full support for both mega-caps and 10 under-the-radar niche holdings ($ENEL.MI, $GLEN.L, $ULVR.L, $PRY.MI, $1919.HK, $2318.HK, $TRIG.L, $HUM, $AZN.L, $ABT.US).
* ⚡ **Stock News & Catalyst Follow-up Commenter**: Monitors breaking news & corporate catalysts for tracked portfolio holdings and automatically publishes professional, targeted Italian update comments under their original eToro thread.
* 🛡️ **Multi-AI Consensus & Real-Time Fact-Checking**: Institutional-grade verification pipeline featuring **Tavily Live Web Search** ground-truth, **Groq LPUs** (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`), and **Mistral AI** (`codestral-latest`). Decomposes recaps into **micro-topics** to surgically verify catalysts while preserving post depth and full historical length (~3,000–4,200 chars).
* 📊 **Community-Driven Engagement Priority**: Selects and prioritizes portfolio stocks based on real-time audience engagement metrics (likes & comments tracked in `data/post_analytics.json`).
* 🤖 **AI Financial Journalism (Google Gemini)**: Natural, engaging financial commentary tailored for European and US markets with automatic multi-model quota fallback (`gemini-3.7-flash` → `gemini-3.6-flash` → `gemini-3.5-flash` → `gemini-2.5-flash`).
* 🎨 **Visual Graphics Engine**: Automated high-res visual assets:
  * **16:9 Crypto Daily Card** (`crypto_card_generator.py`)
  * **1:1 Stock Focus Infographics** (`stock_focus_infographic.py`)
  * **Top & Flop / Winners & Losers Card** (`winners_losers_card.py`)
  * **Cumulative Performance vs Benchmarks Line Chart** (`chart_generator.py`)
  * **Rotating 4-Theme Allocation Pie Charts** (`pie_chart_generator.py`)
* 🍊 **Orange Pi 5 Local Precision Scheduler**: Dual-slot cron triggers on local hardware with hour-bucket deduplication to guarantee on-the-minute execution regardless of daylight saving time (DST) shifts.
* 🌐 **Multi-Platform Syndication**: Automated routing to **eToro Feed**, **Telegram**, **LinkedIn**, **Twitter/X**, **Bluesky**, and **Meta Threads/Facebook/Instagram**.
* 📊 **Interactive Analytics Dashboard (GitHub Pages)**: Live tracking of published posts, best engagement hours, platform distribution, and KPI metrics served from `/docs` on GitHub Pages.

---

## ⏰ Daily & Weekly Market Sessions

| Session Name | Trigger (ITA Local Time) | Content & Generated Visuals | Target Platforms |
| :--- | :--- | :--- | :--- |
| **`European market open`** | 🕘 **09:02** (Mon–Fri) | European market catalysts, Top 5 daily, ATH distance + 3 automatic cross-linking comments | Telegram, eToro Feed |
| **`Stock focus`** | 🕑 **14:00** (Mon–Fri) | Single stock deep-dive with **1:1 HD Infographic**, bull/bear thesis & competitor check | Telegram, eToro Feed |
| **`U.S. market open`** | 🕞 **15:32 / 16:32** (Mon–Fri) | Wall Street opening moves, tech catalysts + 3 automatic cross-linking comments | Telegram, eToro Feed |
| **`Daily crypto recap`** | 🕕 **18:00** (Every Day) | **16:9 Crypto Card**, Fear & Greed Index, $BTC, $ETH, $TRX (in portfolio) + dynamic altcoin | Telegram, eToro Feed |
| **`U.S. market close`** | 🕙 **22:02 / 23:02** (Mon–Fri) | Full daily wrap-up, benchmark comparisons, performance chart, pie chart, top/flop card + 3 comments | Telegram, eToro Feed, Twitter, Bluesky, Threads, FB, IG |
| **`Weekly recap (Sat)`** | 🕙 **10:00** (Saturday) | Weekly portfolio outlook, macro recap, sector performance, **Winners & Losers Card** | Telegram, eToro Feed, LinkedIn |
| **`Copy trading post`** | 🕧 **13:30** (Mon–Fri) & 🕛 **12:00** (Sat) | Formazione & "Perché Copiarmi": track record reale, metriche di rischio e trasparenza + **Copy Trading Card** | Telegram, eToro Feed, Twitter/X, Bluesky |
| **`Weekly recap (Sun)`** | 🕙 **22:00** (Sunday) | Upcoming catalysts, earnings preview, central bank schedule for the week ahead | Telegram, eToro Feed, LinkedIn |
| **`Stock news monitor`** | 🔄 **Scheduled / Event** | News catalyst follow-up commenter under historical single-stock eToro threads | eToro Post Comments |

---

## 📁 Repository Architecture

```
portfolio-daily-recap/
├── .github/workflows/
│   └── daily-recap.yml               # GitHub Actions CI/CD orchestration
├── assets/
│   ├── logos/                        # 70+ high-res local logos (30 crypto + 40+ stocks/ETFs)
│   └── profile_photo.jpg             # Andrea Ravalli branding photo
├── docs/
│   └── index.html                    # Live analytics dashboard (GitHub Pages)
├── scripts/
│   ├── orangepi-scheduler/           # 🍊 Local precision cron dispatcher
│   │   ├── dispatch.sh               # Repository dispatch script with dedup
│   │   ├── crontab.txt               # DST-resilient crontab configuration
│   │   └── README.md                 # Orange Pi setup instructions
│   ├── download_crypto_logos.py      # Download & optimize 30 eToro crypto logos
│   ├── download_logos.py             # Download & optimize stock/ETF logos
│   └── import_etoro_history.py       # eToro portfolio history importer
├── src/
│   ├── ai_news_generator.py          # Gemini AI financial commentary & crypto posts
│   ├── analytics_tracker.py          # Post tracking & GitHub Pages dashboard builder
│   ├── chart_generator.py            # Dark-mode performance vs. benchmark chart
│   ├── config.py                     # Asset definitions, tickers, and emoji mappings
│   ├── cross_link_scheduler.py       # 3-comment automated cross-linking sequence on eToro
│   ├── crypto_card_generator.py      # 16:9 Dark Neon Crypto Daily Recap card generator
│   ├── crypto_fetcher.py             # Live crypto prices, 24h volume & Fear & Greed fetcher
│   ├── data_collector.py             # Main data orchestrator
│   ├── etoro_client.py               # Official eToro API client (feeds, media, instruments)
│   ├── etoro_sender.py               # eToro Social Feed formatting & dispatch
│   ├── finance_fetcher.py            # Yahoo Finance real-time price & volume engine
│   ├── formatter.py                  # Multi-tier recap text formatting
│   ├── gist_storage.py               # Cloud state persistence (ATH, rotation, dedup)
│   ├── pie_chart_generator.py        # 4-theme rotating allocation pie charts
│   ├── social_publisher.py           # Multi-platform routing & publishing coordinator
│   ├── stock_focus_card.py           # 1:1 stock focus square card generator
│   ├── stock_focus_infographic.py    # 1:1 high-res stock deep-dive infographic generator
│   ├── independent_fact_checker.py   # Multi-AI modular consensus fact-checking (Groq + Mistral)
│   ├── post_verifier.py              # Pre-send compliance & deterministic verification gates
│   ├── tavily_search.py              # Live web ground-truth financial news provider
│   ├── telegram_sender.py            # Telegram Bot API integration
│   ├── twitter_sender.py             # Twitter / X API integration
│   ├── bluesky_sender.py             # Bluesky AT Protocol integration
│   ├── linkedin_sender.py            # LinkedIn API integration
│   └── winners_losers_card.py        # Top & Flop visual engagement card generator
├── tests/                            # Automated unittest suite (run by CI: python3 -m unittest discover -s tests)
├── requirements.txt                  # Python dependencies
└── README.md                         # This documentation
```

---

## 🧠 Come Vengono Pensate, Generate e Validate le Notizie

Il processo editoriale e informativo del portafoglio non si affida all'AI in modo acritico, ma implementa un'**architettura quantitativa a più livelli ("LLM-as-a-Judge" con Ground Truth live)**:

```
┌────────────────────────────────────────────────────────┐
│ 1. PRIORITIZZAZIONE ASSET SUL GRADIMENTO COMMUNITY      │
│    (Metriche reali di Like e Commenti da post_analytics)│
└───────────────────────────┬────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────┐
│ 2. GROUND-TRUTH IN TEMPO REALE (Tavily Search API)     │
│    (Notizie certificate, fonti primarie e catalizzatori)│
└───────────────────────────┬────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────┐
│ 3. GENERAZIONE NARRATIVA STRUTTURATA (Google Gemini)    │
│    (Flash models con guardrail temporali e di sessione)│
└───────────────────────────┬────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────┐
│ 4. SCOMPOSIZIONE MODULARE A MICRO-ARGOMENTI            │
│    (Macro, singoli stock bullets, outlook, community)  │
└───────────────────────────┬────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────┐
│ 5. AUDIT PARALLELO & CONSENSO A DUE PASSAGGI           │
│    (Groq LPUs + Mistral AI con cross-verification)     │
└───────────────────────────┬────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────┐
│ 6. PUBBLICAZIONE CERTIFICATA (Zero Allucinazioni)       │
│    (Approvazione unanime e preservazione lunghezza)    │
└────────────────────────────────────────────────────────┘
```

1. **Bilanciamento Intelligente tra Interesse del Pubblico e Rotazione di Nicchia**:
   - I titoli del portafoglio non vengono scelti a caso né lasciati a rotazioni puramente statistiche: l'algoritmo calcola dinamicamente un punteggio di gradimento reale basato sui like e commenti storici della community su eToro (`data/post_analytics.json`).
   - **Ripartizione a Due Fasce (Crowd Favorites vs. Nicchia Strategica)**:
     - **Titoli Mainstream / High-Engagement** (es. $NVDA, $PLTR, $TSM, $CCJ, $AMZN, $TRX): occupano la quota prioritaria (`max_tags - 1`), massimizzando l'interesse, le interazioni e l'attrattività del post per nuovi potenziali copiatori.
     - **Slot Garantito per i Titoli di Nicchia** (es. $ENI.MI, $TRIG.L, $PRY.MI, $AZN.L, $GLEN.L, $1919.HK, $ENEL.MI, $IQQL.DE): esattamente 1 slot è rigidamente riservato e fatto ruotare sistematicamente tra tutti gli asset meno coperti ma strategici del portafoglio.
   - **Memoria Storica di Rotazione (FIFO)**: il sistema traccia i titoli utilizzati negli ultimi 2 cicli completi. In ogni fascia, i titoli usati meno di recente hanno la precedenza assoluta, garantendo che nessuno dei 35+ asset del portafoglio rimanga nell'ombra e che il pubblico scopra anche le tesi d'investimento più difensive o ad alto rendimento da dividendo.

2. **Ground-Truth in Tempo Reale con Tavily Search (Per-Ticker Mirato)**:
   - Prima della stesura, il sistema esegue **ricerche parallele ad alta velocità** su Tavily: una per il quadro macro della sessione e query dedicate individuali per ciascun titolo selezionato, risolvendo il nome societario completo (es. *Taiwan Semiconductor TSMC*, *Cameco uranium*, *Eni*, *TRIG*).
   - Vengono estratti **fatti e numeri concreti del giorno**: accordi industriali (es. cessione quote giacimenti, buyback di azioni), trimestrali, tassi di crescita e contratti vinti, eliminando l'obsolescenza informativa.
   - **Regola Anti-Banalità Tassativa**: È fatto divieto assoluto all'AI di usare formule generiche o frasi fatte (*"continuiamo a seguire con fiducia"*, *"la tesi rimane solida"*). Ogni titolo menzionato deve obbligatoriamente contenere dati e catalizzatori reali verificati.

3. **Audit Indipendente & Consenso Multi-AI (Groq LPUs + Mistral)**:
   - Il post generato viene scomposto in singoli **micro-argomenti** semantici (macro, titoli individuali, spunti di chiusura).
   - Ogni micro-argomento viene verificato in parallelo da **Groq** (modelli open-weight ultra-rapidi su LPUs) e **Mistral AI** (modello europeo indipendente Codestral).
   - **Correzione Chirurgica e Consenso a Due Passaggi**: se una frase contiene un paradosso temporale o un anacronismo istituzionale, viene corretta e validata dal secondo revisore. Il post finale mantiene la ricchezza informativa originaria (3.000–4.200+ caratteri) senza tagliare contenuti validi.
   - **Collocazione Trasparente**: Il manifesto del metodo Multi-AI Consensus viene valorizzato nei post educativi dedicati al **"Perché Copiarmi"** (Copy Trading), lasciando ai post di tutti i giorni il massimo spazio per i numeri e le notizie fresche di mercato.

---

## 🛠️ Setup & Configuration

### Prerequisites
* Python 3.11+
* GitHub Account with standard repository secrets
* *(Optional)* Orange Pi / Raspberry Pi running the local cron dispatcher

### Required Secrets (`Settings > Secrets and variables > Actions`)

| Secret Name | Purpose |
| :--- | :--- |
| `ETORO_USER_KEY` | eToro API User Key for Social Feed publishing |
| `ETORO_USER_NAME` | eToro account username (`andrearavalli`) |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot Token from [@BotFather](https://t.me/botfather) |
| `TELEGRAM_CHAT_ID` | Telegram Channel or Chat ID |
| `GEMINI_API_KEY` | Google AI Studio API Key ([Google AI Studio](https://aistudio.google.com/)) |
| `GROQ_API_KEY` | Groq Cloud API Key for ultrafast independent LPU auditing |
| `MISTRAL_API_KEY` | Mistral AI API Key for European independent auditor check |
| `TAVILY_API_KEY` | Tavily Search API Key for real-time live financial news grounding |
| `TAVILY_API_KEY_SECONDARY` | *(Optional)* Secondary Tavily key for automatic failover when quota is exhausted |
| `GIST_TOKEN` | GitHub Personal Access Token (PAT) for Gist state persistence |
| `LINKEDIN_ACCESS_TOKEN` | *(Optional)* LinkedIn OAuth2 token for weekly posts |
| `TWITTER_API_KEY` / `_SECRET` | *(Optional)* Twitter / X API credentials |
| `BLUESKY_HANDLE` / `_PASSWORD` | *(Optional)* Bluesky login credentials |

---

## 🧪 Local Testing & Verification

Run the comprehensive test suite to preview recaps and generate test cards locally:

```bash
# 1. Run the full automated test suite (all market sessions, cards, verifiers)
python3 -m unittest discover -s tests

# 1b. Preview English posts for all sessions
python3 scripts/preview_english_posts.py

# 2. Test Crypto Daily Recap card generation & live data
python3 src/crypto_card_generator.py

# 3. Generate 10 Niche Stock Focus posts and 1:1 HD infographics
python3 scripts/generate_niche_stock_focus.py

# 4. Dry-run Stock News & Catalyst Follow-up Commenter
python3 src/stock_news_commenter.py --dry-run --ticker ENEL.MI

# 5. Check syntax of Orange Pi dispatcher
bash -n scripts/orangepi-scheduler/dispatch.sh
```

---

## 👤 Author & Profile

* **Popular Investor**: [Andrea Ravalli on eToro](https://www.etoro.com/people/andrearavalli)
* **Hub & Links**: [bio.mega89.uk](https://bio.mega89.uk/)

---
*Maintained with ❤️ for the eToro CopyTrading Community.*
