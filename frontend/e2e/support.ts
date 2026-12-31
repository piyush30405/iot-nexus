/** E2E helpers: TOTP (RFC 6238) for synthetic test accounts, Mailpit lookups, local .env values (LOCAL ONLY). */
import { createHmac, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";

export function readEnv(): Record<string, string> {
  const env: Record<string, string> = {};
  for (const line of readFileSync(resolve(import.meta.dirname, "../../.env"), "utf-8").split(/\r?\n/)) {
    const i = line.indexOf("=");
    if (i > 0 && !line.startsWith("#")) env[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return env;
}

function base32(secret: string): Buffer {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/=+$/, "")) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}

export function totp(secret: string, offsetSteps = 0): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + offsetSteps));
  const mac = createHmac("sha1", base32(secret)).update(counter).digest();
  const offset = (mac[mac.length - 1] ?? 0) & 0x0f;
  const code = (mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000;
  return code.toString().padStart(6, "0");
}

export function testPassword(): string {
  return `e2e-${randomBytes(12).toString("hex")}`; // synthetic, generated per run, never stored
}

export async function mailToken(address: string, timeoutMs = 10_000): Promise<string> {
  const api = `http://127.0.0.1:${readEnv()["IOTN_HOST_MAILPIT_UI_PORT"] ?? "18025"}/api/v1`;
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const found = (await (
      await fetch(`${api}/search?query=${encodeURIComponent(`to:${address}`)}`)
    ).json()) as {
      messages: { ID: string }[];
    };
    const first = found.messages[0];
    if (first) {
      const message = (await (await fetch(`${api}/message/${first.ID}`)).json()) as { Text: string };
      const match = /#token=([A-Za-z0-9_-]{43})/.exec(message.Text);
      if (match?.[1]) return match[1];
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`no e-mail for ${address}`);
}

/** axe-core (already a dev dependency) injected into the page: no extra Playwright adapter needed. */
export async function axeViolations(page: import("@playwright/test").Page): Promise<unknown[]> {
  const axePath = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
  await page.addScriptTag({ path: axePath });
  return page.evaluate(async () => {
    const result = await (
      globalThis as unknown as { axe: { run: () => Promise<{ violations: unknown[] }> } }
    ).axe.run();
    return result.violations;
  });
}
