# FinansTakip — Personal Finance and Expense Tracking Web Application

**Live Production URL:** https://finanstakip.xyz  
**Cloud Mirror URL:** https://finanstakip-sj7d.onrender.com  
**Course:** CENG 371 — Software Engineering (Fall 2026–2027), Sivas University of Science and Technology  
**Developer:** Emir Kıdır (230201056)  
**Instructor:** Prof. Dr. Metin Zontul  

---

## 1. Overview
**FinansTakip** is a full-stack, cloud-deployed personal finance, budgeting, and wealth-tracking web application engineered with **Python/Django (MVC/MVT architecture)**, **Bootstrap 5.3**, and **Chart.js 4.4**. It empowers individuals and students to track multiple wallets (Cash, Checking, Credit Card, Savings), record and filter income/expense transactions with atomic balance synchronization, set monthly category budget limits with real-time 80%/100% toast alerts, track savings goals, automate recurring subscriptions, visualize spending on an interactive monthly calendar, and monitor their **0–100 Financial Health Score**.

---

## 2. Relational Database Architecture (7 Normalized Tables — 3NF)
| # | Table (`db_table`) | Primary Key | Foreign Keys | Core Purpose |
|---|---|---|---|---|
| 1 | `Users` | `UserID` | — | Profiles, explicit opt-in consent, and **Argon2id** password hashes |
| 2 | `Accounts` | `AccountID` | `UserID → Users` | Multi-currency wallets with atomic `CurrentBalance` recalculation |
| 3 | `Categories` | `CategoryID` | `UserID → Users` | Customizable `Income` / `Expense` classification |
| 4 | `Transactions` | `TransactionID` | `UserID`, `AccountID`, `CategoryID` | Financial ledger entries triggering balance updates |
| 5 | `Budgets` | `BudgetID` | `UserID`, `CategoryID` | Monthly spending limits with 80% warning & 100% critical alerts |
| 6 | `SavingsGoals` | `GoalID` | `UserID → Users` | Piggy-bank savings targets and completion percentages |
| 7 | `RecurringTransactions` | `RecurringID` | `UserID`, `AccountID`, `CategoryID` | Fixed monthly bills/subscriptions with one-click posting |

---

## 3. Trustworthy Engineering Pillars (Security, Safety & Ethics)
- **2.1 Security (`finance/security.py`, `config/env_loader.py`):**
  - Server-side input validation & sanitization rejecting SQL Injection (`' OR '1'='1`, `DROP TABLE`, `UNION SELECT`) and XSS (`<script>alert(1)</script>`, `onerror=`) on web forms and REST API payloads.
  - Zero hardcoded secrets in Git: all configuration secrets are loaded from `.env` (excluded via `.gitignore`; template provided in `.env.example`).
- **2.2 Safety (`finance/views.py`, `finance/exchange_service.py`):**
  - Explicit `try/except` around Django `transaction.atomic()` blocks ensuring full **ACID SQL Rollback** on mid-operation failures (verifiable live via `/guvenlik-merkezi/`).
  - External Exchange Rate API integration with 2-second timeout and **Graceful Degradation** to verified fallback rates on disconnect or malformed JSON.
  - Custom `404.html` and `500.html` templates preventing stack-trace leakage.
- **2.3 Ethics & Privacy (`finance/models.py`, `finance/logging_utils.py`, `finance/services.py`):**
  - **Argon2id** (`argon2-cffi`) primary password hashing with automatic upgrade from legacy hashes.
  - Automatic **PII Masking Filter** (`PIIMaskingFilter`) scrubbing emails, tokens, and IP addresses from `logs/app_security_safety.log`.
  - **Ethical UI (Zero Dark Patterns):** Unchecked-by-default KVKK opt-in consent on registration, one-click JSON data portability export (`/profil/verilerim-indir/`), straightforward permanent account deletion (`/profil/hesabi-sil/`), and Bias Audit / Confidence Threshold / Human-in-the-Loop disclaimers on the Financial Health Score.

---

## 4. REST JSON API v1 Endpoints
- `GET /api/v1/health/` — System health, security posture, and table count
- `GET /api/v1/exchange-rates/` — Live TRY/USD/EUR rates (`?simulate_failure=1` tests graceful degradation)
- `GET /api/v1/summary/` — Authenticated net worth, monthly cash flow, and 0–100 health score
- `GET, POST /api/v1/transactions/` — Authenticated transaction listing & creation (supports SQLi/XSS rejection and `simulate_fault: true` ACID rollback test)

---

## 5. Local Setup & Running the Test Suite

```bash
# 1. Copy environment template and configure secrets
cp .env.example .env

# 2. Install dependencies
pip install -r requirements.txt

# 3. Apply relational database migrations & seed demo dataset
python manage.py migrate
python manage.py seed_demo

# 4. Run full Testing Pyramid suite (13 Unit, Integration, System & Acceptance tests)
python manage.py test -v 2

# 5. Start local server
python manage.py runserver 127.0.0.1:8000
```

**Demo Evaluator Credentials:** `admin@finanstakip.xyz` / `demo1234` (or click **"Tek Tıkla Canlı Demo Hesabına Gir"** on the landing page).
