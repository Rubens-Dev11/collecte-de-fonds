/* Interactions. Aucun script en ligne (CSP stricte), aucune requête vers un tiers. */
(function () {
  "use strict";

  // Intl connaît le nombre de décimales de chaque devise ISO (0 pour XAF, JPY…).
  function formatAmount(value, currency, exact) {
    try {
      var opts = { style: "currency", currency: currency };
      if (!exact) opts.maximumFractionDigits = ["XAF", "XOF"].indexOf(currency) !== -1 ? 0 : undefined;
      return new Intl.NumberFormat("fr-FR", opts).format(value);
    } catch (e) {
      return value + " " + currency;
    }
  }

  function parseAmount(text) {
    var v = parseFloat(String(text || "").replace(/\s|\u202f/g, "").replace(",", "."));
    return isFinite(v) ? v : NaN;
  }

  // Taux indicatifs : rates[code] = nombre d'unités de `code` pour 1 euro.
  function convert(amount, from, to, rates) {
    var a = parseFloat(rates[from]), b = parseFloat(rates[to]);
    if (!(a > 0) || !(b > 0)) return NaN;
    return amount / a * b;
  }

  // --- Formulaire de don ----------------------------------------------------
  function initDonationForm() {
    var form = document.getElementById("donation-form");
    var configNode = document.getElementById("donation-config");
    if (!form || !configNode) return;
    var config = JSON.parse(configNode.textContent);

    var currency = form.querySelector("[name=currency]");
    var amount = form.querySelector("[name=amount]");
    var presetBox = form.querySelector("[data-presets]");
    var methodLabels = form.querySelectorAll("[data-method]");
    var submit = form.querySelector("[data-submit-label]");
    var empty = form.querySelector("[data-no-method]");
    var equivalent = form.querySelector("[data-equivalent]");

    function updateEquivalent() {
      if (!equivalent) return;
      var v = parseAmount(amount.value);
      var ref = config.reference;
      var converted = v > 0 && currency.value !== ref ? convert(v, currency.value, ref, config.rates || {}) : NaN;
      equivalent.hidden = !(converted > 0);
      if (converted > 0) equivalent.textContent = "≈ " + formatAmount(converted, ref) + " (indicatif)";
    }

    function renderPresets() {
      var code = currency.value;
      var values = config.presets[code] || [10, 25, 50, 100];
      presetBox.textContent = "";
      values.forEach(function (v) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "preset";
        b.textContent = formatAmount(v, code);
        b.setAttribute("aria-pressed", String(String(v) === amount.value));
        b.addEventListener("click", function () {
          amount.value = v;
          presetBox.querySelectorAll(".preset").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
          b.setAttribute("aria-pressed", "true");
          updateSubmit();
        });
        presetBox.appendChild(b);
      });
    }

    function renderMethods() {
      var allowed = config.methods[currency.value] || [];
      var firstVisible = null;
      var checkedVisible = false;
      methodLabels.forEach(function (label) {
        var input = label.querySelector("input");
        var ok = allowed.indexOf(label.dataset.method) !== -1;
        label.hidden = !ok;
        input.disabled = !ok;
        if (ok && !firstVisible) firstVisible = input;
        if (ok && input.checked) checkedVisible = true;
        if (!ok) input.checked = false;
      });
      if (!checkedVisible && firstVisible) firstVisible.checked = true;
      if (empty) empty.hidden = allowed.length > 0;
    }

    function updateSubmit() {
      if (!submit) return;
      var v = parseAmount(amount.value);
      submit.textContent = v > 0 ? "Donner " + formatAmount(v, currency.value) : submit.dataset.submitLabel;
      updateEquivalent();
    }

    currency.addEventListener("change", function () { renderPresets(); renderMethods(); updateSubmit(); });
    amount.addEventListener("input", function () {
      presetBox.querySelectorAll(".preset").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
      updateSubmit();
    });
    form.addEventListener("submit", function () {
      if (submit) { submit.disabled = true; submit.textContent = "Connexion sécurisée…"; }
    });

    renderPresets();
    renderMethods();
    updateSubmit();
  }

  // --- Convertisseur ----------------------------------------------------------
  function initConverter() {
    var form = document.querySelector("[data-converter]");
    var ratesNode = document.getElementById("converter-rates");
    if (!form || !ratesNode) return;
    var rates = JSON.parse(ratesNode.textContent);
    var amount = form.querySelector("[name=amount]");
    var source = form.querySelector("[name=source]");
    var target = form.querySelector("[name=target]");
    var result = form.querySelector("[data-result]");
    var sourceText = form.querySelector("[data-source-text]");

    // Noms des devises en français fournis par le navigateur (« won sud-coréen »…).
    if (window.Intl && Intl.DisplayNames) {
      try {
        var names = new Intl.DisplayNames(["fr"], { type: "currency" });
        [source, target].forEach(function (select) {
          Array.prototype.forEach.call(select.options, function (opt) {
            if (opt.textContent === opt.value) {
              var n = names.of(opt.value);
              if (n && n !== opt.value) opt.textContent = opt.value + " — " + n.charAt(0).toUpperCase() + n.slice(1);
            }
          });
        });
      } catch (e) { /* navigateur ancien : on garde les codes */ }
    }
    form.querySelectorAll("[data-js-hide]").forEach(function (el) { el.hidden = true; });

    function update() {
      var v = parseAmount(amount.value);
      if (!(v >= 0)) { result.textContent = "—"; return; }
      sourceText.textContent = formatAmount(v, source.value, true);
      var r = convert(v, source.value, target.value, rates);
      result.textContent = r >= 0 ? formatAmount(r, target.value, true) : "taux indisponible";
    }

    [amount, source, target].forEach(function (el) {
      el.addEventListener("input", update);
      el.addEventListener("change", update);
    });
    form.querySelector("[data-swap]").addEventListener("click", function () {
      var s = source.value;
      source.value = target.value;
      target.value = s;
      update();
    });
    form.addEventListener("submit", function (e) { e.preventDefault(); update(); });
    update();
  }

  // --- Partage ----------------------------------------------------------------
  function initShare() {
    document.querySelectorAll("[data-copy]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var text = btn.getAttribute("data-copy");
        if (navigator.share) {
          navigator.share({ title: document.title, url: text }).catch(function () {});
          return;
        }
        if (navigator.clipboard) {
          navigator.clipboard.writeText(text).then(function () {
            var old = btn.textContent;
            btn.textContent = "Lien copié";
            setTimeout(function () { btn.textContent = old; }, 1800);
          });
        }
      });
    });
  }

  // --- Confirmation des actions sensibles ------------------------------------
  function initConfirm() {
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initDonationForm();
    initConverter();
    initShare();
    initConfirm();
  });
})();
