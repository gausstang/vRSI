# vrsi (npm)

JavaScript companion of [vRSI](https://github.com/gausstang/vRSI), "Visible and Verifiable Recursive Self-Improvement":
read and verify vRSI stores from Node.js, and run the Python CLI from npm scripts.

* **No dependencies, no install scripts, no network access.** Node.js ≥ 18.
* Passes the same conformance suite as the Python package, byte for byte.
* Does **not** install Python. Commands other than `verify`, `cat` and `info` need `pip install vrsi`.

```bash
npm install @vrsi/vrsi          # library
npm install -g @vrsi/vrsi       # CLI
```

## CLI

```bash
vrsi verify ./store [--json]     # native JS: hash chain, canonical form, sequence, checkpoints
vrsi cat ./store [--type eval]   # native JS: print records (encrypted records stay encrypted)
vrsi info ./store                # native JS: store manifest
vrsi serve ./store               # forwarded to `python -m vrsi serve ./store`
```

Set `VRSI_PYTHON=/path/to/python` to choose the interpreter used for forwarded commands.

## Library

```js
const vrsi = require("@vrsi/vrsi");

const store = new vrsi.Store("./store");
const report = store.verify();                 // { ok, errors, records, segments, ... }
for (const rec of store.records({ types: ["eval"] })) {
  const bits = vrsi.core.bitset.decode(rec.bits, rec.n);   // LSB-first little-endian base64 bitset -> booleans
}
vrsi.canonicalize({ b: 1, a: [1.5, "x"] });    // RFC 8785 JSON Canonicalization Scheme
```

Encrypted stores are verified at the ciphertext level; decryption is only available in the Python package.

The data format is specified in
[docs/data-format.md](https://github.com/gausstang/vRSI/blob/main/docs/data-format.md).

License: Apache-2.0.
