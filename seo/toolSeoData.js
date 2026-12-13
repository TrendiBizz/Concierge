// UTF-8 | Complete SEO copy, visible FAQs, and JSON-LD builder for all 6 Trendi tools

export const SITE_ORIGIN = "https://trendibizz.com";

export const PUBLISHER = {
  "@type": "Organization",
  name: "TRENDI LIMITED",
  url: SITE_ORIGIN,
};

export const TOOL_SEO_DATA = {
  "ai-receptionist-roi-calculator": {
    slug: "/tools/ai-receptionist-roi-calculator",
    name: "Trendi AI Receptionist ROI Calculator",
    applicationCategory: "BusinessApplication",
    title: "Free AI Receptionist ROI Calculator | Trendi",
    metaDescription:
      "Calculate monthly and annual ROI from switching to a 24/7 AI receptionist. Compare recovered missed calls and admin hours against plan cost—no signup required.",
    schemaDescription:
      "Free browser-based calculator estimating monthly and annual ROI from recovered missed calls and automated phone admin using a 24/7 AI receptionist.",
    heading: "How the AI Receptionist ROI Calculator Works",
    intro:
      "This calculator estimates the net financial return of deploying a 24/7 AI receptionist and virtual back-office assistant for your business. Enter your weekly call volume, missed-call rate, average job or client value, lead-to-customer close rate, and weekly hours spent on phone admin. The tool compares projected recovered revenue plus time saved against your monthly plan cost so you can test the numbers before starting a trial.",
    sections: [
      {
        heading: "The Formula Behind the Estimate",
        bullets: [
          "Recovered Revenue: Weekly Missed Calls x Answer Recovery Rate x Lead Close Rate x Average Job Value x 52/12 weeks.",
          "Admin Time Value: Weekly Phone and Booking Hours Automated x Your Hourly Rate x 52/12 weeks.",
          "Monthly net value: (Recovered Revenue + Admin Time Value) minus Monthly AI Receptionist Cost.",
        ],
      },
      {
        heading: "What This Estimate Does—and Does Not—Guarantee",
        paragraphs: [
          "Every number reflects your own inputs and assumes your business can fulfill the extra bookings captured. It does not guarantee call volume, close rates, or revenue. Try Concierge for seven days with sample enquiries. Live phone setup and provider costs are separate.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Start a 7-day free trial of Concierge", href: "/owner/trial" },
      { label: "Missed-Call Cost Calculator", href: "/tools/missed-call-cost-calculator" },
    ],
    faqs: [
      {
        question: "How accurate is an AI receptionist ROI calculation?",
        answer:
          "It is as accurate as your inputs. Use conservative figures for your close rate and average job value—typically your last 90 days of invoices—so the break-even point stays realistic.",
      },
      {
        question: "Does an AI receptionist replace staff or cover missed calls?",
        answer:
          "Service businesses can use Concierge to answer after-hours, overflow, and on-site missed calls, log every enquiry into a built-in CRM, and book appointments without interrupting active work.",
      },
      {
        question: "Do I need to sign up to use this calculator?",
        answer:
          "No. The calculator runs in your browser with no login or email required.",
      },
      {
        question: "How can I verify the ROI with real calls?",
        answer:
          "Use call logs from a configured phone line and compare recovered jobs against actual costs. A trial alone does not connect your phone line.",
      },
    ],
  },

  "site-check": {
    slug: "/tools/site-check",
    name: "Trendi Website SEO Audit (Site Snapshot)",
    applicationCategory: "DeveloperApplication",
    title: "Free Website SEO Audit & Crawl Readiness Check | Trendi",
    metaDescription:
      "Run a free public technical SEO snapshot: check HTTPS status, robots.txt, XML sitemap, title, H1, canonical, JSON-LD, llms.txt, and PageSpeed—no signup.",
    schemaDescription:
      "Free public technical SEO and crawl-readiness snapshot checking HTTPS status, robots.txt, XML sitemap, llms.txt, on-page metadata, JSON-LD, and PageSpeed.",
    heading: "What the Website SEO Audit Checks",
    intro:
      "This public snapshot verifies whether search engines and AI crawlers can reach and read the foundational elements of your page. Enter an authorised website address to inspect its live HTTP response, HTTPS setup, robots.txt, XML sitemap reachability, llms.txt, core on-page metadata (title, meta description, H1, canonical tag, JSON-LD), and PageSpeed links.",
    sections: [
      {
        heading: "How to Read Your Results",
        bullets: [
          "HTTP and HTTPS Status: Fix any non-200 status, broken redirect chain, or SSL error before editing copy.",
          "Crawl Files (robots.txt, Sitemap, llms.txt): Confirm crawlers are not blocked accidentally and your sitemap resolves cleanly.",
          "On-Page Basics: Verify a single clear H1, unique title and meta description, valid self-referencing canonical, and structured data presence.",
        ],
      },
      {
        heading: "Scope and Limits",
        paragraphs: [
          "A clean snapshot confirms your public technical basics are reachable—it does not measure live Google rankings, indexing speed, or whether ChatGPT, Perplexity, Gemini, or Claude mention your brand. Indexed, Found, and Mentioned are separate stages; if you want hands-on fixes and weekly reporting across search and AI engines, explore Trendi's done-for-you SEO and AI visibility service.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Trendi SEO and AI visibility service", href: "/seo" },
      { label: "AI Crawler Checker", href: "/tools/robots-ai-check" },
    ],
    faqs: [
      {
        question: "Does this website SEO audit check Google rankings or AI mentions?",
        answer:
          "No. It checks public technical crawl and on-page readiness signals. Rankings are tracked in Google Search Console, and AI mentions require testing a fixed prompt set across AI engines.",
      },
      {
        question: "Why does a non-200 HTTP status matter more than SEO copy?",
        answer:
          "If a page returns a 404, 500, or broken redirect, search engines cannot index the content reliably regardless of how well the copy is written.",
      },
      {
        question: "Does this tool check llms.txt alongside robots.txt?",
        answer:
          "Yes. It checks whether both robots.txt and llms.txt are publicly reachable on the domain.",
      },
      {
        question: "Is there a limit or account required to run a site check?",
        answer:
          "No account or signup is required to run public URL snapshots.",
      },
    ],
  },

  "competitor-comparison": {
    slug: "/tools/competitor-comparison",
    name: "Trendi Competitor Page Comparison Tool",
    applicationCategory: "BusinessApplication",
    title: "Free Competitor Page SEO Comparison Tool | Trendi",
    metaDescription:
      "Compare your webpage side-by-side against a ranking competitor. Inspect titles, H1-H3 structure, word count, schema types, and link counts free—no login.",
    schemaDescription:
      "Free side-by-side webpage comparison tool analyzing titles, meta descriptions, headings, content depth, and structured data using pasted page source.",
    heading: "Side-by-Side On-Page Competitor Analysis",
    intro:
      "When a competitor outranks your page for a high-intent search term, the gap is often structural rather than mysterious. Paste the public HTML of your page and a competing page to compare public on-page signals side by side: title tag, meta description, heading hierarchy (H1-H3), content depth, structured data types, canonical setup, and link structure.",
    sections: [
      {
        heading: "What to Look For in the Diff",
        bullets: [
          "Intent Alignment: Check whether the competing page's title and H2s answer specific buyer questions (pricing, comparisons, local coverage, FAQs) that your page skips.",
          "Schema and Entity Clarity: See whether the competitor declares explicit JSON-LD (FAQPage, Product, Service, LocalBusiness) that helps search engines and AI models extract facts.",
          "Actionable Gaps—Not Blind Copying: Use the comparison to spot missing proof, clearer headings, or unanswered objections, then write original content backed by your own business facts.",
        ],
      },
      {
        heading: "What This Tool Does Not Show",
        paragraphs: [
          "Public HTML comparison cannot show private backlink equity, domain history, or Search Console click-through rates. Pair these on-page findings with your own Search Console data—or let Trendi handle your monthly SEO and comparison pages.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Trendi AI SEO services", href: "/ai-seo-services" },
      { label: "Website SEO Audit", href: "/tools/site-check" },
    ],
    faqs: [
      {
        question: "What does the competitor page comparison tool analyze?",
        answer:
          "It compares public on-page elements of two pages side by side, including title tags, meta descriptions, heading structure, content coverage, structured data types, and link counts.",
      },
      {
        question: "Should I copy a competitor's exact word count or headings?",
        answer:
          "No. Use the comparison to identify questions or structural details your page is missing, then answer them more clearly and accurately with your own data.",
      },
      {
        question: "Why might a shorter competitor page still outrank mine?",
        answer:
          "Rankings also depend on external backlinks, brand authority, site-wide internal linking, and user satisfaction—factors that live outside a single page's HTML.",
      },
      {
        question: "Is the competitor comparison tool free to use?",
        answer:
          "Yes. You can compare public HTML directly in your browser without creating an account.",
      },
    ],
  },

  "structured-data-check": {
    slug: "/tools/structured-data-check",
    name: "Trendi Structured Data Checker",
    applicationCategory: "DeveloperApplication",
    title: "Free Structured Data & JSON-LD Checker | Trendi",
    metaDescription:
      "Inspect any webpage's JSON-LD and Schema.org markup for syntax errors, missing properties, and entity consistency across search and AI engines. Free, no login.",
    schemaDescription:
      "Free public JSON-LD and Schema.org checker that extracts structured data blocks, detects syntax issues, and reviews entity fields for search and AI visibility.",
    heading: "Verify Your JSON-LD and Schema.org Markup",
    intro:
      "Structured data gives search engines and AI answer systems machine-readable facts about your organization, services, software tools, pricing, and FAQs. Paste public HTML to extract its JSON-LD blocks, list every detected type, flag invalid JSON syntax, and check whether core entity fields are populated cleanly.",
    sections: [
      {
        heading: "Why Clean Schema Matters for Search and AI Visibility",
        bullets: [
          "Disambiguates Your Brand: Explicit Organization, sameAs, and url fields help Google and AI models distinguish your business from similarly named companies.",
          "Prevents Silent Parsing Failures: A single trailing comma or unescaped quote breaks an entire JSON-LD script block.",
          "Matches Visible Page Content: Every claim in your FAQPage, Offer, or Service markup must match the visible text on the page to stay compliant with Google's structured data guidelines.",
        ],
      },
      {
        heading: "Next Steps After Fixing Schema",
        paragraphs: [
          "After updating JSON-LD on your site, check the updated page source again here and submit the updated page in Google Search Console or via IndexNow. Need help implementing site-wide schema cleanly? Explore Trendi's SEO and AI visibility service.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Trendi SEO and AI visibility service", href: "/seo" },
      { label: "Website SEO Audit", href: "/tools/site-check" },
    ],
    faqs: [
      {
        question: "What structured data formats does this checker inspect?",
        answer:
          "It extracts and inspects JSON-LD (application/ld+json) blocks using Schema.org vocabulary, which is Google's recommended format for structured data.",
      },
      {
        question: "Does adding JSON-LD guarantee rich results or AI citations?",
        answer:
          "No. Valid structured data makes your page eligible for rich results and clearer entity parsing, but Google and AI engines decide independently what to display or cite.",
      },
      {
        question: "What is the most common structured data error?",
        answer:
          "Broken JSON syntax (such as missing commas or unescaped quotes) and schema claims that do not appear in the visible body text of the page.",
      },
      {
        question: "Can I check competitor pages with this tool?",
        answer:
          "Yes. Paste the HTML of a public page to see which Schema.org types it publishes.",
      },
    ],
  },

  "robots-ai-check": {
    slug: "/tools/robots-ai-check",
    name: "Trendi Robots.txt and AI Crawler Checker",
    applicationCategory: "DeveloperApplication",
    title: "Free Robots.txt & AI Crawler Checker | Trendi",
    metaDescription:
      "Check whether your robots.txt allows or blocks Googlebot, Bingbot, OAI-SearchBot, PerplexityBot, Claude-SearchBot, GPTBot, and Google-Extended. Free, no signup.",
    schemaDescription:
      "Free robots.txt checker separating classic and AI search bots (Googlebot, Bingbot, OAI-SearchBot, PerplexityBot, Claude-SearchBot) from training bots (GPTBot, ClaudeBot, Google-Extended).",
    heading: "Separate Search Crawlers from AI Training Bots",
    intro:
      "Many websites accidentally block AI search engines while trying to block model training—or block search bots with an overly broad Disallow rule. Enter your domain to fetch your live robots.txt and see, bot by bot, which crawlers are allowed or blocked.",
    sections: [
      {
        heading: "Two Distinct Bot Groups Checked",
        bullets: [
          "Classic and AI Search Indexing Bots: Googlebot, Bingbot, OAI-SearchBot, PerplexityBot, and Claude-SearchBot handle search retrieval and live citations. Blocking them can prevent your pages from being retrieved or linked in search answers.",
          "Training and Grounding Policy Bots: GPTBot, ClaudeBot, and Google-Extended govern model training or grounding permissions—a separate policy decision from search visibility.",
        ],
      },
      {
        heading: "What This Check Does Not Cover",
        paragraphs: [
          "robots.txt is only the first gate. Web application firewalls (such as Cloudflare bot rules), rate limits, or noindex meta tags can still block a crawler even when robots.txt allows it. Pair this tool with our Website SEO Audit to verify HTTP status and page-level indexability.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Website SEO Audit", href: "/tools/site-check" },
      { label: "Structured Data Checker", href: "/tools/structured-data-check" },
    ],
    faqs: [
      {
        question: "What is the difference between OAI-SearchBot and GPTBot?",
        answer:
          "OAI-SearchBot is used to surface and link sites in ChatGPT search results, whereas GPTBot is associated with OpenAI model training. You can allow search retrieval while setting your own policy on training bots.",
      },
      {
        question: "If I allow AI search bots in robots.txt, will ChatGPT or Perplexity cite me?",
        answer:
          "Allowing crawlers removes a technical block, but it does not guarantee citations. Your pages still need clear facts, strong authority, and crawlable HTML.",
      },
      {
        question: "Can Cloudflare or my host still block AI bots if robots.txt allows them?",
        answer:
          "Yes. Firewall rules, bot fight modes, or IP blocks at the CDN or server layer can stop bots before they read your page even when robots.txt permits access.",
      },
      {
        question: "Does this tool modify my robots.txt file?",
        answer:
          "No. It is a read-only public check of your live robots.txt rules.",
      },
    ],
  },

  "missed-call-cost-calculator": {
    slug: "/tools/missed-call-cost-calculator",
    name: "Trendi Missed Call Cost Calculator",
    applicationCategory: "BusinessApplication",
    title: "Free Missed Call Cost Calculator | Revenue Loss | Trendi",
    metaDescription:
      "Work out what missed business calls cost you every month and year using your own call count, average job value, and close rate. Free browser tool—no signup.",
    schemaDescription:
      "Free browser-based calculator estimating monthly and annual revenue lost from unanswered business calls using your own call count, average job value, and close rate.",
    heading: "Calculate What Missed Calls Cost Your Business",
    intro:
      "When a caller hits voicemail while you are on tools, with a client, or closed for the evening, they may ring the next business on Google. This calculator works out what those unanswered calls cost your business each month and year using your own missed-call count, average job value, and lead-to-job close rate.",
    sections: [
      {
        heading: "The Missed-Call Revenue Formula",
        bullets: [
          "Weekly Lost Revenue: Weekly Missed Calls x Close Rate (%) x Average Job Value.",
          "Monthly Lost Revenue: Weekly Lost Revenue x 4.33.",
          "Annual Lost Revenue: Weekly Lost Revenue x 52.",
        ],
      },
      {
        heading: "Built for High-Value Service and Trade Businesses",
        paragraphs: [
          "Even 3 to 5 missed calls a week compounds quickly for builders, plumbers, electricians, dentists, mechanics, accountants, real estate agents, and property managers. Want to capture every enquiry 24/7 and book jobs straight into your schedule? Test Concierge free for 7 days, or run the AI Receptionist ROI Calculator next to compare recovery against plan cost.",
        ],
      },
    ],
    relatedLinks: [
      { label: "Test Concierge free for 7 days", href: "/owner/trial" },
      { label: "AI Receptionist ROI Calculator", href: "/tools/ai-receptionist-roi-calculator" },
    ],
    faqs: [
      {
        question: "How is missed-call revenue loss calculated?",
        answer:
          "Multiply your weekly missed calls by your typical lead-to-job close rate and your average job value, then multiply by 4.33 for monthly loss or 52 for annual loss.",
      },
      {
        question: "Should I count spam calls in my weekly missed-call number?",
        answer:
          "No. Exclude robocalls and repeat callers who already reached you later—only enter genuine unanswered new enquiries for an honest estimate.",
      },
      {
        question: "What if I do not know my exact close rate?",
        answer:
          "Divide recent won jobs by qualified enquiries. Test lower and higher rates if you have little history.",
      },
      {
        question: "How can I stop losing leads to missed calls without hiring full-time reception staff?",
        answer:
          "Connect a 24/7 AI receptionist like Concierge to answer calls when you are unavailable, log every caller's details into a built-in CRM, and book open appointment slots—starting with a 7-day free trial.",
      },
    ],
  },
};

export function buildToolJsonLd(toolKey, canonicalOverride) {
  const tool = TOOL_SEO_DATA[toolKey];
  if (!tool) {
    throw new Error(`Unknown toolKey: ${toolKey}`);
  }

  const canonicalUrl = canonicalOverride || `${SITE_ORIGIN}${tool.slug}`;

  return {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "SoftwareApplication",
        name: tool.name,
        applicationCategory: tool.applicationCategory,
        operatingSystem: "Web",
        url: canonicalUrl,
        description: tool.schemaDescription,
        isAccessibleForFree: true,
        offers: {
          "@type": "Offer",
          price: "0",
          priceCurrency: "USD",
        },
        publisher: PUBLISHER,
      },
      {
        "@type": "FAQPage",
        mainEntity: tool.faqs.map((faq) => ({
          "@type": "Question",
          name: faq.question,
          acceptedAnswer: {
            "@type": "Answer",
            text: faq.answer,
          },
        })),
      },
    ],
  };
}
