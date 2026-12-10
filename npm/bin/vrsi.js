#!/usr/bin/env node
"use strict";
/* vrsi CLI for Node. `verify`, `cat` and `info` run natively in JavaScript;
   every other command is forwarded to the Python CLI (`python -m vrsi`). */
const path = require("path");
const { Store, runPython, version } = require("../lib");

const NATIVE = ["verify", "cat", "info"];

function usage() {
  console.log("vrsi (npm) " + version + "\n" +
    "  vrsi verify <store> [--json]   verify a store in JavaScript (no Python needed)\n" +
    "  vrsi cat <store> [--type T]    print records (encrypted ones stay encrypted)\n" +
    "  vrsi info <store>              print the store manifest\n" +
    "  vrsi <any other command>       forwarded to the Python vRSI CLI (pip install vrsi)");
}

function main(argv) {
  const [cmd, ...rest] = argv;
  if (!cmd || cmd === "-h" || cmd === "--help") { usage(); return cmd ? 0 : 2; }
  if (cmd === "--version") { console.log("vrsi (npm) " + version); return 0; }
  if (!NATIVE.includes(cmd) || rest.includes("--python")) {
    const r = runPython(argv.filter((a) => a !== "--python"));
    if (r.error) console.error("error: " + r.error);
    return r.status;
  }
  const storeArg = rest.find((a) => !a.startsWith("--"));
  if (!storeArg) { usage(); return 2; }
  let store;
  try { store = new Store(path.resolve(storeArg)); } catch (e) { console.error("error: " + e.message); return 3; }
  if (cmd === "info") { console.log(JSON.stringify(store.manifest, null, 2)); return 0; }
  if (cmd === "cat") {
    const ti = rest.indexOf("--type");
    const types = ti >= 0 ? [rest[ti + 1]] : null;
    for (const r of store.records({ types })) process.stdout.write(JSON.stringify(r) + "\n");
    return 0;
  }
  const rep = store.verify();
  if (rest.includes("--json")) console.log(JSON.stringify(rep, null, 2));
  else {
    console.log((rep.ok ? "OK" : "FAILED") + ": " + rep.records + " records in " + rep.segments + " segments, head " + rep.head);
    if (store.encrypted) console.log("note: encrypted lines checked by chain and structure only");
    rep.warnings.forEach((w) => console.log("warning: " + w));
    rep.errors.forEach((e) => console.log("error: " + e));
  }
  return rep.ok ? 0 : 1;
}

process.exitCode = main(process.argv.slice(2));
