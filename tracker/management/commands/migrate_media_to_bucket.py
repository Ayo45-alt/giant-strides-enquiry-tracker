import hashlib
from pathlib import Path

from botocore.exceptions import ClientError
from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError


CHUNK_SIZE = 1024 * 1024


def _digest_and_size(file_obj):
    digest = hashlib.sha256()
    size = 0

    while chunk := file_obj.read(CHUNK_SIZE):
        digest.update(chunk)
        size += len(chunk)

    return digest.hexdigest(), size


class Command(BaseCommand):
    help = (
        "Copy local media files to the configured Railway Bucket "
        "and verify their contents without deleting local originals."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Check the migration plan without uploading files.",
        )

    def handle(self, *args, **options):
        if not settings.USE_RAILWAY_BUCKET:
            raise CommandError(
                "Enable Railway Bucket storage with "
                "USE_RAILWAY_BUCKET=True before migrating media."
            )

        media_root = Path(settings.MEDIA_ROOT).resolve()
        if not media_root.is_dir():
            raise CommandError(
                "The local media directory does not exist."
            )

        files = sorted(
            path
            for path in media_root.rglob("*")
            if path.is_file() and not path.is_symlink()
        )

        uploaded = 0
        already_present = 0

        for path in files:
            key = path.relative_to(media_root).as_posix()

            with path.open("rb") as local_file:
                local_digest, local_size = _digest_and_size(local_file)
                local_file.seek(0)

                try:
                    object_exists = default_storage.exists(key)
                except ClientError as exc:
                    error_code = exc.response.get(
                        "Error",
                        {},
                    ).get("Code", "unknown")
                    raise CommandError(
                        "Railway Bucket rejected the configured "
                        "credentials or access ("
                        f"{error_code}). Verify the bucket's S3 "
                        "credentials and permissions."
                    ) from exc

                if object_exists:
                    with default_storage.open(key, "rb") as stored_file:
                        stored_digest, stored_size = _digest_and_size(
                            stored_file
                        )

                    if (
                        local_digest != stored_digest
                        or local_size != stored_size
                    ):
                        raise CommandError(
                            "An object already exists with different "
                            "contents. No existing object was overwritten."
                        )

                    already_present += 1
                    continue

                if options["dry_run"]:
                    uploaded += 1
                    continue

                saved_name = default_storage.save(
                    key,
                    File(local_file),
                )

                if saved_name != key:
                    raise CommandError(
                        "The storage backend changed a destination key; "
                        "the migration stopped to avoid changing file paths."
                    )

                with default_storage.open(key, "rb") as stored_file:
                    stored_digest, stored_size = _digest_and_size(
                        stored_file
                    )

                if (
                    local_digest != stored_digest
                    or local_size != stored_size
                ):
                    raise CommandError(
                        "An uploaded object did not match its local source. "
                        "The local original has been kept."
                    )

                uploaded += 1

        action = "Would upload" if options["dry_run"] else "Uploaded"
        self.stdout.write(
            self.style.SUCCESS(
                f"{action}: {uploaded}; already present and verified: "
                f"{already_present}; local originals retained."
            )
        )
