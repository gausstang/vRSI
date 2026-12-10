"use strict";
/**
 * Read and verify a vRSI store (format vrsi/0.1) without Python.
 * Verification covers the hash chain, gap-free sequence numbers, RFC 8785
 * canonical form, segment headers, checkpoints and sidecars. Encrypted lines are
 * verified structurally and by chain (decryption is available in Python only).
 */
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const { canonicalize } = require("./jcs");

const FORMAT = "vrsi/0.1";
const GENESIS = "0".repeat(64);

function sha256hex(buf) {
  return crypto.createHash("sha256").update(buf).digest("hex");
}

class Store {
  constructor(root) {
    this.root = path.resolve(root);
    const mpath = path.join(this.root, "vrsi.json");
    if (!fs.existsSync(mpath)) throw new Error("not a vRSI store (missing vrsi.json): " + this.root);
    this.manifest = JSON.parse(fs.readFileSync(mpath, "utf8"));
    if (this.manifest.format !== FORMAT) {
      throw new Error("unsupported store format " + this.manifest.format + " (this package reads " + FORMAT + ")");
    }
    this.storeId = this.manifest.store;
    this.encrypted = this.manifest.enc !== null && this.manifest.enc !== undefined;
  }

  segments() {
    const dir = path.join(this.root, "log");
    if (!fs.existsSync(dir)) return [];
    return fs.readdirSync(dir)
      .filter((n) => /^\d{6}\.jsonl$/.test(n))
      .map((n) => parseInt(n.slice(0, 6), 10))
      .sort((a, b) => a - b);
  }

  segmentPath(seg) {
    return path.join(this.root, "log", String(seg).padStart(6, "0") + ".jsonl");
  }

  /** Yield parsed records (encrypted ones as their outer envelope). */
  *records({ since = 0, until = Infinity, types = null, run = null } = {}) {
    for (const seg of this.segments()) {
      const data = fs.readFileSync(this.segmentPath(seg));
      for (const raw of splitLines(data)) {
        if (!raw.length) continue;
        const rec = JSON.parse(raw.toString("utf8"));
        if (rec.seq < since) continue;
        if (rec.seq >= until) return;
        if (types && !types.includes(rec.t)) continue;
        if (run !== null && rec.run !== run) continue;
        yield rec;
      }
    }
  }

  verify() {
    return verify(this);
  }
}

function splitLines(buf) {
  const out = [];
  let start = 0;
  for (let i = 0; i < buf.length; i++) {
    if (buf[i] === 0x0a) {
      out.push(buf.subarray(start, i));
      start = i + 1;
    }
  }
  if (start < buf.length) out.push(buf.subarray(start));
  return out;
}

function verify(store) {
  const rep = { ok: true, records: 0, segments: 0, encryptedLines: 0, head: GENESIS, errors: [], warnings: [] };
  const err = (m) => rep.errors.push(m);
  let prev = GENESIS;
  let expectSeq = 0;
  const segs = store.segments();
  if (segs.length && segs[0] !== 1) err("first segment is " + segs[0] + ", expected 1");
  for (let i = 1; i < segs.length; i++) if (segs[i] !== segs[i - 1] + 1) err("segment gap after " + segs[i - 1]);
  const seenIds = new Set();
  for (const seg of segs) {
    rep.segments++;
    const tag = String(seg).padStart(6, "0");
    const data = fs.readFileSync(store.segmentPath(seg));
    if (data.length && data[data.length - 1] !== 0x0a) err(tag + ": torn tail (last line has no newline)");
    const lines = splitLines(data);
    if (lines.length && data[data.length - 1] === 0x0a && lines[lines.length - 1].length === 0) lines.pop();
    let count = 0;
    let hasCkpt = false;
    lines.forEach((raw, idx) => {
      const where = tag + ":" + (idx + 1);
      let obj;
      try {
        obj = JSON.parse(raw.toString("utf8"));
      } catch (e) {
        err(where + ": not valid JSON");
        prev = sha256hex(raw);
        expectSeq++;
        return;
      }
      let canon = null;
      try { canon = Buffer.from(canonicalize(obj), "utf8"); } catch (e) { err(where + ": " + e.message); }
      if (canon && !canon.equals(raw)) err(where + ": line is not in RFC 8785 canonical form");
      if (obj === null || typeof obj !== "object" || Array.isArray(obj)) { err(where + ": not an object"); return; }
      if (obj.v !== FORMAT) err(where + ": unknown format version " + obj.v);
      if (obj.prev !== prev) err(where + ": hash chain broken (prev mismatch)");
      if (obj.seq !== expectSeq) err(where + ": seq " + obj.seq + ", expected " + expectSeq);
      if (hasCkpt) err(where + ": record after checkpoint");
      if (obj.t === "enc") {
        rep.encryptedLines++;
        if (!store.encrypted) err(where + ": encrypted line in an unencrypted store");
        if (typeof obj.ct !== "string" || typeof obj.kid !== "string") err(where + ": malformed encrypted line");
      } else {
        if (store.encrypted && obj.t !== "seg" && obj.t !== "checkpoint") err(where + ": plaintext record in an encrypted store");
        if (seenIds.has(obj.id)) err(where + ": duplicate id");
        seenIds.add(obj.id);
        if (idx === 0 && obj.t !== "seg") err(where + ": segment must start with a seg record");
        if (obj.t === "seg") {
          if (idx !== 0) err(where + ": seg record not at segment start");
          if (obj.seg !== seg) err(where + ": seg number does not match file");
          if (obj.store !== store.storeId) err(where + ": store id mismatch");
        }
        if (obj.t === "checkpoint") {
          hasCkpt = true;
          if (obj.count !== count) err(where + ": checkpoint count mismatch");
          if (obj.last !== prev) err(where + ": checkpoint last-hash mismatch");
        }
      }
      prev = sha256hex(raw);
      expectSeq++;
      count++;
      rep.records++;
    });
    const cpath = path.join(store.root, "log", tag + ".ckpt");
    if (fs.existsSync(cpath)) {
      let ck = null;
      try { ck = JSON.parse(fs.readFileSync(cpath, "utf8")); } catch (e) { ck = null; }
      if (ck === null || typeof ck !== "object" || Array.isArray(ck)) {
        err(tag + ": checkpoint sidecar is damaged (not a JSON object)");
      } else {
        if (ck.last !== prev || ck.lines !== count) err(tag + ": checkpoint sidecar mismatch (segment truncated or altered)");
        if (ck.seg !== seg || ck.bytes !== data.length || ck.next_seq !== expectSeq) {
          err(tag + ": checkpoint sidecar does not describe this segment (seg, bytes or next_seq differ)");
        }
        if (!hasCkpt) err(tag + ": sidecar exists but checkpoint record missing");
      }
    } else if (seg !== segs[segs.length - 1]) {
      rep.warnings.push(tag + ": closed without checkpoint sidecar");
    } else if (!hasCkpt) {
      rep.warnings.push(tag + ": active or unclean segment (no checkpoint yet)");
    }
  }
  rep.head = prev;
  rep.ok = rep.errors.length === 0;
  return rep;
}

module.exports = { Store, verify, sha256hex, FORMAT, GENESIS };
