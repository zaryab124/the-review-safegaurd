# AI ReviewGuard — Simple User Working Flow Guide

**Owned by IMPACT Enterprise**  
This guide explains in plain English how any business owner, team member, or marketing agency uses **AI ReviewGuard** from day one—no technical background required.

---

## Quick Overview of the 6-Step Daily Flow

```text
Sign Up / Sign In
   └──► Step 1: Add Your Business Location(s)
           └──► Step 2: Add / Import CSV / Sync Google Reviews
                   └──► Step 3: Run AI Review Check
                           ├──► Real Customer Review ──► Step 4: AI Reply Studio (Draft → Edit → Approve → Publish)
                           └──► Policy Violation    ──► Step 5: Reports & Evidence (Upload Proof → Approve → Submit on Google)
                                   └──► Step 6: Analytics & CSV / PDF Exports
```

---

## Step-by-Step Instructions

### 0. Create Your Private Account (1 minute)
1. Go to `/signup`.
2. Choose your **Account Type**:
   - **Business**: For single-location or multi-location businesses.
   - **Marketing Agency**: If you manage reputation for multiple separate client businesses.
3. Enter your **Business/Agency Name**, **Full Name**, **Work Email**, and a **Password (at least 10 characters)**.
4. Click **Create Free Workspace**. You are automatically signed in with a secure private session—no other account can ever see your data.
   - Next time you visit, sign in at `/login`.

---

### Step 1 — Add Your Business Location (`/dashboard/locations`)
Every review belongs to a physical store, office, clinic, or branch.
1. Click **1. Locations** in the left menu.
2. Enter your **Location Name** (e.g., *Main Street Dental*), optional street address, **City**, and 2-letter **Country** (e.g., `US`, `UK`, `AE`).
3. Click **Add Location**.
   - *Tip:* The Starter plan supports up to 2 locations. Upgrade anytime in **Plan & Billing** if you manage more.

---

### Step 2 — Bring In Your Customer Reviews (`/dashboard/reviews`)
Click **2. Reviews** in the left menu. You have **three simple options**:
- **Option A — Add a Single Review (Fastest):** Click **Add Review**, select your location, enter the reviewer's name, choose 1–5 stars, paste the review comment, and click **Save Review**.
- **Option B — Bulk Import via CSV:** Click **Import CSV**, click **Download CSV Template** to see the exact format, upload your `.csv` file (or paste the text), and click **Import Reviews**. Duplicates are automatically skipped.
- **Option C — Connect Google Business Profile:** Click **Google Connect** in the left menu to connect your official Google Business Profile via OAuth once Google API credentials are enabled in production.

---

### Step 3 — Check Reviews with AI (`/dashboard/intelligence`)
1. On **2. Reviews**, click **AI Check** next to any review — **OR** open **3. AI Check** and paste any review text directly into the **Quick Paste Review Checker**.
2. AI ReviewGuard inspects the review and gives you:
   - **Primary Classification** (e.g., *Genuine Negative Feedback*, *Genuine Positive Feedback*, *Potential Spam*, *Potential Fake Engagement*, *Harassment or Threats*, *Conflict of Interest*).
   - **Three Transparent Scores (0–100):** *Violation Likelihood*, *Evidence Strength*, and *Model Confidence* (internal assessment scores, not a guarantee of Google removal).
   - **Policy Reference & Plain-English Explanation** showing why the review does or does not appear to violate Google policy.
   - **Recommended Next Step** (Reply to customer vs. Collect evidence & prepare a policy report).
3. **Important Ethical Rule:** A harsh 1-star review from a real unhappy customer is protected as *Genuine Negative Feedback*—never falsely flagged as removable. Handle real customer complaints in **Step 4**.

---

### Step 4 — Write & Approve Customer Replies (`/dashboard/responses`)
1. Open **4. Reply Studio**.
2. *(One-time setup)* Scroll to **Brand Voice Settings** at the bottom and set your **Brand Personality**, **Communication Style**, **Default Tone**, **Words to Avoid**, and **Customer Service Guidelines**, then click **Save Brand Voice**.
3. At the top, select a saved review, pick a **Tone** (*Professional*, *Friendly*, *Empathetic*, *Formal*) and **Length** (*Short*, *Medium*, *Detailed*), and click **Generate Draft**.
4. Review the draft and edit any wording you want. AI ReviewGuard automatically checks for **Privacy Risks** (accidentally mentioning phone numbers, emails, medical info, or order numbers) and flags sensitive disputes for human review.
5. Click **Approve Reply**.
6. Click **Publish to Google** (if Google Business Profile is connected) OR copy the text, post it on Google Maps, and click **Mark Published Manually**. *AI ReviewGuard never publishes any reply without your approval.*

---

### Step 5 — Upload Proof & Prepare Policy Reports (`/dashboard/reports`)
Use this step **only** when a review genuinely appears to violate Google's content policies (e.g., spam links, competitor promotion, threats, hate speech, or someone who was never a customer).
1. Open **5. Reports & Evidence**.
2. Under **Upload Proof or Investigation Note**, pick the review, give your evidence a short title and factual summary, optionally attach a PNG/JPG screenshot or PDF receipt, and click **Save Supporting Evidence**.
3. Under **Prepare a Policy Violation Report**, select the review and click **Generate Report Draft**.
4. Inspect the generated policy draft and click **Approve Report**.
5. Click the **Official Google Reporting Tool** link on the report card to submit your report directly to Google (Google does not offer an API to auto-delete reviews, and AI ReviewGuard never fakes a submission).
6. After you submit it on Google, click **I Submitted This to Google**, and once Google replies, click **Mark Removed** or **Mark Not Removed** to keep your audit history accurate.

---

### Step 6 — View Analytics & Export Reports (`/dashboard/analytics`)
1. Open **6. Analytics & Exports**.
2. Filter by **All locations** or a specific location to see real totals: Total Reviews, Average Rating, Response Rate, Potential Violations, Sentiment Breakdown, Frequently Mentioned Complaints, and AI-grounded Insights.
3. Click **Export CSV** (for Excel/Sheets) or **Export PDF** (for clean executive reports) to download immediately.

---

## Managing Team, Billing, Settings & Agencies

- **Team (`/dashboard/team`)**: Invite teammates with strict least-privilege roles:
  - *Business Manager*: Manages locations, reviews, reports, and replies.
  - *Support Agent*: Can draft and edit replies, but cannot publish without approval.
  - *Analyst*: Read-only access to reviews and analytics.
- **Plan & Billing (`/dashboard/billing`)**: View real-time usage meters, switch plans (*Starter*, *Growth*, *Professional*, *Agency*, *Enterprise*), or view invoices.
- **Account Settings (`/dashboard/settings`)**: Update your profile name, workspace name, timezone, change password (automatically signs out other devices), or permanently delete your account.
- **Agency Portal (`/agency`)**: If you signed up as a Marketing Agency, create isolated clients under **Clients**, add client locations, invite client owners (who keep full control over their own Google account permissions), export consolidated client reports, and configure your logo, colors, and PDF report branding in **Brand & White-Label**.
