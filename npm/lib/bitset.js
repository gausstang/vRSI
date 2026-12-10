"use strict";
/** vRSI bitsets: item i is bit (i % 8), least significant first, of byte floor(i / 8); base64. */

function decode(b64, n) {
  const bytes = Buffer.from(b64, "base64");
  if (bytes.toString("base64") !== b64) throw new Error("invalid base64 bitset");
  if (bytes.length !== Math.ceil(n / 8)) throw new Error("bitset length does not match n");
  const out = new Array(n);
  for (let i = 0; i < n; i++) out[i] = ((bytes[i >> 3] >> (i & 7)) & 1) === 1;
  for (let i = n; i < bytes.length * 8; i++) {
    if ((bytes[i >> 3] >> (i & 7)) & 1) throw new Error("padding bits beyond n must be zero");
  }
  return out;
}

function encode(bools) {
  const bytes = Buffer.alloc(Math.ceil(bools.length / 8));
  bools.forEach((b, i) => { if (b) bytes[i >> 3] |= 1 << (i & 7); });
  return bytes.toString("base64");
}

function indices(bools) {
  const out = [];
  bools.forEach((b, i) => { if (b) out.push(i); });
  return out;
}

module.exports = { decode, encode, indices };
