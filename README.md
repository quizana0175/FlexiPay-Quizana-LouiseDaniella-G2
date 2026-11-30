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
* **Real-Time Deduction**: The drawn principal is immediately added to utilized balance and deducted from available spending credit.

---

### 4. Repayment Logging & Overdue Penalty Engine
* **Payment Channels**: GCash E-Wallet, Maya (PayMaya), Online Bank Transfer (InstaPay/PESONet), Debit Card, and Over-The-Counter.
* **Overdue Penalty Formula**: If repayment is settled past due date, automatically calculates late penalty (`5% of due + ₱10/day overdue`).
* **Payment Allocation Waterfall**: Late Penalty $\to$ Interest & Fees $\to$ Principal.
* **Official Printable Receipts**: Computer-generated receipts with transaction breakdown and print support (`window.print()`).

---

### 5. Multi-Field Search & Dynamic Filtering
* **Borrower Directory**: Search across name, email, phone, ID number; filter by KYC status, credit standing, tier, and delinquency.
* **Loans Directory**: Filter across loan reference, merchant, tenure (1, 3, 6 mo), status, and category.
* **Collections Ledger**: Filter by payment method, date, or borrower.

---

### 6. Executive Financial Reports & Analytics
* **Daily Collection Summaries**: Inflows by payment rail, principal vs interest vs penalties breakdown.
* **Revolving Credit Portfolio Utilization**: Total approved credit, utilized balance, and utilization rate (%).
* **Overdue Loan Register**: Delinquent accounts, days past due (DPD), overdue principal, and accrued penalties.
* **Visual Data Charts**: Chart.js 7-day collections trend line and portfolio headroom doughnut chart.
* **Print & Export**: Printable report layout (`@media print`) + one-click CSV export for collections and overdue registers.

---

## 🗄️ Database Configuration (PostgreSQL / Supabase)

The project is built specifically for **PostgreSQL** or **Supabase** via `psycopg2-binary` and `dj-database-url`.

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

*(Note: On the login page `/login/`, quick-fill buttons are provided to sign into any demo account with a single click).*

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
