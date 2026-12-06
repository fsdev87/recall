# Draft email to the supervisor on A4 scope changes

**Drafted by Claude Code. Only Mustafa or Aleena sends it, from their own university account, after reading
and editing it.** Replace anything that is no longer true on the day you send it.

---

**To:** Dr. Akhtar Jamil
**Cc:** Sohaib Sulman (TA), Mustafa Faraz
**Subject:** Generative AI Assignment 4 – Recall (Pure Product) – scope changes for your agreement – 23I-0628, 23I-0631

Dear Sir,

We are submitting Assignment 4 for Recall. Before you mark it, we would like to state the changes from the
approved proposal and ask for your agreement on them.

1. **Question answering stays an agent (no change to the approved design).** We compared the agent with
   SQL-only and RAG-only on 100 questions, as you suggested. The agent and RAG-only both answered 99% and
   SQL-only 81%. We kept the agent because it made fewer unsupported claims (2.5% against 7.5%) and answers
   exact and date questions from database queries rather than retrieved text. RAG-only is faster, and we report
   that cost.

2. **The API moved from Singapore to Oregon (USA).** On 29 November, Gemini started refusing requests from our
   Singapore server ("User location is not supported"), so we moved the API to Render's Oregon region. The
   database and the app are unchanged. This adds network delay from Pakistan, which our latency figures include.

3. **Extended features are deferred.** Gift suggestions, the fully local private mode, shared family memories and
   Urdu-specific models are not in A4, as your feedback allowed. The app states in Settings that it runs in cloud
   mode and which services receive the data.

4. **Weekly reflection email.** The proposal named the Gmail API. The reflection (F7) is built and shown in the
   app, and email goes out over standard SMTP when it is configured, so no Gmail access to a user's account is
   needed. The reflection only uses confirmed facts; code computes every count, and sentences that add
   anything not in the facts are rejected.

5. **How the test labels were checked.** Our test labels were drafted with an AI tool and checked by a second,
   independent AI model (agreement kappa 0.82), not by people. We state this in every document and treat our
   accuracy numbers as an upper bound. For A4, we both rated a sample of answers and reflection sentences on
   our own, and we report our agreement with each other and with the automatic judge.

6. **Not done.** Word error rate on mixed Urdu/English speech is not measured yet: it needs real recordings,
   and we did not use synthetic speech. English and Urdu are reported separately on public recordings. The
   answer time target (8 s at the 95th percentile) is not met on the free tier.

We also used Claude Code to write much of the code and the documents; this is described in our AI tool
declaration. Both of us have reviewed the system and can explain it.

Please let us know if any of these changes is not acceptable.

Regards,
Aleena Babar (23I-0628)
Mustafa Faraz (23I-0631)

---

**Before sending, check:**
- Point 5: send it only after both rating sheets are filled in; otherwise change it to "we are rating…".
- Point 4: if SMTP is not configured on Render, say the email is ready but not switched on.
