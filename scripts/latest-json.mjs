#!/usr/bin/env node
// Adds one platform to a release's latest.json, the file installed copies of Wheelie read to
// find the newest version. The Windows job writes the file; the Linux job adds its AppImage.
//
//   node scripts/latest-json.mjs <latest.json> <platform> <url> <signature-file>
//
// See docs/releasing.md.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

/** `latest` with `platform` (such as "linux-x86_64") pointing at `url`, signed by `signature`. */
export function addPlatform(latest, platform, url, signature) {
  const sig = String(signature ?? "").trim();
  if (!sig) throw new Error(`No updater signature for ${platform}. Is the TAURI_SIGNING_PRIVATE_KEY secret set?`);
  if (!/^https:\/\//.test(url)) throw new Error(`The update URL must be https: ${url}`);
  return { ...latest, platforms: { ...latest.platforms, [platform]: { signature: sig, url } } };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const [file, platform, url, sigFile] = process.argv.slice(2);
  if (!file || !platform || !url || !sigFile) {
    console.error("usage: node scripts/latest-json.mjs <latest.json> <platform> <url> <signature-file>");
    process.exit(2);
  }
  const latest = JSON.parse(readFileSync(file, "utf8"));
  writeFileSync(file, JSON.stringify(addPlatform(latest, platform, url, readFileSync(sigFile, "utf8")), null, 2) + "\n");
  console.log(readFileSync(file, "utf8"));
}
