// Builds docs/a4/pitch/Recall_pitch.pptx. Content from docs/proposal/proposal.md §2 and §10 and eval/results.
const pptxgen = require("pptxgenjs");
const path = require("path");

const OUT = process.argv[2];
const INK = "1C1E2E", SLATE = "3B4A6B", AMBER = "E08A1E", TEAL = "2E6F73", WHITE = "FFFFFF", MUTED = "6B7280", LIGHT = "F4F5F8";
const H = "Cambria", B = "Calibri";

const pptx = new pptxgen();
pptx.layout = "LAYOUT_WIDE"; // 13.33 x 7.5 in
pptx.author = "Recall team";
pptx.title = "Recall investor pitch";

function title(slide, text, sub) {
  slide.addText(text, { x: 0.6, y: 0.35, w: 12.1, h: 0.8, fontFace: H, fontSize: 32, bold: true, color: INK });
  if (sub) slide.addText(sub, { x: 0.6, y: 1.1, w: 12.1, h: 0.5, fontFace: B, fontSize: 16, color: SLATE });
}
function footer(slide, n) {
  slide.addText(`Recall  ·  ${n}`, { x: 0.6, y: 7.0, w: 4, h: 0.3, fontFace: B, fontSize: 10, color: MUTED });
}
function content(n, t, sub) {
  const s = pptx.addSlide();
  s.background = { color: WHITE };
  title(s, t, sub);
  footer(s, n);
  return s;
}
function card(s, x, y, w, h, head, body, accent) {
  s.addShape(pptx.ShapeType.rect, { x, y, w, h, fill: { color: LIGHT }, line: { color: LIGHT } });
  s.addShape(pptx.ShapeType.rect, { x, y, w: 0.08, h, fill: { color: accent || AMBER }, line: { color: accent || AMBER } });
  s.addText(head, { x: x + 0.25, y: y + 0.15, w: w - 0.4, h: 0.5, fontFace: H, fontSize: 18, bold: true, color: INK });
  s.addText(body, { x: x + 0.25, y: y + 0.65, w: w - 0.4, h: h - 0.8, fontFace: B, fontSize: 17, color: SLATE, valign: "top" });
}

// 1. Title
{
  const s = pptx.addSlide();
  s.background = { color: INK };
  s.addText("Recall", { x: 0.8, y: 1.6, w: 11.7, h: 1.3, fontFace: H, fontSize: 66, bold: true, color: WHITE });
  s.addText("Say it once. Recall remembers who, what and when.", { x: 0.8, y: 2.95, w: 11.7, h: 0.8, fontFace: H, fontSize: 28, color: AMBER });
  s.addText("A personal memory assistant for voice notes, text and screenshots, in English and Roman Urdu",
    { x: 0.8, y: 3.8, w: 11.7, h: 0.6, fontFace: B, fontSize: 18, color: "C9CEDB" });
  s.addText("Mustafa Faraz (23I-0631)   ·   Aleena Babar (23I-0628)\nAI-4009 Generative AI, FAST NUCES Islamabad, December 2026",
    { x: 0.8, y: 5.4, w: 11.7, h: 0.9, fontFace: B, fontSize: 16, color: "C9CEDB" });
  s.addNotes("Hi, we're Mustafa and Aleena, and this is Recall. You say a moment of your day once, by voice, text or a screenshot, and Recall remembers who was there, what was promised and when. It works in English and in the Roman Urdu most of us actually speak.");
}

// 2. Problem
{
  const s = content(2, "The problem: small things slip through", "Promises, birthdays and plans get lost in chats, notes and camera rolls");
  card(s, 0.6, 1.9, 3.9, 2.4, "Forgotten promises", "\"I'll send Ali the notes by Friday\" is said once and never written down.");
  card(s, 4.72, 1.9, 3.9, 2.4, "Missed dates", "A birthday mentioned in passing, a poster screenshot never added to the calendar.", TEAL);
  card(s, 8.84, 1.9, 3.9, 2.4, "Unanswerable questions", "\"When did I last meet my cousin?\" means scrolling through months of messages.", SLATE);
  s.addText("Chatbots with memory keep loose summaries: they can't count meetings, give exact dates or show where a fact came from.",
    { x: 0.6, y: 4.7, w: 12.1, h: 0.9, fontFace: B, fontSize: 17, italic: true, color: INK });
  s.addNotes("Everyone makes small commitments all day: send the notes, call on a birthday, meet for chai. They end up scattered across WhatsApp, notes and screenshots, so we forget them. And when you ask a chatbot when you last met someone, it can't count, can't give an exact date, and can't show you the source.");
}

// 3. Solution
{
  const s = content(3, "The solution: AI proposes, code decides, you confirm", "Every fact keeps its source entry and its history");
  card(s, 0.6, 1.9, 3.9, 3.2, "AI proposes", "Gemini reads \"kal Hamza bhai ke saath chai pi, Friday tak notes bhejne hain\" and proposes: a meeting with Hamza bhai, and a promise to send notes, each with the exact words it came from.");
  card(s, 4.72, 1.9, 3.9, 3.2, "Code decides", "Code turns \"kal\" and \"Friday tak\" into real dates, decides whether this is the Hamza you already know, and counts meetings with SQL, never the model.", TEAL);
  card(s, 8.84, 1.9, 3.9, 3.2, "You confirm", "Nothing becomes memory until you confirm it on the review screen, and nothing reaches your Google Calendar until you approve it.", SLATE);
  s.addNotes("Our core idea is a strict split. The AI only proposes: it extracts people, events and promises from what you said, with the exact words as evidence. Code makes the decisions that must be exact: dates, identity and counts. And you stay in control: you confirm facts before they're saved, and approve every calendar event.");
}

// 4. Demo
{
  const s = content(4, "Demo", "Live at recall-six-pearl.vercel.app");
  const steps = [
    ["1", "Voice note in Roman Urdu", "Recorded live in the app and transcribed by Whisper"],
    ["2", "Review with source spans", "Each proposed fact highlights the words it came from; fix or reject before saving"],
    ["3", "Ask with citations", "\"When did I last meet Hamza bhai?\" answered from SQL, linked to the entry"],
    ["4", "Approve a calendar suggestion", "The promise becomes a reminder only after you approve it"],
  ];
  steps.forEach(([n, h, b], i) => {
    const y = 1.85 + i * 1.2;
    s.addShape(pptx.ShapeType.ellipse, { x: 0.7, y, w: 0.8, h: 0.8, fill: { color: i % 2 ? TEAL : AMBER }, line: { color: WHITE } });
    s.addText(n, { x: 0.7, y, w: 0.8, h: 0.8, align: "center", valign: "middle", fontFace: H, fontSize: 24, bold: true, color: WHITE });
    s.addText(h, { x: 1.8, y: y - 0.05, w: 10.8, h: 0.5, fontFace: H, fontSize: 20, bold: true, color: INK });
    s.addText(b, { x: 1.8, y: y + 0.42, w: 10.8, h: 0.45, fontFace: B, fontSize: 15, color: SLATE });
  });
  s.addNotes("Here is the flow we'll show live. We record a voice note in Roman Urdu. The review screen shows each fact next to the words it came from, and we confirm. Then we ask when we last met Hamza bhai, and the answer cites the entry. Finally we approve the reminder, and only then does it go to Google Calendar.");
}

// 5. Evidence
{
  const s = content(5, "It works: measured, not assumed", "Test sets of 50 to 139 items per component, each against a simpler baseline");
  const stats = [["0.987", "extraction F1"], ["99%", "questions answered right"], ["0", "calendar events without approval"], ["1.00", "retrieval Recall@5"]];
  stats.forEach(([v, l], i) => {
    const x = 0.6 + i * 3.05;
    s.addText(v, { x, y: 1.75, w: 2.9, h: 0.9, fontFace: H, fontSize: 40, bold: true, color: i % 2 ? TEAL : AMBER });
    s.addText(l, { x, y: 2.6, w: 2.9, h: 0.5, fontFace: B, fontSize: 14, color: SLATE });
  });
  s.addChart(pptx.ChartType.bar, [
    { name: "dateparser library", labels: ["English", "Roman Urdu"], values: [81.6, 13.5] },
    { name: "Recall", labels: ["English", "Roman Urdu"], values: [97.7, 98.1] },
  ], {
    x: 0.6, y: 3.3, w: 7.6, h: 3.5, barDir: "col", barGrouping: "clustered", chartColors: ["A6B3C9", AMBER],
    showLegend: true, legendPos: "b", legendFontFace: B, legendFontSize: 12,
    showValue: true, dataLabelFormatCode: "0.0", dataLabelFontSize: 11, dataLabelFontFace: B,
    valAxisMaxVal: 100, valAxisMinVal: 0, valAxisLabelFontSize: 10, catAxisLabelFontSize: 13, catAxisLabelFontFace: B,
    showTitle: true, title: "Date resolution accuracy (%), by language", titleFontFace: H, titleFontSize: 14, titleColor: INK,
    valGridLine: { color: "E5E7EB", size: 0.5 },
  });
  s.addText("Labels were made and checked by AI (no person labelled the test data), so these numbers are an upper bound. A human rating of a sample is part of A4.",
    { x: 8.5, y: 3.6, w: 4.2, h: 2.4, fontFace: B, fontSize: 13, italic: true, color: MUTED, valign: "top" });
  s.addNotes("We measured every AI component against a baseline. Extraction F1 is 0.987, the question agent answers 99 percent of 100 test questions, it never created a calendar event without approval, and retrieval finds the right entry in the top five every time. The chart shows why dates are code: a standard library gets 13.5 percent of Roman Urdu dates, ours gets 98. One honest caveat: our test labels were made by AI, so treat these as an upper bound.");
}

// 6. Market
{
  const s = content(6, "Market", "Start with students and young professionals in Pakistan");
  const rings = [["149M", "internet users in Pakistan (DataReportal)", 4.2, "C9CEDB"], ["~15M", "reachable: students and young professionals using productivity apps (our estimate, 10%)", 3.0, TEAL], ["1,000", "active users, year-one goal", 1.7, AMBER]];
  rings.forEach(([v, l, d, c]) => {
    s.addShape(pptx.ShapeType.ellipse, { x: 3.0 - d / 2, y: 4.3 - d / 2, w: d, h: d, fill: { color: c }, line: { color: WHITE, width: 2 } });
  });
  s.addText("149M", { x: 1.0, y: 2.35, w: 4, h: 0.5, align: "center", fontFace: H, fontSize: 18, bold: true, color: INK });
  s.addText("15M", { x: 1.0, y: 3.0, w: 4, h: 0.5, align: "center", fontFace: H, fontSize: 18, bold: true, color: WHITE });
  s.addText("1,000", { x: 1.0, y: 4.05, w: 4, h: 0.5, align: "center", fontFace: H, fontSize: 18, bold: true, color: WHITE });
  rings.forEach(([v, l], i) => {
    s.addText([{ text: v + "  ", options: { bold: true, color: i === 2 ? AMBER : INK, fontFace: H } }, { text: l, options: { color: SLATE } }],
      { x: 6.0, y: 2.1 + i * 1.15, w: 6.7, h: 0.9, fontFace: B, fontSize: 17 });
  });
  s.addText("Works in English worldwide; Roman Urdu dates, nicknames and honorifics are our edge at home.",
    { x: 6.0, y: 5.6, w: 6.7, h: 0.8, fontFace: B, fontSize: 15, italic: true, color: INK });
  s.addNotes("Pakistan has about 149 million internet users. If around ten percent are students and young professionals already using productivity apps, that's roughly 15 million people we can reach; that's our own estimate. Our year-one goal is just 1,000 active users. The product also works in English anywhere, but Roman Urdu support is what sets us apart here.");
}

// 7. Business model
{
  const s = content(7, "Business model: freemium", "Free to start, Plus for people who rely on it");
  card(s, 0.6, 1.9, 5.9, 2.9, "Free", "• 50 entries and 30 questions a month\n• Voice and text capture\n• Review, cited answers, reminders\n• Acquisition stays cheap", SLATE);
  card(s, 6.8, 1.9, 5.9, 2.9, "Plus: PKR 499 / US$3.99 a month", "• Unlimited entries and questions\n• Screenshots of posters and tickets\n• Weekly reflection\n• Export of all your data", AMBER);
  s.addText("Later: a Private plan with a fully local model, for users who want nothing to leave their device.",
    { x: 0.6, y: 5.1, w: 12.1, h: 0.6, fontFace: B, fontSize: 16, italic: true, color: INK });
  s.addNotes("We use freemium. The free plan gives 50 entries and 30 questions a month, enough to build the habit. Plus, at 499 rupees or 3.99 dollars abroad, unlocks unlimited use, screenshots, the weekly reflection and export. Later we'd add a Private plan that runs the model locally.");
}

// 8. Costs
{
  const s = content(8, "Costs: about US$263 a month for 500 users", "About US$0.53 per active user on paid tiers (so user data is not used for training)");
  s.addChart(pptx.ChartType.bar, [{
    name: "US$ per month",
    labels: ["Questions", "Transcription", "Extraction", "Supabase", "Vercel", "Render", "Other", "Screenshots"],
    values: [78, 56, 55, 25, 20, 14, 10, 4],
  }], {
    x: 0.6, y: 1.75, w: 8.2, h: 5.1, barDir: "bar", chartColors: [TEAL], showValue: true, dataLabelFontSize: 12, dataLabelFontFace: B,
    catAxisLabelFontSize: 13, catAxisLabelFontFace: B, valAxisHidden: true, valGridLine: { style: "none" }, catAxisOrientation: "maxMin",
  });
  s.addText([
    { text: "Model APIs are the largest share", options: { bold: true, color: INK, breakLine: true } },
    { text: "Questions, transcription and extraction are 72% of the total.", options: { color: SLATE, breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Plus pays for itself early", options: { bold: true, color: INK, breakLine: true } },
    { text: "A heavy user costs about US$0.40 in AI; Plus is profitable at a few hundred paying users.", options: { color: SLATE } },
  ], { x: 9.1, y: 2.0, w: 3.7, h: 4.2, fontFace: B, fontSize: 15, valign: "top" });
  s.addNotes("For a 500-user pilot on paid tiers, we estimate about 263 dollars a month, around 53 cents per user. Most of it is model APIs: answering questions, transcription and extraction. Hosting and the database are small. A heavy user costs about 40 cents in AI, so Plus becomes profitable at a few hundred paying users.");
}

// 9. Competition
{
  const s = content(9, "Competition", "Others store notes or summaries; Recall keeps checked facts with sources");
  const Y = "✓", N = "—";
  const head = ["", "Recall", "ChatGPT / Gemini memory", "Notion AI", "Mem", "Day One"].map((t, i) => ({
    text: t, options: { bold: true, color: WHITE, fill: { color: i === 1 ? AMBER : SLATE }, fontFace: H, align: i ? "center" : "left" },
  }));
  const rows = [
    ["Structured facts (people, promises, dates)", Y, N, "by hand", N, N],
    ["Exact dates and counts", Y, N, N, N, N],
    ["Cites the source entry", Y, N, "partly", "partly", N],
    ["Review before saving", Y, N, N, N, N],
  ].map((r, ri) => r.map((t, i) => ({ text: t, options: { align: i ? "center" : "left", bold: i === 1, color: i === 1 ? TEAL : INK, fill: { color: ri % 2 ? WHITE : LIGHT } } })));
  s.addTable([head, ...rows], { x: 0.6, y: 1.9, w: 12.1, colW: [3.9, 1.4, 2.2, 1.6, 1.5, 1.5], fontFace: B, fontSize: 15, rowH: 0.75, border: { type: "solid", color: "D9DDE5", pt: 0.75 }, valign: "middle" });
  s.addText("Sources: product pages, November 2026 (proposal Table 2).", { x: 0.6, y: 6.1, w: 12, h: 0.4, fontFace: B, fontSize: 11, color: MUTED });
  s.addNotes("ChatGPT and Gemini do have memory, but as loose summaries: no exact dates, no counts, no link back to what you said, and no review before saving. Notion makes you build the structure yourself, Mem works on note text, and Day One is a journal that never acts on its entries. Recall is the only one with reviewed, structured facts that cite their source.");
}

// 10. Team and ask
{
  const s = pptx.addSlide();
  s.background = { color: INK };
  s.addText("Team and ask", { x: 0.6, y: 0.35, w: 12.1, h: 0.8, fontFace: H, fontSize: 32, bold: true, color: WHITE });
  s.addText([
    { text: "Mustafa Faraz", options: { bold: true, color: AMBER, fontFace: H, fontSize: 20, breakLine: true } },
    { text: "Architecture, AI pipeline, question agent, evaluation results, deployment", options: { color: "C9CEDB", breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "Aleena Babar", options: { bold: true, color: AMBER, fontFace: H, fontSize: 20, breakLine: true } },
    { text: "Frontend, datasets and label verification, business and funding, weekly reflection (F7)", options: { color: "C9CEDB" } },
  ], { x: 0.6, y: 1.5, w: 5.9, h: 3.6, fontFace: B, fontSize: 16, valign: "top" });
  s.addText([
    { text: "Our ask", options: { bold: true, color: WHITE, fontFace: H, fontSize: 22, breakLine: true } },
    { text: "• NIC Islamabad incubation, cohort 7: mentoring, network and a first grant", options: { breakLine: true } },
    { text: "• Google for Startups Cloud credits: pays for Gemini, our largest cost", options: { breakLine: true } },
    { text: " ", options: { breakLine: true } },
    { text: "A 12-month, 500-user pilot costs about US$3,200 to run.", options: { bold: true, color: AMBER } },
  ], { x: 7.0, y: 1.5, w: 5.8, h: 3.6, fontFace: B, fontSize: 17, color: "C9CEDB", valign: "top" });
  s.addText("Built with AI coding assistance (Claude Code), disclosed in our AI tool declaration.  ·  recall-six-pearl.vercel.app",
    { x: 0.6, y: 6.6, w: 12.1, h: 0.4, fontFace: B, fontSize: 12, color: "8E95A8" });
  s.addNotes("Mustafa leads the architecture, the AI pipeline and evaluation; Aleena leads the frontend, the datasets, the business side and the weekly reflection. Our ask: a place in NIC Islamabad's next cohort, and Google for Startups cloud credits to cover Gemini. A full 12-month pilot with 500 users costs about 3,200 dollars to run. Thank you.");
}

// Appendix: Lean Canvas
{
  const s = content("Appendix", "Appendix: Lean Canvas (updated for A4)");
  const blocks = [
    ["Problem", "Small promises, plans and facts about people are forgotten; notes are scattered; chatbots can't answer exact questions about your life or show sources", 0, 0, 1, 2],
    ["Solution", "Voice, text and screenshot capture; reviewed memory; cited answers; reminders with approval; person overview; weekly reflection; accounts", 1, 0, 1, 1],
    ["Key metrics", "Weekly active users, entries per user, share of reminders approved, answer accuracy, free→Plus conversion", 1, 1, 1, 1],
    ["Unique value proposition", "\"Say it once. Recall remembers who, what and when, asks before saving, and shows you the source.\"", 2, 0, 1, 2],
    ["Unfair advantage", "Versioned memory with sources; code-checked dates and counts; Roman Urdu dates and Pakistani honorifics; measured evaluation", 3, 0, 1, 1],
    ["Channels", "University societies, campus ambassadors, short demo videos, productivity communities, NIC network", 3, 1, 1, 1],
    ["Customer segments", "University students and young professionals in Pakistan (English, Roman Urdu); later parents and freelancers worldwide", 4, 0, 1, 2],
    ["Cost structure", "Model APIs (largest share), hosting, database, development time; about US$0.53 per active user", 0, 2, 2.5, 1],
    ["Revenue streams", "Plus subscription (PKR 499 / US$3.99); later a Private (local) plan and family plans", 2.5, 2, 2.5, 1],
  ];
  const X0 = 0.6, Y0 = 1.35, CW = 12.1 / 5, RH = 1.8;
  blocks.forEach(([h, b, c, r, cw, rh]) => {
    const x = X0 + c * CW, y = Y0 + r * RH, w = cw * CW - 0.08, hh = rh * RH - 0.08;
    s.addShape(pptx.ShapeType.rect, { x, y, w, h: hh, fill: { color: h === "Unique value proposition" ? "FDF3E6" : LIGHT }, line: { color: "D9DDE5" } });
    s.addText(h, { x: x + 0.1, y: y + 0.05, w: w - 0.2, h: 0.35, fontFace: H, fontSize: 12, bold: true, color: h === "Unique value proposition" ? AMBER : TEAL });
    s.addText(b, { x: x + 0.1, y: y + 0.4, w: w - 0.2, h: hh - 0.45, fontFace: B, fontSize: 11, color: INK, valign: "top" });
  });
  s.addNotes("Our Lean Canvas, updated for A4: accounts, the weekly reflection, reminders and the person overview are now part of the solution.");
}

pptx.writeFile({ fileName: OUT }).then(f => console.log("wrote " + f));

