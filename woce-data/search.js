(function () {
  "use strict";

  var engine = window.WoceSearch;
  var SEARCH_URL = "/data/woce/search.json";
  var FLAGS_URL = "/data/woce/quality_flags.json";
  var TRACKS_URL = "/data/woce/tracks.json";
  var PARAMS_URL = "/data/woce/parameters.json";
  var CRUISES_URL = "/data/woce/cruises.json";
  var COAST_URL = "/woce-data/coastline.geojson";
  var NCEI_URL = "https://www.ncei.noaa.gov/archive/accession/0000841";
  var VESSEL_RE = /^https:\/\/researchvessels\.org\/vessels\/MV-\d{4}\.html$/;

  var state = {
    cruises: [],
    flags: {},
    tracks: null,
    parameters: null,
    details: null,
    coastline: null,
    map: null,
    mapReady: false,
    selected: "",
    lastResult: null
  };

  var form = document.getElementById("search-form");
  var statusEl = document.getElementById("search-status");
  var explainEl = document.getElementById("empty-explain");
  var aliasEl = document.getElementById("alias-choice");
  var resultsEl = document.getElementById("results");
  var cardsEl = document.getElementById("result-cards");
  var countNoPos = document.getElementById("nopos-count");
  var mapPanel = document.getElementById("map-panel");
  var mapEl = document.getElementById("map");
  var mapStatus = document.getElementById("map-status");

  function $(id) {
    return document.getElementById(id);
  }

  function announce(text) {
    statusEl.textContent = text;
  }

  function loadJson(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (res) {
      if (!res.ok) {
        throw new Error("Could not load " + url);
      }
      return res.json();
    });
  }

  function checkedValues(name) {
    return Array.prototype.map.call(form.querySelectorAll('input[name="' + name + '"]:checked'), function (el) {
      return el.value;
    });
  }

  function readForm() {
    return engine.parseFilters({
      q: $("q").value,
      ship: $("ship").value,
      line: $("line").value,
      program: checkedValues("program").join(","),
      scientist: $("scientist").value,
      start: $("start").value,
      end: $("end").value,
      decade: $("decade").value,
      region: $("region").value,
      west: $("west").value,
      south: $("south").value,
      east: $("east").value,
      north: $("north").value,
      parameter: checkedValues("parameter").join(","),
      param_side: $("param_side").value,
      dtype: checkedValues("dtype").join(","),
      pmin: $("pmin").value,
      pmax: $("pmax").value,
      series: checkedValues("series").join(","),
      era: $("era").value,
      nopos: $("nopos").checked ? "1" : "",
      expand: $("expand").checked ? "1" : ""
    });
  }

  function setChecked(name, values) {
    var want = {};
    (values || []).forEach(function (v) { want[v] = true; });
    Array.prototype.forEach.call(form.querySelectorAll('input[name="' + name + '"]'), function (el) {
      el.checked = !!want[el.value];
    });
  }

  function fillForm(filters) {
    $("q").value = filters.q || filters.expocode || "";
    $("ship").value = (filters.ships || []).join(", ");
    $("line").value = (filters.lines || []).join(", ");
    $("scientist").value = filters.scientist || "";
    $("start").value = filters.start || "";
    $("end").value = filters.end || "";
    $("decade").value = filters.decade || "";
    $("region").value = filters.region || "";
    $("west").value = filters.west == null ? "" : filters.west;
    $("south").value = filters.south == null ? "" : filters.south;
    $("east").value = filters.east == null ? "" : filters.east;
    $("north").value = filters.north == null ? "" : filters.north;
    $("param_side").value = filters.paramSide || "either";
    $("pmin").value = filters.pmin == null ? "" : filters.pmin;
    $("pmax").value = filters.pmax == null ? "" : filters.pmax;
    $("era").value = filters.era || "";
    $("nopos").checked = !!filters.showNoPos;
    $("expand").checked = !!filters.expandSeries;
    setChecked("program", filters.programs);
    setChecked("parameter", filters.parameters);
    setChecked("dtype", filters.dataTypes);
    setChecked("series", filters.series);
  }

  function writeUrl(filters) {
    var query = engine.filtersToQuery(filters);
    var next = window.location.pathname + (query ? "?" + query : "");
    window.history.replaceState(null, "", next);
  }

  function unknown(value) {
    if (value == null || value === "" || (Array.isArray(value) && !value.length)) {
      return "unknown";
    }
    return value;
  }

  function formatList(value) {
    if (!value || !value.length) {
      return "unknown";
    }
    return value.join(", ");
  }

  function vesselHtml(cruise) {
    var name = engine.shipName(cruise);
    var code = cruise.ship_code ? " (" + cruise.ship_code + ")" : "";
    if (!name) {
      return "Ship name unknown" + code;
    }
    var html = escapeHtml(name) + escapeHtml(code);
    if (cruise.vessel_url && VESSEL_RE.test(cruise.vessel_url)) {
      html = '<a href="' + cruise.vessel_url + '" target="_blank" rel="noopener">' + html +
        '<span class="visually-hidden"> (opens in a new tab)</span></a>';
    }
    if (cruise.probable_ship_label) {
      html += ' <span class="probable-ship">' + escapeHtml(cruise.probable_ship_label) + "</span>";
    }
    return html;
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function flagText(expocode) {
    var flags = state.flags[expocode];
    if (!flags || !flags.length) {
      return "";
    }
    var labels = {
      large_track_gap: "Warning: large gap in the recorded track",
      antimeridian_crossing: "Warning: track crosses the date line",
      reversed_date_range: "Warning: end date is before start date",
      isolated_zero_point: "Warning: isolated zero position in the track"
    };
    return flags.map(function (flag) {
      return labels[flag] || ("Warning: " + flag);
    }).join(". ");
  }

  function linksHtml(cruise) {
    var bits = [];
    if (cruise.url) {
      bits.push('<a href="' + cruise.url + '" target="_blank" rel="noopener">CCHDO<span class="visually-hidden"> (opens in a new tab)</span></a>');
    }
    if (cruise.dvd_2002_types && cruise.dvd_2002_types.length) {
      bits.push('<a href="' + NCEI_URL + '" target="_blank" rel="noopener">NCEI 2002 release<span class="visually-hidden"> (opens in a new tab)</span></a>');
    } else {
      bits.push('<a href="' + NCEI_URL + '" target="_blank" rel="noopener">NCEI accession 0000841<span class="visually-hidden"> (opens in a new tab)</span></a>');
    }
    bits.push('<a href="/woce-data/cruise/' + encodeURIComponent(cruise.expocode) + '/">Cruise page</a>');
    return bits.join(" · ");
  }

  function cruiseSummary(row) {
    var cruise = row.cruise;
    var warn = flagText(cruise.expocode);
    return {
      cruise: cruise,
      expocode: cruise.expocode,
      aliases: formatList(cruise.aliases),
      shipHtml: vesselHtml(cruise),
      dates: (cruise.start || "unknown") + " to " + (cruise.end || "unknown"),
      lines: formatList(engine.lineTokens(cruise)),
      programs: formatList(cruise.programs),
      scientist: formatList(cruise.chief_scientists),
      types: formatList(cruise.cchdo_data_types),
      regionKind: row.regionKind || "",
      warning: warn,
      links: linksHtml(cruise)
    };
  }

  function renderResults(result) {
    state.lastResult = result;
    var grouped = engine.groupTimeSeries(result.matches, result.filters.expandSeries);
    resultsEl.innerHTML = "";
    cardsEl.innerHTML = "";
    aliasEl.hidden = true;
    explainEl.hidden = true;

    if (result.aliasChoices && result.aliasChoices.length > 1) {
      aliasEl.hidden = false;
      aliasEl.innerHTML = "<p>This code matches more than one cruise. Choose one:</p><ul>" +
        result.aliasChoices.map(function (code) {
          return '<li><a href="/woce-data/cruise/' + encodeURIComponent(code) + '/">' + escapeHtml(code) + "</a></li>";
        }).join("") + "</ul>";
    }

    if (!result.count) {
      var exp = result.explanation || {};
      var most = exp.removedMost;
      var untested = exp.untested || {};
      var untestedBits = Object.keys(untested).map(function (key) {
        return untested[key] + " cruises could not be tested for " + key + " because a field is empty";
      });
      explainEl.hidden = false;
      explainEl.innerHTML = "<p>No cruises match these filters.</p>" +
        (most ? "<p>The filter that removed the most cruises is " + escapeHtml(most.label) +
          ". Without it, " + most.restored + " cruises would remain.</p>" : "") +
        (untestedBits.length ? "<p>" + untestedBits.join(". ") + ".</p>" : "") +
        "<p>Unknown values are left as unknown. They are not treated as none.</p>";
      announce("No cruises match these filters.");
      return;
    }

    grouped.forEach(function (item) {
      if (item.type === "series") {
        var seriesRow = document.createElement("tr");
        seriesRow.className = "series-row";
        seriesRow.innerHTML = '<td colspan="8"><button type="button" class="series-toggle" data-series="' +
          item.key + '" aria-expanded="false">' + escapeHtml(item.label) + ": " + item.rows.length +
          " cruises. Show cruises</button></td>";
        resultsEl.appendChild(seriesRow);
        item.rows.forEach(function (row) {
          resultsEl.appendChild(cruiseTableRow(row, item.key));
        });
        cardsEl.appendChild(seriesCard(item));
      } else {
        resultsEl.appendChild(cruiseTableRow(item.row));
        cardsEl.appendChild(cruiseCard(item.row));
      }
    });

    announce(result.count === 1 ? "1 cruise matches." : result.count + " cruises match.");
  }

  function cruiseTableRow(row, seriesKey) {
    var info = cruiseSummary(row);
    var tr = document.createElement("tr");
    if (seriesKey) {
      tr.className = "series-member";
      tr.hidden = true;
      tr.setAttribute("data-series-member", seriesKey);
    }
    tr.innerHTML =
      "<td><a href=\"/woce-data/cruise/" + encodeURIComponent(info.expocode) + "/\">" + escapeHtml(info.expocode) +
      "</a> <button type=\"button\" class=\"pick-cruise\" data-expocode=\"" + escapeHtml(info.expocode) +
      "\">Map</button></td>" +
      "<td>" + escapeHtml(info.aliases) + "</td>" +
      "<td>" + info.shipHtml + "</td>" +
      "<td>" + escapeHtml(info.dates) + "</td>" +
      "<td>" + escapeHtml(info.lines) + "</td>" +
      "<td>" + escapeHtml(info.programs) + "</td>" +
      "<td>" + info.links + (info.regionKind ? "<div class=\"muted\">" + escapeHtml(info.regionKind) + "</div>" : "") +
      (info.warning ? "<div class=\"warn\">" + escapeHtml(info.warning) + "</div>" : "") + "</td>";
    return tr;
  }

  function cruiseCard(row, seriesKey) {
    var info = cruiseSummary(row);
    var article = document.createElement("article");
    article.className = "result-card" + (seriesKey ? " series-member" : "");
    if (seriesKey) {
      article.hidden = true;
      article.setAttribute("data-series-member", seriesKey);
    }
    article.innerHTML =
      "<h3><a href=\"/woce-data/cruise/" + encodeURIComponent(info.expocode) + "/\">" + escapeHtml(info.expocode) +
      "</a></h3>" +
      "<p><button type=\"button\" class=\"pick-cruise\" data-expocode=\"" + escapeHtml(info.expocode) +
      "\">Show on map</button></p>" +
      "<p>Ship: " + info.shipHtml + "</p>" +
      "<p>Dates: " + escapeHtml(info.dates) + "</p>" +
      "<p>Line: " + escapeHtml(info.lines) + "</p>" +
      "<p>Program: " + escapeHtml(info.programs) + "</p>" +
      "<p>Aliases: " + escapeHtml(info.aliases) + "</p>" +
      "<p>" + info.links + "</p>" +
      (info.warning ? "<p class=\"warn\">" + escapeHtml(info.warning) + "</p>" : "");
    return article;
  }

  function seriesCard(item) {
    var wrap = document.createElement("div");
    wrap.className = "series-card";
    wrap.innerHTML = "<button type=\"button\" class=\"series-toggle\" data-series=\"" + item.key +
      "\" aria-expanded=\"false\">" + escapeHtml(item.label) + ": " + item.rows.length +
      " cruises. Show cruises</button>";
    item.rows.forEach(function (row) {
      wrap.appendChild(cruiseCard(row, item.key));
    });
    return wrap;
  }

  function runSearch(updateHistory) {
    var filters = readForm();
    var extras = { tracks: state.tracks, parameters: state.parameters };
    var needParams = filters.pmin != null || filters.pmax != null;
    var start = Promise.resolve();
    if (needParams && !state.parameters) {
      announce("Loading pressure details.");
      start = loadJson(PARAMS_URL).then(function (data) {
        state.parameters = data;
      });
    }
    start.then(function () {
      extras.parameters = state.parameters;
      extras.tracks = state.tracks;
      var result = engine.search(state.cruises, filters, extras);
      if (updateHistory) {
        writeUrl(filters);
      }
      renderResults(result);
      if (state.mapReady) {
        drawMap(result);
      }
    }).catch(function (err) {
      announce(err.message || "Search failed.");
    });
  }

  function download(filename, text, type) {
    var blob = new Blob([text], { type: type || "text/plain" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    announce("Export finished: " + filename);
  }

  function exportCsv() {
    if (!state.lastResult) {
      return;
    }
    var lines = ["expocode,ship,ship_code,start,end,lines,programs,cchdo_url"];
    state.lastResult.matches.forEach(function (row) {
      var c = row.cruise;
      var vals = [
        c.expocode,
        engine.shipName(c),
        c.ship_code || "",
        c.start || "",
        c.end || "",
        engine.lineTokens(c).join(";"),
        (c.programs || []).join(";"),
        c.url || ""
      ].map(function (v) {
        return '"' + String(v).replace(/"/g, '""') + '"';
      });
      lines.push(vals.join(","));
    });
    download("woce-cruises.csv", lines.join("\n"), "text/csv");
  }

  function exportUrls() {
    if (!state.lastResult) {
      return;
    }
    var text = state.lastResult.matches.map(function (row) {
      return row.cruise.url;
    }).join("\n");
    download("woce-cruise-urls.txt", text, "text/plain");
  }

  function copySearchLink() {
    var href = window.location.href;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(href).then(function () {
        announce("Copied link to this search.");
      }).catch(function () {
        window.prompt("Copy this search link", href);
      });
    } else {
      window.prompt("Copy this search link", href);
    }
  }

  function splitTrack(points) {
    var lines = [];
    var current = [];
    points.forEach(function (pt, i) {
      var latlng = [pt[1], pt[0]];
      if (i > 0) {
        var prev = points[i - 1];
        if (Math.abs(pt[0] - prev[0]) > 180) {
          if (current.length) {
            lines.push(current);
          }
          current = [];
        }
      }
      current.push(latlng);
    });
    if (current.length) {
      lines.push(current);
    }
    return lines;
  }

  function ensureMapLibs() {
    if (window.L) {
      return Promise.resolve();
    }
    return new Promise(function (resolve, reject) {
      var css = document.createElement("link");
      css.rel = "stylesheet";
      css.href = "/woce-data/vendor/leaflet/leaflet.css";
      document.head.appendChild(css);
      var script = document.createElement("script");
      script.src = "/woce-data/vendor/leaflet/leaflet.js";
      script.onload = resolve;
      script.onerror = function () { reject(new Error("Could not load the map library.")); };
      document.body.appendChild(script);
    });
  }

  function openMap() {
    mapPanel.hidden = false;
    $("open-map").setAttribute("aria-expanded", "true");
    mapStatus.textContent = "Loading coastline and tracks.";
    var jobs = [ensureMapLibs()];
    if (!state.tracks) {
      jobs.push(loadJson(TRACKS_URL).then(function (data) { state.tracks = data; }));
    }
    if (!state.coastline) {
      jobs.push(loadJson(COAST_URL).then(function (data) { state.coastline = data; }));
    }
    Promise.all(jobs).then(function () {
      if (!state.map) {
        state.map = L.map(mapEl, { worldCopyJump: true, minZoom: 1 }).setView([10, 0], 2);
        state.map.invalidateSize();
        L.geoJSON(state.coastline, {
          style: { color: "#9cf6e4", weight: 1, fillColor: "#143044", fillOpacity: 0.9 }
        }).addTo(state.map);
        var drawing = false;
        var startLatLng = null;
        state.map.on("click", function (ev) {
          if (!drawing) {
            startLatLng = ev.latlng;
            drawing = true;
            mapStatus.textContent = "Click the opposite corner of the box.";
            return;
          }
          drawing = false;
          $("west").value = startLatLng.lng.toFixed(3);
          $("south").value = Math.min(startLatLng.lat, ev.latlng.lat).toFixed(3);
          $("east").value = ev.latlng.lng.toFixed(3);
          $("north").value = Math.max(startLatLng.lat, ev.latlng.lat).toFixed(3);
          $("region").value = "";
          mapStatus.textContent = "Box copied into the region fields. Press Search to apply it.";
        });
      }
      state.mapReady = true;
      state.map.invalidateSize();
      window.requestAnimationFrame(function () {
        state.map.invalidateSize();
        if (state.lastResult) {
          drawMap(state.lastResult);
        }
      });
      if (state.lastResult) {
        drawMap(state.lastResult);
      }
      mapStatus.textContent = "Map ready. Tracks use a solid line for the selected cruise and a dashed line for other matches.";
    }).catch(function (err) {
      mapStatus.textContent = err.message || "The map could not load.";
    });
  }

  function drawMap(result) {
    if (!state.map || !state.tracks) {
      return;
    }
    if (state.trackLayer) {
      state.map.removeLayer(state.trackLayer);
    }
    var group = L.layerGroup();
    var drawn = 0;
    result.matches.forEach(function (row) {
      var points = state.tracks[row.cruise.expocode];
      if (!points || !points.length) {
        return;
      }
      var selected = row.cruise.expocode === state.selected;
      splitTrack(points).forEach(function (line) {
        L.polyline(line, {
          color: selected ? "#ffe08a" : "#ffc3b3",
          weight: selected ? 3 : 1.5,
          dashArray: selected ? null : "6 4",
          opacity: 0.95
        }).bindTooltip(row.cruise.expocode).addTo(group);
      });
      drawn += 1;
    });
    group.addTo(state.map);
    state.trackLayer = group;
    mapEl.setAttribute("data-tracks-loaded", String(drawn));
    if (state.selected && state.tracks[state.selected]) {
      mapEl.setAttribute("data-selected-track", state.selected);
      var longest = [];
      splitTrack(state.tracks[state.selected]).forEach(function (line) {
        if (line.length > longest.length) {
          longest = line;
        }
      });
      if (longest.length) {
        state.map.fitBounds(longest, { padding: [20, 20], maxZoom: 5 });
      }
    }
    mapStatus.textContent = drawn + " tracks drawn for the current results.";
  }

  function selectCruise(expocode) {
    state.selected = expocode;
    if (!state.mapReady) {
      openMap();
    } else if (!state.tracks) {
      loadJson(TRACKS_URL).then(function (data) {
        state.tracks = data;
        drawMap(state.lastResult);
      });
    } else {
      drawMap(state.lastResult);
    }
    announce("Selected cruise " + expocode + ".");
  }

  function bind() {
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      runSearch(true);
    });
    $("decade").addEventListener("change", function () {
      var decade = $("decade").value;
      if (decade) {
        $("start").value = decade + "-01-01";
        $("end").value = String(Number(decade) + 9) + "-12-31";
      }
    });
    $("region").addEventListener("change", function () {
      var named = engine.NAMED_REGIONS[$("region").value];
      if (named) {
        $("west").value = named.west;
        $("south").value = named.south;
        $("east").value = named.east;
        $("north").value = named.north;
      }
    });
    $("open-map").addEventListener("click", openMap);
    $("toggle-filters").addEventListener("click", function () {
      var open = form.classList.toggle("is-open");
      $("toggle-filters").setAttribute("aria-expanded", open ? "true" : "false");
    });
    $("show-results").addEventListener("click", function () {
      form.classList.remove("is-open");
      $("toggle-filters").setAttribute("aria-expanded", "false");
      runSearch(true);
      $("results-heading").focus();
    });
    $("export-csv").addEventListener("click", exportCsv);
    $("export-urls").addEventListener("click", exportUrls);
    $("copy-link").addEventListener("click", copySearchLink);
    document.body.addEventListener("click", function (ev) {
      var pick = ev.target.closest(".pick-cruise");
      if (pick) {
        selectCruise(pick.getAttribute("data-expocode"));
      }
      var toggle = ev.target.closest(".series-toggle");
      if (toggle) {
        var key = toggle.getAttribute("data-series");
        var open = toggle.getAttribute("aria-expanded") === "true";
        Array.prototype.forEach.call(document.querySelectorAll('[data-series="' + key + '"]'), function (btn) {
          btn.setAttribute("aria-expanded", open ? "false" : "true");
          btn.textContent = btn.textContent.replace(open ? "Hide cruises" : "Show cruises", open ? "Show cruises" : "Hide cruises");
        });
        Array.prototype.forEach.call(document.querySelectorAll('[data-series-member="' + key + '"]'), function (el) {
          el.hidden = open;
        });
      }
    });
  }

  function init() {
    if (!form || !engine) {
      return;
    }
    bind();
    var filters = engine.parseFilters(new URLSearchParams(window.location.search));
    fillForm(filters);
    announce("Loading the cruise index.");
    Promise.all([
      loadJson(SEARCH_URL),
      loadJson(FLAGS_URL)
    ]).then(function (pair) {
      state.cruises = pair[0];
      state.flags = (pair[1] && pair[1].cruises) || {};
      countNoPos.textContent = String(state.cruises.filter(function (c) { return !c.bbox; }).length);
      runSearch(false);
    }).catch(function (err) {
      announce(err.message || "The cruise index could not be loaded.");
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
