import base64
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand, CommandError


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class Command(BaseCommand):
    help = "Generate a VAPID key pair for Web Push (keep the private key secret)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--env-file",
            help="Append the keys to this .env file instead of printing them.",
        )
        parser.add_argument("--subject", default="", help="Contact for push services, e.g. mailto:you@example.com")

    def handle(self, *args, env_file=None, subject="", **options):
        key = ec.generate_private_key(ec.SECP256R1())
        private = _b64url(key.private_numbers().private_value.to_bytes(32, "big"))
        public = _b64url(
            key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        )
        lines = [f"WEBPUSH_VAPID_PUBLIC_KEY={public}", f"WEBPUSH_VAPID_PRIVATE_KEY={private}"]
        if subject:
            lines.append(f"WEBPUSH_VAPID_SUBJECT={subject}")

        if not env_file:
            self.stdout.write("\n".join(lines))
            return
        path = Path(env_file)
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        if "WEBPUSH_VAPID_PRIVATE_KEY=" in existing:
            raise CommandError(f"{path} already has VAPID keys; remove them first to replace them.")
        with path.open("a", encoding="utf-8") as fh:
            if existing and not existing.endswith("\n"):
                fh.write("\n")
            fh.write("\n".join(lines) + "\n")
        self.stdout.write(self.style.SUCCESS(f"VAPID keys written to {path}"))
