// UTF-8 | Drop-in crawlable SEO wrapper + visible FAQ + JSON-LD renderer
import React from "react";
import { TOOL_SEO_DATA, buildToolJsonLd } from "./toolSeoData";

export default function ToolSeoSection({ toolKey, canonicalUrl }) {
  const data = TOOL_SEO_DATA[toolKey];
  if (!data) {
    return null;
  }

  const jsonLd = buildToolJsonLd(toolKey, canonicalUrl);

  return (
    <section
      aria-labelledby={`seo-heading-${toolKey}`}
      className="tool-seo-wrapper reading-chapter wrap"

    >
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replaceAll("<", "\\u003c") }}
      />

      <h2 id={`seo-heading-${toolKey}`}>{data.heading}</h2>
      <p>{data.intro}</p>

      {data.sections.map((section) => (
        <div key={section.heading}>
          <h3>{section.heading}</h3>
          {section.paragraphs &&
            section.paragraphs.map((text, idx) => <p key={idx}>{text}</p>)}
          {section.bullets && (
            <ul>
              {section.bullets.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          )}
        </div>
      ))}

      {data.relatedLinks && data.relatedLinks.length > 0 && (
        <nav aria-label="Related resources">
          <h3>Next Steps</h3>
          <ul>
            {data.relatedLinks.map((link) => (
              <li key={link.href}>
                <a href={link.href}>{link.label}</a>
              </li>
            ))}
          </ul>
        </nav>
      )}

      <div>
        <h3>Frequently Asked Questions</h3>
        <dl>
          {data.faqs.map((faq) => (
            <div key={faq.question}>
              <dt>{faq.question}</dt>
              <dd>{faq.answer}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
