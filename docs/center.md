# Centre node: several RSI processes on one page

**English** · [简体中文](zh-CN/center.md) · [日本語](ja/center.md) · [한국어](ko/center.md) · [Español](es/center.md) · [Deutsch](de/center.md) · [Français](fr/center.md)

One dashboard shows one store. To watch several RSI processes at once, each machine keeps its dashboard (a **sub-node**) and sends its numbers to a **centre node**, a separate program with its own page. The centre shows numbers only. Records, artifacts and logs never leave the sub-node.

## 1. What a sub-node sends

One table, the same one `vrsi metrics` prints and both pages export as CSV (format `vrsi-metrics/1`):

```
store,snapshot,run,template,stage,metric,field,value,of
01a25545-8bc1-751a-970b-ed3106b7af55,54,,,,verified,,1,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,count,,120,
01a25545-8bc1-751a-970b-ed3106b7af55,54,exp-1,hf-lora,train_log,latest,loss,0.41,120
```

* `store` is the store's random identifier, `snapshot` how many records were read.
* The first row says whether the store verifies (`verified`: 1 or 0).
* A run set up from a [template](templates.md) has one `count` row per stage and one row per tile of the template (`latest`, `mean`, `min`, `max`, `sum` of a number field; `of` = how many records had the field). Any other run has one `count` row per record type.
* Nothing else exists in the format. The centre reads every cell strictly: a number where a number belongs, a metric from the list above, names of at most 128 characters without control characters. A log line, another column or a longer text is refused as a whole.

**Names leave the sub-node**: the names of runs, templates, stages and fields are sent as written. Do not put personal data into them.

```bash
vrsi metrics ./store --out metrics.csv           # the same table from the command line
```

## 2. Set up

The centre node and the sender are a package of their own, `vrsi-center`, with the command `vrsi-center`. Install it on the centre's machine and on every sub-node that sends. `vrsi` itself has no code that listens beyond its own machine or connects to another one; a machine without `vrsi-center` cannot send anything.

```bash
python -m pip install vrsi-center                # brings vrsi in the same version
```

Each side makes a key and a certificate and gives the certificate to the other side. `vrsi-center cert` needs the optional package (`pip install "vrsi[crypto]"`); without it the command prints the equivalent `openssl` line. Certificates from your own tooling work too, as long as the key is elliptic-curve (P-256 or Ed25519).

```bash
# on the machine or in the container of the centre
vrsi-center cert center --out /srv/vrsi-center          # center.key (stays here) and center.pem
mkdir /srv/vrsi-center/nodes

# on every sub-node
vrsi-center cert gpu-box-1 --out ~/.vrsi-link           # gpu-box-1.key (stays here) and gpu-box-1.pem

# exchange the .pem files (they are not secret):
#   gpu-box-1.pem  ->  centre:   /srv/vrsi-center/nodes/gpu-box-1.pem
#   center.pem     ->  sub-node: ~/.vrsi-link/center.pem
```

Start the centre. It listens on all addresses of its machine by default (`--host` to choose one), because receiving from other machines is what it is for. The file name in `nodes/` is the name the page shows; adding or removing a sub-node needs a restart.

```bash
vrsi-center serve /srv/vrsi-center --port 8766         # https://<address of the centre>:8766/
```

Start the uplink on the sub-node. It is a process of its own, off unless you start it, and it sends only to the address you give.

```bash
vrsi-center uplink ./store --center centre.example:8766 \
    --cert ~/.vrsi-link/gpu-box-1.pem --key ~/.vrsi-link/gpu-box-1.key \
    --center-cert ~/.vrsi-link/center.pem        # every 30 s; --interval N, --once
vrsi serve ./store                               # the sub-node's own dashboard, as before
```

## 3. Login

Both pages need a login: the sub-node dashboard (`vrsi serve`) and the centre.

* A new dashboard starts with user name `admin` and password `admin`. **Change both** under *Account* at the bottom of the page. Until then the page and the start-up output show a warning; the default login keeps working.
* The password is not stored. The file holds a random salt and the scrypt hash (N=2^15, r=8, p=1) per user: `<store>/keys/dashboard-users.json` for a sub-node, `<directory>/center-users.json` for the centre, readable by the owner only.
* Wrong passwords are counted per user name and per address they come from: five within a minute lock that pair for a minute, so a stranger's wrong passwords do not lock you out from your own address. At most two password checks run at once; a further login at that moment is answered `429` and can simply be repeated.
* A login is a session cookie (`HttpOnly`, `SameSite=Strict`, on the centre also `Secure`), valid for 8 hours and gone when the server restarts. Changing user name or password ends all other sessions.
* Forgotten password: stop the server, delete the users file, start again. The login is `admin` / `admin` again.

## 4. The encrypted link

* TLS 1.3 only, from the Python standard library. Earlier versions and plain HTTP get no answer.
* No certificate authority and no host names: each side accepts exactly the certificate file it was given (pinning). The sub-node checks the centre's certificate, the centre checks the sub-node's.
* Certificates with an RSA key are refused at start-up.
* The centre's page uses the same certificate. A browser does not know it and shows a warning until you import `center.pem` as trusted or put the centre behind your own reverse proxy.
* At start-up the centre prints the SHA-256 fingerprint of its certificate. Before you accept the browser's warning, compare it with the fingerprint the browser shows; otherwise someone between you and the centre could read your password.
* The private keys lie unencrypted on disk, readable by their owner only. On Windows the file mode has no effect: protect the folder with its access rights. A certificate from `vrsi-center cert` is valid for five years.
* To withdraw a sub-node, delete its file in `nodes/` and restart the centre.

## 5. Not in the same container

The centre must not share a container with a sub-node. Two checks enforce what a program can see: `vrsi-center uplink` refuses a centre address that is this machine (loopback), and the centre refuses a table whose sender has a loopback address or the centre's own address, which is the case exactly when both run in one network namespace. Two containers on one host have different addresses and are accepted. This check compares addresses and is best effort: another container that uses the host's network is refused although it is a different container, and a sender whose address is rewritten on the way (NAT) can pass although it is in the same one. Keeping the two apart remains a matter of how you deploy them.

## 6. Export

Both pages have one export: *Export metrics (CSV)*, the table above (the centre adds the columns `node` and `received`). Neither page nor the link can hand out records or JSONL. `vrsi export` on the sub-node's own command line is unchanged; it is how you feed your own data systems, and it needs access to the store itself. In an exported file, a name that begins with `=`, `+`, `-`, `@` or a tab has an apostrophe put in front, so that a spreadsheet program does not read it as a formula. What a sub-node sends is not changed.

## 7. Limits

* The centre keeps the latest table of each store (`<directory>/metrics/<node>/<store>.csv`), no history. Deleting a node's folder erases what the centre holds of it.
* The centre's page reads again every 5 seconds; a store not heard of for 2 minutes is marked.
* The centre can only watch. It has no code that opens a store and no way to send anything to a sub-node.
* Tested on one machine with the same-container checks replaced in the tests; not yet run across real containers or machines.
* The centre serves at most 64 connections at once, keeps at most 64 stores per sub-node and accepts a store's table at most every 5 seconds (`429` otherwise). A table has at most 4 MiB and 50,000 rows.
