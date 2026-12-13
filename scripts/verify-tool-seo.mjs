// UTF-8 | Node 18+ zero-dependency SEO, JSON-LD, claim-check, and IndexNow verifier
// Usage:
//   BASE_URL=http://localhost:3000 node scripts/verify-tool-seo.mjs
//   BASE_URL=https://trendibizz.com node scripts/verify-tool-seo.mjs
//   BASE_URL=https://trendibizz.com INDEXNOW_KEY=your_key node scripts/verify-tool-seo.mjs --indexnow

import { TOOL_SEO_DATA, buildToolJsonLd } from "../seo/toolSeoData.js";

const BASE_URL = (process.env.BASE_URL || "https://trendibizz.com").replace(/\/$/, "");
const SEND_INDEXNOW = process.argv.includes("--indexnow");
const INDEXNOW_KEY = process.env.INDEXNOW_KEY || "";

const BANNED_CLAIM_PATTERNS = [
  /guaranteed\s+#1/i,
  /guarantee\s+rankings/i,
  /guaranteed\s+rankings/i,
  /guaranteed\s+revenue/i,
];

function stripHtml(html) {
  return html
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&#(39|x27);/g, "'")
    .replace(/&nbsp;/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function extractTag(html, regex) {
  const match = html.match(regex);
  return match ? match[1].trim() : "";
}

function extractJsonLdBlocks(html) {
  const blocks = [];
  const regex = /<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi;
  let match;
  while ((match = regex.exec(html)) !== null) {
    blocks.push(JSON.parse(match[1].trim()));
  }
  return blocks;
}

function flattenGraph(blocks) {
  const nodes = [];
  for (const block of blocks) {
    if (Array.isArray(block["@graph"])) {
      nodes.push(...block["@graph"]);
    } else if (Array.isArray(block)) {
      nodes.push(...block);
    } else {
      nodes.push(block);
    }
  }
  return nodes;
}

async function verifyTool(toolKey, config) {
  const url = `${BASE_URL}${config.slug}`;
  const issues = [];

  const res = await fetch(url, { redirect: "follow" });
  const html = await res.text();

  if (res.status !== 200) {
    issues.push(`HTTP ${res.status}`);
  }

  const title = extractTag(html, /<title[^>]*>([\s\S]*?)<\/title>/i);
  const metaDesc = extractTag(html, /<meta content="([^"]*)" name="description"/i) || extractTag(
    html,
    /<meta[^>]*name=["']description["'][^>]*content=["']([^"']*)["'][^>]*>/i
  );
  const canonical = extractTag(html, /<link href="([^"]*)" rel="canonical"/i) || extractTag(
    html,
    /<link[^>]*rel=["']canonical["'][^>]*href=["']([^"']*)["'][^>]*>/i
  );

  if (stripHtml(title) !== config.title) issues.push("Title mismatch");
  if (stripHtml(metaDesc) !== config.metaDescription) issues.push("Description mismatch");
  if (!canonical || canonical !== "https://trendibizz.com"+config.slug || res.redirected) {
    issues.push(`Canonical mismatch (${canonical || "missing"})`);
  }

  let hasSoftwareApp = false;
  let hasFaqPage = false;

  try {
    const blocks = extractJsonLdBlocks(html);
    const nodes = flattenGraph(blocks);
    const softwareNodes = nodes.filter((n) => n["@type"] === "SoftwareApplication");
    const faqNodes = nodes.filter((n) => n["@type"] === "FAQPage");

    hasSoftwareApp = softwareNodes.length === 1;
    hasFaqPage = faqNodes.length === 1;

    if (softwareNodes.length !== 1) {
      issues.push(`Expected 1 SoftwareApplication, found ${softwareNodes.length}`);
    }
    if (faqNodes.length !== 1) {
      issues.push(`Expected 1 FAQPage, found ${faqNodes.length}`);
    }

    const expected = buildToolJsonLd(toolKey)["@graph"];
    if (JSON.stringify([softwareNodes[0],faqNodes[0]]) !== JSON.stringify(expected)) issues.push("Schema mismatch");
    const visibleText = stripHtml(html);

    const visibleFaq = stripHtml(extractTag(html, /<!-- tool-seo -->([\s\S]*?)<!-- end-tool-seo -->/i));
    if (!visibleFaq.includes(config.heading) || !visibleFaq.includes(config.intro)) issues.push("Missing crawlable introduction");
    if (faqNodes.length === 1) {
      const entities = faqNodes[0].mainEntity || [];
      if (entities.length < 4) {
        issues.push(`Expected at least 4 FAQs, found ${entities.length}`);
      }
      for (const item of entities) {
        if (!visibleFaq.includes(item.name)) {
          issues.push(`FAQ question missing from visible text: ${item.name}`);
        }
        const answerText = item.acceptedAnswer?.text || "";
        if (!visibleFaq.includes(answerText)) {
          issues.push(`FAQ answer missing from visible text for: ${item.name}`);
        }
      }
    }

    for (const pattern of BANNED_CLAIM_PATTERNS) {
      if (pattern.test(visibleText)) {
        issues.push(`Content claim violation matched ${pattern}`);
      }
    }
  } catch (err) {
    issues.push(`Invalid JSON-LD: ${err.message}`);
  }

  return {
    toolKey,
    url,
    status: res.status,
    titleOk: Boolean(title),
    metaOk: Boolean(metaDesc),
    softwareAppOk: hasSoftwareApp,
    faqPageOk: hasFaqPage,
    passed: issues.length === 0,
    issues,
  };
}

async function submitIndexNow(urls) {
  if (!INDEXNOW_KEY) {
    throw new Error("INDEXNOW_KEY environment variable is required with --indexnow");
  }
  const host = new URL(BASE_URL).hostname;
  const payload = {
    host,
    key: INDEXNOW_KEY,
    keyLocation: `${BASE_URL}/${INDEXNOW_KEY}.txt`,
    urlList: urls,
  };

  const res = await fetch("https://api.indexnow.org/indexnow", {
    method: "POST",
    headers: { "Content-Type": "application/json; charset=utf-8" },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    throw new Error(`IndexNow failed with HTTP ${res.status}: ${await res.text()}`);
  }
  console.log(`IndexNow accepted ${urls.length} URLs (HTTP ${res.status}).`);
}

async function main() {
  const results = [];
  for (const [key, config] of Object.entries(TOOL_SEO_DATA)) {
    results.push(await verifyTool(key, config));
  }

  console.table(
    results.map((r) => ({
      Tool: r.toolKey,
      HTTP: r.status,
      TitleMeta: r.titleOk && r.metaOk ? "PASS" : "FAIL",
      SoftwareApp: r.softwareAppOk ? "PASS" : "FAIL",
      FAQPage: r.faqPageOk ? "PASS" : "FAIL",
      Result: r.passed ? "PASS" : r.issues.join("; "),
    }))
  );

  const failed = results.filter((r) => !r.passed);
  if (failed.length > 0) {
    console.error(`\nVerification failed on ${failed.length} tool page(s).`);
    process.exit(1);
  }

  console.log(`\nAll ${results.length} tool pages passed SEO, JSON-LD, FAQ parity, and claim checks.`);

  if (SEND_INDEXNOW) {
    if (BASE_URL !== "https://trendibizz.com") throw Error("Production URLs required");
    await submitIndexNow(results.map((r) => r.url));
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
