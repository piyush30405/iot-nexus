/** Creates a synthetic platform admin through the real CLI (D-29 bootstrap) for the identity journey. */
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { resolve } from "node:path";

import { readEnv, testPassword } from "./support";

export default function globalSetup() {
  const env = readEnv();
  const email = `e2e-root-${randomBytes(5).toString("hex")}@example.test`;
  const password = testPassword();
  const out = execFileSync(
    "uv",
    [
      "run",
      "--project",
      resolve(import.meta.dirname, "../../backend"),
      "iotnexus",
      "admin",
      "create-platform-admin",
      "--email",
      email,
      "--name",
      "E2E Platform Admin",
      "--password-stdin",
    ],
    {
      input: `${password}\n`,
      encoding: "utf-8",
      env: {
        ...process.env,
        IOTN_ENV: "local",
        IOTN_DB_HOST: "127.0.0.1",
        IOTN_DB_PORT: env["IOTN_HOST_PG_PORT"] ?? "15432",
        IOTN_DB_NAME: "iotnexus",
        IOTN_DB_OWNER_PASSWORD: env["IOTN_DB_OWNER_PASSWORD"] ?? "",
        IOTN_DATA_KEY: env["IOTN_DATA_KEY"] ?? "",
        IOTN_SESSION_KEY: env["IOTN_SESSION_KEY"] ?? "",
      },
    },
  );
  const secret = /secret: ([A-Z2-7]+)/.exec(out)?.[1];
  if (!secret) throw new Error("platform admin bootstrap did not print a TOTP secret");
  process.env["E2E_ROOT_EMAIL"] = email;
  process.env["E2E_ROOT_PASSWORD"] = password;
  process.env["E2E_ROOT_TOTP"] = secret;
}
