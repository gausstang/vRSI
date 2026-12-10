# vrsi-center

The centre node of [vRSI](../../README.md): one page for the metrics of many sub-nodes, and the command with which a
sub-node sends them. It is a separate package so that `vrsi` itself holds no code that listens beyond its own machine
and no code that connects to another one.

```bash
pip install vrsi-center            # on the centre's machine and on every sub-node that sends
vrsi-center cert NAME --out DIR    # key material for the link (needs "vrsi[crypto]"), or use OpenSSL
vrsi-center serve DIR              # the centre node: TLS 1.3, login
vrsi-center uplink STORE --center HOST:PORT --cert node.pem --key node.key --center-cert center.pem
```

What is sent is the metrics table only (numbers per run and stage, `vrsi metrics STORE`); records, artifacts and logs
stay on the sub-node. The link is TLS 1.3 with certificates pinned on both sides. The centre node must run in another
container or machine than its sub-nodes.

Guide: [docs/center.md](../../docs/center.md). Security: [docs/security.md](../../docs/security.md).
