/* NBA Starting Lineups ([nba_starting_lineups], rb-nba-lineups.php).
   Renders one date's games as matchup rows of two lineup cards; pages through dates;
   keeps today live (poll while visible, newest request wins, deadline + backoff). */
(function () {
  "use strict";

  var POLL_MS = 30000;
  var POLL_MAX_MS = 300000;
  var FETCH_DEADLINE_MS = 10000;
  var DAY_MS = 86400000;
  var TZ = "America/New_York";
  var RULED_OUT = { OUT: 1, OFS: 1, SUSP: 1, DOUBT: 1, WTW: 1 };
  var DATE_SPAN_DAYS = 366; // the server's ?date= window (RB_NBALU_DATE_SPAN)

  var queue = window.rbNbaLineupsQueue = window.rbNbaLineupsQueue || [];

  // Team logo: retry .svg when the .png 404s (Washington ships only was.svg), then hide.
  window.rbNbaLineupsLogo = window.rbNbaLineupsLogo || function (img) {
    if (img.src.slice(-4).toLowerCase() === ".png") {
      img.src = img.src.slice(0, -4) + ".svg";
      return;
    }
    img.onerror = null;
    img.style.visibility = "hidden";
  };

  function esc(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  // Times are absolute Eastern ("7:30 PM ET"), formatted in the browser.
  function clock(ts) {
    if (!ts) { return ""; }
    try {
      return new Intl.DateTimeFormat("en-US", { timeZone: TZ, hour: "numeric", minute: "2-digit" }).format(new Date(ts * 1000)) + " ET";
    } catch (ignore) { // eslint-disable-line no-unused-vars
      return "";
    }
  }

  // "2026-10-22" -> "Thu, Oct 22" (noon UTC keeps the calendar day in every zone).
  function dayLabel(ymd, opts) {
    var d = new Date(ymd + "T12:00:00Z");
    try {
      return new Intl.DateTimeFormat("en-US", opts || { timeZone: "UTC", weekday: "short", month: "short", day: "numeric" }).format(d);
    } catch (ignore) { // eslint-disable-line no-unused-vars
      return ymd;
    }
  }

  // Today's Eastern date, recomputed so a tab left open past midnight rolls over.
  function todayEt(fallback) {
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
    } catch (ignore) { // eslint-disable-line no-unused-vars
      return fallback;
    }
  }

  function daysApart(a, b) {
    return Math.round((Date.parse(a + "T12:00:00Z") - Date.parse(b + "T12:00:00Z")) / DAY_MS);
  }

  function shiftDay(ymd, n) {
    return new Date(Date.parse(ymd + "T12:00:00Z") + n * DAY_MS).toISOString().slice(0, 10);
  }

  function injFlag(inj) {
    if (!inj) { return ""; }
    var cls = RULED_OUT[inj.short] ? "is-out" : "is-q";
    return '<span class="rb-nbalu-flag ' + cls + '" title="' + esc(inj.label) + '">' + esc(inj.short === "QUES" ? "Q" : inj.short) + "</span>";
  }

  function row(s, flag, cls) {
    var name = s.playerUrl ? '<a href="' + esc(s.playerUrl) + '">' + esc(s.name) + "</a>" : esc(s.name);
    return '<li class="' + (cls || "") + '"><span class="rb-nbalu-pos">' + esc(s.pos || "â") + "</span>" +
      '<span class="rb-nbalu-num">' + (s.jersey !== "" && s.jersey !== undefined ? "#" + esc(s.jersey) : "") + "</span>" +
      '<span class="rb-nbalu-name">' + name + "</span>" + (flag || "<span></span>") + "</li>";
  }

  // Confirmed: a scratched starter stays visible (struck) just above whoever replaced him.
  function confirmedRows(card) {
    var outFor = {};
    (card.changes || []).forEach(function (c) {
      if (c.in && c.out) { outFor[c.in.id] = { out: c.out, at: c.at }; }
    });
    return card.starters.map(function (s) {
      var c = outFor[s.id];
      if (!c) { return row(s, injFlag(s.inj)); }
      return row({ name: c.out.name, pos: s.pos, jersey: "" }, '<span class="rb-nbalu-flag is-out">Scratched</span>', "is-scratched") +
        row(s, '<span class="rb-nbalu-flag is-in">In ' + esc(clock(c.at).replace(" ET", "")) + "</span>");
    }).join("");
  }

  function projectedRows(card) {
    return card.starters.map(function (s) { return row(s, injFlag(s.inj)); }).join("");
  }

  function footer(card) {
    if (card.status === "confirmed") {
      var by = '<a href="' + esc(card.source.url) + '" target="_blank" rel="noopener">@' + esc(card.source.handle) + "</a>";
      var changed = card.changes && card.changes.length;
      var parts = [(changed ? "Updated " : "Posted ") + esc(clock(card.postedAt)) + " by " + by];
      if (changed) { parts.push("First posted " + esc(clock(card.firstPosted))); }
      return parts.map(function (p) { return "<li>" + p + "</li>"; }).join("");
    }
    if (card.basis === "sdio") { return ""; }
    // Staff picks carry no label: a projection on our page already reads as ours (Alex, 2026-10-21).
    if (card.basis === "staff") { return ""; }
    var adjusted = card.adjustments && card.adjustments.length ? ", adjusted for injuries" : "";
    return "<li>Based on last game (" + esc(dayLabel(card.projectedFrom, { timeZone: "UTC", month: "short", day: "numeric" })) + ")" + adjusted + "</li>";
  }

  function cardHtml(side, homeAway) {
    var card = side.card;
    var status = !card ? "none" : (card.status === "confirmed" && card.changes && card.changes.length ? "changed" : card.status);
    // Full label on desktop, short on phones (more room for the team name).
    var label = { confirmed: ["â Confirmed", "â Conf."], changed: ["Changed", "Changed"], projected: ["Projected", "Proj."], none: ["Not posted", "Not posted"] }[status];
    var body = !card
      ? '<div class="rb-nbalu-wait">Lineup not posted yet.</div>'
      : '<ul class="rb-nbalu-rows">' + (card.status === "confirmed" ? confirmedRows(card) : projectedRows(card)) + "</ul>";

    return '<article class="rb-nbalu-card" data-key="' + esc(side.team) + '" data-sig="' + esc(card ? card.status + ":" + card.starters.map(function (s) { return s.id; }).join(",") : "") + '">' +
      '<div class="rb-nbalu-chead"><img class="rb-nbalu-logo" src="' + esc(side.logo) + '" alt="" loading="lazy" onerror="rbNbaLineupsLogo(this)" />' +
      '<div class="rb-nbalu-tname">' + esc(side.nick) + "<small>" + homeAway + "</small></div>" +
      '<span class="rb-nbalu-status is-' + status + '"><span class="rb-nbalu-long">' + label[0] + '</span><span class="rb-nbalu-short">' + label[1] + "</span></span></div>" +
      body + (card && footer(card) ? '<ul class="rb-nbalu-foot">' + footer(card) + "</ul>" : "") + "</article>";
  }

  function gameHtml(g) {
    var tip = [clock(g.tip), g.channel].filter(Boolean).join(" Â· ");
    return '<section class="rb-nbalu-game"><div class="rb-nbalu-ghead"><span class="rb-nbalu-matchup">' + esc(g.away.teamName) + " @ " + esc(g.home.teamName) + "</span>" +
      '<span class="rb-nbalu-tip">' + esc(tip) + "</span></div>" +
      '<div class="rb-nbalu-pair">' + cardHtml(g.away, "Away") + cardHtml(g.home, "Home") + "</div></section>";
  }

  function Tool(cfg, el) {
    this.cfg = cfg;
    this.el = el;
    this.date = cfg.today;
    this.payload = cfg.payload && cfg.payload.date === cfg.today ? cfg.payload : null;
    this.confirmedOnly = false;
    this.seq = 0;
    this.delay = POLL_MS;
    this.timer = null;
    this.sigs = {};
    this.failed = false;
  }

  Tool.prototype.render = function (flash) {
    var p = this.payload;
    var games = p ? p.games : [];
    var teams = 0;
    var confirmed = 0;
    games.forEach(function (g) {
      [g.away, g.home].forEach(function (s) {
        teams++;
        if (s.card && s.card.status === "confirmed") { confirmed++; }
      });
    });
    var shown = this.confirmedOnly ? games.filter(function (g) {
      return (g.away.card && g.away.card.status === "confirmed") || (g.home.card && g.home.card.status === "confirmed");
    }) : games;

    var count = this.failed ? "Couldnât load lineups. Retryingâ¦" : !p ? "Loadingâ¦" : (games.length ? "<b>" + confirmed + "</b> of " + teams + " teams confirmed" + (this.date === this.cfg.today && p.generatedAt ? " Â· updated " + esc(clock(p.generatedAt)) : "") : "");
    var list = this.failed && !p ? '<div class="rb-nbalu-empty">Couldnât load lineups. Retryingâ¦</div>' : !p ? "" : (shown.length ? shown.map(gameHtml).join("") : '<div class="rb-nbalu-empty">' + (games.length ? "No confirmed lineups yet." : "No NBA games on " + esc(dayLabel(this.date)) + ".") + "</div>");

    this.el.innerHTML =
      '<div class="rb-nbalu-bar" role="toolbar" aria-label="Lineup filters">' +
      '<div class="rb-nbalu-date"><button type="button" data-act="prev" aria-label="Previous day"' + (daysApart(this.cfg.today, this.date) >= DATE_SPAN_DAYS ? " disabled" : "") + ">â¹</button>" + esc(dayLabel(this.date)) +
      '<button type="button" data-act="next" aria-label="Next day"' + (daysApart(this.date, this.cfg.today) >= DATE_SPAN_DAYS ? " disabled" : "") + ">âº</button></div>" +
      (this.date !== this.cfg.today ? '<button type="button" data-act="today">Today</button>' : "") +
      '<button type="button" data-act="all" class="' + (this.confirmedOnly ? "" : "is-on") + '">All games</button>' +
      '<button type="button" data-act="confirmed" class="' + (this.confirmedOnly ? "is-on" : "") + '">Confirmed only</button>' +
      '<span class="rb-nbalu-spacer"></span><span class="rb-nbalu-count">' + count + "</span></div>" +
      '<div class="rb-nbalu-games">' + list + "</div>";

    // Flash a card whose lineup changed while the reader was watching.
    var sigs = {};
    var self = this;
    Array.prototype.forEach.call(this.el.querySelectorAll(".rb-nbalu-card"), function (c) {
      var k = c.getAttribute("data-key");
      sigs[k] = c.getAttribute("data-sig");
      if (flash && self.sigs[k] !== undefined && self.sigs[k] !== sigs[k]) { c.classList.add("is-flash"); }
    });
    this.sigs = sigs;
  };

  // Newest request wins: a date click beats an in-flight poll.
  Tool.prototype.load = function (date, isPoll) {
    var self = this;
    var seq = ++this.seq;
    var ctrl = window.AbortController ? new AbortController() : null;
    var deadline = setTimeout(function () { if (ctrl) { ctrl.abort(); } }, FETCH_DEADLINE_MS);
    if (!isPoll) { this.el.classList.add("is-loading"); }

    var url = this.cfg.payloadUrl + (this.cfg.payloadUrl.indexOf("?") === -1 ? "?" : "&") + "date=" + encodeURIComponent(date);
    return fetch(url, { credentials: "omit", signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) {
        if (!r.ok) { throw new Error("HTTP " + r.status); }
        return r.json();
      })
      .then(function (data) {
        if (seq !== self.seq || !data || !data.games) { return; }
        self.payload = data;
        self.failed = false;
        self.delay = POLL_MS;
        self.render(isPoll);
      })
      .catch(function () {
        if (seq !== self.seq) { return; }
        self.delay = Math.min(self.delay * 2, POLL_MAX_MS) + Math.floor(Math.random() * 3000);
        // Keep what's on screen; never claim "no games" because a request failed.
        self.failed = true;
        self.render(false);
        if (!isPoll) { self.schedule(true); }
      })
      .then(function () {
        clearTimeout(deadline);
        if (seq === self.seq) { self.el.classList.remove("is-loading"); }
      });
  };

  Tool.prototype.go = function (date) {
    this.date = date;
    this.payload = null;
    this.failed = false;
    this.sigs = {};
    this.render(false);
    this.load(date, false);
    this.schedule();
  };

  // Poll today while the tab is visible (and retry any date that failed to load).
  Tool.prototype.schedule = function (retry) {
    var self = this;
    clearTimeout(this.timer);
    if (this.date !== this.cfg.today && !retry) { return; }
    this.timer = setTimeout(function () {
      var now = todayEt(self.cfg.today);
      if (self.date === self.cfg.today && now !== self.cfg.today) {
        self.cfg.today = now;
        self.go(now);
        return;
      }
      if (!document.hidden) { self.load(self.date, self.payload !== null); }
      self.schedule();
    }, this.delay);
  };

  Tool.prototype.start = function () {
    var self = this;
    this.el.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("button[data-act]") : null;
      if (!b) { return; }
      var act = b.getAttribute("data-act");
      if (act === "prev") { self.go(shiftDay(self.date, -1)); }
      if (act === "next") { self.go(shiftDay(self.date, 1)); }
      if (act === "today") { self.go(self.cfg.today); }
      if (act === "all" || act === "confirmed") {
        self.confirmedOnly = act === "confirmed";
        self.render(false);
      }
    });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && self.date === self.cfg.today) { self.load(self.date, true); }
    });

    this.render(false);
    if (!this.payload) { this.load(this.date, false); }
    this.schedule();
  };

  function mountAll() {
    while (queue.length) {
      var cfg = queue.shift();
      var el = document.getElementById(cfg.containerId);
      if (el && !el.getAttribute("data-mounted")) {
        el.setAttribute("data-mounted", "1");
        new Tool(cfg, el).start();
      }
    }
  }

  window.rbNbaLineupsMount = mountAll;
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountAll);
  } else {
    mountAll();
  }
}());
