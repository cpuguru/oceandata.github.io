#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");
const engine = require("../../woce-data/search-engine.js");

const ROOT = path.resolve(__dirname, "../..");
const search = JSON.parse(fs.readFileSync(path.join(ROOT, "data/woce/search.json"), "utf8"));
const tracks = JSON.parse(fs.readFileSync(path.join(ROOT, "data/woce/tracks.json"), "utf8"));

function codes(result) {
  return result.matches.map((row) => row.cruise.expocode).sort();
}

function assert(cond, message) {
  if (!cond) {
    throw new Error(message);
  }
}

function run(filters) {
  return engine.search(search, engine.parseFilters(filters), { tracks: tracks });
}

const p15 = run({ q: "P15S", expand: "1" });
const p15codes = codes(p15);
["3175CG90_1", "31DSCG96_1", "09FA20010524", "09SS20090203", "096U20160426", "320620110219"].forEach((code) => {
  assert(p15codes.indexOf(code) !== -1, "P15S search missing " + code);
});
assert(p15.count >= 6, "P15S search returned too few cruises: " + p15.count);

const expo = run({ q: "3175MB93", expand: "1" });
assert(expo.count === 1 && expo.matches[0].cruise.expocode === "3175MB93", "expocode 3175MB93 did not return that cruise");

const ship = run({ q: "Moana Wave", expand: "1" });
assert(ship.count === 68, "Moana Wave search expected 68 cruises, got " + ship.count);
ship.matches.forEach((row) => {
  assert(row.cruise.display_ship_name === "Moana Wave", "Moana Wave display name missing on " + row.cruise.expocode);
  assert(row.cruise.vessel_url === "https://researchvessels.org/vessels/MV-0051.html", "Moana Wave vessel URL is not the canonical form");
});

const bios = run({ q: "BIOS19900108", expand: "1" });
assert(bios.count === 1 && bios.matches[0].cruise.expocode === "BIOS19900108", "BIOS cruise search failed");
assert(bios.matches[0].cruise.probable_ship_label === "probable ship", "BIOS cruise is missing the probable ship label");
assert(bios.matches[0].cruise.display_ship_name === "Weatherbird II", "BIOS cruise display ship name is wrong");

const dateLine = run({
  west: "160",
  south: "-40",
  east: "-160",
  north: "40",
  expand: "1"
});
assert(dateLine.count > 0, "date line box returned no cruises");

const hiddenNoPos = run({
  west: "-180",
  south: "-90",
  east: "180",
  north: "90",
  expand: "1"
});
const shownNoPos = run({
  west: "-180",
  south: "-90",
  east: "180",
  north: "90",
  nopos: "1",
  expand: "1"
});
assert(hiddenNoPos.withoutPositions === 110, "expected 110 cruises without positions");
assert(shownNoPos.count === hiddenNoPos.count + 110, "showing cruises without positions did not add 110 records");

const empty = run({ q: "P15S", ship: "Moana Wave", expand: "1" });
assert(empty.count === 0, "combined P15S and Moana Wave should be empty");
assert(empty.explanation && empty.explanation.removedMost, "empty result did not explain which filter removed the most cruises");

const grouped = engine.search(search, engine.parseFilters({ expand: "" }), {});
const groups = engine.groupTimeSeries(grouped.matches, false);
assert(groups.some((item) => item.type === "series" && item.key === "bermuda"), "Bermuda time series was not grouped");
assert(groups.some((item) => item.type === "series" && item.key === "hawaii"), "Hawaii time series was not grouped");

const unknownShip = search.filter((row) => !row.display_ship_name && !row.ship);
assert(unknownShip.length > 0, "expected some cruises with unknown ship names");

console.log("P15S", p15.count, p15codes.join(","));
console.log("expocode", expo.matches[0].cruise.expocode);
console.log("Moana Wave", ship.count);
console.log("BIOS", bios.matches[0].cruise.expocode, bios.matches[0].cruise.probable_ship_label);
console.log("date line", dateLine.count);
console.log("no positions", hiddenNoPos.withoutPositions);
console.log("empty explanation", empty.explanation.removedMost.label, empty.explanation.removedMost.restored);
console.log("check_search.js passed");
