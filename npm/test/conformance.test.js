"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");
const { Store, canonicalize, bitset } = require("../lib");

const CONF = process.env.VRSI_CONFORMANCE || path.join(__dirname, "..", "..", "conformance");

test("valid store verifies and matches the reference head", () => {
  const st = new Store(path.join(CONF, "valid", "basic"));
  const rep = st.verify();
  assert.deepStrictEqual(rep.errors, []);
  const exp = JSON.parse(fs.readFileSync(path.join(CONF, "valid", "basic.expected.json"), "utf8"));
  assert.strictEqual(rep.records, exp.records);
  assert.strictEqual(rep.head, exp.head);
  assert.deepStrictEqual([...st.records()].map((r) => r.t), exp.types);
});

const expected = JSON.parse(fs.readFileSync(path.join(CONF, "invalid", "expected.json"), "utf8"));
for (const name of Object.keys(expected).sort()) {
  test("invalid store fails: " + name, () => {
    const rep = new Store(path.join(CONF, "invalid", name)).verify();
    assert.strictEqual(rep.ok, false);
    assert.ok(rep.errors.some((e) => e.includes(expected[name])), JSON.stringify(rep.errors));
  });
}

test("JCS and bitset vectors", () => {
  const v = JSON.parse(fs.readFileSync(path.join(CONF, "vectors", "vectors.json"), "utf8"));
  for (const c of v.jcs) assert.strictEqual(canonicalize(JSON.parse(c.input)), c.canonical);
  for (const c of v.bitset) {
    const bools = new Array(c.n).fill(false);
    c.indices.forEach((i) => { bools[i] = true; });
    assert.strictEqual(bitset.encode(bools), c.b64);
    assert.deepStrictEqual(bitset.indices(bitset.decode(c.b64, c.n)), c.indices);
  }
});

test("canonicalize rejects unsafe values", () => {
  assert.throws(() => canonicalize(NaN));
  assert.throws(() => canonicalize(2 ** 53));
  assert.throws(() => canonicalize("\ud800"));
  assert.strictEqual(canonicalize({ b: [1, 2.5, null], a: -0 }), '{"a":0,"b":[1,2.5,null]}');
});

test("CLI verify exit codes", () => {
  const bin = path.join(__dirname, "..", "bin", "vrsi.js");
  const ok = spawnSync(process.execPath, [bin, "verify", path.join(CONF, "valid", "basic")], { encoding: "utf8" });
  assert.strictEqual(ok.status, 0, ok.stdout + ok.stderr);
  const bad = spawnSync(process.execPath, [bin, "verify", path.join(CONF, "invalid", "edited-field")], { encoding: "utf8" });
  assert.strictEqual(bad.status, 1);
  const missing = spawnSync(process.execPath, [bin, "verify", path.join(os.tmpdir(), "no-such-vrsi")], { encoding: "utf8" });
  assert.strictEqual(missing.status, 3);
});

test("a damaged or mismatching checkpoint sidecar is reported, not thrown", () => {
  const src = path.join(CONF, "valid", "basic");
  for (const [name, change] of [
    ["garbage", () => "xx"],
    ["array", () => "[]"],
    ["bytes", (ck) => JSON.stringify(Object.assign(ck, { bytes: 1 }))],
    ["next_seq", (ck) => JSON.stringify(Object.assign(ck, { next_seq: 0 }))],
    ["seg", (ck) => JSON.stringify(Object.assign(ck, { seg: 9 }))],
  ]) {
    const dst = fs.mkdtempSync(path.join(os.tmpdir(), "vrsi-ckpt-"));
    fs.cpSync(src, dst, { recursive: true });
    const cpath = path.join(dst, "log", "000001.ckpt");
    fs.writeFileSync(cpath, change(JSON.parse(fs.readFileSync(cpath, "utf8"))));
    const rep = new Store(dst).verify();
    assert.strictEqual(rep.ok, false, name);
    assert.ok(rep.errors.some((e) => e.includes("sidecar")), name + ": " + JSON.stringify(rep.errors));
    fs.rmSync(dst, { recursive: true, force: true });
  }
});
