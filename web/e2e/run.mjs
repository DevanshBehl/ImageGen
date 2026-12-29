// Drives the built app in Chrome against a real host with the fake engine. No models are loaded.
// Usage: pnpm build && pnpm e2e   (screenshots go to e2e/out)
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "playwright-core";

const root = resolve(import.meta.dirname, "../..");
const bin = join(root, "host/.venv/bin");
const work = mkdtempSync(join(tmpdir(), "veyra-e2e-"));
const out = join(import.meta.dirname, "out");
rmSync(out, { recursive: true, force: true });
mkdirSync(out);
const port = 8493;
const url = `http://127.0.0.1:${port}`;
const env = {
  ...process.env, VEYRA_DATA_DIR: join(work, "data"), VEYRA_PORT: String(port),
  VEYRA_COMFY_DIR: join(root, "inference/tests/fake_comfy"), VEYRA_COMFY_PYTHON: join(bin, "python"),
  VEYRA_WORKFLOW: join(work, "wf.json"), VEYRA_KEEP_AWAKE: "false", FAKE_STEP_SECONDS: "0.06",
};
const input = (class_type, inputs) => ({ class_type, inputs });
writeFileSync(join(work, "wf.json"), JSON.stringify({
  nodes: {
    1: input("LoadImage", { image: "" }), 2: input("Text", { text: "" }),
    3: input("KSampler", { model: "real.safetensors", seed: 0, steps: 0, resolution: 0 }),
    4: input("SaveImage", {}),
  },
  bindings: { image: ["1", "image"], prompt: ["2", "text"], seed: ["3", "seed"],
    steps: ["3", "steps"], resolution: ["3", "resolution"] },
  output: "4", references: ["2", "image_"],
}));
const photo = join(work, "scene.png");
execFileSync(join(bin, "python"), ["-c", `
from PIL import Image, ImageDraw
im = Image.linear_gradient("L").resize((1200, 900)); im = Image.merge("RGB", (im.point(lambda v: 90 + v // 3), im.point(lambda v: 120 + v // 4), im.point(lambda v: 210 - v // 4)))
d = ImageDraw.Draw(im); d.ellipse((820, 120, 960, 260), fill=(250, 214, 120)); d.polygon([(0, 900), (420, 420), (760, 900)], fill=(58, 74, 92)); d.polygon([(420, 900), (860, 520), (1200, 900)], fill=(40, 54, 70)); im.save(${JSON.stringify(photo)})`]);

const start = async () => {
  const server = spawn(join(bin, "veyra"), ["serve"], { env, stdio: "inherit" });
  for (let i = 0; i < 100; i++) {
    if (await fetch(`${url}/api/me`).catch(() => null)) return server;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("The host did not start");
};
const stop = (server) => new Promise((done) => { server.once("exit", done); server.kill("SIGINT"); });
const code = () => execFileSync(join(bin, "veyra"), ["pair"], { env, encoding: "utf8" })
  .match(/[A-Z0-9]{4}-[A-Z0-9]{4}/)[0].replace("-", "");

let server = await start();
const browser = await chromium.launch({ channel: "chrome", headless: true });
const problems = [];
let expectOffline = false;
try {
  const context = await browser.newContext({ viewport: { width: 1360, height: 860 } });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  page.on("console", (m) => {
    // A 401 before pairing is expected; so are failed requests while the host is down.
    if (m.type() === "error" && !/401/.test(m.text()) && !expectOffline) problems.push(m.text());
  });
  const shot = async (name) => { await page.waitForTimeout(600); await page.screenshot({ path: join(out, `${name}.png`) }); };
  const send = async (text) => {
    await page.getByLabel("Instruction").fill(text);
    await page.getByLabel("Instruction").press("Enter");
  };
  const step = async (name, run) => { await run(); console.log(`ok  ${name}`); };

  await step("unpaired browser sees only the pairing page", async () => {
    await page.goto(url);
    await page.getByRole("heading", { name: "Pair this device" }).waitFor();
    await shot("01-pair");
  });
  await step("pairing link signs in and leaves the address bar", async () => {
    await page.goto(`${url}/#pair=${code()}`);
    await page.reload();
    await page.getByRole("heading", { name: "What would you like to change?" }).waitFor();
    assert.equal(new URL(page.url()).hash, "");
    await shot("02-new");
  });
  await step("settings are saved", async () => {
    await page.getByRole("button", { name: /^Settings/ }).click();
    await page.getByLabel(/^Preserve the rest/).selectOption("off");
    await page.getByRole("button", { name: "Create a pairing code" }).click();
    await page.getByText("Valid for 5 minutes").waitFor();
    await shot("03-settings");
    // The fake engine needs no memory, so the test must also run on a busy Mac.
    const status = await page.evaluate(async () => (await fetch("/api/settings", {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ min_available_gib: 0 }) })).status);
    assert.equal(status, 200);
    await page.keyboard.press("Escape");
  });
  await step("draft survives adding the first photo", async () => {
    await page.getByRole("button", { name: "Change the background" }).click();
    await page.locator("input[type=file]").setInputFiles(photo);
    await page.waitForURL(/\/c\//);
    assert.match(await page.getByLabel("Instruction").inputValue(), /hotel lobby/);
  });
  await step("an edit completes and becomes the source", async () => {
    await send("Make the sky warmer");
    await page.getByText("Editing this version").waitFor();
    await page.getByText("Editing Version 1").waitFor();
    assert.equal(await page.locator(".topbar h1").textContent(), "Make the sky warmer");
    await page.waitForTimeout(300);
    await page.waitForFunction(() => {
      const e = document.querySelector(".scroll");
      return e.scrollHeight - e.scrollTop - e.clientHeight < 30;
    });
    await page.locator(".picture .full.loaded").nth(1).waitFor();
    await page.waitForTimeout(550);
    await shot("04-result");
  });
  await step("progress shows real steps, then stop is confirmed", async () => {
    await send("slow");
    await page.getByText(/Step \d+ of 100/).waitFor();
    await page.waitForTimeout(1500);
    await shot("05-progress");
    await page.getByRole("button", { name: "Stop", exact: true }).click();
    await page.getByText("Cancelled").waitFor();
  });
  await step("reading above is not disturbed; reuse, copy and the sidebar work", async () => {
    await page.locator(".scroll").evaluate((e) => e.scrollTo(0, 0));
    await page.locator(".to-end.shown").waitFor();
    await page.locator(".instruction").first().hover();
    await page.getByRole("button", { name: "Use again" }).first().click();
    assert.equal(await page.getByLabel("Instruction").inputValue(), "Make the sky warmer");
    await page.getByLabel("Instruction").fill("");
    await page.getByRole("button", { name: "Go to the latest" }).click();
    await page.locator(".to-end:not(.shown)").waitFor();
    await page.getByRole("button", { name: "Hide the sidebar" }).click();
    await page.waitForFunction(() => document.querySelector(".workspace").getBoundingClientRect().left < 1);
    await shot("15-focus");
    await page.getByRole("button", { name: "Show the sidebar" }).click();
    await page.waitForFunction(() => document.querySelector(".workspace").getBoundingClientRect().left > 271);
    const font = await page.evaluate(() =>
      [...document.fonts].some((f) => f.family.includes("Inter") && f.status === "loaded"));
    assert.ok(font, "the bundled font did not load");
  });
  await step("an earlier version can be edited", async () => {
    await page.getByRole("button", { name: "Choose which version to edit" }).click();
    await page.waitForTimeout(150);
    await shot("06-versions");
    await page.getByRole("option", { name: "Original" }).click();
    await page.getByText("Editing Original").waitFor();
    await send("Try a cooler palette");
    await page.getByText("Editing Version 2").waitFor();
  });
  await step("queue can be reordered and cancelled", async () => {
    await send("slow");
    await page.getByText(/Step \d+ of 100/).waitFor();
    for (const text of ["first in line", "second in line"]) {
      await send(text);
      await page.locator(".instruction", { hasText: text }).waitFor();
    }
    await page.getByRole("button", { name: /^Queue/ }).click();
    const rows = page.locator(".queue li");
    await rows.nth(2).waitFor();
    await rows.nth(2).getByRole("button", { name: "Move earlier" }).click();
    await rows.nth(1).getByText("second in line").waitFor();
    // While sliding, a row may only travel between its old and new place, never over the heading.
    assert.ok(await page.evaluate(() => document.querySelector(".queue li").getBoundingClientRect().top
      >= document.querySelector(".dialog-head").getBoundingClientRect().bottom), "rows cover the heading");
    await page.waitForTimeout(300);
    await shot("07-queue");
    await rows.nth(2).getByRole("button", { name: "Cancel" }).click();
    await rows.nth(0).getByRole("button", { name: "Stop" }).click();
    await page.getByText("No edits are waiting").waitFor();
    await page.keyboard.press("Escape");
    await page.locator("dialog").waitFor({ state: "detached" });
  });
  await step("failures are explained", async () => {
    await send("error");
    await page.getByText("This edit failed").waitFor();
    await page.getByText(/aten::fake_op/).first().waitFor();
  });
  await step("viewer compares, zooms and moves between versions", async () => {
    await page.getByRole("button", { name: "Compare with Original" }).first().click();
    await page.getByLabel("Comparison position").fill("40");
    await page.waitForTimeout(300);
    await shot("08-compare");
    const handle = await page.locator(".split span").boundingBox();
    await page.mouse.move(handle.x + 18, handle.y + 18);
    await page.mouse.down();
    await page.mouse.move(handle.x + 218, handle.y + 18, { steps: 5 });
    await page.mouse.up();
    assert.ok(Number(await page.getByLabel("Comparison position").inputValue()) > 50, "the handle does not drag");
    const zoom = page.locator(".zoom");
    const before = await zoom.textContent();
    await page.locator(".stage").hover();
    await page.mouse.wheel(0, -400);
    await page.waitForFunction((b) => document.querySelector(".zoom").textContent !== b, before);
    await page.getByRole("button", { name: "Actual size" }).click();
    await page.waitForFunction(() => document.querySelector(".zoom").textContent === "100%");
    await page.getByRole("button", { name: "Next version" }).click();
    await page.getByRole("dialog", { name: "Version 2" }).waitFor();
    const [file] = await Promise.all([page.waitForEvent("download"),
      page.getByRole("link", { name: "Download" }).last().click()]);
    assert.match(file.suggestedFilename(), /^veyra-.*\.png$/);
    await page.keyboard.press("Escape");
    await page.getByRole("dialog").waitFor({ state: "detached" });
  });
  await step("only the painted area changes, with a reference attached", async () => {
    await page.getByRole("button", { name: "Choose which version to edit" }).click();
    await page.getByRole("option", { name: "Original" }).click();
    await page.getByText("Editing Original").waitFor();
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"),
      page.getByRole("button", { name: "Add a reference" }).click()]);
    await chooser.setFiles(photo);
    await page.getByRole("button", { name: "Remove the reference" }).waitFor();
    await page.getByText("Editing Original").waitFor();
    await page.getByRole("button", { name: "Paint an area" }).click();
    // Zoom first: the painted position must still match the image.
    await page.getByRole("button", { name: "Zoom in" }).click();
    const box = await page.locator(".canvas canvas").boundingBox();
    const at = (x, y) => [box.x + box.width * x, box.y + box.height * y];
    await page.mouse.move(...at(0.4, 0.4));
    await page.mouse.down();
    await page.mouse.move(...at(0.6, 0.4), { steps: 8 });
    await page.mouse.up();
    await shot("13-paint");
    await page.getByRole("button", { name: "Use this area" }).click();
    await page.getByText("Only the painted area").waitFor();
    await shot("14-composer");
    await send("Change the painted part");
    await page.getByText("Editing Version 4").waitFor();
    await page.getByText("Limited to a painted area").waitFor();
    const colours = await page.evaluate(async () => {
      const id = location.pathname.split("/").pop();
      const { images } = await (await fetch(`/api/conversations/${id}`)).json();
      const read = async (image) => {
        const bitmap = await createImageBitmap(await (await fetch(`/api/images/${image.id}/file`)).blob());
        const canvas = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d");
        canvas.drawImage(bitmap, 0, 0);
        const pixel = (x, y) => [...canvas.getImageData(bitmap.width * x, bitmap.height * y, 1, 1).data].join();
        return { inside: pixel(0.5, 0.4), outside: pixel(0.1, 0.1), corner: pixel(0.9, 0.9) };
      };
      return [await read(images[0]), await read(images.at(-1))];
    });
    assert.notEqual(colours[0].inside, colours[1].inside);
    assert.equal(colours[0].outside, colours[1].outside);
    assert.equal(colours[0].corner, colours[1].corner);
  });
  await step("wrong files are refused", async () => {
    await page.locator("input[type=file]").setInputFiles(join(work, "wf.json"));
    await page.getByRole("alert").getByText("Choose a PNG").waitFor();
    await page.getByRole("button", { name: "Dismiss" }).click();
  });
  await step("rename and search", async () => {
    await page.locator(".row").hover();
    await page.getByRole("button", { name: /^Options for/ }).click();
    await page.getByRole("button", { name: "Rename" }).click();
    await page.getByLabel("Conversation title").fill("Mountain study");
    await page.keyboard.press("Enter");
    await page.locator(".row", { hasText: "Mountain study" }).waitFor();
    await page.keyboard.press("ControlOrMeta+k");
    await page.keyboard.type("nothing like this");
    await page.getByText("Nothing found").waitFor();
    await page.getByLabel("Search conversations").fill("");
    await page.locator(".row").waitFor();
    await page.getByRole("button", { name: "Hide the sidebar" }).click();
    await page.waitForTimeout(350);
    await page.keyboard.press("ControlOrMeta+k");
    await page.keyboard.type("Mountain");
    assert.equal(await page.getByLabel("Search conversations").inputValue(), "Mountain");
    await page.getByLabel("Search conversations").fill("");
  });
  await step("a second device sees the same conversation live", async () => {
    const phone = await (await browser.newContext({
      viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage();
    phone.on("pageerror", (e) => problems.push(`phone: ${e.message}`));
    phone.setDefaultTimeout(8000);
    await phone.goto(`${url}/#pair=${code()}`);
    await phone.getByRole("button", { name: "Conversations", exact: true }).click();
    await phone.waitForTimeout(300);
    await phone.screenshot({ path: join(out, "09-phone-list.png") });
    await phone.getByRole("link", { name: "Mountain study" }).click();
    await send("Sent from the desktop");
    await phone.locator(".instruction", { hasText: "Sent from the desktop" }).waitFor();
    await phone.getByText("Editing Version 5").waitFor();
    const wide = await phone.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(wide <= 0, `page is ${wide}px too wide on a phone`);
    const sendBox = await phone.getByRole("button", { name: "Send" }).boundingBox();
    assert.ok(sendBox.x + sendBox.width <= 390, "Send is off the edge on a phone");
    await phone.waitForFunction(() => {
      const e = document.querySelector(".scroll");
      return e.scrollHeight - e.scrollTop - e.clientHeight < 30;
    }, null, { timeout: 3000 });
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: join(out, "10-phone.png") });
    await phone.context().close();
  });
  await step("host restart is shown, and everything returns", async () => {
    await send("slow");
    await page.getByText(/Step \d+ of 100/).waitFor();
    expectOffline = true;
    await stop(server);
    await page.getByText("Not connected to the Mac").waitFor();
    await shot("11-offline");
    server = await start();
    await page.getByText("Interrupted", { exact: true }).waitFor({ timeout: 20000 });
    await page.getByText("Not connected to the Mac").waitFor({ state: "detached" });
    expectOffline = false;
    await shot("12-interrupted");
  });
  await step("deleting removes the conversation", async () => {
    await page.locator(".row").hover();
    await page.getByRole("button", { name: /^Options for/ }).click();
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
    await page.getByRole("heading", { name: "What would you like to change?" }).waitFor();
    await page.getByText("Your conversations will appear here").waitFor();
  });
  assert.deepEqual(problems, []);
  console.log("All passed");
} catch (error) {
  const page = browser.contexts()[0]?.pages()[0];
  await page?.screenshot({ path: join(out, "failure.png") }).catch(() => {});
  console.error(error.message, problems);
  process.exitCode = 1;
} finally {
  await browser.close();
  await stop(server);
  rmSync(work, { recursive: true, force: true });
}
