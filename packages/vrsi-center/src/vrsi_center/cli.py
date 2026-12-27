"""The command ``vrsi-center``: ``serve`` (the centre node), ``uplink`` (a sub-node sends its
metrics) and ``cert`` (key material for the link between the two)."""

from __future__ import annotations

import argparse
import logging
import os
import ssl
import sys
from typing import List, Optional

from vrsi.cli.common import EXIT_ERROR, EXIT_OK, EXIT_USAGE, key_options, open_store, start_language, start_logging
from vrsi.core.store import StoreError

from ._version import __version__
from .texts import tr as _

log = logging.getLogger(__name__)


def cmd_serve(a: argparse.Namespace) -> int:
    from .link import LinkError
    from .server import serve
    try:
        serve(a.directory, a.host, a.port, a.lang)
    except (LinkError, ValueError, OSError, ssl.SSLError) as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


def cmd_uplink(a: argparse.Namespace) -> int:
    from .link import LinkError, certificates, client_context
    from .uplink import on_this_machine, run
    host, _sep, port = a.center.rpartition(":")
    host = host.strip("[]")
    if not host or not port.isdigit():
        print(_("error: %s") % _("--center takes HOST:PORT"), file=sys.stderr)
        return EXIT_USAGE
    if on_this_machine(host):
        print(_("error: %s") % _("the centre node must run in another container or machine than the sub-node"),
              file=sys.stderr)
        return EXIT_USAGE
    try:
        context = client_context(a.cert, a.key, a.center_cert)
        center = certificates(a.center_cert)
    except (LinkError, OSError, ssl.SSLError) as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR

    def report(ok: bool, detail: str) -> None:
        if ok:
            log.info(_("sending metrics to %s"), a.center)
        else:
            log.warning(_("metrics not sent: %s"), detail)

    try:
        sent = run(open_store(a), host, int(port), context, center, interval=a.interval, once=a.once, report=report)
    except KeyboardInterrupt:
        return EXIT_OK
    return EXIT_OK if sent else EXIT_ERROR


def cmd_cert(a: argparse.Namespace) -> int:
    from vrsi.security.crypto import CryptoUnavailable

    from .link import CERT_DAYS, LinkError, new_certificate
    try:
        key, cert = new_certificate(a.name, a.out)
    except CryptoUnavailable:
        # the same certificate without the optional package
        print(_("making a certificate needs the optional package (pip install \"vrsi[crypto]\"), "
                "or make one with OpenSSL:"), file=sys.stderr)
        print("openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days %d -subj /CN=%s "
              "-keyout %s -out %s" % (CERT_DAYS, a.name, os.path.join(a.out, a.name + ".key"),
                                      os.path.join(a.out, a.name + ".pem")), file=sys.stderr)
        return EXIT_ERROR
    except FileExistsError as exc:
        print(_("error: %s") % (_("%s exists; choose another file name") % exc), file=sys.stderr)
        return EXIT_ERROR
    except LinkError as exc:
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_USAGE
    print(_("wrote %s") % key)
    print(_("wrote %s") % cert)
    print(_("keep the .key file on this machine; give the .pem file to the other side of the link"))
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vrsi-center", description=_(
        "vRSI centre node: the metrics of many sub-nodes on one page, over an encrypted link"))
    p.add_argument("--version", action="version", version="vrsi-center " + __version__)
    sub = p.add_subparsers(dest="cmd")

    help_ = _("start the centre node: one page for the metrics of many sub-nodes (TLS 1.3, login)")
    sp = sub.add_parser("serve", help=help_, description=help_)
    sp.add_argument("directory", help=_("the centre's directory: center.pem, center.key, nodes/<name>.pem"))
    # all addresses by default: receiving from other machines is the centre's purpose
    sp.add_argument("--host", default="0.0.0.0",  # noqa: S104  # nosec B104
                    help=_("address to listen on (default: all addresses of this machine)"))
    sp.add_argument("--port", type=int, default=8766)
    sp.add_argument("--lang", metavar="LANG", help=_(
        "default interface language of the page: en, zh-CN, ja, ko, es, de or fr (else the VRSI_LANG "
        "environment variable, else the browser language; readers can always switch in the page)"))
    sp.set_defaults(fn=cmd_serve)

    help_ = _("send the store's metrics (numbers only) to a centre node over the encrypted link")
    sp = sub.add_parser("uplink", help=help_, description=help_)
    sp.add_argument("store", help=_("path to a vRSI store directory"))
    key_options(sp)
    sp.add_argument("--center", required=True, metavar="HOST:PORT", help=_("address of the centre node"))
    sp.add_argument("--cert", required=True, help=_("this sub-node's certificate (PEM)"))
    sp.add_argument("--key", required=True, help=_("this sub-node's private key (PEM)"))
    sp.add_argument("--center-cert", required=True, help=_("the centre node's certificate (PEM); no other is accepted"))
    sp.add_argument("--interval", type=float, default=30, help=_("seconds between two tables (default 30, at least 5)"))
    sp.add_argument("--once", action="store_true", help=_("send one table and stop"))
    sp.set_defaults(fn=cmd_uplink)

    help_ = _("make a private key and a certificate for the link between sub-node and centre node")
    sp = sub.add_parser("cert", help=help_, description=help_)
    sp.add_argument("name", help=_("name in the certificate and of the two files"))
    sp.add_argument("--out", default=".", help=_("directory to write NAME.key and NAME.pem to"))
    sp.set_defaults(fn=cmd_cert)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    start_language()
    start_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return int(args.fn(args))
    except (StoreError, FileNotFoundError, PermissionError, ValueError) as exc:  # the store of `uplink` cannot be opened
        print(_("error: %s") % exc, file=sys.stderr)
        return EXIT_ERROR
