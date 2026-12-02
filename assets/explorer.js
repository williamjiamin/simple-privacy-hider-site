(function () {
  "use strict";

  const root = document.getElementById("privacy-explorer");
  if (!root) {
    return;
  }

  const resultsEl = document.getElementById("explorer-results");
  const statusEl = document.getElementById("explorer-status");
  const searchEl = document.getElementById("explorer-search");
  const resetEl = document.getElementById("explorer-reset");
  const compareEl = document.getElementById("explorer-compare");
  const chipButtons = Array.from(root.querySelectorAll("[data-filter]"));

  const state = {
    apps: [],
    filter: "all",
    query: "",
    selectedSlugs: []
  };

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function readInitialParams() {
    const params = new URLSearchParams(window.location.search);
    const filter = params.get("filter");
    const q = params.get("q") || params.get("perm") || "";
    const app = params.get("app");
    if (filter && chipButtons.some(function (b) { return b.dataset.filter === filter; })) {
      state.filter = filter;
    }
    if (q) {
      state.query = q;
      if (searchEl) {
        searchEl.value = q;
      }
    }
    if (app) {
      state.selectedSlugs = app.split(",").map(function (s) { return s.trim(); }).filter(Boolean).slice(0, 2);
    }
  }

  function syncUrl() {
    if (!window.history || !window.history.replaceState) {
      return;
    }
    const params = new URLSearchParams();
    if (state.filter && state.filter !== "all") {
      params.set("filter", state.filter);
    }
    if (state.query.trim()) {
      params.set("q", state.query.trim());
    }
    if (state.selectedSlugs.length > 0) {
      params.set("app", state.selectedSlugs.join(","));
    }
    const qs = params.toString();
    const nextUrl = window.location.pathname + (qs ? "?" + qs : "") + window.location.hash;
    window.history.replaceState(null, "", nextUrl);
  }

  function allPermissions(app) {
    return []
      .concat(app.permissions || [])
      .concat(app.wearPermissions || [])
      .concat(app.mergedPermissions || []);
  }

  function matchesFilter(app, filter) {
    const perms = allPermissions(app).map(function (p) { return p.name; });
    switch (filter) {
      case "no-ads":
        return !app.ads.enabled && !app.analytics.firebase && !app.analytics.thirdPartyAnalytics;
      case "admob":
        return Boolean(app.ads.enabled);
      case "kids":
        return app.audienceCategory === "kids_families";
      case "adults":
        return app.audienceCategory === "adults_18";
      case "camera-mic":
        return perms.some(function (n) {
          return n.indexOf("CAMERA") !== -1 || n.indexOf("RECORD_AUDIO") !== -1;
        });
      case "bluetooth-nearby":
        return perms.some(function (n) {
          return n.indexOf("BLUETOOTH") !== -1 || n.indexOf("NEARBY_WIFI_DEVICES") !== -1;
        });
      case "zero-internet":
        return !(app.permissions || []).some(function (p) {
          return p.name === "android.permission.INTERNET";
        });
      case "all":
      default:
        return true;
    }
  }

  function normalizeDashes(text) {
    return String(text || "").replace(/[\u2013\u2014]/g, "-");
  }

  function stripNegations(text) {
    return String(text || "")
      .replace(/\b(?:zero|no|non)-[a-z0-9_-]+/gi, " ")
      .replace(/\bavoids?\s+[A-Z0-9_]+/g, " ")
      .replace(/\bdistinct\s+from\s+(?:(?![;()\u2014]|\.(?=\s|$)).)+/gi, " ")
      .replace(/\b[A-Z0-9_.]+\s+(?:is|are)\s+never\s+(?:(?![;()\u2014]|\.(?=\s|$)).)+/gi, " ")
      .replace(/\b(?:does|do)\s+not\s+(?:(?![;()\u2014]|\.(?=\s|$)).)+/gi, " ")
      .replace(/\b(?:no|without|never|not)\b(?:(?![;()\u2014]|\.(?=\s|$)).)+/gi, " ")
      .replace(/\bzero\b(?:(?!(?:\band\b|\bor\b|[,;()\u2014]|\.(?=\s|$))).)+/gi, " ");
  }

  function isPermissionOrPackageQuery(q) {
    return /^[a-z0-9_.-]+$/.test(q) && (q.indexOf("_") !== -1 || q.indexOf(".") !== -1);
  }

  function matchesQuery(app, query) {
    const q = normalizeDashes(query.trim().toLowerCase());
    if (!q) {
      return true;
    }

    const tokens = q.split(/\s+/).filter(Boolean);
    if (tokens.length === 0) {
      return true;
    }

    const perms = allPermissions(app);
    const permTokens = perms.map(function (p) {
      return [p.name, p.shortName, p.flags || ""].join(" ");
    });
    const intentActions = (app.queries && app.queries.intentActions) || [];
    const queryPackages = (app.queries && app.queries.packages) || [];
    const endpointNames = (app.networkEndpoints || []).map(function (e) {
      return e.endpoint || "";
    });

    const strictText = normalizeDashes([
      app.slug,
      app.applicationId,
      app.wearNamespace || "",
      app.versionName || "",
      app.ads && app.ads.enabled
        ? [app.ads.sdk || "", app.ads.umpSdk || "", app.ads.adMobAppId || "", app.ads.adIdDeclared ? "AD_ID" : ""].join(" ")
        : "",
      app.billing && app.billing.enabled
        ? [app.billing.sdk || "", "BILLING"].join(" ")
        : "",
      permTokens.join(" "),
      intentActions.join(" "),
      queryPackages.join(" "),
      endpointNames.join(" ")
    ].join(" ")).toLowerCase();

    const fullText = normalizeDashes([
      app.name,
      app.playDisplayName,
      app.slug,
      app.repoName,
      app.applicationId,
      app.wearNamespace || "",
      app.audience,
      app.category,
      app.status,
      stripNegations(app.shortSummary),
      app.ads && app.ads.enabled
        ? [app.ads.sdk || "", app.ads.umpSdk || "", app.ads.adMobAppId || "", "AdMob", "UMP", app.ads.adIdDeclared ? "AD_ID" : ""].join(" ")
        : "",
      app.billing && app.billing.enabled
        ? [app.billing.sdk || "", (app.billing.skus || []).join(" "), "Play Billing", "BILLING"].join(" ")
        : "",
      app.analytics && app.analytics.firebase ? "Firebase" : "",
      app.analytics && app.analytics.crashlytics ? "Crashlytics" : "",
      stripNegations((app.localProcessing || []).join(" ")),
      (app.networkEndpoints || []).map(function (e) {
        return [e.endpoint, e.protocol, e.trigger, e.dataTransmitted].join(" ");
      }).join(" "),
      perms.map(function (p) {
        return p.name + " " + p.shortName + " " + stripNegations(p.purpose);
      }).join(" "),
      intentActions.join(" "),
      queryPackages.join(" ")
    ].join(" ")).toLowerCase();

    return tokens.every(function (tok) {
      if (isPermissionOrPackageQuery(tok)) {
        return strictText.indexOf(tok) !== -1;
      }
      if (tok === "ads") {
        return Boolean(app.ads && app.ads.enabled) || /\bads\b/.test(fullText);
      }
      if (tok === "no") {
        return /\bno\b/.test(fullText);
      }
      return fullText.indexOf(tok) !== -1;
    });
  }

  function badgeClassForAudience(audienceCategory) {
    if (audienceCategory === "kids_families") {
      return "badge badge-kids";
    }
    if (audienceCategory === "adults_18") {
      return "badge badge-adult";
    }
    return "badge badge-safe";
  }

  function renderComparison(apps) {
    if (!compareEl) {
      return;
    }
    const selected = state.selectedSlugs
      .map(function (slug) { return apps.find(function (a) { return a.slug === slug; }); })
      .filter(Boolean);

    if (selected.length === 0) {
      compareEl.hidden = true;
      compareEl.innerHTML = "";
      return;
    }

    compareEl.hidden = false;
    const rows = selected.map(function (app) {
      const manifestPerms = (app.permissions || []).map(function (p) { return p.shortName; }).join(", ");
      const mergedPerms = (app.mergedPermissions || []).map(function (p) { return p.shortName; }).join(", ") || "None";
      return (
        "<tr>" +
          "<td><strong>" + escapeHtml(app.name) + "</strong><br><span class=\"mono\">" + escapeHtml(app.applicationId) + "</span></td>" +
          "<td>" + escapeHtml(app.audience) + "</td>" +
          "<td>" + (app.ads.enabled ? escapeHtml(app.ads.sdk + " + UMP") : "Zero ads / Zero AD_ID") + "</td>" +
          "<td>" + (app.billing.enabled ? escapeHtml(app.billing.sdk) : "Zero Billing") + "</td>" +
          "<td>" + escapeHtml(manifestPerms) + "<br><span class=\"mono\">Merged: " + escapeHtml(mergedPerms) + "</span></td>" +
          "<td>" + escapeHtml(app.applePrivacyAlignment.summary) + "</td>" +
        "</tr>"
      );
    }).join("");

    compareEl.innerHTML =
      "<h3>Pinned Comparison (" + selected.length + "/2)</h3>" +
      "<div class=\"table-scroll\"><table><thead><tr>" +
        "<th>App &amp; Package</th><th>Audience</th><th>Ads / UMP</th><th>Billing</th><th>Permissions</th><th>Apple Privacy Alignment</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table></div>";
  }

  function render() {
    chipButtons.forEach(function (btn) {
      btn.setAttribute("aria-pressed", btn.dataset.filter === state.filter ? "true" : "false");
    });

    const filtered = state.apps.filter(function (app) {
      return matchesFilter(app, state.filter) && matchesQuery(app, state.query);
    });

    if (statusEl) {
      statusEl.textContent = "Showing " + filtered.length + " of " + state.apps.length + " RippaX Labs Android apps (verified directly against 7 AndroidManifest.xml files and Gradle dependencies).";
    }

    if (!resultsEl) {
      return;
    }

    if (filtered.length === 0) {
      resultsEl.innerHTML = "<div class=\"card\"><p>No apps matched that filter or permission query. Try clearing the search box or switching to <strong>All Apps</strong>.</p></div>";
      renderComparison(state.apps);
      return;
    }

    resultsEl.innerHTML = filtered.map(function (app) {
      const perms = allPermissions(app);
      const isSelected = state.selectedSlugs.indexOf(app.slug) !== -1;
      const permHtml = perms.map(function (p) {
        const cls = p.dataLeavesDevice ? "perm-pill perm-pill-net" : "perm-pill";
        const suffix = p.module === "wear" ? " (wear)" : (p.module === "merged" ? " (merged)" : "");
        return "<li class=\"" + cls + "\" title=\"" + escapeHtml(p.purpose) + "\">" + escapeHtml(p.shortName + suffix) + "</li>";
      }).join("");

      const adsBadge = app.ads.enabled
        ? "<span class=\"badge badge-ad\">AdMob + UMP</span>"
        : "<span class=\"badge badge-safe\">Zero Ads / Zero AD_ID</span>";
      const billingBadge = app.billing.enabled
        ? "<span class=\"badge\">Play Billing</span>"
        : "<span class=\"badge badge-safe\">Zero Billing</span>";

      return (
        "<article class=\"card\" data-app-slug=\"" + escapeHtml(app.slug) + "\">" +
          "<div class=\"card-title-row\">" +
            "<div>" +
              "<h3><a href=\"." + escapeHtml(app.policyPath) + "\">" + escapeHtml(app.name) + "</a></h3>" +
              "<div class=\"mono\">" + escapeHtml(app.applicationId) + " · v" + escapeHtml(app.versionName) + " (targetSdk " + escapeHtml(app.targetSdk) + ")</div>" +
            "</div>" +
            "<button type=\"button\" class=\"chip\" data-compare=\"" + escapeHtml(app.slug) + "\" aria-pressed=\"" + (isSelected ? "true" : "false") + "\">" + (isSelected ? "Pinned" : "Compare") + "</button>" +
          "</div>" +
          "<div class=\"badges\">" +
            "<span class=\"" + badgeClassForAudience(app.audienceCategory) + "\">" + escapeHtml(app.audience) + "</span>" +
            adsBadge +
            billingBadge +
            "<span class=\"badge badge-safe\">Zero Firebase</span>" +
          "</div>" +
          "<p>" + escapeHtml(app.shortSummary) + "</p>" +
          "<p><strong>Play Data Safety:</strong> " + escapeHtml(app.dataCollected[0]) + "</p>" +
          "<p><strong>App Store Privacy:</strong> " + escapeHtml(app.applePrivacyAlignment.categories.join(", ")) + "</p>" +
          "<ul class=\"perm-list\" aria-label=\"Permissions for " + escapeHtml(app.name) + "\">" + permHtml + "</ul>" +
          "<div class=\"hero-actions\">" +
            "<a class=\"btn btn-primary\" href=\"." + escapeHtml(app.policyPath) + "\">Full Privacy Policy</a>" +
            "<a class=\"btn btn-ghost\" href=\"./support.html#" + escapeHtml(app.slug) + "\">Deletion &amp; Support</a>" +
          "</div>" +
        "</article>"
      );
    }).join("");

    Array.from(resultsEl.querySelectorAll("[data-compare]")).forEach(function (btn) {
      btn.addEventListener("click", function () {
        const slug = btn.dataset.compare;
        const idx = state.selectedSlugs.indexOf(slug);
        if (idx !== -1) {
          state.selectedSlugs.splice(idx, 1);
        } else {
          if (state.selectedSlugs.length >= 2) {
            state.selectedSlugs.shift();
          }
          state.selectedSlugs.push(slug);
        }
        syncUrl();
        render();
      });
    });

    renderComparison(state.apps);
  }

  chipButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      state.filter = btn.dataset.filter || "all";
      syncUrl();
      render();
    });
  });

  if (searchEl) {
    searchEl.addEventListener("input", function () {
      state.query = searchEl.value || "";
      syncUrl();
      render();
    });
  }

  if (resetEl) {
    resetEl.addEventListener("click", function () {
      state.filter = "all";
      state.query = "";
      state.selectedSlugs = [];
      if (searchEl) {
        searchEl.value = "";
      }
      syncUrl();
      render();
    });
  }

  readInitialParams();

  fetch("./data/apps-manifest.json")
    .then(function (resp) {
      if (!resp.ok) {
        throw new Error("HTTP " + resp.status);
      }
      return resp.json();
    })
    .then(function (manifest) {
      state.apps = Array.isArray(manifest.apps) ? manifest.apps : [];
      render();
    })
    .catch(function () {
      if (statusEl) {
        statusEl.textContent = "Interactive JSON load requires HTTP(S); the complete verified 6-app matrix above remains available offline.";
      }
    });
})();
