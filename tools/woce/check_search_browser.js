#!/usr/bin/env node
"use strict";

const { spawn } = require("child_process");
const http = require("http");
const path = require("path");

const ROOT = path.resolve(__dirname, "../..");
const PORT = 8766;
const BASE = "http://127.0.0.1:" + PORT;

function get(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      resolve(res.statusCode);
    }).on("error", reject);
  });
}

async function waitForServer() {
  for (let i = 0; i < 40; i += 1) {
    try {
      const status = await get(BASE + "/woce-data/search/");
      if (status === 200) {
        return;
      }
    } catch (err) {
      // Server is still starting.
    }
    await new Promise((resolve) => setTimeout(resolve, 150));
  }
  throw new Error("Local server did not start");
}

async function main() {
  let puppeteer;
  try {
    puppeteer = require("puppeteer-core");
  } catch (err) {
    console.log("check_search_browser.js skipped: puppeteer-core is not installed");
    return;
  }
  const chrome = process.env.CHROME_PATH || "/usr/bin/google-chrome";
  const server = spawn("python3", ["-m", "http.server", String(PORT)], {
    cwd: ROOT,
    stdio: "ignore"
  });
  try {
    await waitForServer();
    const browser = await puppeteer.launch({
      executablePath: chrome,
      headless: "new",
      args: ["--no-sandbox", "--disable-gpu"]
    });
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 900 });
    await page.goto(BASE + "/woce-data/search/?q=3175CG90_1&expand=1", { waitUntil: "networkidle0" });
    await page.waitForFunction(() => /1 cruise matches/.test(document.getElementById("search-status").textContent));
    await page.click("#open-map");
    await page.waitForFunction(() => document.getElementById("map") && document.getElementById("map").getAttribute("data-tracks-loaded"));
    await page.click('.results-table .pick-cruise[data-expocode="3175CG90_1"]');
    await page.waitForFunction(() => document.getElementById("map").getAttribute("data-selected-track") === "3175CG90_1");
    const loaded = await page.$eval("#map", (el) => el.getAttribute("data-tracks-loaded"));
    if (!loaded || Number(loaded) < 1) {
      throw new Error("map did not load tracks for the selected cruise");
    }
    console.log("map tracks loaded for 3175CG90_1:", loaded);
    await browser.close();
  } finally {
    server.kill();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
