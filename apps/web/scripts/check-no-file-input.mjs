// AGENTS.md rule 8: the buyer flow has no file picker. Only the seller's ProductsPage chunk may contain
// an <input type="file">. Run after `vite build`; exits 1 when any other chunk has one.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// fileURLToPath, not URL.pathname: on Windows the pathname is "/C:/..." and readdirSync cannot open it.
const dir = fileURLToPath(new URL("../dist/assets/", import.meta.url));
const FILE_INPUT = /type:\s*[`"']file[`"']/;
const ALLOWED = /^ProductsPage-[\w-]+\.js$/;

const offenders = readdirSync(dir)
  .filter((f) => f.endsWith(".js") && !ALLOWED.test(f))
  .filter((f) => FILE_INPUT.test(readFileSync(join(dir, f), "utf8")));

if (offenders.length) {
  console.error(`file input found outside ProductsPage: ${offenders.join(", ")}`);
  process.exit(1);
}
console.log("ok: file input only in ProductsPage");
