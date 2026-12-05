#!/usr/bin/env python3
"""2026-12-05 comparison spokes: Ruby Receptionists, Dialpad. Reuses build() from make_page.py (its head, up to the first page).
Run: python3 scripts/seo/make_alt_pages.py  (writes website/<slug>.html), then sitemap --write and check.
Competitor facts are dated 5 December 2026 and sourced in QA/verification/2026-12-05-competitor-facts.md.
Air AI is deliberately NOT built: its site no longer sells a voice agent (unverifiable)."""
from pathlib import Path
src = (Path(__file__).with_name("make_page.py")).read_text(encoding="utf-8")
exec(src[: src.index('build("ai-answering-service"')])
DATE, DATE_LONG = "2026-12-05", "5 December 2026"
HOME = '<a href="/">AI receptionist and AI office</a>'

build("ruby-receptionists-alternative",
  "Ruby Receptionists alternative: Concierge vs Ruby | Trendi",
  "Concierge vs Ruby Receptionists: per-minute human receptionist plans against a flat USD $199 a month AI office. Where each fits.",
  "COMPARISON", "A Ruby Receptionists alternative for any business",
  f"Ruby Receptionists sells live human receptionists billed by the minute. Concierge is an {HOME} at one flat monthly price. This page says where each fits.",
  [("The short version",
    "<p>Choose Ruby if you want a person on every call and you are happy to pay for their minutes. Choose Concierge if you want an AI assistant covering phone, chat, email and SMS for one flat price, set up and tested for you. Neither promises more customers; they decide who answers and how you pay for it.</p>"),
   ("Price, as published",
    "<p>From Ruby's own plans page (checked 5 December 2026): receptionist plans start at about $250 a month for 50 minutes and rise to about $1,725 a month for 500 minutes, with 100 and 200 minutes in between. Ruby's pages show two sets of figures for each size, so confirm the one that applies to your billing at <a href=\"https://www.ruby.com/plans-and-pricing/\" rel=\"nofollow noopener\">ruby.com/plans-and-pricing</a>. Chat is sold separately.</p>"
    "<p>Concierge is USD $199 a month with a 3-month minimum, including setup, testing, a business phone number, voice answering, SMS and email confirmations, voicemail, CRM and integrations. Provider charges for calls and SMS are separate.</p>"),
   ("How per-minute billing works",
    "<p>Ruby charges for the minutes a receptionist spends on a call, plus after-call notes. A plan holds a fixed number of minutes, so cost follows call length and call count. As an illustration only: ten calls a day of three minutes each is about 900 minutes a month, well above the largest published Ruby plan, while the same traffic costs Concierge one flat price. At five calls a month the position reverses. Count your real minutes before you compare.</p>"),
   ("Where Ruby fits better",
    "<p>Ruby's receptionists are real people. For sensitive calls, complaints, or callers who want a human voice, that matters, and Concierge is an AI assistant, not a person. Ruby also has no long minimum on its smaller plans in what we checked, while Concierge has a 3-month minimum.</p>"),
   ("What Concierge adds",
    "<p>One price whatever the call volume, with website chat, email and SMS handled alongside the phone, a built-in CRM, and one conversation history per customer. When it does not know an answer it says so and takes the caller's details. See <a href=\"/ai-answering-service-vs-human\">AI answering service vs human</a> and <a href=\"/ai-office-cost\">what an AI receptionist costs</a> for the full cost maths.</p>")],
  [("Is Concierge a Ruby Receptionists replacement?", "For answering calls, capturing enquiries and booking, yes, with an AI assistant instead of a person. If you need a live human on every call, Ruby does that and Concierge does not."),
   ("How much does Ruby cost compared with Concierge?", "Ruby's published plans run from about $250 a month for 50 minutes to about $1,725 for 500 minutes (checked 5 December 2026). Concierge is USD $199 a month flat with a 3-month minimum."),
   ("Which is cheaper?", "It depends on how many minutes your calls use. A very low volume can cost less on a small Ruby plan; a high volume usually costs less at a flat price. Count your calls first."),
   ("Do you guarantee results?", "No. We do not promise leads, sales, rankings or AI mentions.")])

build("dialpad-ai-receptionist-alternative",
  "Dialpad AI receptionist alternative | Trendi",
  "Concierge vs Dialpad AI Agents: credit-based AI billing on a phone-system plan against a flat USD $199 a month AI office. Where each fits.",
  "COMPARISON", "A Dialpad AI receptionist alternative",
  f"Dialpad sells a business phone system with AI agents billed by credits. Concierge is an {HOME} at one flat monthly price. This page says where each fits.",
  [("The short version",
    "<p>Choose Dialpad if you want a full business phone system for your team and an AI agent as part of it. Choose Concierge if you want an AI assistant that answers enquiries across phone, chat, email and SMS for one flat price, without changing your phone system.</p>"),
   ("Price, as published",
    "<p>From Dialpad's own pricing page (checked 5 December 2026): its AI Agents are bought as a pool of credits, and a conversation counts only when the AI retrieves information or takes an action such as scheduling or routing. Dialpad's phone plans are priced per user, from $15 a user a month on Standard and $25 on Pro, and the AI agent is not included in those figures. We did not find a published price per conversation, so ask Dialpad for a quote. See <a href=\"https://www.dialpad.com/pricing/\" rel=\"nofollow noopener\">dialpad.com/pricing</a>.</p>"
    "<p>Concierge is USD $199 a month with a 3-month minimum, including setup, testing, a business phone number, voice answering, SMS and email confirmations, voicemail, CRM and integrations. Provider charges for calls and SMS are separate.</p>"),
   ("What you are really comparing",
    "<p>Dialpad is a phone system first: seats for your staff, with AI added. Concierge is not a phone system and does not replace your team's phones. It answers enquiries and records them. If you need new phones for staff, Concierge is not the answer. If your phones are fine and you only miss enquiries, a flat-price assistant may cost far less than moving your whole phone system.</p>"),
   ("Where Dialpad fits better",
    "<p>Dialpad suits a team that needs desk phones, softphones, call routing and reporting across several people. Concierge covers none of that.</p>"),
   ("What Concierge adds",
    "<p>A single price whatever the number of conversations, no per-user seats, website chat, email and SMS handled with the phone, a built-in CRM, and setup and testing done with you. When it does not know an answer it says so and takes the caller's details. See <a href=\"/ai-office-cost\">what an AI receptionist costs</a> and <a href=\"/best-ai-office\">how to choose an AI receptionist</a>.</p>")],
  [("Is Concierge a Dialpad replacement?", "Not as a phone system. For the AI receptionist part, answering enquiries and booking, it is an alternative. It does not give your staff phones."),
   ("How much does Dialpad's AI cost compared with Concierge?", "Dialpad sells AI Agents by credit pool and we found no published per-conversation price (checked 5 December 2026); its phone plans start at $15 a user a month. Concierge is USD $199 a month flat with a 3-month minimum."),
   ("Which is cheaper?", "That depends on your conversation volume and whether you also need a phone system. Ask Dialpad for a quote and count your enquiries."),
   ("Do you guarantee results?", "No. We do not promise leads, sales, rankings or AI mentions.")])
