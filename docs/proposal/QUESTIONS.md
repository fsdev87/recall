# Questions and differences found while writing the proposal and frontend

SPEC.md was not changed. Each item needs a decision by the team; the proposal currently follows SPEC.

1. **Feature numbering.** The approval email numbered features F1 to F8 (F6 reminders, F7 reflection,
   F8 timeline). SPEC section 3 has F1 to F9 and adds F9 corrections and conflicts. The proposal uses
   SPEC's numbering. If the supervisor compares against the approval email, mention the renumbering.

2. **Monitoring tool.** The planning chat listed Langfuse. SPEC and the code use the `calls` table
   instead. The proposal describes the `calls` table and does not mention Langfuse.

3. **Local model in A3.** The planning chat listed an optional local Qwen via Ollama. SPEC section 10
   and Sir's feedback put the fully local mode in A4 (extended). The proposal puts it in A4.

4. **Answer latency target.** The approval email promised answers under 8 s at p95. The measured agent
   latency is 12.9 s at p50 and 34.9 s at p95 (from Pakistan, free tier). The proposal keeps the 8 s
   target, reports the gap honestly and lists fixes. Decide whether to keep or relax the target.

5. **A4 dates.** The A4 deadline is not in the repo. The proposal assumes four weekly milestones from
   30 November 2026 (Table 17). Replace with the real dates.

6. **Pricing and A4 split are proposals, not decisions.** Plus at about PKR 499 (US$3.99 abroad) per
   month, the 500-user pilot assumptions (90 entries, 60 questions, 10 screenshots, 1 hour of audio per
   user per month), and the A4 leads (Mustafa: auth, storage, local mode; Aleena: F7 reflection with the
   Gmail API, identity hints). SPEC says "weekly reflection email" without naming Gmail.

7. **Length.** The brief says about 4 to 8 pages; the PDF is 16 pages including references, because
   Sir's feedback asked for a detailed schedule, roles, costs, business model and evaluations.

8. **Preview links and CORS (backend, not changed here).** `backend/app/config.py` allows only exact
   origins (`FRONTEND_ORIGIN` plus localhost), so Vercel preview URLs such as
   `recall-<hash>-mustafa-farazs-projects.vercel.app` cannot call the API: a preflight from one returned
   400. Previews are also behind Vercel Deployment Protection. Options: add `allow_origin_regex` for
   `https://recall-[a-z0-9]+-mustafa-farazs-projects\.vercel\.app` in `main.py`, or test PRs on
   localhost against the deployed API (which works today).

9. **D38 (my cousin Hamza asks instead of auto-linking)** differs from SPEC 6.4 step 4. The proposal
   describes the behaviour in the code (asks when a new relation appears).
