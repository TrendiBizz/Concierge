/* Ask one question about a public website. The answer is inserted as text, never as HTML. */
(function () {
  "use strict";
  var form = document.getElementById("try-form");
  var out = document.getElementById("try-out");
  if (!form || !out) return;
  var button = form.querySelector("button");

  function add(parent, tag, text) {
    var node = document.createElement(tag);
    if (text) node.textContent = text;
    parent.appendChild(node);
    return node;
  }

  function show(data) {
    out.replaceChildren();
    add(out, "h2", "Concierge would say");
    add(out, "p", data.answer);
    var read = add(out, "p", "Pages read: ");
    read.className = "fine";
    data.pages.forEach(function (url, i) {
      if (i) read.append(", ");
      if (!/^https?:\/\//.test(url)) return;
      var link = add(read, "a", url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""));
      link.href = url;
      link.rel = "noopener nofollow";
    });
    var next = add(add(out, "p"), "a", "Try 7 days free");
    next.className = "btn";
    next.href = "/owner/trial";
  }

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    button.disabled = true;
    out.replaceChildren();
    add(out, "p", "Reading your website. This can take up to 30 seconds.");
    try {
      var response = await fetch("/api/try-concierge", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ url: form.elements.url.value, question: form.elements.question.value }),
      });
      var data = await response.json();
      if (!response.ok) throw new Error(data.message || "");
      show(data);
      if (typeof gtag === "function") gtag("event", "demo_answer");
    } catch (error) {
      out.replaceChildren();
      add(out, "p", error instanceof SyntaxError || error instanceof TypeError || !error.message
        ? "The demo is unavailable right now. Try again in a minute." : error.message);
    } finally {
      button.disabled = false;
    }
  });
})();
