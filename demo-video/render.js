#!/usr/bin/env node
// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
"use strict";

const HELP = `Take pictures of the page of the film; build/data.js has to be there.

  node render.js [options] FILE.mp4       the whole film, without sound
  node render.js --check                  only test that the browser starts
  node render.js --shots DIRECTORY [SCENE | SECOND]...
      stills of these seconds, or of a scene every two seconds; without any, of every scene

  --scale S      size of the pictures; 1 is 1920 x 1080
  --crf N        quality of the film for x264, 22; a larger number makes a smaller file
  --browsers N   take so many pictures at the same time; default: one for each processor

A picture is taken only if something has moved. Needs ffmpeg, and Playwright with Chromium
(npm install --global playwright; npx playwright install chromium).`;

const { execFileSync, spawn } = require("node:child_process");
const { once } = require("node:events");
const { mkdirSync } = require("node:fs");
const { availableParallelism } = require("node:os");
const { join, resolve } = require("node:path");
const { pathToFileURL } = require("node:url");
const { parseArgs } = require("node:util");

const FRAMES_PER_SECOND = 30;
const PAGE = pathToFileURL(resolve(__dirname, "page/index.html")).href;

function fail(message) {
  console.error(`render.js: ${message}`);
  process.exit(1);
}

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
  page.on("pageerror", (error) => fail(error.message));
  await page.goto(PAGE);
  await page.evaluate(() => document.fonts.ready);
  return page;
}

async function takePicture(page, second, options = {}) {
  await page.evaluate((t) => film.seek(t), second);
  return page.screenshot({ type: "png", ...options });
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
    for (const second of seconds) {
      const path = join(directory, `${second.toFixed(1).padStart(5, "0")}.png`);
      await takePicture(page, second, { path });
    }
  }
}

/** The numbers of the frames that differ from the one before, the first frame included. */
function changingFrames(spans, count) {
  const isChanging = new Uint8Array(count);
  const margin = 2; // frames, for the rounding of the times
  isChanging[0] = 1;
  for (const [begin, end] of spans) {
    const first = Math.max(0, Math.floor(begin * FRAMES_PER_SECOND) - margin);
    const last = Math.ceil(end * FRAMES_PER_SECOND) + margin;
    if (last >= 0) isChanging.fill(1, first, last + 1);
  }
  return Array.from(isChanging.keys()).filter((frame) => isChanging[frame]);
}

/** An ffmpeg that makes a film of the pictures that are written to it. */
function encoder(file, crf) {
  const input = `-f image2pipe -framerate ${FRAMES_PER_SECOND} -c:v png -i -`;
  const colours = "-vf scale=out_color_matrix=bt709:out_range=tv -pix_fmt yuv420p";
  const labels = "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv";
  const quality = `-c:v libx264 -preset slow -tune animation -crf ${crf}`;
  const keyFrames = `-g ${20 * FRAMES_PER_SECOND}`; // rare, because each costs as much as 2 seconds
  const options = `-y -loglevel error ${input} ${colours} ${labels} ${quality} ${keyFrames}`;
  const ffmpeg = spawn("ffmpeg", [...options.split(" "), file], {
    stdio: ["pipe", "inherit", "inherit"],
  });
  ffmpeg.on("error", (error) => fail(error.message));
  ffmpeg.on("close", (status) => status && fail("ffmpeg has failed"));
  ffmpeg.stdin.on("error", () => {}); // its end is reported by "close"
  return ffmpeg;
}

/** Each page takes one picture of a batch; then the batch is written in order. */
async function makeFilm(pages, file, crf) {
  const length = await pages[0].evaluate(() => film.length);
  const count = Math.ceil(length * FRAMES_PER_SECOND);
  const frames = changingFrames(await pages[0].evaluate(() => film.spans()), count);
  const ffmpeg = encoder(file, crf);
  const finished = once(ffmpeg, "close");
  for (let first = 0; first < frames.length; first += pages.length) {
    const batch = frames.slice(first, first + pages.length);
    const pictures = await Promise.all(
      batch.map((frame, i) => takePicture(pages[i], frame / FRAMES_PER_SECOND)),
    );
    for (const [i, picture] of pictures.entries()) {
      const next = frames[first + i + 1] ?? count;
      for (let frame = batch[i]; frame < next; frame++) {
        if (!ffmpeg.stdin.write(picture)) await once(ffmpeg.stdin, "drain");
      }
    }
    if ((first / pages.length) % 100 === 0) {
      console.log(`${(batch[0] / FRAMES_PER_SECOND).toFixed(0)} of ${length.toFixed(0)} seconds`);
    }
  }
  ffmpeg.stdin.end();
  await finished;
}

function readArguments() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      browsers: { type: "string", default: String(availableParallelism()) },
      check: { type: "boolean" },
      crf: { type: "string", default: "22" },
      help: { type: "boolean", short: "h" },
      scale: { type: "string", default: "1" },
      shots: { type: "string" },
    },
  });
  const isFilm = !values.check && !values.shots;
  if (values.help || (isFilm && positionals.length !== 1)) {
    console.log(HELP);
    process.exit(values.help ? 0 : 2);
  }
  return { ...values, isFilm, positionals };
}

async function main() {
  const { browsers: number, check, crf, isFilm, positionals, scale, shots } = readArguments();
  const { chromium } = playwright();
  const start = () => chromium.launch();
  const browsers = await Promise.all(Array.from({ length: isFilm ? Number(number) : 1 }, start));
  if (!check) {
    const pages = await Promise.all(browsers.map((browser) => openPage(browser, Number(scale))));
    if (shots) await takeStills(pages[0], shots, positionals);
    else await makeFilm(pages, positionals[0], crf);
  }
  await Promise.all(browsers.map((browser) => browser.close()));
}

main().catch((error) => fail(error.message));
