/* CoMo Events 2.0 on the web, same as the iPhone app:
 *  - voice search (the browser's speech recognition) with the same request parser as VoiceCommand.swift
 *  - place search on the map (areas, ranked places, event venues, OpenStreetMap on Enter)
 *  - "All places" layer and the liveliness rank (places2.json, scripts/rank_places.py)
 *  - photo grids from past events and the venue's own Instagram (venueinfo.json, scripts/build_venueinfo.py)
 *  - usual price per venue
 *  - festive looks (Christmas snow and Santa, Halloween, Thanksgiving, Diwali, Eid, New Year, Fourth of July)
 * Change this file and the Swift files together. */
(function () {
  "use strict";
  var C = window.CoMo; if (!C) return;
  var state = C.state, el = C.el, ic = C.ic, esc = C.esc;
  var $ = function (id) { return document.getElementById(id); };
  var S = function () { return window.SmartSearch; };
  var CENTER = [38.9517, -92.3341];

  // Icons the main app doesn't have (Material-style paths, 24x24).
  var IC2 = {
    mic: "M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z",
    stop: "M7 7h10v10H7z",
    close: "M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
    fire: "M13.5.67s.74 2.65.74 4.8c0 2.06-1.35 3.73-3.41 3.73-2.07 0-3.63-1.67-3.63-3.73l.03-.36C5.21 7.51 4 10.62 4 14c0 4.42 3.58 8 8 8s8-3.58 8-8C20 8.61 17.41 3.8 13.5.67zM11.71 19c-1.78 0-3.22-1.4-3.22-3.14 0-1.62 1.05-2.76 2.81-3.12 1.77-.36 3.6-1.21 4.62-2.58.39 1.29.59 2.65.59 4.04 0 2.65-2.15 4.8-4.8 4.8z",
    photo: "M21 19V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2zM8.5 13.5l2.5 3 3.5-4.5 4.5 6H5l3.5-4.5z",
    insta: "M7 2h10a5 5 0 0 1 5 5v10a5 5 0 0 1-5 5H7a5 5 0 0 1-5-5V7a5 5 0 0 1 5-5zm0 2a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3V7a3 3 0 0 0-3-3H7zm5 3.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9zm0 2a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM17.5 6a1 1 0 1 1 0 2 1 1 0 0 1 0-2z",
    keyboard: "M20 5H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zM5 8h2v2H5V8zm0 3h2v2H5v-2zm11 5H8v-2h8v2zm0-3h-2v-2h2v2zm0-3h-2V8h2v2zm3 3h-2v-2h2v2zm0-3h-2V8h2v2z",
    chevL: "M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12z",
    chevR: "M10 6 8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z",
    store: "M20 4H4v2h16V4zm1 10v-2l-1-5H4l-1 5v2h1v6h10v-6h4v6h2v-6h1zm-9 4H6v-4h6v4z"
  };
  function ic2(n) { return '<i class="ic"><svg viewBox="0 0 24 24"><path d="' + IC2[n] + '"/></svg></i>'; }

  function norm(s) { return S() ? S().norm(s) : String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }
  /** Same as VenueInfoStore.key / build_venueinfo.py key(): norm without a leading "the". */
  function key(n) { var k = norm(n); if (k.indexOf("the ") === 0) k = k.slice(4); return k; }
  function squash(s) { return String(s || "").replace(/ /g, ""); }
  function meters(aLat, aLng, bLat, bLng) {
    var R = 6371000, r = Math.PI / 180, dLa = (bLat - aLat) * r, dLo = (bLng - aLng) * r;
    var h = Math.sin(dLa / 2) * Math.sin(dLa / 2) + Math.cos(aLat * r) * Math.cos(bLat * r) * Math.sin(dLo / 2) * Math.sin(dLo / 2);
    return 2 * R * Math.asin(Math.sqrt(h));
  }
  function titleCase(s) { return String(s || "").replace(/\b\w/g, function (c) { return c.toUpperCase(); }); }
  function bucket(min) { return Math.floor(Date.now() / (min * 60000)); }

  // ================================================================ data
  var venueInfo = { venues: {}, alias: {} }, places = [], loaded = { info: false, places: false };
  function loadInfo() {
    return fetch("venueinfo.json?t=" + bucket(30)).then(function (r) { return r.json(); })
      .then(function (d) { venueInfo = { venues: d.venues || {}, alias: d.alias || {} }; loaded.info = true; }).catch(function () {});
  }
  function loadPlaces() {
    return fetch("places2.json?t=" + bucket(60)).then(function (r) { if (!r.ok) throw 0; return r.json(); })
      .then(function (d) { places = (d.places || []).slice().sort(function (a, b) { return (b.score || 0) - (a.score || 0); }); loaded.places = true; })
      .catch(function () {});
  }

  var GROUPS = {
    nightlife: { label: "Bars & clubs", icon: "glass", color: "var(--nightlife)" },
    food: { label: "Restaurants", icon: "food", color: "var(--food)" },
    fun: { label: "Fun & games", icon: "game", color: "var(--party)" },
    culture: { label: "Museums & arts", icon: "museum", color: "var(--arts)" },
    coffee: { label: "Coffee & hangouts", icon: "cup", color: "var(--religious)" },
    outdoors: { label: "Parks & trails", icon: "tree", color: "var(--family)" },
    shopping: { label: "Shopping", icon: "bag", color: "var(--sports)" }
  };
  function group(p) { return GROUPS[p.category] || GROUPS.fun; }

  // ================================================================ venue info: photos and usual prices
  function info(venue) {
    var k = key(venue);
    if (k.length < 3) return null;
    var v = venueInfo.venues;
    if (v[k]) return v[k];
    if (venueInfo.alias[k] && v[venueInfo.alias[k]]) return v[venueInfo.alias[k]];
    if (k.length < 6) return null;
    for (var kk in v) if (kk.length >= 6 && (k.indexOf(kk + " ") === 0 || kk.indexOf(k + " ") === 0)) return v[kk];
    return null;
  }
  function allPhotos(row) { return row ? (row.ig || []).concat(row.photos || []) : []; }
  /** "Usually $5–$10" (2+ paid events), "Usually free" (mostly free), else nothing. Same as VenuePrice.usualText. */
  function usualText(pr) {
    if (!pr) return null;
    if (pr.lo != null && pr.hi != null && pr.n - pr.free >= 2) return "Usually " + C.priceRange(pr.lo, pr.hi);
    if (pr.free >= 2 && pr.free * 2 >= pr.n) return "Usually free";
    return null;
  }
  var STOP2 = ["night", "nights", "live", "weekly", "with", "and", "the", "at", "show", "event", "club", "presents", "columbia", "como", "mizzou", "2026", "2027"];
  /** The venue's gallery, or pictures of similar past events elsewhere (same title words), as in VenueInfoStore.photos(for:). */
  function photosFor(e, limit) {
    limit = limit || 18;
    var own = allPhotos(info(e.venue)).filter(function (p) { return p.u !== e.imageUrl; });
    if (own.length >= 3) return { photos: own.slice(0, limit), similar: false };
    var stop = new Set(STOP2); if (S() && S().stop) S().stop.forEach(function (w) { stop.add(w); });
    var words = new Set(norm(e.title).split(" ").filter(function (w) { return w.length >= 4 && !stop.has(w) && !/^\d+$/.test(w); }));
    if (!words.size) return { photos: own, similar: false };
    var mine = key(e.venue), sim = [];
    Object.keys(venueInfo.venues).forEach(function (k) {
      if (k === mine) return;
      (venueInfo.venues[k].photos || []).forEach(function (p) {
        var n = 0; norm(p.t).split(" ").forEach(function (w) { if (words.has(w)) n++; });
        if (n > 0 && p.u !== e.imageUrl) sim.push([p, n]);
      });
    });
    sim.sort(function (a, b) { return a[1] !== b[1] ? b[1] - a[1] : (b[0].d > a[0].d ? 1 : -1); });
    var seen = new Set(), out = own.slice();
    for (var i = 0; i < sim.length && out.length < limit; i++) { var t = norm(sim[i][0].t); if (!seen.has(t)) { seen.add(t); out.push(sim[i][0]); } }
    return { photos: out, similar: !own.length && out.length > 0 };
  }
  var fmtShort = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric" });
  function photoDate(p) { var d = p.d ? new Date(p.d + "T12:00:00") : null; return d && !isNaN(d) ? fmtShort.format(d) : ""; }
  function credit(p) { return p.h ? "@" + p.h + " on Instagram" : (p.s || "Event listing"); }

  /** Instagram-style 3-column grid; a tap opens the photo with where it came from. */
  function gallery(title, photos, similar, handle) {
    var box = el("div", "glass card v2-gallery");
    if (!photos || !photos.length) return null;
    var head = el("div", "v2-ghead", ic2("photo") + "<b>" + esc(similar ? "Photos from similar events" : title) + "</b>");
    if (handle) {
      var a = el("a", "v2-handle glass capsule", "@" + esc(handle)); a.href = "https://www.instagram.com/" + encodeURIComponent(handle) + "/"; a.target = "_blank"; a.rel = "noopener";
      a.onclick = function () { C.track("click/gallery-instagram"); };
      head.appendChild(a);
    }
    box.appendChild(head);
    var grid = el("div", "v2-grid"), shown = photos.slice(0, 18);
    shown.forEach(function (p, i) {
      var b = el("button", "v2-tile"); b.type = "button"; b.setAttribute("aria-label", p.t || "Photo");
      var img = el("img"); img.loading = "lazy"; img.decoding = "async"; img.alt = ""; img.referrerPolicy = "no-referrer"; img.src = p.u;
      img.onload = function () { b.classList.add("ok"); };
      img.onerror = function () { b.remove(); if (!grid.children.length) box.remove(); };
      b.appendChild(img);
      b.onclick = function () { viewer(shown, i); };
      grid.appendChild(b);
    });
    box.appendChild(grid);
    box.appendChild(el("small", "v2-gnote", similar ? "From past events like this one at other places. Tap a photo to see where it came from."
      : "From past events here and the place's own posts. Tap a photo to see where it came from."));
    return box;
  }
  function viewer(list, i) {
    var v = el("div", "v2-viewer"); v.setAttribute("role", "dialog");
    function show() {
      var p = list[i];
      v.innerHTML = "";
      var x = el("button", "glass circle v2-x", ic2("close")); x.type = "button"; x.title = "Close"; x.onclick = close; v.appendChild(x);
      var img = el("img"); img.alt = p.t || ""; img.referrerPolicy = "no-referrer"; img.src = p.u; v.appendChild(img);
      if (list.length > 1) {
        var l = el("button", "glass circle v2-prev", ic2("chevL")); l.type = "button"; l.onclick = function (ev) { ev.stopPropagation(); i = (i - 1 + list.length) % list.length; show(); };
        var r = el("button", "glass circle v2-next", ic2("chevR")); r.type = "button"; r.onclick = function (ev) { ev.stopPropagation(); i = (i + 1) % list.length; show(); };
        v.appendChild(l); v.appendChild(r);
      }
      var cap = el("div", "v2-cap glass", "<b>" + esc(p.t || "") + "</b><small>" + esc(credit(p)) + (photoDate(p) ? " · " + esc(photoDate(p)) : "") + "</small>");
      if (p.l) { var a = el("a", "ylink small", ic("arrow") + (p.h ? "Open on Instagram" : "Open the listing")); a.href = p.l; a.target = "_blank"; a.rel = "noopener"; cap.appendChild(a); }
      v.appendChild(cap);
    }
    function close() { v.remove(); document.removeEventListener("keydown", keys); }
    function keys(ev) { if (ev.key === "Escape") close(); if (ev.key === "ArrowRight" && list.length > 1) { i = (i + 1) % list.length; show(); } if (ev.key === "ArrowLeft" && list.length > 1) { i = (i - 1 + list.length) % list.length; show(); } }
    v.addEventListener("click", function (ev) { if (ev.target === v) close(); });
    document.addEventListener("keydown", keys);
    show(); document.body.appendChild(v);
  }

  // ================================================================ places: matching, events, panel
  var AREAS = [
    ["Downtown (The District)", ["downtown", "district", "the district"], 38.9517, -92.3341],
    ["Mizzou campus", ["campus", "mizzou", "university", "mu"], 38.9404, -92.3277],
    ["North Village Arts District", ["north village", "arts district"], 38.9555, -92.3305],
    ["Broadway & 9th", ["broadway", "9th street", "ninth street"], 38.9516, -92.3280],
    ["Stephens College", ["stephens"], 38.9546, -92.3245],
    ["Columbia College", ["columbia college"], 38.9583, -92.3237],
    ["Forum / Nifong", ["forum", "nifong"], 38.9196, -92.3378],
    ["Columbia Mall / Stadium Blvd", ["mall", "columbia mall", "stadium"], 38.9606, -92.3769]
  ];
  function areaMatch(q) {
    var n = norm(q); if (n.length < 3) return [];
    return AREAS.filter(function (a) { return a[1].some(function (w) { return w.indexOf(n) === 0 || n.indexOf(w) >= 0; }) || norm(a[0]).indexOf(n) >= 0; })
      .map(function (a) { return { name: a[0], lat: a[2], lng: a[3], isArea: true }; });
  }
  function placeMatch(name) {
    var k = squash(key(name)); if (k.length < 4) return null;
    for (var i = 0; i < places.length; i++) {
      var pk = squash(key(places[i].name));
      if (pk === k || (k.length > 6 && pk.indexOf(k) >= 0) || (pk.length > 6 && k.indexOf(pk) >= 0)) return places[i];
    }
    return null;
  }
  function fromPlace(p) { return { name: p.name, lat: p.lat, lng: p.lng, address: p.address, place: p, isArea: false }; }
  /** Upcoming events at a target: within 60 m (450 m for an area) or with the same name. Same as PlaceTarget.events(in:). */
  function eventsAt(t, list) {
    var now = new Date(), radius = t.isArea ? 450 : 60, k = squash(key(t.place ? t.place.name : t.name));
    return (list || state.events).filter(function (e) {
      if (C.effectiveEnd(e) < now) return false;
      if (e.lat != null && e.lng != null && meters(e.lat, e.lng, t.lat, t.lng) <= radius) return true;
      if (t.isArea || k.length < 4) return false;
      var v = squash(key(e.venue));
      return v && (v === k || (v.length > 6 && k.indexOf(v) >= 0) || (k.length > 6 && v.indexOf(k) >= 0));
    }).sort(function (a, b) { return a._start - b._start; });
  }
  function pillLink(icon, label, href, track) {
    var a = el("a", "glass capsule label v2-pl", icon + "<span>" + esc(label) + "</span>"); a.href = href; a.target = "_blank"; a.rel = "noopener";
    if (track) a.onclick = function () { C.track(track); };
    return a;
  }
  /** One place: what's on there now and later, its photos, its usual cover, and how to get there. Uses the venue sheet. */
  function openPlace(t, fly) {
    var map = C.getMap();
    if (fly !== false && map) map.flyTo({ center: [t.lng, t.lat], zoom: t.isArea ? 15 : 16.4, pitch: 45, duration: 900 });
    var p = t.place, inf = t.isArea ? null : info(p ? p.name : t.name), evs = eventsAt(t), now = new Date();
    $("sheet-title").textContent = t.name;
    var rows = $("sheet-rows"); rows.innerHTML = "";
    var top = el("div", "v2-placehead");
    var meta = [];
    if (p) meta.push(esc(group(p).label));
    if (p && p.rank && p.rank <= 60) meta.push('<span class="v2-rank">' + ic2("fire") + "#" + p.rank + " liveliest</span>");
    if (t.isArea) meta.push("Area");
    top.innerHTML = (meta.length ? '<div class="v2-meta">' + meta.join(" ") + "</div>" : "") +
      "<b>" + (evs.length ? evs.length + (evs.length === 1 ? " event coming up" : " events coming up") : "Nothing listed here yet") + "</b>" +
      ((t.address || (p && p.address)) ? "<small>" + esc(t.address || p.address) + "</small>" : "") +
      (p && p.blurb ? "<p>" + esc(p.blurb) + "</p>" : "") +
      (inf && usualText(inf.price) ? '<div class="v2-usual">' + ic("tag") + esc(usualText(inf.price)) + "</div>" : "");
    var btns = el("div", "v2-btns");
    var d = pillLink(ic("car"), "Directions", "https://maps.apple.com/?daddr=" + t.lat + "," + t.lng + "&q=" + encodeURIComponent(t.name), "click/place-directions");
    d.classList.add("y"); btns.appendChild(d);
    if (p && p.website) btns.appendChild(pillLink(ic("arrow"), "Website", p.website, "click/place-website"));
    if (p && p.phone) { var ph = el("a", "glass capsule label v2-pl", ic("phone") + "<span>Call</span>"); ph.href = "tel:" + String(p.phone).replace(/[^\d+]/g, ""); btns.appendChild(ph); }
    var handle = (inf && inf.instagram) || (p && p.instagram);
    if (handle) btns.appendChild(pillLink(ic2("insta"), "Instagram", "https://www.instagram.com/" + encodeURIComponent(handle) + "/", "click/place-instagram"));
    top.appendChild(btns);
    rows.appendChild(top);
    var g = inf ? gallery("Photos from " + (inf.name || t.name), allPhotos(inf), false, inf.instagram) : null;
    if (g) rows.appendChild(g);
    var last = null;
    evs.slice(0, 80).forEach(function (e) {
      var dd = C.startOfDay(e._start).getTime();
      if (dd !== last) { last = dd; rows.appendChild(el("div", "rowh", C.dayHeader(e._start))); }
      rows.appendChild(C.row(e, now));
    });
    $("sheet").hidden = false;
    C.track("place/" + key(t.name).replace(/ /g, "-"));
  }

  // ================================================================ hooks called by app.js
  /** Event detail: usual price at the venue and the photo grid, right after the facts card. */
  function detail(e, body, facts) {
    var go = function () {
      var inf = info(e.venue);
      var u = inf && usualText(inf.price);
      if (u && !facts.querySelector(".v2-usualfact")) facts.appendChild(el("div", "v2-usualfact", ic("tag") + "<span>" + esc(u) + " at " + esc(e.venue) + ", going by past events</span>"));
      if (body.querySelector(".v2-gallery")) return;
      var ph = photosFor(e);
      var g = gallery("Photos from " + (e.venue || "this place"), ph.photos, ph.similar, ph.similar ? null : inf && inf.instagram);
      // Before the description, like the iPhone app (the rest of the panel is built after this hook returns).
      if (g) body.insertBefore(g, body.querySelector(".desc, .good, .src") || null);
    };
    var later = function () { setTimeout(function () { if (body.isConnected) go(); }, 0); };
    if (loaded.info) later(); else loadInfo().then(later);
  }
  /** Venue sheet from a map pin: rank, usual price and the photo grid. */
  function sheet(h, rows, head) {
    var name = h.place; if (!name) return;
    var go = function () {
      var p = placeMatch(name), inf = info(name), small = head.querySelector("div");
      if (p && p.rank && p.rank <= 60 && small) small.insertAdjacentHTML("afterbegin", '<span class="v2-rank">' + ic2("fire") + "#" + p.rank + " liveliest</span>");
      var u = inf && usualText(inf.price);
      if (u && small) small.insertAdjacentHTML("beforeend", "<small>" + ic("tag") + " " + esc(u) + "</small>");
      var g = inf ? gallery("Photos from " + (inf.name || name), allPhotos(inf), false, inf.instagram) : null;
      if (g) head.parentNode.insertBefore(g, head.nextSibling);
    };
    Promise.all([loaded.info ? 0 : loadInfo(), loaded.places ? 0 : loadPlaces()]).then(go);
  }

  // ================================================================ "All places" layer
  var placesOn = C.store.load("map.places", true), placeMarkers = [];
  function placesChip() {
    var b = el("button", "chip glass v2-allplaces" + (placesOn ? " on" : ""), '<span class="dot">' + ic2("store") + "</span>All places");
    b.type = "button"; b.style.setProperty("--c", "#8e8e93"); b.title = "Show bars, restaurants and hangouts, even with no events listed";
    b.onclick = function () { placesOn = !placesOn; C.store.save("map.places", placesOn); if (placesOn) C.track("click/all-places"); C.renderControls(); drawPlaces(); };
    return b;
  }
  function drawPlaces() {
    var map = C.getMap(); if (!map) return;
    placeMarkers.forEach(function (m) { m.remove(); }); placeMarkers = [];
    if (!placesOn || !places.length) return;
    places.forEach(function (p) {
      var g = group(p);
      var w = el("button", "v2-place" + (p.popular ? " pop" : ""), '<span class="d">' + ic(g.icon) + "</span><span class=\"n\">" + esc(p.name) + "</span>");
      w.type = "button"; w.style.setProperty("--c", g.color); w.title = p.name + (p.rank ? " · #" + p.rank + " liveliest" : "");
      w.onclick = function (ev) { ev.stopPropagation(); openPlace(fromPlace(p), false); };
      placeMarkers.push(new maplibregl.Marker({ element: w, anchor: "center" }).setLngLat([p.lng, p.lat]).addTo(map));
    });
    zoomPlaces();
    C.renderMarkers();   // event pins go back on top
  }
  function zoomPlaces() {
    var map = C.getMap(); if (!map) return;
    var z = map.getZoom(), box = map.getContainer();
    box.classList.toggle("v2-z14", z >= 14); box.classList.toggle("v2-z15", z >= 15); box.classList.toggle("v2-z16", z >= 16.6);
  }

  // ================================================================ map top: search pill, mic, banner, note
  function topRow() {
    var top = document.querySelector("#screen-map .map-top"); if (!top || $("v2-top")) return;
    var row = el("div", "v2-top"); row.id = "v2-top";
    var s = el("button", "glass capsule v2-search", ic("search") + "<span>Search a place or area</span>"); s.type = "button"; s.onclick = openSearch;
    var m = el("button", "v2-mic", ic2("mic")); m.type = "button"; m.title = "Ask by voice"; m.setAttribute("aria-label", "Ask by voice"); m.onclick = openVoice;
    row.appendChild(s); row.appendChild(m);
    top.insertBefore(row, top.firstChild);
    var banner = el("div", "glass capsule v2-banner"); banner.id = "v2-banner"; banner.hidden = true;
    var note = el("div", "glass capsule v2-note"); note.id = "v2-note"; note.hidden = true;
    var count = $("count"); count.parentNode.insertBefore(banner, count.nextSibling); banner.parentNode.insertBefore(note, banner.nextSibling);
  }
  var noteT;
  function setNote(msg) {
    var n = $("v2-note"); if (!n) return;
    clearTimeout(noteT);
    if (!msg) { n.hidden = true; return; }
    n.textContent = msg; n.hidden = false;
    noteT = setTimeout(function () { n.hidden = true; }, 9000);
  }
  function setOverride(label, events, fromVoice) {
    state.override = label ? { label: label, events: events } : null;
    var b = $("v2-banner"), c = $("count");
    if (label) {
      b.innerHTML = (fromVoice ? ic2("mic") : ic("sparkles")) + "<span>" + esc(label) + "</span><b>" + events.length + "</b>";
      var x = el("button", "v2-bx", ic2("close")); x.type = "button"; x.title = "Show everything again"; x.onclick = function () { setOverride(null); setNote(null); };
      b.appendChild(x); b.hidden = false;
    } else b.hidden = true;
    C.recompute();
  }
  function frame(list) {
    var map = C.getMap(); if (!map) return;
    var pts = list.filter(function (e) { return e.lat != null && e.lng != null; });
    if (!pts.length) return;
    var b = new maplibregl.LngLatBounds();
    pts.forEach(function (e) { b.extend([e.lng, e.lat]); });
    map.fitBounds(b, { padding: { top: 230, bottom: 230, left: 50, right: 50 }, maxZoom: 15.6, duration: 900 });
  }
  function overrideList() {
    var list = state.override.events.filter(function (e) { return C.effectiveEnd(e) >= new Date(); });
    $("sheet-title").textContent = state.override.label + " · " + list.length;
    var rows = $("sheet-rows"); rows.innerHTML = ""; var last = null, now = new Date();
    list.forEach(function (e) { var d = C.startOfDay(e._start).getTime(); if (d !== last) { last = d; rows.appendChild(el("div", "rowh", C.dayHeader(e._start))); } rows.appendChild(C.row(e, now)); });
    $("sheet").hidden = false;
  }

  // ================================================================ place search
  function panel(cls, build) {
    closePanels();
    var p = el("div", "v2-panel " + cls); p.setAttribute("role", "dialog");
    var card = el("div", "v2-pcard glass");
    p.appendChild(card);
    p.addEventListener("click", function (ev) { if (ev.target === p) closePanels(); });
    build(card);
    document.body.appendChild(p);
    return p;
  }
  function closePanels() { document.querySelectorAll(".v2-panel").forEach(function (p) { if (p._stop) p._stop(); p.remove(); }); }
  function openSearch() {
    C.track("click/place-search");
    panel("v2-searchp", function (card) {
      var bar = el("div", "v2-sbar");
      var box = el("div", "glass capsule search", ic("search"));
      var inp = el("input"); inp.type = "search"; inp.placeholder = "Search a place, street or area"; inp.autocomplete = "off"; inp.enterKeyHint = "search";
      box.appendChild(inp);
      var x = el("button", "glass circle", ic2("close")); x.type = "button"; x.title = "Close"; x.onclick = closePanels;
      bar.appendChild(box); bar.appendChild(x); card.appendChild(bar);
      var res = el("div", "v2-results"); card.appendChild(res);
      var osm = [];
      function sec(title, items) {
        if (!items.length) return;
        res.appendChild(el("div", "v2-sec", esc(title)));
        var list = el("div", "glass card v2-list");
        items.forEach(function (it) { list.appendChild(it); });
        res.appendChild(list);
      }
      function item(title, sub, iconHtml, color, rank, go) {
        var b = el("button", "v2-item", '<span class="v2-ico" style="--c:' + color + '">' + iconHtml + "</span><span class=\"t\"><b>" + esc(title) + "</b>" + (sub ? "<small>" + esc(sub) + "</small>" : "") + "</span>" +
          (rank ? '<span class="v2-rank">' + ic2("fire") + "#" + rank + "</span>" : ""));
        b.type = "button"; b.onclick = function () { closePanels(); go(); };
        return b;
      }
      function placeItem(p) {
        var g = group(p), up = p.upcoming ? " · " + p.upcoming + (p.upcoming === 1 ? " event coming up" : " events coming up") : "";
        return item(p.name, (p.kind || g.label) + up, ic(g.icon), g.color, p.rank && p.rank <= 60 ? p.rank : null, function () { openPlace(fromPlace(p)); });
      }
      function draw() {
        res.innerHTML = "";
        var q = norm(inp.value), sq = squash(q);
        if (!q) {
          sec("Liveliest places in Columbia", places.filter(function (p) { return p.popular; }).slice(0, 20).map(placeItem));
          res.appendChild(el("p", "v2-hint", "Try a bar, a street, a park or “downtown”. Ranked by how lively each place is: events we've seen there, events coming up, its Instagram, and whether it's near downtown or campus. Place data © OpenStreetMap contributors."));
          return;
        }
        sec("Areas", areaMatch(q).map(function (a) { return item(a.name, "Area of town", ic("pin"), "var(--gold)", null, function () { openPlace(a); }); }));
        var words = q.split(" ");
        var ours = places.filter(function (p) {
          if (sq.length >= 3 && squash(norm(p.name)).indexOf(sq) >= 0) return true;
          var hay = norm(p.name + " " + (p.kind || "") + " " + group(p).label + " " + (p.address || ""));
          return words.every(function (w) { return hay.indexOf(w) >= 0; });
        }).sort(function (a, b) {
          var pa = squash(norm(a.name)).indexOf(sq) === 0, pb = squash(norm(b.name)).indexOf(sq) === 0;
          if (pa !== pb) return pa ? -1 : 1;
          return (b.score || 0) - (a.score || 0);
        }).slice(0, 25);
        sec("Places", ours.map(placeItem));
        var seen = new Set(ours.map(function (p) { return key(p.name); })), vs = [];
        state.events.some(function (e) {
          if (!e.venue || e.lat == null) return false;
          var nv = norm(e.venue), k = key(e.venue);
          if ((nv.indexOf(q) >= 0 || squash(nv).indexOf(sq) >= 0) && !seen.has(k)) {
            seen.add(k);
            vs.push(item(e.venue, e.address || "", ic("pin"), "var(--community)", null, function () { openPlace({ name: e.venue, lat: e.lat, lng: e.lng, address: e.address }); }));
          }
          return vs.length >= 8;
        });
        sec("Event venues", vs);
        if (osm.length) sec("OpenStreetMap", osm);
        else {
          var more = el("button", "v2-more", ic("search") + "Search the map for “" + esc(inp.value.trim()) + "”"); more.type = "button";
          more.onclick = function () { nominatim(inp.value.trim()); };
          res.appendChild(more);
        }
      }
      // OpenStreetMap's Nominatim, one request per search (no search-as-you-type, per its usage policy), Columbia only.
      function nominatim(q) {
        if (!q) return;
        var url = "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&bounded=1&viewbox=-92.48,39.05,-92.20,38.85&q=" + encodeURIComponent(q);
        fetch(url, { headers: { "Accept": "application/json" } }).then(function (r) { return r.json(); }).then(function (list) {
          osm = (list || []).map(function (m) {
            var name = m.name || String(m.display_name).split(",")[0];
            var addr = String(m.display_name).split(",").slice(1, 3).join(",").trim();
            var area = !m.name && /road|residential|suburb|neighbourhood/.test(m.type || "");
            return item(name, addr, ic("pin"), "var(--muted)", null, function () { openPlace({ name: name, lat: +m.lat, lng: +m.lon, address: addr, isArea: area }); });
          });
          if (!osm.length) osm = [el("div", "v2-hint", "Nothing found on the map for that.")];
          draw();
        }).catch(function () { C.toast("Map search is busy. Try again in a moment."); });
      }
      var t; inp.addEventListener("input", function () { osm = []; clearTimeout(t); t = setTimeout(draw, 80); });
      inp.addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); var first = res.querySelector(".v2-item"); if (first && !osm.length && norm(inp.value).length >= 3 && res.querySelectorAll(".v2-item").length) first.click(); else nominatim(inp.value.trim()); } if (ev.key === "Escape") closePanels(); });
      Promise.all([loaded.places ? 0 : loadPlaces()]).then(draw);
      setTimeout(function () { inp.focus(); }, 50);
    });
  }

  // ================================================================ voice: parser (port of VoiceCommand.swift)
  var FILLERS = new Set(("show me find search for what whats what's is are there any anything some something events event happening going on the a an please can could you i want to see " +
    "do things thing stuff hey ok okay list get give tell about where wheres which places place spots spot good best fun cool lets let us we my of in at near " +
    "around and or with that this these those it be will would like go out how plans plan today tonight now right currently open take bring up all every everything " +
    "nearby close by area local here happen happens on. has have got looking look options ideas idea suggest recommend who when time times date dates next upcoming " +
    "soon later evening night tomorrow weekend week live currently moment free food dogs dog parties party music concert concerts kids family").split(" "));
  var CATEGORY_WORDS = [
    [["party", "parties", "partying", "club", "clubs", "clubbing", "rave", "raves", "dj", "djs", "dance party", "turn up", "rager"], ["party", "nightlife"]],
    [["bar", "bars", "drinks", "drinking", "nightlife", "happy hour", "pub", "pubs", "brewery", "breweries", "night out", "going out"], ["nightlife"]],
    [["music", "concert", "concerts", "live music", "band", "bands", "gig", "gigs", "show music", "jazz", "rock", "country", "hip hop"], ["music"]],
    [["food", "eat", "eating", "dinner", "lunch", "brunch", "breakfast", "restaurant", "restaurants", "tasting", "food truck"], ["food"]],
    [["art", "arts", "theater", "theatre", "museum", "museums", "comedy", "film", "films", "movie", "movies", "gallery", "play", "plays", "dance", "ballet", "opera"], ["arts"]],
    [["sports", "sport", "game", "games", "football", "basketball", "baseball", "soccer", "volleyball", "wrestling", "run", "race", "5k"], ["sports"]],
    [["family", "kids", "kid", "children", "child", "toddler", "toddlers", "family friendly"], ["family"]],
    [["campus", "students", "student", "university", "college", "mizzou events"], ["campus"]],
    [["church", "temple", "worship", "religious", "mosque", "prayer", "faith", "service", "services", "mass", "bible"], ["religious"]],
    [["community", "volunteer", "volunteering", "meetup", "meetups", "club meeting", "workshop", "workshops", "class", "classes"], ["community"]]
  ];
  var KEEP_AS_QUERY = ["jazz", "rock", "country", "hip hop", "comedy", "trivia", "karaoke", "bingo", "yoga", "drag", "open mic", "poetry", "film", "movie", "movies",
    "ballet", "opera", "football", "basketball", "baseball", "soccer", "volleyball", "wrestling", "brunch", "tasting", "workshop", "workshops", "5k", "race", "christmas",
    "holiday", "diwali", "eid", "halloween", "thanksgiving", "market", "farmers market", "trivia night", "game night", "board games", "bowling", "art walk",
    "first friday", "dance", "salsa", "hindu", "temple", "church", "mosque"];
  var KEEP_SET = new Set(KEEP_AS_QUERY);
  function byLenDesc(a, b) { return b.length - a.length; }

  function parse(raw, placeNames) {
    var c = { nav: null, clear: false, darkMode: null, window: null, day: null, live: false, nearMe: false, radius: 1600, place: null,
      categories: new Set(), freeFood: false, dogs: false, freeOnly: false, audience: null, query: "", heard: String(raw || "").trim() };
    var t = " " + norm(String(raw || "").replace(/’/g, "'")) + " ";
    function has(p) { return t.indexOf(" " + p + " ") >= 0; }
    function eat(p) { if (!has(p)) return false; t = t.split(" " + p + " ").join(" "); return true; }
    function eatAny(ps) { var any = false; ps.forEach(function (p) { if (eat(p)) any = true; }); return any; }
    function allFill(s) { return s.split(" ").filter(Boolean).every(function (w) { return FILLERS.has(w); }); }

    if (eatAny(["dark mode", "night mode", "turn on dark", "switch to dark"])) { c.darkMode = true; return c; }
    if (eatAny(["light mode", "day mode", "turn on light", "switch to light"])) { c.darkMode = false; return c; }
    if (eatAny(["clear", "reset", "show everything", "show all events", "cancel", "start over", "clear filters", "remove filters"]) && allFill(t)) { c.clear = true; return c; }
    var navs = [[["saved events", "my saved", "my favorites", "favorites", "saved"], "saved"], [["my profile", "profile", "settings", "my account"], "profile"],
      [["places tab", "open places", "all places", "browse places"], "places"], [["upcoming tab", "open upcoming", "event list", "list view"], "upcoming"]];
    for (var i = 0; i < navs.length; i++) {
      if (navs[i][0].some(has)) {
        var open = has("open") || has("go to") || has("show") || has("take me to") || t.split(" ").filter(Boolean).length <= 3;
        if (open && !has("near") && !has("tonight")) { c.nav = navs[i][1]; return c; }
      }
    }
    if (eatAny(["right now", "happening now", "going on now", "at the moment", "currently", "live now", "open now", "this minute", "as we speak"])) { c.live = true; c.window = "now"; }
    if (!c.live && has("live") && !has("live music") && !has("live band") && !has("live bands") && !has("live show")) { eatAny(["happening live", "going on live", "live"]); c.live = true; c.window = "now"; }
    if (eatAny(["tonight", "today", "this evening", "this afternoon", "this morning", "later today"])) c.window = c.window || "today";
    if (eatAny(["tomorrow", "tomorrow night", "tomorrow evening"])) { c.day = "tomorrow"; c.window = "week"; }
    if (eatAny(["this weekend", "weekend", "saturday", "sunday", "friday night", "on the weekend"])) c.window = c.window || "weekend";
    if (eatAny(["this week", "next few days", "next 7 days", "next seven days", "coming days", "soon", "upcoming", "coming up"])) c.window = c.window || "week";
    if (eatAny(["anytime", "any time", "all upcoming", "ever"])) c.window = "all";

    if (eatAny(["walking distance", "walkable", "within walking"])) { c.nearMe = true; c.radius = 1000; }
    if (eatAny(["near me", "nearby", "around me", "close to me", "close by", "closeby", "in my area", "around here", "near here", "my area", "my location",
      "where i am", "near my location", "close", "my neighborhood"])) c.nearMe = true;

    if (eatAny(["free food", "free pizza", "free snacks", "free lunch", "free dinner", "free meal", "free meals"])) c.freeFood = true;
    if (eatAny(["dog", "dogs", "puppy", "puppies", "dog friendly", "pet", "pets", "adoption"])) c.dogs = true;
    if (eatAny(["for free", "free events", "free stuff", "free things", "no cover", "free entry", "free"])) c.freeOnly = true;
    if (eatAny(["for singles", "singles"])) c.audience = "singles";
    if (eatAny(["for couples", "date night", "date ideas", "romantic", "couples"])) c.audience = "couples";
    if (eatAny(["with friends", "for groups", "group"])) c.audience = "groups";

    var names = (placeNames || []).slice().sort(byLenDesc);
    for (var j = 0; j < names.length; j++) {
      var nm = names[j];
      if (nm.length >= 4 && has(nm)) {
        c.place = nm; eat(nm);
        t = t.replace(/ (at|in|on|near|around|inside|by|over at|from)( the)? +$/, " ");
        t = t.replace(/ (at|in|on|near|around|inside|by|from)( the)? (?=\w)/g, " ");
        break;
      }
    }
    if (!c.place) {
      var m = / (?:at|in|on|near|around|inside|by|over at|from) (?!me |my |here |the moment |night )(.+?) $/.exec(t);
      if (m) {
        var p = m[1].trim(), stripped = true;
        while (stripped) {
          stripped = false;
          ["the ", "at ", "in ", "on ", "near ", "around ", "by ", "over "].forEach(function (lead) { if (p.indexOf(lead) === 0) { p = p.slice(lead.length); stripped = true; } });
        }
        if (["columbia", "town", "como", "columbia mo", "columbia missouri", "the city", "city"].indexOf(p) < 0 && p && !allFill(p)) {
          c.place = p;
          var gStart = m.index + m[0].length - 1 - m[1].length;
          t = t.slice(0, gStart) + " ";
          t = t.replace(/ (at|in|on|near|around|inside|by|over at|from) $/, " ");
        }
      }
    }
    var query = [];
    KEEP_AS_QUERY.slice().sort(byLenDesc).forEach(function (q) { if (has(q)) { query.push(q); eat(q); } });
    CATEGORY_WORDS.forEach(function (cw) { cw[0].slice().sort(byLenDesc).forEach(function (w) { if (eat(w)) cw[1].forEach(function (k) { c.categories.add(k); }); }); });
    if (query.length && c.categories.size === 1 && ["sports", "arts", "music", "religious"].indexOf(Array.from(c.categories)[0]) >= 0) c.categories = new Set();
    if (c.freeFood) c.categories.delete("food");
    var left = t.split(" ").filter(function (w) { return w && !FILLERS.has(w) && w.length >= 3 && !/^\d+$/.test(w); });
    query = query.concat(left);
    c.query = query.join(" ");
    if (!c.place && !c.categories.size && !c.freeFood && !c.dogs && c.query.split(" ").filter(Boolean).length >= 1 &&
        !KEEP_SET.has(c.query) && left.length === query.length && left.length <= 4) { c.place = c.query; c.query = ""; }
    return c;
  }
  function isEmpty(c) {
    return !c.nav && !c.clear && c.darkMode == null && !c.window && !c.day && !c.live && !c.nearMe && !c.place && !c.categories.size &&
      !c.freeFood && !c.dogs && !c.freeOnly && !c.audience && !c.query;
  }
  function label(c) {
    var parts = [];
    if (c.freeFood) parts.push("Free food");
    if (c.dogs) parts.push("Dog events");
    if (c.categories.size && !c.freeFood) {
      var main = c.categories.has("party") ? ["party"] : Array.from(c.categories).sort();
      parts.push(main.map(function (k) { return C.CATS[k].label; }).join(" & "));
    }
    if (c.query) parts.push(titleCase(c.query));
    if (c.freeOnly) parts.push("free");
    if (!parts.length) parts.push("Events");
    if (c.place) parts.push("at " + titleCase(c.place));
    if (c.nearMe) parts.push("near you");
    if (c.live) parts.push("now");
    else if (c.day === "tomorrow") parts.push("tomorrow");
    else if (c.window) parts.push({ today: "today", weekend: "this weekend", week: "this week", now: "now", all: "" }[c.window] || "");
    return parts.filter(Boolean).join(" · ");
  }
  window.CoMoVoiceParse = parse;   // for tests in the console
  window.CoMoVoiceLabel = label;

  // ================================================================ voice: carrying out a request (port of MapScreen.run)
  var GENERIC = new Set(["online", "tbd", "columbia", "downtown", "campus", "home", "park", "church", "library"]);
  function placeNames() {
    var s = new Set();
    places.forEach(function (p) { s.add(key(p.name)); });
    state.events.forEach(function (e) { if (e.venue && e.lat != null) s.add(key(e.venue)); });
    return Array.from(s).filter(function (n) { return n.length >= 5 && !GENERIC.has(n) && n.split(" ").length <= 5; });
  }
  function resolvePlace(p) {
    var a = areaMatch(p)[0]; if (a) return a;
    var pl = placeMatch(p); if (pl) return fromPlace(pl);
    var k = squash(key(p));
    if (k.length >= 4) {
      var e = state.events.find(function (e) { var v = squash(key(e.venue)); return e.lat != null && v && (v === k || (k.length > 5 && v.indexOf(k) >= 0)); });
      if (e) return { name: e.venue || p, lat: e.lat, lng: e.lng, address: e.address };
    }
    if (S() && S().wordSim) {
      var f = places.find(function (x) { return S().wordSim(k, squash(key(x.name))) > 0; });
      if (f) return fromPlace(f);
    }
    return null;
  }
  function locate() {
    return new Promise(function (resolve) {
      if (!navigator.geolocation) return resolve(null);
      navigator.geolocation.getCurrentPosition(function (pos) { resolve([pos.coords.latitude, pos.coords.longitude]); }, function () { resolve(null); },
        { enableHighAccuracy: false, timeout: 6000, maximumAge: 300000 });
    });
  }
  function run(text, fromVoice) {
    C.track(fromVoice ? "click/voice" : "click/voice-typed");
    setNote(null);
    var c = parse(text, placeNames());
    if (c.darkMode != null) { var th = c.darkMode ? "dark" : "light"; try { localStorage.setItem("theme", th); } catch (e) {} C.applyTheme(th); return; }
    if (c.clear) { state.categories.clear(); state.freeFood = false; state.dogs = false; state.audience = ""; C.renderControls(); setOverride(null); return; }
    if (c.nav) { C.showTab(c.nav); return; }
    if (isEmpty(c)) { setNote("Didn't catch that. Try “parties near me” or “what's at Dive Bar tonight”."); return; }
    var target = c.place ? resolvePlace(c.place) : null;
    var onlyPlace = !c.categories.size && !c.query && !c.freeFood && !c.dogs && !c.freeOnly && !c.nearMe && !c.window && !c.live && !c.day && !c.audience;
    if (target && onlyPlace) { C.showTab("map"); openPlace(target); return; }
    if (c.place && !target) { c.query = (c.query + " " + c.place).trim(); c.place = null; }
    var go = function (me) { show(c, target, text, fromVoice, me); };
    if (c.nearMe) locate().then(go); else go(null);
  }
  function show(c, target, text, fromVoice, me) {
    var now = new Date(), tomorrow = new Date(C.startOfDay(now).getTime() + 864e5), after = new Date(tomorrow.getTime() + 864e5);
    var here = me || CENTER;
    function matches(c) {
      var list = state.events.filter(function (e) { return C.effectiveEnd(e) >= now; });
      if (c.live) list = list.filter(function (e) { return e._start <= now; });
      else if (c.day === "tomorrow") list = list.filter(function (e) { return e._start >= tomorrow && e._start < after; });
      else list = list.filter(function (e) { return C.inWindow(e, c.window || "week", now); });
      if (c.categories.size) list = list.filter(function (e) { return C.kinds(e).some(function (k) { return c.categories.has(k); }); });
      if (c.freeFood) list = list.filter(C.isFreeFood);
      if (c.dogs) list = list.filter(C.isDog);
      if (c.freeOnly) list = list.filter(function (e) { return e.priceMax === 0 || String(e.price || "").toLowerCase() === "free"; });
      if (c.audience) list = list.filter(function (e) { return (e.audience || []).indexOf(c.audience) >= 0; });
      if (c.nearMe) list = list.filter(function (e) { return e.lat != null && meters(e.lat, e.lng, here[0], here[1]) <= c.radius; });
      if (target) list = eventsAt(target, list);
      if (c.query && S() && S().ready) list = S().search(c.query, list, now, function () { return 0; }).map(function (x) { return x.e; });
      else if (c.query) { var q = norm(c.query); list = list.filter(function (e) { return norm(e.title + " " + (e.venue || "")).indexOf(q) >= 0; }); }
      else list = C.rankWithinDays(list);
      return list;
    }
    var used = Object.assign({}, c, { categories: new Set(c.categories) }), list = matches(c), extra = null;
    if (c.nearMe && !me) extra = "Location is off, so this is near downtown.";
    if (!list.length && c.live) { used.live = false; used.window = "today"; list = matches(used); if (list.length) extra = "Nothing on right this minute. Here's the rest of today."; }
    if (!list.length && c.nearMe) { used.nearMe = false; list = matches(used); if (list.length) extra = "Nothing close by. Here's all of Columbia."; }
    var lab = label(used);
    if (target) lab = lab.replace("at " + titleCase(c.place || ""), "at " + target.name);
    if (!list.length) { setNote("No events found for “" + text + "”. Try another time or place."); return; }
    C.showTab("map");
    setNote(extra);
    setOverride(lab, list, fromVoice);
    var map = C.getMap();
    if (target && map) map.flyTo({ center: [target.lng, target.lat], zoom: target.isArea ? 14.8 : 16, pitch: 45, duration: 900 });
    else if (used.nearMe && me && map) {
      var d = used.radius / 111000;
      map.fitBounds([[me[1] - d * 1.3, me[0] - d], [me[1] + d * 1.3, me[0] + d]], { padding: 60, duration: 900 });
    } else frame(list);
  }

  // ================================================================ voice: the sheet
  var EXAMPLES = ["Parties near me right now", "What's at Dive Bar tonight", "Live music this weekend", "Free food on campus today", "Trivia tomorrow",
    "Dog events this weekend", "Something fun downtown tonight", "Family events near me"];
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  function openVoice() {
    C.track("click/mic");
    var p = panel("v2-voicep", function (card) {
      card.innerHTML = '<div class="grabber"></div><h2 class="v2-vt"></h2><p class="v2-vs"></p>';
      var mic = el("button", "v2-bigmic", '<span class="ring"></span><span class="core">' + ic2("mic") + "</span>"); mic.type = "button";
      card.appendChild(mic);
      var typeRow = el("div", "v2-type");
      var tbtn = el("button", "v2-typebtn", ic2("keyboard") + "Type instead"); tbtn.type = "button";
      var form = el("form", "glass capsule v2-tform"); form.hidden = true;
      var inp = el("input"); inp.placeholder = "Type what you're looking for"; inp.enterKeyHint = "search"; form.appendChild(inp);
      var go = el("button", "", "Go"); go.type = "submit"; form.appendChild(go);
      typeRow.appendChild(tbtn); typeRow.appendChild(form); card.appendChild(typeRow);
      card.appendChild(el("div", "v2-sec", "Try saying"));
      var ex = el("div", "v2-examples");
      EXAMPLES.forEach(function (x) { var b = el("button", "glass capsule", esc(x)); b.type = "button"; b.onclick = function () { finish(x, false); }; ex.appendChild(b); });
      card.appendChild(ex);
      card.appendChild(el("small", "v2-vpriv", "Your browser turns your words into text (Chrome and Edge use Google's service, Safari uses Apple's). Only the text is used, here in the page. Nothing is recorded or kept by us."));
      var vt = card.querySelector(".v2-vt"), vs = card.querySelector(".v2-vs"), rec = null, heard = "", done = false;
      function set(title, sub, listening) { vt.textContent = title; vs.textContent = sub; vs.classList.toggle("said", !!heard && listening !== null); mic.classList.toggle("on", !!listening); mic.title = listening ? "Stop listening" : "Start listening"; }
      function finish(text, voice) { if (done) return; done = true; stop(); closePanels(); C.playSound && C.playSound("tap"); run(text, voice); }
      function stop() { if (rec) { try { rec.onend = null; rec.abort(); } catch (e) {} rec = null; } mic.classList.remove("on"); }
      function start() {
        if (!SR) { set("Type what you're looking for", "Voice needs Chrome, Edge or Safari. You can type the same thing here.", false); showType(); return; }
        heard = ""; stop();
        rec = new SR(); rec.lang = "en-US"; rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
        rec.onresult = function (ev) {
          var txt = ""; for (var i = 0; i < ev.results.length; i++) txt += ev.results[i][0].transcript;
          heard = txt.trim(); vs.textContent = "“" + heard + "”"; vs.classList.add("said");
          if (ev.results[ev.results.length - 1].isFinal && heard) finish(heard, true);
        };
        rec.onerror = function (ev) {
          if (ev.error === "not-allowed" || ev.error === "service-not-allowed") set("Voice is off", "Allow the microphone for comoevent.com in your browser to search by voice, or type instead.", false);
          else if (ev.error === "no-speech") set("Didn't catch that", "I didn't hear anything. Tap the mic and try again, or type instead.", false);
          else set("Didn't catch that", "Voice search isn't available right now. Type instead.", false);
          rec = null;
        };
        rec.onend = function () { if (done) return; if (heard) finish(heard, true); else if (rec) { set("Didn't catch that", "I didn't catch that. Tap the mic and try again, or type instead.", false); rec = null; } };
        try { rec.start(); set("Listening…", "Ask for events near you, at a place, or by kind and time.", true); }
        catch (e) { set("Couldn't listen", "Voice search isn't available right now. Type instead.", false); }
      }
      function showType() { tbtn.hidden = true; form.hidden = false; setTimeout(function () { inp.focus(); }, 30); }
      mic.onclick = function () { if (rec) { if (heard) finish(heard, true); else stop(); set("Tap the mic and ask", "Ask for events near you, at a place, or by kind and time.", false); } else start(); };
      tbtn.onclick = function () { stop(); set("What are you looking for?", "Ask for events near you, at a place, or by kind and time.", false); showType(); };
      form.onsubmit = function (ev) { ev.preventDefault(); var v = inp.value.trim(); if (v) finish(v, false); };
      set("Tap the mic and ask", "Ask for events near you, at a place, or by kind and time.", false);
      card._start = start; card._stop = stop;
    });
    p._stop = function () { var c = p.querySelector(".v2-pcard"); if (c && c._stop) c._stop(); };
    // Browsers only allow the microphone after a tap; this click counts, so start right away.
    var card = p.querySelector(".v2-pcard"); if (card && card._start) card._start();
  }

  // ================================================================ festive looks (port of Festival.swift)
  var DIWALI = { 2025: [10, 20], 2026: [11, 8], 2027: [10, 29], 2028: [10, 17], 2029: [11, 5], 2030: [10, 26], 2031: [11, 14], 2032: [11, 2] };
  var FEST = {
    christmas: { name: "Christmas", greeting: "Merry Christmas, Columbia!", emoji: "🎄", query: "christmas holiday lights santa", wash: ["217,26,38", "13,140,64"], flyer: "🦌🦌🛷🎅",
      bubbles: ["Ho ho ho!", "Merry Christmas!", "Gifts for everyone!", "Ho ho ho! Here's a pick for you"], burst: ["🎁", "⭐️", "❄️", "🎄", "🍪", "🎁"] },
    newYear: { name: "New Year", greeting: "Happy New Year, Columbia!", emoji: "🎆", query: "new years eve", wash: ["255,204,51", "89,51,179"], flyer: "🥳🎉",
      bubbles: ["Happy New Year!", "Cheers!"], burst: ["🎉", "🎊", "✨", "🥂"] },
    halloween: { name: "Halloween", greeting: "Happy Halloween!", emoji: "🎃", query: "halloween", wash: ["255,128,0", "115,38,153"], flyer: "🦇🎃🦇",
      bubbles: ["Boo!", "Trick or treat!", "Spooky picks ahead"], burst: ["🍬", "🍭", "👻", "🦇", "🎃"] },
    thanksgiving: { name: "Thanksgiving", greeting: "Happy Thanksgiving!", emoji: "🦃", query: "thanksgiving", wash: ["242,140,38", "153,77,26"], flyer: "🦃", walk: true,
      bubbles: ["Gobble gobble!", "Happy Thanksgiving!"], burst: ["🍂", "🍁", "🥧", "🌽"] },
    diwali: { name: "Diwali", greeting: "Happy Diwali!", emoji: "🪔", query: "diwali", wash: ["255,153,0", "217,26,128"], flyer: "🪔✨🪔",
      bubbles: ["Happy Diwali!", "Shubh Deepavali!"], burst: ["✨", "🎆", "🪔", "🌸"] },
    eidAlFitr: { name: "Eid al-Fitr", greeting: "Eid Mubarak!", emoji: "🌙", query: "eid", wash: ["26,153,102", "217,179,51"], flyer: "🏮🌙🏮",
      bubbles: ["Eid Mubarak!", "Eid Saeed!"], burst: ["⭐️", "🌙", "✨", "🍬"] },
    eidAlAdha: { name: "Eid al-Adha", greeting: "Eid Mubarak!", emoji: "🌙", query: "eid", wash: ["26,153,102", "217,179,51"], flyer: "🏮🌙🏮",
      bubbles: ["Eid Mubarak!", "Eid Saeed!"], burst: ["⭐️", "🌙", "✨", "🍬"] },
    fourthOfJuly: { name: "Fourth of July", greeting: "Happy Fourth of July!", emoji: "🎇", query: "fireworks fourth of july", wash: ["217,26,38", "26,64,191"], flyer: "🦅🇺🇸",
      bubbles: ["Happy Fourth!", "Boom!"], burst: ["🎆", "⭐️", "🎇"] }
  };
  var ORDER = ["christmas", "newYear", "halloween", "thanksgiving", "diwali", "eidAlFitr", "eidAlAdha", "fourthOfJuly"];
  var eidCache = {};
  /** Gregorian date in `year` of a Hijri month/day, from the browser's Umm al-Qura calendar. */
  function eid(month, day, year) {
    var k = year + "-" + month + "-" + day; if (k in eidCache) return eidCache[k];
    var out = null;
    try {
      var f = new Intl.DateTimeFormat("en-u-ca-islamic-umalqura", { month: "numeric", day: "numeric" });
      for (var d = new Date(year, 0, 1, 12); d.getFullYear() === year; d.setDate(d.getDate() + 1)) {
        var parts = f.formatToParts(d), m = 0, dd = 0;
        parts.forEach(function (p) { if (p.type === "month") m = +p.value; if (p.type === "day") dd = +p.value; });
        if (m === month && dd === day) { out = new Date(d); break; }
      }
    } catch (e) {}
    return (eidCache[k] = out);
  }
  function spec(f, year) {
    var d = function (m, day) { return new Date(year, m - 1, day); };
    switch (f) {
      case "christmas": return [d(12, 25), 24, 1];
      case "newYear": return [d(12, 31), 1, 1];
      case "halloween": return [d(10, 31), 7, 0];
      case "fourthOfJuly": return [d(7, 4), 2, 0];
      case "thanksgiving": var n1 = d(11, 1), off = (4 - n1.getDay() + 7) % 7; return [d(11, 1 + off + 21), 3, 1];
      case "diwali": return DIWALI[year] ? [d(DIWALI[year][0], DIWALI[year][1]), 2, 2] : null;
      case "eidAlFitr": var a = eid(10, 1, year); return a ? [a, 1, 2] : null;
      case "eidAlAdha": var b = eid(12, 10, year); return b ? [b, 1, 3] : null;
    }
    return null;
  }
  function active(date) {
    date = date || new Date();
    var y = date.getFullYear(), best = null;
    ORDER.forEach(function (f) {
      [y, y - 1].forEach(function (yr) {
        var s = spec(f, yr); if (!s) return;
        var day = C.startOfDay(s[0]);
        var a = new Date(day); a.setDate(a.getDate() - s[1]);
        var b = new Date(day); b.setDate(b.getDate() + s[2] + 1);
        if (date < a || date >= b) return;
        var dist = f === "christmas" ? Infinity : Math.abs(date - (day.getTime() + 43200000));
        if (!best || dist < best[1]) best = [f, dist];
      });
    });
    return best ? best[0] : null;
  }
  function festiveMode() { try { return localStorage.getItem("festive.mode") || "auto"; } catch (e) { return "auto"; } }
  function current() {
    var m = festiveMode(), q = new URLSearchParams(location.search).get("festival");
    if (q && FEST[q]) return q;
    if (m === "off") return null;
    if (FEST[m]) return m;
    return active();
  }
  window.CoMoFestival = { active: active, spec: spec };

  var fest = null, raf = 0, canvas, flyerEl, greetEl, giftEl, t0 = performance.now();
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  function rnd(i, salt) { var v = Math.sin(i * 12.9898 + salt * 78.233) * 43758.5453; return v - Math.floor(v); }
  function setupFestive() {
    fest = current();
    var scr = $("screen-map");
    [canvas, flyerEl, greetEl, giftEl].forEach(function (x) { if (x) x.remove(); });
    canvas = flyerEl = greetEl = giftEl = null;
    cancelAnimationFrame(raf);
    document.documentElement.classList.toggle("festive", !!fest);
    if (!fest) return;
    var F = FEST[fest];
    document.documentElement.style.setProperty("--w1", "rgba(" + F.wash[0] + ",.20)");
    document.documentElement.style.setProperty("--w2", "rgba(" + F.wash[1] + ",.18)");
    canvas = el("canvas", "v2-snow"); canvas.setAttribute("aria-hidden", "true"); scr.appendChild(canvas);
    flyerEl = el("button", "v2-flyer", '<span class="v2-bubble" hidden></span><span class="em">' + F.flyer + "</span>"); flyerEl.type = "button";
    flyerEl.setAttribute("aria-label", fest === "christmas" ? "Santa. Tap for a Christmas pick" : F.name + " surprise");
    if (fest !== "christmas") flyerEl.classList.add("ltr");
    flyerEl.onclick = flyerTap; scr.appendChild(flyerEl);
    greetEl = el("button", "v2-greet", "<span>" + F.emoji + "</span>" + esc(F.greeting) + ic2("chevR")); greetEl.type = "button";
    greetEl.style.background = "linear-gradient(90deg,rgba(" + F.wash[0] + ",.92),rgba(" + F.wash[1] + ",.92))";
    greetEl.onclick = showFestive;
    var note = $("v2-note") || $("count"); note.parentNode.insertBefore(greetEl, note.nextSibling);
    frameLoop();
  }
  function festiveEvents() {
    var F = FEST[fest], now = new Date();
    var list = state.events.filter(function (e) { return C.effectiveEnd(e) >= now && C.inWindow(e, "all", now); });
    if (S() && S().ready) return S().search(F.query, list, now, function () { return 0; }).map(function (x) { return x.e; });
    var words = F.query.split(" ");
    return list.filter(function (e) { var n = norm(e.title + " " + (e.description || "")); return words.some(function (w) { return n.indexOf(w) >= 0; }); });
  }
  function showFestive() {
    var list = festiveEvents();
    C.track("click/festive-" + fest);
    if (!list.length) { setNote("No " + FEST[fest].name + " events listed yet. Check back soon."); return; }
    setOverride(FEST[fest].name + " events", list, false); frame(list);
  }
  function flyerTap(ev) {
    ev.stopPropagation();
    var F = FEST[fest];
    C.playSound && C.playSound("favorite");
    if (navigator.vibrate) try { navigator.vibrate(20); } catch (e) {}
    var b = flyerEl.querySelector(".v2-bubble"); b.textContent = F.bubbles[Math.floor(Math.random() * F.bubbles.length)]; b.hidden = false;
    setTimeout(function () { b.hidden = true; }, 1800);
    var r = flyerEl.getBoundingClientRect(), scr = $("screen-map").getBoundingClientRect();
    for (var i = 0; i < 10; i++) {
      var s = el("span", "v2-burst", F.burst[i % F.burst.length]), a = i / 10 * Math.PI * 2 + 0.3;
      s.style.left = (r.left - scr.left + r.width / 2) + "px"; s.style.top = (r.top - scr.top + r.height / 2) + "px";
      s.style.setProperty("--dx", Math.cos(a) * 140 + "px"); s.style.setProperty("--dy", Math.sin(a) * 140 + 60 + "px");
      $("screen-map").appendChild(s); setTimeout(s.remove.bind(s), 1700);
    }
    gift();
  }
  /** A surprise pick after tapping Santa: a festive event, else something good coming up soon. */
  function gift() {
    var now = new Date(), list = festiveEvents().filter(function (e) { return e._start >= now || C.isLive(e, now); });
    if (!list.length) list = state.visible.filter(function (e) { return C.effectiveEnd(e) >= now; }).slice(0, 12);
    if (!list.length) return;
    var e = list[Math.floor(Math.random() * Math.min(list.length, 8))];
    if (giftEl) giftEl.remove();
    giftEl = el("div", "v2-gift glass", "<small>" + esc(fest === "christmas" ? "Santa's pick for you" : FEST[fest].name + " pick for you") + "</small>");
    var card = C.miniCard(e, now); card.onclick = function () { C.openDetail(e); giftEl.remove(); };
    giftEl.appendChild(card);
    var bottom = document.querySelector("#screen-map .map-bottom"); bottom.insertBefore(giftEl, bottom.firstChild);
    var g = giftEl; setTimeout(function () { if (g.isConnected) g.remove(); }, 7000);
  }
  function frameLoop() {
    var last = 0;
    function tick(now) {
      raf = requestAnimationFrame(tick);
      if (!canvas || document.hidden || $("screen-map").hidden) return;
      if (now - last < (reduce ? 1000 : 33)) return;
      last = now;
      draw(reduce ? 0 : (now - t0) / 1000);
    }
    raf = requestAnimationFrame(tick);
  }
  function draw(t) {
    var w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(2, window.devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
    var ctx = canvas.getContext("2d"); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);
    var i;
    if (fest === "christmas") {
      for (i = 0; i < 70; i++) {
        var sp = 18 + rnd(i, 1) * 34, r = 1.4 + rnd(i, 2) * 2.8;
        var y = ((rnd(i, 3) * h + t * sp) % (h + 20)) - 10;
        var x = rnd(i, 4) * w + Math.sin(t * (0.5 + rnd(i, 5)) + i) * 14;
        ctx.fillStyle = "rgba(255,255,255," + (0.55 + rnd(i, 6) * 0.4) + ")";
        ctx.shadowColor = "rgba(0,0,0,.18)"; ctx.shadowBlur = 2;
        ctx.beginPath(); ctx.arc(x + r, y + r, r, 0, Math.PI * 2); ctx.fill();
      }
      ctx.shadowBlur = 0;
    } else if (fest === "halloween" || fest === "thanksgiving") {
      var sy = fest === "halloween" ? ["🦇", "🍂", "🦇"] : ["🍂", "🍁", "🍂"];
      ctx.globalAlpha = 0.7;
      for (i = 0; i < 14; i++) {
        var s2 = 20 + rnd(i, 1) * 26, yy = ((rnd(i, 3) * h + t * s2) % (h + 40)) - 20, xx = rnd(i, 4) * w + Math.sin(t * 0.8 + i) * 30;
        ctx.save(); ctx.translate(xx, yy); ctx.rotate(t * (rnd(i, 5) - 0.5) * 2);
        ctx.font = (14 + rnd(i, 6) * 10) + "px serif"; ctx.textAlign = "center"; ctx.fillText(sy[i % 3], 0, 0); ctx.restore();
      }
      ctx.globalAlpha = 1;
    } else {
      var cols = fest === "diwali" ? ["255,149,0", "255,214,10", "255,55,95"] : fest === "fourthOfJuly" ? ["255,59,48", "255,255,255", "10,132,255"]
        : fest === "newYear" ? ["255,214,10", "255,255,255", "175,82,222"] : ["255,214,10", "255,255,255", "102,212,207"];
      for (i = 0; i < 36; i++) {
        var tw = 0.5 + 0.5 * Math.sin(t * (1.5 + rnd(i, 1) * 2) + i), px = rnd(i, 2) * w, py = rnd(i, 3) * h * 0.75, rr = 1.5 + rnd(i, 4) * 2.5 * tw;
        ctx.fillStyle = "rgba(" + cols[i % 3] + "," + (0.25 + tw * 0.6) + ")"; ctx.beginPath(); ctx.arc(px, py, rr, 0, Math.PI * 2); ctx.fill();
      }
      if (fest === "newYear" || fest === "fourthOfJuly" || fest === "diwali") {
        for (var k = 0; k < 3; k++) {
          var per = 4.5, ph = ((t + k * 1.5) % per) / per, cx = (0.2 + 0.3 * k) * w + rnd(Math.floor(t / per) + k, 7) * 40, cy = h * (0.15 + 0.08 * k);
          for (var j = 0; j < 14; j++) {
            var an = j / 14 * Math.PI * 2, rad = ph * 70;
            ctx.fillStyle = "rgba(" + cols[(j + k) % 3] + "," + (1 - ph) + ")"; ctx.beginPath(); ctx.arc(cx + Math.cos(an) * rad, cy + Math.sin(an) * rad, 2, 0, Math.PI * 2); ctx.fill();
          }
        }
      }
    }
    // The flyer crosses every 26 s (Santa right to left, others left to right), bobbing gently.
    if (flyerEl) {
      var p = (t % 26) / 26, ltr = fest !== "christmas", walk = !!FEST[fest].walk;
      var fx = reduce ? w * 0.78 : (ltr ? -120 + (w + 240) * p : w + 120 - (w + 240) * p);
      var fy = reduce ? h * 0.47 : (walk ? h * 0.70 : h * 0.47 + Math.sin(t * 1.6) * 14);
      var rot = walk ? Math.sin(t * 8) * 4 : Math.sin(t * 1.6) * 5;
      flyerEl.style.transform = "translate(" + Math.round(fx) + "px," + Math.round(fy) + "px) translate(-50%,-50%) rotate(" + rot.toFixed(1) + "deg)";
    }
  }
  function festiveCard() {
    var card = el("div", "glass card pcard v2-festive");
    var now = active();
    card.innerHTML = "<h3>Festive themes" + (now ? '<span class="v2-fnow">' + FEST[now].emoji + " " + esc(FEST[now].name) + "</span>" : "") + "</h3>";
    var sel = el("select", "v2-fsel");
    [["auto", "Follow the calendar"], ["off", "Off"]].concat(ORDER.map(function (f) { return [f, "Preview " + FEST[f].emoji + " " + FEST[f].name]; }))
      .forEach(function (o) { var op = el("option", "", esc(o[1])); op.value = o[0]; if (festiveMode() === o[0]) op.selected = true; sel.appendChild(op); });
    sel.onchange = function () { try { localStorage.setItem("festive.mode", sel.value); } catch (e) {} C.track("click/festive-" + sel.value); setupFestive(); };
    card.appendChild(sel);
    card.appendChild(el("p", "", "Santa and snow at Christmas, bats at Halloween, falling leaves at Thanksgiving, lamps for Diwali, lanterns for Eid and fireworks at New Year. Tap Santa (or the turkey, or the lanterns) on the map for a surprise."));
    return card;
  }

  // ================================================================ hooks and start
  window.CoMoV2 = { detail: detail, sheet: sheet, placesChip: placesChip, festiveCard: festiveCard, openPlace: openPlace, run: run,
    info: info, usualText: usualText, allPhotos: allPhotos, gallery: gallery, placeMatch: placeMatch, parse: parse };

  document.addEventListener("DOMContentLoaded", function () {
    topRow();
    setupFestive();
    var allBtn = $("all-btn");
    if (allBtn) { var orig = allBtn.onclick; allBtn.onclick = function (ev) { if (state.override) overrideList(); else if (orig) orig.call(allBtn, ev); }; }
    loadInfo(); loadPlaces().then(function () {
      var map = C.getMap();
      if (!map) return;
      var ready = function () { drawPlaces(); map.on("zoom", zoomPlaces); };
      if (map.loaded()) ready(); else map.once("load", ready);
    });
    // Deep links: ?voice=1 opens the mic, ?place=<name> opens a place, ?ask=<words> runs a request.
    var q = new URLSearchParams(location.search);
    if (q.get("place")) loadPlaces().then(function () { var t = resolvePlace(q.get("place")); if (t) openPlace(t); });
    if (q.get("ask")) { var waitAsk = function () { if (state.events.length) run(q.get("ask"), false); else setTimeout(waitAsk, 300); }; loadPlaces().then(waitAsk); }
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") closePanels(); });
  });
})();
