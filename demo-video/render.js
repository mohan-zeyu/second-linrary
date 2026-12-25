#!/usr/bin/env node
// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
"use strict";

const HELP = `Take pictures of the page of the film, build/data.js included.

  node render.js [--scale S] [--crf N] FILE.mp4       the whole film, without sound
  node render.js --check                              only test that the browser starts
  node render.js --shots DIRECTORY [SCENE | SECOND]...
      stills of these seconds, or of a scene every two seconds; without any, of every scene

  --scale S   size of the pictures; 1 is 1920 x 1080
  --crf N     quality of the film for x264: 18 is hardly to be told from the page, more is smaller

A still picture is taken only once, however long it stands. Needs Playwright with Chromium
(npm install --global playwright; npx playwright install chromium) and ffmpeg.`;

const { execFileSync, spawn } = require("node:child_process");
const { mkdirSync } = require("node:fs");
const { join, resolve } = require("node:path");
const { pathToFileURL } = require("node:url");
const { parseArgs } = require("node:util");

const FRAMES_PER_SECOND = 30;
const PAGE = pathToFileURL(resolve(__dirname, "page/index.html")).href;

/** Playwright, installed for this project or for the whole machine. */
function playwright() {
  const root = execFileSync("npm", ["root", "--global"], { encoding: "utf8" }).trim();
  for (const place of ["playwright", join(root, "playwright")]) {
    try {
      return require(place);
    } catch (error) {
      if (error.code !== "MODULE_NOT_FOUND") throw error;
    }
  }
  throw new Error("Playwright is missing: npm install --global playwright");
}

async function openPage(browser, scale) {
  const viewport = { width: 1920, height: 1080 };
  const page = await browser.newPage({ viewport, deviceScaleFactor: scale });
  page.on("pageerror", (error) => {
    console.error(`page: ${error.message}`);
    process.exit(1);
  });
  await page.goto(PAGE);
  await page.evaluate(() => document.fonts.ready);
  return page;
}

async function takeStills(page, directory, wanted) {
  mkdirSync(directory, { recursive: true });
  const scenes = await page.evaluate(() => DATA.timeline.scenes);
  const names = wanted.length ? wanted : scenes.map(({ name }) => name);
  for (const name of names) {
    const scene = scenes.find((s) => s.name === name);
    const seconds = [];
    if (scene) for (let t = scene.start + 1; t < scene.end; t += 2) seconds.push(t);
    else if (Number.isNaN(Number(name))) throw new Error(`no scene ${name}`);
    else seconds.push(Number(name));
    for (const t of seconds) {
      await page.evaluate((second) => film.seek(second), t);
      await page.screenshot({ path: join(directory, `${t.toFixed(1).padStart(5, "0")}.png`) });
    }
  }
}

/** For each frame, whether something moves in it or has moved shortly before. */
function movingFrames(spans, count) {
  const moving = new Uint8Array(count);
  const margin = 2;
  for (const [begin, end] of spans) {
    const first = Math.max(0, Math.floor(begin * FRAMES_PER_SECOND) - margin);
    const last = Math.min(count - 1, Math.ceil(end * FRAMES_PER_SECOND) + margin);
    moving.fill(1, first, last + 1);
  }
  return moving;
}

/** An ffmpeg that makes a film of the pictures that are written to it. */
function encoder(file, crf) {
  const input = `-f image2pipe -framerate ${FRAMES_PER_SECOND} -c:v png -i -`;
  const colours = "-vf scale=out_color_matrix=bt709:out_range=tv -pix_fmt yuv420p";
  const labels = "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv";
  const quality = `-c:v libx264 -preset slow -tune animation -crf ${crf}`;
  const options = `-y -loglevel error ${input} ${colours} ${labels} ${quality}`.split(" ");
  return spawn("ffmpeg", [...options, file], { stdio: ["pipe", "inherit", "inherit"] });
}

async function makeFilm(page, file, crf) {
  const length = await page.evaluate(() => film.length);
  const count = Math.ceil(length * FRAMES_PER_SECOND);
  const moving = movingFrames(await page.evaluate(() => film.spans()), count);
  const ffmpeg = encoder(file, crf);
  const finished = new Promise((done) => ffmpeg.on("close", done));
  let picture;
  for (let frame = 0; frame < count; frame++) {
    if (moving[frame] || !picture) {
      await page.evaluate((second) => film.seek(second), frame / FRAMES_PER_SECOND);
      picture = await page.screenshot({ type: "png" });
    }
    if (!ffmpeg.stdin.write(picture)) await new Promise((go) => ffmpeg.stdin.once("drain", go));
    if (frame % (20 * FRAMES_PER_SECOND) === 0) {
      console.log(`${frame / FRAMES_PER_SECOND} of ${Math.round(length)} seconds`);
    }
  }
  ffmpeg.stdin.end();
  if (await finished) throw new Error("ffmpeg has failed");
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      check: { type: "boolean" },
      crf: { type: "string", default: "22" },
      help: { type: "boolean", short: "h" },
      scale: { type: "string", default: "1" },
      shots: { type: "string" },
    },
  });
  if (values.help || !(values.check || values.shots || positionals.length === 1)) {
    console.log(HELP);
    return values.help ? 0 : 2;
  }
  const browser = await playwright().chromium.launch();
  try {
    if (values.check) return 0;
    const page = await openPage(browser, Number(values.scale));
    if (values.shots) await takeStills(page, values.shots, positionals);
    else await makeFilm(page, positionals[0], values.crf);
  } finally {
    await browser.close();
  }
  return 0;
}

main().then(
  (status) => process.exit(status),
  (error) => {
    console.error(`render.js: ${error.message}`);
    process.exit(1);
  },
);
