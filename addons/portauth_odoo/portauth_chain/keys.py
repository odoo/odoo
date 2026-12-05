"""Generate the five buyer signing keys and load them from environment variables.

Private keys never touch the repository: `generate` writes them to the ignored
`.portauth/keys.env`, and every consumer reads them back from the environment.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping

from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from odoo.addons.portauth_odoo.portauth_chain.profiles import AGENTS, BUYER_ISSUER_ID

KEY_NAMES = ("buyer_issuer", "coordinator", "procurement", "ap", "payments")
DEFAULT_OUT_DIR = Path(".portauth")


class KeyConfigError(RuntimeError):
    """A signing key is missing from, or unreadable in, the environment."""


def env_var(name: str) -> str:
    return f"PORTAUTH_KEY_{name.upper()}"


def kid_for(name: str) -> str:
    if name == "buyer_issuer":
        return f"{BUYER_ISSUER_ID}/buyer-1"
    return f"{AGENTS[name]}#key-1"


def generate_private_jwk(kid: str) -> dict[str, Any]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = ECAlgorithm.to_jwk(private_key, as_dict=True)
    jwk.update({"kid": kid, "alg": "ES256", "use": "sig"})
    return jwk


def public_jwk(private_jwk: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in private_jwk.items() if k != "d"}


def encode_env_value(jwk: dict[str, Any]) -> str:
    raw = json.dumps(jwk, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def load_private_jwk(name: str, environ: Mapping[str, str] = os.environ) -> dict[str, Any]:
    var = env_var(name)
    value = environ.get(var)
    if not value:
        raise KeyConfigError(f"{var} is not set; run `python -m portauth_chain.keys generate` and source .portauth/keys.env")
    try:
        padded = value + "=" * (-len(value) % 4)
        jwk = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (binascii.Error, UnicodeError, ValueError):
        raise KeyConfigError(f"{var} is not a base64url-encoded JWK") from None
    if not isinstance(jwk, dict) or jwk.get("kty") != "EC" or "d" not in jwk:
        raise KeyConfigError(f"{var} does not hold an EC private JWK")
    return jwk


def generate_key_files(out_dir: Path = DEFAULT_OUT_DIR, force: bool = False) -> Path:
    env_file = out_dir / "keys.env"
    if env_file.exists() and not force:
        raise FileExistsError(f"{env_file} already exists; pass --force to replace every key")

    jwks_dir = out_dir / "jwks"
    jwks_dir.mkdir(parents=True, exist_ok=True)
    # Public keys are served by a different container UID, including when setup
    # uses umask 077 to protect API keys and the private environment file.
    jwks_dir.chmod(0o755)
    lines = []
    for name in KEY_NAMES:
        jwk = generate_private_jwk(kid_for(name))
        lines.append(f"export {env_var(name)}='{encode_env_value(jwk)}'")
        public_file = jwks_dir / f"{name}.json"
        public_file.write_text(
            json.dumps({"keys": [public_jwk(jwk)]}, indent=2) + "\n", encoding="utf-8"
        )
        public_file.chmod(0o644)

    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env_file.chmod(0o600)
    return env_file


def issuer_key_sql(private_jwk: dict[str, Any]) -> str:
    """SQL that makes PortAuth's issuer sign with the buyer key from now on."""
    kid = private_jwk["kid"].replace("'", "''")
    public = json.dumps(public_jwk(private_jwk), sort_keys=True)
    private = json.dumps(private_jwk, sort_keys=True)
    return (
        "BEGIN;\n"
        "UPDATE portauth_signing_keys SET active = FALSE, rotated_at = NOW() WHERE active = TRUE;\n"
        "INSERT INTO portauth_signing_keys (kid, algorithm, public_jwk, private_jwk, active)\n"
        f"VALUES ('{kid}', 'ES256', '{public}', '{private}', TRUE)\n"
        "ON CONFLICT (kid) DO UPDATE SET active = TRUE, rotated_at = NULL,\n"
        "  public_jwk = EXCLUDED.public_jwk, private_jwk = EXCLUDED.private_jwk;\n"
        "COMMIT;\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="write .portauth/keys.env and public JWKS files")
    generate.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    generate.add_argument("--force", action="store_true", help="replace existing keys")
    commands.add_parser("issuer-sql", help="print SQL installing PORTAUTH_KEY_BUYER_ISSUER into PortAuth")
    args = parser.parse_args(argv)

    try:
        if args.command == "generate":
            env_file = generate_key_files(args.out, args.force)
            print(f"Wrote {len(KEY_NAMES)} keys to {env_file} (mode 600). Load them with: source {env_file}")
        else:
            sys.stdout.write(issuer_key_sql(load_private_jwk("buyer_issuer")))
    except (FileExistsError, KeyConfigError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
