/* WOCE cruise search engine. Used by the search page and by Node checks. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.WoceSearch = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var TIME_SERIES = {
    bermuda: { id: "bermuda", label: "Bermuda time series", programs: ["BATS", "Hydrostation S"] },
    hawaii: { id: "hawaii", label: "Hawaii time series", programs: ["HOT"] }
  };

  var PARAM_FAMILIES = {
    temperature: ["temperature", "temp"],
    salinity: ["salinity", "salinity"],
    oxygen: ["oxygen"],
    nutrients: ["silicate", "phosphate", "nitrate", "nitrite"],
    cfcs: ["cfc"],
    carbon: ["carbon", "fco2", "pco2", "ph_total", "partial_pressure_of_co2", "fco2"]
  };

  var NAMED_REGIONS = {
    "north-atlantic": { label: "North Atlantic", west: -80, south: 0, east: 0, north: 70 },
    "south-atlantic": { label: "South Atlantic", west: -70, south: -60, east: 20, north: 0 },
    "north-pacific": { label: "North Pacific", west: 120, south: 0, east: -100, north: 66 },
    "south-pacific": { label: "South Pacific", west: 140, south: -60, east: -70, north: 0 },
    "indian": { label: "Indian Ocean", west: 20, south: -50, east: 120, north: 30 },
    "southern": { label: "Southern Ocean", west: -180, south: -80, east: 180, north: -50 },
    "arctic": { label: "Arctic Ocean", west: -180, south: 66, east: 180, north: 90 },
    "mediterranean": { label: "Mediterranean Sea", west: -6, south: 30, east: 37, north: 46 },
    "date-line-pacific": { label: "Pacific date line box", west: 160, south: -40, east: -160, north: 40 }
  };

  function norm(value) {
    return String(value == null ? "" : value).trim().toLowerCase();
  }

  function list(value) {
    if (!value) {
      return [];
    }
    return Array.isArray(value) ? value : [value];
  }

  function splitCsv(value) {
    if (!value) {
      return [];
    }
    if (Array.isArray(value)) {
      return value.map(function (item) { return String(item).trim(); }).filter(Boolean);
    }
    return String(value).split(",").map(function (item) { return item.trim(); }).filter(Boolean);
  }

  function shipName(cruise) {
    return cruise.display_ship_name || cruise.ship || "";
  }

  function lineTokens(cruise) {
    var tokens = [];
    list(cruise.woce_lines).forEach(function (label) {
      String(label).split(",").forEach(function (part) {
        var token = part.trim();
        if (token) {
          tokens.push(token);
        }
      });
    });
    return tokens;
  }

  function isTimeSeries(cruise, key) {
    var programs = list(cruise.programs);
    var spec = TIME_SERIES[key];
    if (!spec) {
      return false;
    }
    return spec.programs.some(function (name) {
      return programs.indexOf(name) !== -1;
    });
  }

  function timeSeriesKey(cruise) {
    if (isTimeSeries(cruise, "bermuda")) {
      return "bermuda";
    }
    if (isTimeSeries(cruise, "hawaii")) {
      return "hawaii";
    }
    return "";
  }

  function parseNumber(value) {
    if (value === "" || value == null) {
      return null;
    }
    var n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function parseFilters(input) {
    var src = input || {};
    var get = function (key) {
      if (typeof src.get === "function") {
        return src.get(key);
      }
      return src[key];
    };
    var region = get("region") || "";
    var named = NAMED_REGIONS[region] || null;
    var west = parseNumber(get("west"));
    var south = parseNumber(get("south"));
    var east = parseNumber(get("east"));
    var north = parseNumber(get("north"));
    if (named && west == null && south == null && east == null && north == null) {
      west = named.west;
      south = named.south;
      east = named.east;
      north = named.north;
    }
    return {
      q: (get("q") || "").trim(),
      expocode: (get("expocode") || "").trim(),
      ships: splitCsv(get("ship")),
      lines: splitCsv(get("line")),
      programs: splitCsv(get("program")),
      scientist: (get("scientist") || "").trim(),
      start: (get("start") || "").trim(),
      end: (get("end") || "").trim(),
      decade: (get("decade") || "").trim(),
      region: region,
      west: west,
      south: south,
      east: east,
      north: north,
      parameters: splitCsv(get("parameter")),
      paramSide: (get("param_side") || "either").trim() || "either",
      dataTypes: splitCsv(get("dtype")),
      pmin: parseNumber(get("pmin")),
      pmax: parseNumber(get("pmax")),
      series: splitCsv(get("series")),
      era: (get("era") || "").trim(),
      showNoPos: get("nopos") === "1" || get("nopos") === true,
      expandSeries: get("expand") === "1" || get("expand") === true
    };
  }

  function hasBox(filters) {
    return filters.west != null && filters.south != null && filters.east != null && filters.north != null;
  }

  function lonInBox(lon, west, east) {
    if (west <= east) {
      return lon >= west && lon <= east;
    }
    return lon >= west || lon <= east;
  }

  function latInBox(lat, south, north) {
    return lat >= south && lat <= north;
  }

  function pointInBox(lon, lat, filters) {
    return lonInBox(lon, filters.west, filters.east) && latInBox(lat, filters.south, filters.north);
  }

  function boxesOverlap1d(a0, a1, b0, b1, wrapA, wrapB) {
    function ranges(lo, hi, wrap) {
      if (!wrap) {
        return [[lo, hi]];
      }
      return [[lo, 180], [-180, hi]];
    }
    var ar = ranges(a0, a1, wrapA);
    var br = ranges(b0, b1, wrapB);
    return ar.some(function (a) {
      return br.some(function (b) {
        return a[0] <= b[1] && b[0] <= a[1];
      });
    });
  }

  function bboxOverlaps(bbox, filters) {
    if (!bbox) {
      return false;
    }
    var latOk = bbox.south <= filters.north && filters.south <= bbox.north;
    if (!latOk) {
      return false;
    }
    var cruiseWrap = !!bbox.wrapped || bbox.west > bbox.east;
    var queryWrap = filters.west > filters.east;
    return boxesOverlap1d(bbox.west, bbox.east, filters.west, filters.east, cruiseWrap, queryWrap);
  }

  function bboxInside(bbox, filters) {
    if (!bbox) {
      return false;
    }
    var corners = [
      [bbox.west, bbox.south],
      [bbox.west, bbox.north],
      [bbox.east, bbox.south],
      [bbox.east, bbox.north]
    ];
    return corners.every(function (pt) {
      return pointInBox(pt[0], pt[1], filters);
    }) && !bbox.wrapped;
  }

  function regionMatch(cruise, filters, tracks) {
    if (!hasBox(filters)) {
      return { ok: true, kind: "", untested: false };
    }
    var points = tracks && tracks[cruise.expocode];
    if (points && points.length) {
      var any = points.some(function (pt) {
        return pointInBox(pt[0], pt[1], filters);
      });
      if (any) {
        return { ok: true, kind: "position in box", untested: false };
      }
      if (bboxOverlaps(cruise.bbox, filters)) {
        return { ok: true, kind: "extent overlaps", untested: false };
      }
      return { ok: false, kind: "", untested: false };
    }
    if (!cruise.bbox) {
      return { ok: !!filters.showNoPos, kind: "no position", untested: true };
    }
    if (bboxInside(cruise.bbox, filters) || (
      cruise.bbox.west === cruise.bbox.east && cruise.bbox.south === cruise.bbox.north &&
      pointInBox(cruise.bbox.west, cruise.bbox.south, filters)
    )) {
      return { ok: true, kind: "position in box", untested: false };
    }
    if (bboxOverlaps(cruise.bbox, filters)) {
      return { ok: true, kind: "extent overlaps", untested: false };
    }
    return { ok: false, kind: "", untested: false };
  }

  function dateValue(text, endOfDay) {
    if (!text) {
      return null;
    }
    if (/^\d{4}$/.test(text)) {
      return text + (endOfDay ? "-12-31" : "-01-01");
    }
    if (/^\d{4}-\d{2}$/.test(text)) {
      return text + (endOfDay ? "-31" : "-01");
    }
    return text;
  }

  function decadeRange(decade) {
    if (!/^\d{4}$/.test(decade)) {
      return null;
    }
    var startYear = Number(decade);
    return { start: startYear + "-01-01", end: (startYear + 9) + "-12-31" };
  }

  function dateMatch(cruise, filters) {
    var start = dateValue(filters.start, false);
    var end = dateValue(filters.end, true);
    if (filters.decade) {
      var decade = decadeRange(filters.decade);
      if (decade) {
        start = start && start > decade.start ? start : decade.start;
        end = end && end < decade.end ? end : decade.end;
      }
    }
    if (!start && !end) {
      return { ok: true, untested: false };
    }
    if (!cruise.start) {
      return { ok: false, untested: true };
    }
    var cruiseEnd = cruise.end || cruise.start;
    if (start && cruiseEnd < start) {
      return { ok: false, untested: false };
    }
    if (end && cruise.start > end) {
      return { ok: false, untested: false };
    }
    return { ok: true, untested: false };
  }

  function textHas(hay, needle) {
    return norm(hay).indexOf(norm(needle)) !== -1;
  }

  function codeMatch(cruise, query) {
    if (!query) {
      return { ok: true, via: "" };
    }
    var q = norm(query);
    if (norm(cruise.expocode) === q || norm(cruise.expocode).indexOf(q) === 0 || textHas(cruise.expocode, query)) {
      return { ok: true, via: "expocode" };
    }
    var aliases = list(cruise.aliases);
    for (var i = 0; i < aliases.length; i += 1) {
      if (norm(aliases[i]) === q || textHas(aliases[i], query)) {
        return { ok: true, via: "alias" };
      }
    }
    return { ok: false, via: "" };
  }

  function queryMatch(cruise, query) {
    if (!query) {
      return { ok: true, via: "", untested: false };
    }
    var code = codeMatch(cruise, query);
    if (code.ok) {
      return { ok: true, via: code.via, untested: false };
    }
    if (textHas(shipName(cruise), query) || textHas(cruise.ship, query) || textHas(cruise.ship_code, query)) {
      return { ok: true, via: "ship", untested: false };
    }
    if (lineTokens(cruise).some(function (line) { return textHas(line, query) || norm(line) === norm(query); })) {
      return { ok: true, via: "line", untested: false };
    }
    if (list(cruise.chief_scientists).some(function (name) { return textHas(name, query); })) {
      return { ok: true, via: "scientist", untested: false };
    }
    if (list(cruise.programs).some(function (name) { return textHas(name, query); })) {
      return { ok: true, via: "program", untested: false };
    }
    var missingShip = !shipName(cruise);
    var missingLine = !lineTokens(cruise).length;
    var missingSci = !list(cruise.chief_scientists).length;
    return { ok: false, via: "", untested: missingShip || missingLine || missingSci };
  }

  function shipMatch(cruise, ships) {
    if (!ships.length) {
      return { ok: true, untested: false };
    }
    var name = shipName(cruise);
    if (!name && !cruise.ship_code) {
      return { ok: false, untested: true };
    }
    var ok = ships.some(function (ship) {
      return textHas(name, ship) || textHas(cruise.ship, ship) || norm(cruise.ship_code) === norm(ship);
    });
    return { ok: ok, untested: false };
  }

  function lineMatch(cruise, lines) {
    if (!lines.length) {
      return { ok: true, untested: false };
    }
    var tokens = lineTokens(cruise);
    if (!tokens.length) {
      return { ok: false, untested: true };
    }
    var ok = lines.some(function (line) {
      return tokens.some(function (token) {
        return norm(token) === norm(line) || textHas(token, line);
      });
    });
    return { ok: ok, untested: false };
  }

  function programMatch(cruise, programs) {
    if (!programs.length) {
      return { ok: true, untested: false };
    }
    var have = list(cruise.programs);
    if (!have.length) {
      return { ok: false, untested: true };
    }
    var ok = programs.some(function (program) {
      return have.some(function (item) { return norm(item) === norm(program); });
    });
    return { ok: ok, untested: false };
  }

  function scientistMatch(cruise, scientist) {
    if (!scientist) {
      return { ok: true, untested: false };
    }
    var names = list(cruise.chief_scientists);
    if (!names.length) {
      return { ok: false, untested: true };
    }
    return { ok: names.some(function (name) { return textHas(name, scientist); }), untested: false };
  }

  function familyHits(names, family) {
    var keys = PARAM_FAMILIES[family] || [family];
    return list(names).some(function (name) {
      var n = norm(name);
      return keys.some(function (key) { return n.indexOf(key) !== -1; });
    });
  }

  function dvdHasFamily(cruise, family, side) {
    var types = list(cruise.dvd_2002_types).map(norm);
    if (!types.length) {
      return false;
    }
    if (family !== "temperature" && family !== "salinity") {
      return false;
    }
    if (side === "bottle") {
      return types.indexOf("bottle") !== -1;
    }
    if (side === "ctd") {
      return types.indexOf("ctd") !== -1;
    }
    return true;
  }

  function parameterMatch(cruise, filters) {
    if (!filters.parameters.length) {
      return { ok: true, untested: false };
    }
    var side = filters.paramSide;
    var bottle = cruise.cchdo_bottle_parameters;
    var ctd = cruise.cchdo_ctd_parameters;
    var bottleUnknown = bottle == null;
    var ctdUnknown = ctd == null;
    var matched = filters.parameters.some(function (family) {
      var bottleHit = side !== "ctd" && familyHits(bottle, family);
      var ctdHit = side !== "bottle" && familyHits(ctd, family);
      var dvdHit = dvdHasFamily(cruise, family, side);
      return bottleHit || ctdHit || dvdHit;
    });
    if (matched) {
      return { ok: true, untested: false };
    }
    var untested = false;
    if (side !== "ctd" && bottleUnknown && !list(cruise.dvd_2002_types).length) {
      untested = true;
    }
    if (side !== "bottle" && ctdUnknown && !list(cruise.dvd_2002_types).length) {
      untested = true;
    }
    return { ok: false, untested: untested };
  }

  function dataTypeMatch(cruise, types) {
    if (!types.length) {
      return { ok: true, untested: false };
    }
    var current = list(cruise.cchdo_data_types).map(norm);
    var dvd = list(cruise.dvd_2002_types).map(norm);
    if (!current.length && !dvd.length) {
      return { ok: false, untested: cruise.cchdo_data_types == null && cruise.dvd_2002_types == null };
    }
    var ok = types.some(function (want) {
      var w = norm(want);
      return current.indexOf(w) !== -1 || dvd.indexOf(w) !== -1;
    });
    return { ok: ok, untested: false };
  }

  function pressureRange(cruise, parameters) {
    var ranges = [];
    var dvd = cruise.dvd_2002_pressure;
    if (dvd) {
      ["bottle", "CTD", "ctd"].forEach(function (key) {
        if (dvd[key] && dvd[key].min != null && dvd[key].max != null) {
          ranges.push({ min: dvd[key].min, max: dvd[key].max, source: "2002" });
        }
      });
    }
    var extra = parameters && parameters[cruise.expocode];
    if (extra) {
      ["bottle", "ctd"].forEach(function (key) {
        var block = extra[key];
        if (block && block.pressure && block.pressure.min != null && block.pressure.max != null) {
          ranges.push({ min: block.pressure.min, max: block.pressure.max, source: "cchdo" });
        }
      });
    }
    return ranges;
  }

  function pressureMatch(cruise, filters, parameters) {
    if (filters.pmin == null && filters.pmax == null) {
      return { ok: true, untested: false };
    }
    var ranges = pressureRange(cruise, parameters);
    if (!ranges.length) {
      return { ok: false, untested: true };
    }
    var wantMin = filters.pmin == null ? -Infinity : filters.pmin;
    var wantMax = filters.pmax == null ? Infinity : filters.pmax;
    var ok = ranges.some(function (range) {
      return range.min <= wantMax && wantMin <= range.max;
    });
    return { ok: ok, untested: false };
  }

  function seriesMatch(cruise, series) {
    if (!series.length) {
      return { ok: true, untested: false };
    }
    var ok = series.some(function (key) { return isTimeSeries(cruise, key); });
    return { ok: ok, untested: false };
  }

  function eraMatch(cruise, era) {
    if (!era) {
      return { ok: true, untested: false };
    }
    if (era === "woce-tagged") {
      if (!list(cruise.programs).length) {
        return { ok: false, untested: true };
      }
      return { ok: list(cruise.programs).indexOf("WOCE") !== -1, untested: false };
    }
    if (era === "1990-2002") {
      return { ok: cruise.selection === "era_1990_2002", untested: false };
    }
    if (era === "later") {
      return { ok: cruise.selection === "later_repeat", untested: false };
    }
    return { ok: true, untested: false };
  }

  function evaluate(cruise, filters, extras) {
    extras = extras || {};
    var checks = {
      q: queryMatch(cruise, filters.q || filters.expocode),
      ship: shipMatch(cruise, filters.ships),
      line: lineMatch(cruise, filters.lines),
      program: programMatch(cruise, filters.programs),
      scientist: scientistMatch(cruise, filters.scientist),
      dates: dateMatch(cruise, filters),
      region: regionMatch(cruise, filters, extras.tracks),
      parameter: parameterMatch(cruise, filters),
      dtype: dataTypeMatch(cruise, filters.dataTypes),
      pressure: pressureMatch(cruise, filters, extras.parameters),
      series: seriesMatch(cruise, filters.series),
      era: eraMatch(cruise, filters.era)
    };
    if (filters.expocode && !filters.q) {
      checks.q = codeMatch(cruise, filters.expocode);
      checks.q.untested = false;
    }
    var failed = [];
    var untested = [];
    Object.keys(checks).forEach(function (key) {
      if (!checks[key].ok) {
        failed.push(key);
      }
      if (checks[key].untested) {
        untested.push(key);
      }
    });
    return {
      ok: failed.length === 0,
      failed: failed,
      untested: untested,
      via: checks.q.via || "",
      regionKind: checks.region.kind || ""
    };
  }

  function activeFilterNames(filters) {
    var names = [];
    if (filters.q || filters.expocode) names.push("q");
    if (filters.ships.length) names.push("ship");
    if (filters.lines.length) names.push("line");
    if (filters.programs.length) names.push("program");
    if (filters.scientist) names.push("scientist");
    if (filters.start || filters.end || filters.decade) names.push("dates");
    if (hasBox(filters)) names.push("region");
    if (filters.parameters.length) names.push("parameter");
    if (filters.dataTypes.length) names.push("dtype");
    if (filters.pmin != null || filters.pmax != null) names.push("pressure");
    if (filters.series.length) names.push("series");
    if (filters.era) names.push("era");
    return names;
  }

  function withoutFilter(filters, name) {
    var copy = parseFilters({});
    Object.keys(filters).forEach(function (key) {
      copy[key] = filters[key];
    });
    if (name === "q") {
      copy.q = "";
      copy.expocode = "";
    } else if (name === "ship") {
      copy.ships = [];
    } else if (name === "line") {
      copy.lines = [];
    } else if (name === "program") {
      copy.programs = [];
    } else if (name === "scientist") {
      copy.scientist = "";
    } else if (name === "dates") {
      copy.start = "";
      copy.end = "";
      copy.decade = "";
    } else if (name === "region") {
      copy.region = "";
      copy.west = copy.south = copy.east = copy.north = null;
    } else if (name === "parameter") {
      copy.parameters = [];
    } else if (name === "dtype") {
      copy.dataTypes = [];
    } else if (name === "pressure") {
      copy.pmin = null;
      copy.pmax = null;
    } else if (name === "series") {
      copy.series = [];
    } else if (name === "era") {
      copy.era = "";
    }
    return copy;
  }

  var FILTER_LABELS = {
    q: "the code, ship, line, scientist, or program text",
    ship: "ship",
    line: "WOCE line",
    program: "program",
    scientist: "chief scientist",
    dates: "dates",
    region: "region",
    parameter: "parameters",
    dtype: "data type",
    pressure: "pressure",
    series: "time series",
    era: "program era"
  };

  function search(cruises, rawFilters, extras) {
    var filters = rawFilters && rawFilters.q !== undefined && rawFilters.ships ? rawFilters : parseFilters(rawFilters);
    extras = extras || {};
    var matched = [];
    var untestedCounts = {};
    var noPos = 0;
    cruises.forEach(function (cruise) {
      if (!cruise.bbox) {
        noPos += 1;
      }
      var result = evaluate(cruise, filters, extras);
      result.untested.forEach(function (key) {
        untestedCounts[key] = (untestedCounts[key] || 0) + 1;
      });
      if (result.ok) {
        matched.push({ cruise: cruise, via: result.via, regionKind: result.regionKind });
      }
    });

    var explanation = null;
    if (!matched.length) {
      var names = activeFilterNames(filters);
      var best = null;
      names.forEach(function (name) {
        var relaxed = withoutFilter(filters, name);
        var count = 0;
        cruises.forEach(function (cruise) {
          if (evaluate(cruise, relaxed, extras).ok) {
            count += 1;
          }
        });
        if (!best || count > best.restored) {
          best = { filter: name, label: FILTER_LABELS[name] || name, restored: count };
        }
      });
      explanation = {
        removedMost: best,
        untested: untestedCounts
      };
    }

    var aliasChoices = [];
    var codeQuery = filters.expocode || filters.q;
    if (codeQuery) {
      var exact = [];
      cruises.forEach(function (cruise) {
        var hit = codeMatch(cruise, codeQuery);
        if (hit.ok && (norm(cruise.expocode) === norm(codeQuery) || list(cruise.aliases).some(function (alias) {
          return norm(alias) === norm(codeQuery);
        }))) {
          exact.push(cruise.expocode);
        }
      });
      if (exact.length > 1) {
        aliasChoices = exact;
      }
    }

    return {
      filters: filters,
      matches: matched,
      count: matched.length,
      withoutPositions: cruises.filter(function (cruise) { return !cruise.bbox; }).length,
      withoutPositionsInIndex: noPos,
      explanation: explanation,
      aliasChoices: aliasChoices
    };
  }

  function groupTimeSeries(matches, expand) {
    if (expand) {
      return matches.map(function (row) {
        return { type: "cruise", row: row };
      });
    }
    var grouped = [];
    var buckets = { bermuda: [], hawaii: [] };
    matches.forEach(function (row) {
      var key = timeSeriesKey(row.cruise);
      if (key) {
        buckets[key].push(row);
      } else {
        grouped.push({ type: "cruise", row: row });
      }
    });
    ["bermuda", "hawaii"].forEach(function (key) {
      if (buckets[key].length) {
        grouped.unshift({
          type: "series",
          key: key,
          label: TIME_SERIES[key].label,
          rows: buckets[key]
        });
      }
    });
    return grouped;
  }

  function filtersToQuery(filters) {
    var params = [];
    function add(key, value) {
      if (value == null || value === "" || (Array.isArray(value) && !value.length)) {
        return;
      }
      params.push(encodeURIComponent(key) + "=" + encodeURIComponent(Array.isArray(value) ? value.join(",") : value));
    }
    add("q", filters.q);
    add("expocode", filters.expocode);
    add("ship", filters.ships);
    add("line", filters.lines);
    add("program", filters.programs);
    add("scientist", filters.scientist);
    add("start", filters.start);
    add("end", filters.end);
    add("decade", filters.decade);
    add("region", filters.region);
    add("west", filters.west);
    add("south", filters.south);
    add("east", filters.east);
    add("north", filters.north);
    add("parameter", filters.parameters);
    if (filters.paramSide && filters.paramSide !== "either") {
      add("param_side", filters.paramSide);
    }
    add("dtype", filters.dataTypes);
    add("pmin", filters.pmin);
    add("pmax", filters.pmax);
    add("series", filters.series);
    add("era", filters.era);
    if (filters.showNoPos) add("nopos", "1");
    if (filters.expandSeries) add("expand", "1");
    return params.join("&");
  }

  return {
    TIME_SERIES: TIME_SERIES,
    PARAM_FAMILIES: PARAM_FAMILIES,
    NAMED_REGIONS: NAMED_REGIONS,
    parseFilters: parseFilters,
    search: search,
    groupTimeSeries: groupTimeSeries,
    filtersToQuery: filtersToQuery,
    shipName: shipName,
    timeSeriesKey: timeSeriesKey,
    lineTokens: lineTokens,
    hasBox: hasBox
  };
});
