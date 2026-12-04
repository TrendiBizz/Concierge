(function () {
  var s = document.currentScript;
  var key = s && s.getAttribute("data-key");
  if (!key) return;
  var base = s.src.replace(/\/reviews-widget\.js.*$/, "");
  fetch(base + "/api/v1/reviews?key=" + encodeURIComponent(key)).then(function (r) { return r.json(); }).then(function (d) {
    if (!d.reviews || !d.reviews.length) return;
    var root = document.createElement("div");
    root.style.cssText = "font-family:system-ui,sans-serif;display:grid;gap:12px;max-width:640px";
    d.reviews.forEach(function (r) {
      var card = document.createElement("div");
      card.style.cssText = "border:1px solid #ddd;border-radius:10px;padding:12px 14px";
      var head = document.createElement("div");
      head.textContent = "★".repeat(r.rating) + "☆".repeat(5 - r.rating) + "  " + r.author;
      var body = document.createElement("p");
      body.textContent = r.body;
      card.appendChild(head); card.appendChild(body);
      if (r.reply) { var rp = document.createElement("p"); rp.style.cssText = "color:#555;font-size:.9em"; rp.textContent = "Reply: " + r.reply; card.appendChild(rp); }
      root.appendChild(card);
    });
    s.parentNode.insertBefore(root, s);
  }).catch(function () {});
})();
