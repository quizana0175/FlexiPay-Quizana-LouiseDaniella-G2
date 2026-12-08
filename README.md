# FlexiPay: Consumer Credit Line and Installment Financing System for Online Shoppers

> **Model**: Modern Digital Credit & Buy-Now-Pay-Later (BNPL) Platform (Modeled after **BillEase**).  
> **Technology Stack**: Full Stack Django (Django ORM, Authentication, and Django Templates) + PostgreSQL / Supabase.  
> **Styling**: Tailwind CSS (via CDN) + Lucide Icons + Chart.js + Print Layouts (`@media print`).

---

## 🚀 Key System Features

### 1. Account & Security Feature
* **Account Registration**:
  * Validation for all required fields, valid email format, unique username, and unique email.
  * Password confirmation matching check.
  * **Cryptographic Password Hashing**: Passwords are securely hashed with PBKDF2/SHA256 using Django's built-in authentication—never stored in plain text.
  * Real-time success and error alerts (`django.contrib.messages`).
* **Login & Logout**:
  * Authenticates via Username or Email + Password.
  * Clear validation error displays for invalid credentials.
  * Secure session termination on logout.
  * Protected views guarded with `@login_required` and custom role access decorators.
* **Role-Based User Dashboards & Access Controls**:
  * **Role 1: Credit Evaluation Administrator (`ADMIN`)** — KYC underwriting, credit limit approvals, portfolio utilization, delinquency monitoring, daily collection summaries, and financial analytics.
  * **Role 2: Consumer Borrower (`BORROWER`)** — Real-time available spending ceiling, e-commerce checkout financing simulation, 1/3/6-month amortization schedules, online installment payments, and credit health score.
  * **URL Access Control**: Strict isolation prevents URL tampering. Borrowers attempting to open admin routes and admins attempting to open borrower dashboards are blocked and redirected with access warnings.
* **User Profile**:
  * Logged-in users view their comprehensive profile (personal, contact, employment status, monthly income, government ID).
  * Profile updates with email uniqueness enforcement and photo/KYC upload.
  * Proof of income upload (payslip, COE, ITR or bank statement; PDF/JPG/PNG/WEBP up to 5 MB), viewable only by the borrower and Credit Administrators.
  * **Strict Privacy Isolation**: Users can only view and edit their own profile (`request.user`).

---

### 2. Revolving Credit Line & KYC Management
* **Revolving Credit Ceilings**: Approved credit ceiling (e.g. ₱20,000 to ₱50,000+), outstanding drawn balance, and real-time available headroom (`credit_limit - utilized_balance`).
* **Instant Balance Restoral**: As installments are paid, the principal is restored immediately to the user's available spending limit.
* **KYC Risk Profiling**: Government ID types (PhilSys National ID, Passport, Driver's License, UMID, etc.), proof of income, and administrator review logs.
* **Repayment Credit Score**: Dynamic FICO-like credit rating (300 to 850) that rewards on-time payments (+15 pts) and penalizes overdue installments (-20 pts).

---

### 3. Purchase Drawdown & Automated Amortization Engine
* **Online Shopping Checkout Simulation**: Enter Merchant (Shopee, Lazada, Power Mac Center, etc.), Order Number, Category, Item Description, and Order Amount.
* **Real-Time Limit Guard**: Validates that order amount does not exceed available credit line.
* **Tenure Options**:
  * **1 Month**: Promotional 0.0% interest rate, ₱50 platform fee.
  * **3 Months**: 2.5% monthly flat/reducing interest rate, ₱150 platform fee.
  * **6 Months**: 3.0% monthly flat/reducing interest rate, ₱250 platform fee.
* **Automated Monthly Schedule Generation**: Generates 30-day spaced installments with transparent breakdowns of Principal, Interest, Platform Fee, and Total Due.
* **Admin Loan Approval**: Each financing request starts as *Pending Approval*. Its amount is held against the borrower's available credit so they cannot over-apply, and a Credit Administrator approves or rejects it (with remarks) from the dashboard queue or the loan page.
* **Real-Time Deduction on Approval**: On approval, the drawn principal is added to the utilized balance, deducted from available spending credit, and the installment schedule is generated (due dates count from the approval date). Rejecting releases the hold.

---

### 4. Repayment Logging & Overdue Penalty Engine
* **Payment Channels**: GCash E-Wallet, Maya (PayMaya), Online Bank Transfer (InstaPay/PESONet), Debit Card, and Over-The-Counter.
* **Overdue Penalty Formula**: If repayment is settled past due date, automatically calculates late penalty (`5% of due + ₱10/day overdue`).
* **Automatic Overdue Tracking**: A delinquency sweep marks unpaid installments *Overdue* the day after their due date and recalculates the late penalty daily until the first late payment locks it in. It runs automatically when dashboards, directories and reports load, and can be scheduled daily with `python manage.py mark_overdue`.
* **Delinquent Loans**: A loan with any installment 60 or more days past due becomes *Delinquent / Overdue* (DEFAULTED) and the borrower's credit line is set to *Frozen*. The loan returns to *Active* once it catches up; the administrator decides when to unfreeze the credit line.
* **Repayment Score**: +15 for an installment paid on time; -20 when an installment goes overdue, and another -20 for every further 30 days it stays unpaid.
* **Payment Allocation Waterfall**: Late Penalty $\to$ Interest & Fees $\to$ Principal.
* **Official Printable Receipts**: Computer-generated receipts with transaction breakdown and print support (`window.print()`).

---

### 5. Multi-Field Search & Dynamic Filtering
* **Borrower Directory**: Search across name, email, phone, ID number; filter by KYC status, credit standing, tier, and delinquency.
* **Loans Directory**: Filter across loan reference, merchant, tenure (1, 3, 6 mo), status (including Pending Approval), category, and payment progress (not started, under halfway, past halfway, fully paid).
* **Collections Ledger**: Filter by payment method, payment date range (from / to), or borrower.
* **Product Categories**: Credit Administrators add, rename, and remove financing categories from the admin portal (*Categories* menu). Categories already used by loans cannot be deleted.

---

### 6. Executive Financial Reports & Analytics
* **Daily Collection Summaries**: Inflows by payment rail, principal vs interest vs penalties breakdown, for today or any past date picked on the report (the collections CSV exports that same date).
* **Revolving Credit Portfolio Utilization**: Total approved credit, utilized balance, and utilization rate (%).
* **Overdue Loan Register**: Delinquent accounts, days past due (DPD), overdue principal, and accrued penalties.
* **Visual Data Charts**: Chart.js 7-day collections trend line and portfolio headroom doughnut chart.
* **Print & Export**: Printable report layout (`@media print`) + one-click CSV export for collections and overdue registers.

---

## 🗄️ Database Configuration (PostgreSQL / Supabase)

The project is built specifically for **PostgreSQL** or **Supabase** via `psycopg2-binary` and `dj-database-url`.

Start by copying the sample settings file, then fill in your values (every setting is explained inside it):
```bash
cp .env.sample .env      # Windows Command Prompt: copy .env.sample .env
```

### Using Supabase (Recommended Cloud PostgreSQL)
1. In your [Supabase Dashboard](https://supabase.com), go to **Project Settings** $\to$ **Database** $\to$ **Connection string**.
2. Select **URI** (or **Transaction Pooler**, port 6543).
3. Copy the URI and place it inside your `.env` file in the project root:
   ```env
   DATABASE_URL=postgresql://postgres.[YOUR-PROJECT-REF]:[YOUR-PASSWORD]@aws-0-[REGION].pooler.supabase.com:6543/postgres?sslmode=require
   SECRET_KEY=replace-with-a-random-secret
   DEBUG=False
   ALLOWED_HOSTS=localhost,127.0.0.1
   ```
   Generate `SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. Keep `.env` local and never commit it.

### Using Local PostgreSQL
If you have a local PostgreSQL server running on port 5432:
```env
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/flexipay_db
```

---

## ⚡ Quick Start & Demonstration

### 1. Apply Migrations
```bash
python manage.py migrate
```

### 2. Seed Demonstration Accounts & Real-World BNPL Data
Run the built-in seed command:
```bash
python manage.py seed_flexipay
```

### 3. Demo User Accounts (Pre-configured)

| Role | Username | Password | Purpose & Key Highlights |
| :--- | :--- | :--- | :--- |
| **Credit Administrator** | `credit_admin` | `AdminPassword123!` | Executive dashboard, review KYC, adjust limits, financial reports, overdue monitor. |
| **Verified Borrower** | `maria_santos` | `Borrower123!` | ₱35,000 credit line, active iPad purchase, 1 settled installment via GCash, high score (785). |
| **Pending Borrower** | `juan_delacruz` | `Borrower123!` | KYC pending evaluation for admin to approve. |
| **Delinquent Borrower** | `robert_lim` | `Borrower123!` | Overdue installment (14 DPD) to test late penalty calculation, delinquency reports, and collection receipts. |

*(Note: Sign in at `/login/` using the username (or email) and password above. Use `credit_admin` to test admin features, `maria_santos` for the normal borrower flow, `juan_delacruz` for KYC approval, and `robert_lim` for late penalties & collections.)*

### 4. Run the Development Server
```bash
python manage.py runserver
```
Visit: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

### 5. Run the Automated Unit Test Suite
```bash
python manage.py test
```
The Django test suite covers registration, authentication, role access, profile isolation, drawdown validation and privacy, payment balance enforcement, financing calculations, limit restoration, penalties, and CSV exports.

---

## ☁️ Deploying to Render

The repo includes everything Render needs: `render.yaml` (Blueprint), `build.sh` (install → `collectstatic` → `migrate`), `.python-version`, and `gunicorn` / `whitenoise` in `requirements.txt`.

### 1. Create a Supabase Storage bucket (for uploads)
Render's disk is wiped on every deploy, so profile photos and KYC documents are stored in Supabase Storage.
1. Supabase Dashboard → **Storage** → **New bucket** → e.g. `flexipay-media`. Keep **Public bucket OFF**: FlexiPay serves files through its own permission-checked pages.
2. **Storage → S3 Configuration**: copy the **Endpoint** and **Region**, then click **New access key** and copy the **Access Key ID** and **Secret Access Key**.

### 2. Deploy the Blueprint
1. Push the project to GitHub.
2. Render Dashboard → **New** → **Blueprint** → pick the repo.
   *If `manage.py` is inside a sub-folder of the repo, uncomment `rootDir` in `render.yaml` first.*
3. Render asks for the secret values:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Supabase **Session pooler** connection string (same as your local `.env`) |
| `SUPABASE_STORAGE_BUCKET` | Bucket name, e.g. `flexipay-media` |
| `SUPABASE_S3_ENDPOINT` | Endpoint from Storage → S3 Configuration |
| `SUPABASE_S3_REGION` | Region from the same page |
| `SUPABASE_S3_ACCESS_KEY_ID` / `SUPABASE_S3_SECRET_ACCESS_KEY` | The access key you created |

`SECRET_KEY` is generated automatically, `DEBUG` is set to `False`, and the `*.onrender.com` address is added to `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` automatically.

> **Free plan note:** the service sleeps after ~15 minutes without visitors; the next visit takes 30–60 seconds to wake it up. Open the site a minute before a demo.

### 3. Keep it online until grades are released
Supabase pauses free projects after about a week with no database activity, and Render's free plan sleeps after ~15 idle minutes. `/healthz/` runs one tiny database query, so pinging it regularly prevents both.
1. Create a free account at [UptimeRobot](https://uptimerobot.com) (or any uptime monitor).
2. **Add New Monitor** → type **HTTP(s)** → URL `https://<your-app>.onrender.com/healthz/` → interval **10 minutes**.
3. It should report `ok`. A `503` means the database is unreachable: check the Supabase dashboard (and click **Restore** if the project was paused).
