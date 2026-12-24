/* Interactions. Aucun script en ligne (CSP stricte), aucune requête vers un tiers. */
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Intl connaît le nombre de décimales de chaque devise ISO (0 pour XAF, JPY…).
  function formatAmount(value, currency, exact) {
    try {
      var opts = { style: "currency", currency: currency };
      if (!exact && (["XAF", "XOF"].indexOf(currency) !== -1 || Number(value) % 1 === 0)) {
        opts.minimumFractionDigits = 0;
        opts.maximumFractionDigits = 0;
      }
      return new Intl.NumberFormat("fr-FR", opts).format(value);
    } catch (e) {
      return value + " " + currency;
    }
  }

  function parseAmount(text) {
    var v = parseFloat(String(text || "").replace(/\s|\u202f|\u00a0/g, "").replace(",", "."));
    return isFinite(v) ? v : NaN;
  }

  // Taux indicatifs : rates[code] = nombre d'unités de `code` pour 1 euro.
  function convert(amount, from, to, rates) {
    var a = parseFloat(rates[from]), b = parseFloat(rates[to]);
    if (!(a > 0) || !(b > 0)) return NaN;
    return amount / a * b;
  }

  function each(nodes, fn) { Array.prototype.forEach.call(nodes, fn); }

  // --- Circuit : la piste du pays choisi s'allume ---------------------------
  function setRegion(region) {
    each(document.querySelectorAll("[data-circuit]"), function (circuit) {
      var active = null;
      each(circuit.querySelectorAll("[data-region]"), function (el) {
        var on = el.getAttribute("data-region") === region;
        el.classList.toggle("is-active", on);
        if (on && el.tagName.toLowerCase() === "path") active = el;
      });
      var current = circuit.querySelector("[data-current]");
      if (!current || !active || reduceMotion) return;
      current.setAttribute("d", active.getAttribute("d"));
      current.classList.remove("is-flowing");
      void current.getBoundingClientRect(); // relance l'animation
      current.classList.add("is-flowing");
    });
    each(document.querySelectorAll("[data-tabs]"), function (tabs) { selectTab(tabs, region, false); });
  }

  function layoutCircuits() {
    each(document.querySelectorAll("[data-circuit]"), function (circuit) {
      var svg = circuit.querySelector("svg.traces");
      var chip = circuit.querySelector(".chip");
      if (!svg || !chip) return;
      var box = svg.getBoundingClientRect();
      if (!box.height || !box.width) return; // masqué (mobile)
      var chipBox = chip.getBoundingClientRect();
      var connectors = circuit.querySelectorAll(".connector");
      var n = connectors.length;
      each(connectors, function (c, i) {
        var r = c.getBoundingClientRect();
        var y = ((r.top + r.height / 2) - box.top) / box.height * 100;
        var spread = Math.min(chipBox.height * 0.7, 30 * n) / (n > 1 ? n - 1 : 1);
        var ty = ((chipBox.top + chipBox.height / 2) - box.top + (i - (n - 1) / 2) * spread) / box.height * 100;
        var bend = 18 + Math.abs(i - (n - 1) / 2) * 5;
        var d = Math.abs(y - ty) < 0.5 ? "M0 " + y.toFixed(2) + " H100"
          : "M0 " + y.toFixed(2) + " H" + bend.toFixed(1) + " L" + (bend + 22).toFixed(1) + " " + ty.toFixed(2) + " H100";
        var path = svg.querySelector('path[data-region="' + c.getAttribute("data-region") + '"]');
        if (path) path.setAttribute("d", d);
      });
    });
  }

  // --- Onglets des régions --------------------------------------------------
  function selectTab(root, region, focus) {
    var tabs = root.querySelectorAll("[role=tab]");
    var found = false;
    each(tabs, function (t) { if (t.getAttribute("data-region") === region) found = true; });
    if (!found) return;
    each(tabs, function (t) {
      var on = t.getAttribute("data-region") === region;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      if (on && focus) t.focus();
    });
    each(root.querySelectorAll("[data-panel]"), function (p) {
      p.hidden = p.getAttribute("data-panel") !== region;
    });
  }

  function initTabs() {
    each(document.querySelectorAll("[data-tabs]"), function (root) {
      var tabs = Array.prototype.slice.call(root.querySelectorAll("[role=tab]"));
      if (!tabs.length) return;
      var selected = tabs.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0] || tabs[0];
      selectTab(root, selected.getAttribute("data-region"), false);
      tabs.forEach(function (tab, i) {
        tab.addEventListener("click", function () { selectTab(root, tab.getAttribute("data-region"), false); });
        tab.addEventListener("keydown", function (e) {
          var next = null;
          if (e.key === "ArrowRight" || e.key === "ArrowDown") next = tabs[(i + 1) % tabs.length];
          if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = tabs[(i - 1 + tabs.length) % tabs.length];
          if (e.key === "Home") next = tabs[0];
          if (e.key === "End") next = tabs[tabs.length - 1];
          if (next) { e.preventDefault(); selectTab(root, next.getAttribute("data-region"), true); }
        });
      });
    });
  }

  // --- Formulaire de contribution -------------------------------------------
  function initDonationForm() {
    var form = document.getElementById("donation-form");
    var configNode = document.getElementById("donation-config");
    if (!form || !configNode) return;
    var config = JSON.parse(configNode.textContent);

    var country = form.querySelector("[name=donor_country]");
    var currency = form.querySelector("[name=currency]");
    var amount = form.querySelector("[name=amount]");
    var presetBox = form.querySelector("[data-presets]");
    var methodLabels = form.querySelectorAll("[data-method]");
    var submit = form.querySelector("[data-submit-label]");
    var empty = form.querySelector("[data-no-method]");
    var equivalent = form.querySelector("[data-equivalent]");
    var nameInput = form.querySelector("[name=donor_name]");
    var anonymous = form.querySelector("[name=is_anonymous]");
    var hideAmount = form.querySelector("[name=hide_amount]");
    var previewValue = form.querySelector("[data-preview-value]");
    var journey = document.querySelector("[data-journey]");
    var journeyTitle = document.querySelector("[data-journey-title]");

    function selectedMethod() {
      var checked = form.querySelector("[name=method]:checked");
      return checked ? checked.value : "";
    }

    function hasCurrency(code) {
      return Array.prototype.some.call(currency.options, function (o) { return o.value === code; });
    }

    function updateEquivalent() {
      if (!equivalent) return;
      var v = parseAmount(amount.value);
      var ref = config.reference;
      var converted = v > 0 && currency.value !== ref ? convert(v, currency.value, ref, config.rates || {}) : NaN;
      equivalent.hidden = !(converted > 0);
      if (converted > 0) equivalent.textContent = "≈ " + formatAmount(converted, ref) + " pour la cagnotte (taux indicatif, avant frais du prestataire)";
    }

    function renderPresets() {
      var code = currency.value;
      var values = config.presets[code] || [10, 25, 50, 100];
      presetBox.textContent = "";
      values.forEach(function (v) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "preset";
        b.textContent = new Intl.NumberFormat("fr-FR").format(v); // la devise est juste à côté
        b.setAttribute("aria-label", formatAmount(v, code));
        b.setAttribute("aria-pressed", String(String(v) === amount.value));
        b.addEventListener("click", function () {
          amount.value = v;
          each(presetBox.querySelectorAll(".preset"), function (x) { x.setAttribute("aria-pressed", "false"); });
          b.setAttribute("aria-pressed", "true");
          refresh();
        });
        presetBox.appendChild(b);
      });
    }

    function renderMethods() {
      var allowed = config.methods[currency.value] || [];
      var firstVisible = null;
      var checkedVisible = false;
      each(methodLabels, function (label) {
        var input = label.querySelector("input");
        var ok = allowed.indexOf(label.getAttribute("data-method")) !== -1;
        label.hidden = !ok;
        input.disabled = !ok;
        if (ok && !firstVisible) firstVisible = input;
        if (ok && input.checked) checkedVisible = true;
        if (!ok) input.checked = false;
      });
      if (!checkedVisible && firstVisible) firstVisible.checked = true;
      if (empty) empty.hidden = allowed.length > 0;
    }

    function updateJourney() {
      if (!journey) return;
      var route = config.routes[selectedMethod()];
      if (!route) return;
      var items = journey.querySelectorAll("li");
      each(items, function (li, i) {
        li.querySelector("strong").textContent = config.stepTitles[i] || "";
        li.querySelector("span").textContent = route.steps[i] || "";
      });
      if (journeyTitle) {
        var where = country && country.value ? config.countryNames[country.value] : "";
        journeyTitle.textContent = "Le trajet de votre don\u00a0: " + route.label.toLowerCase() + (where ? ", depuis " + where : "") + " · " + route.delay.toLowerCase();
      }
    }

    function updatePreview() {
      if (!previewValue) return;
      var name = anonymous && anonymous.checked ? "Anonyme" : (nameInput && nameInput.value.trim()) || "Votre nom";
      var where = country && country.value ? config.countryNames[country.value] : "votre pays";
      var v = parseAmount(amount.value);
      var shown = hideAmount && hideAmount.checked ? "montant masqué" : (v > 0 ? formatAmount(v, currency.value) : "votre montant");
      previewValue.textContent = name + " · " + where + " · " + shown;
    }

    function updateSubmit() {
      if (!submit) return;
      var v = parseAmount(amount.value);
      submit.textContent = v > 0 ? "Contribuer " + formatAmount(v, currency.value) : submit.getAttribute("data-submit-label");
    }

    function refresh() {
      updateSubmit();
      updateEquivalent();
      updatePreview();
      updateJourney();
    }

    if (country) {
      country.addEventListener("change", function () {
        var code = country.value;
        var cur = config.countryCurrency[code];
        if (cur && hasCurrency(cur) && cur !== currency.value) {
          currency.value = cur;
          amount.value = "";
          renderPresets();
          renderMethods();
        }
        if (code) setRegion(config.countryRegion[code] || "monde");
        refresh();
      });
    }
    currency.addEventListener("change", function () { renderPresets(); renderMethods(); refresh(); });
    amount.addEventListener("input", function () {
      each(presetBox.querySelectorAll(".preset"), function (x) { x.setAttribute("aria-pressed", "false"); });
      refresh();
    });
    each(form.querySelectorAll("[name=method]"), function (r) { r.addEventListener("change", refresh); });
    [nameInput, anonymous, hideAmount].forEach(function (el) {
      if (!el) return;
      el.addEventListener("input", updatePreview);
      el.addEventListener("change", updatePreview);
    });

    // Message et « au nom de » : repliés tant qu'on ne les demande pas.
    each(form.querySelectorAll("[data-toggle]"), function (toggle) {
      var target = document.getElementById(toggle.getAttribute("data-toggle"));
      if (!target) return;
      function sync() {
        target.hidden = !toggle.checked;
        if (!toggle.checked) {
          each(target.querySelectorAll("input, textarea"), function (f) { f.value = ""; });
        }
      }
      toggle.addEventListener("change", function () {
        sync();
        if (toggle.checked) { var f = target.querySelector("input, textarea"); if (f) f.focus(); }
      });
      var hasValue = Array.prototype.some.call(target.querySelectorAll("input, textarea"), function (f) { return f.value; });
      if (hasValue) toggle.checked = true;
      sync();
    });

    form.addEventListener("submit", function () {
      if (submit) { submit.disabled = true; submit.textContent = "Connexion sécurisée…"; }
    });
    // Retour arrière du navigateur : le bouton redevient utilisable.
    window.addEventListener("pageshow", function () { if (submit) { submit.disabled = false; updateSubmit(); } });

    renderPresets();
    renderMethods();
    refresh();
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
          each(select.options, function (opt) {
            if (opt.textContent === opt.value) {
              var n = names.of(opt.value);
              if (n && n !== opt.value) opt.textContent = opt.value + " — " + n.charAt(0).toUpperCase() + n.slice(1);
            }
          });
        });
      } catch (e) { /* navigateur ancien : on garde les codes */ }
    }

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

  // --- Copier, partager ---------------------------------------------------------
  function flash(btn, text) {
    var old = btn.textContent;
    btn.textContent = text;
    setTimeout(function () { btn.textContent = old; }, 1800);
  }

  function copy(btn, text) {
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { flash(btn, "Copié"); }, function () { flash(btn, "Copie impossible"); });
    } else {
      flash(btn, "Sélectionnez et copiez");
    }
  }

  function initCopy() {
    each(document.querySelectorAll("[data-copy]"), function (btn) {
      btn.addEventListener("click", function () {
        var url = btn.getAttribute("data-copy");
        if (navigator.share && window.matchMedia("(pointer: coarse)").matches) {
          navigator.share({ title: document.title, url: url }).catch(function () {});
          return;
        }
        copy(btn, url);
      });
    });
    each(document.querySelectorAll("[data-copy-text]"), function (btn) {
      btn.addEventListener("click", function () { copy(btn, btn.getAttribute("data-copy-text")); });
    });
  }

  // --- Divers --------------------------------------------------------------------
  function initConfirm() {
    each(document.querySelectorAll("form[data-confirm]"), function (form) {
      form.addEventListener("submit", function (e) {
        if (!window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
      });
    });
  }

  function initProgressive() {
    each(document.querySelectorAll("[data-js-only]"), function (el) { el.hidden = false; });
    each(document.querySelectorAll("[data-js-hide]"), function (el) { el.hidden = true; });
    each(document.querySelectorAll("form[data-autosubmit] select"), function (select) {
      select.addEventListener("change", function () { select.form.submit(); });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    layoutCircuits();
    var lit = document.querySelector("[data-circuit] .connector.is-active");
    if (lit) setRegion(lit.getAttribute("data-region")); // le courant parcourt la piste une fois au chargement
    var resizeTimer;
    window.addEventListener("resize", function () { clearTimeout(resizeTimer); resizeTimer = setTimeout(layoutCircuits, 120); });
    initProgressive();
    initTabs();
    initDonationForm();
    initConverter();
    initCopy();
    initConfirm();
  });
})();
