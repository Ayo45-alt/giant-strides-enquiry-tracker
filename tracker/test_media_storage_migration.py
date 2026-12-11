from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from botocore.exceptions import ClientError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings


class InMemoryStorage:
    def __init__(self):
        self.files = {}

    def exists(self, name):
        return name in self.files

    def open(self, name, mode="rb"):
        if mode != "rb":
            raise ValueError("Only read mode is supported by this test storage.")
        return BytesIO(self.files[name])

    def save(self, name, content):
        self.files[name] = content.read()
        return name


class MigrateMediaToBucketCommandTests(SimpleTestCase):
    def setUp(self):
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.media_root = Path(self.temp_dir.name)

        (self.media_root / "tutor_cvs").mkdir()
        (self.media_root / "tutor_cvs" / "sample.pdf").write_bytes(
            b"private cv contents"
        )

    @override_settings(USE_RAILWAY_BUCKET=True)
    @patch(
        "tracker.management.commands.migrate_media_to_bucket.default_storage"
    )
    def test_uploads_and_verifies_files_then_skips_matching_objects(
        self,
        storage,
    ):
        memory_storage = InMemoryStorage()
        storage.exists.side_effect = memory_storage.exists
        storage.open.side_effect = memory_storage.open
        storage.save.side_effect = memory_storage.save

        with override_settings(MEDIA_ROOT=self.media_root):
            call_command("migrate_media_to_bucket")
            call_command("migrate_media_to_bucket")

        self.assertEqual(
            memory_storage.files,
            {"tutor_cvs/sample.pdf": b"private cv contents"},
        )
        self.assertEqual(storage.save.call_count, 1)

    @override_settings(USE_RAILWAY_BUCKET=True)
    @patch(
        "tracker.management.commands.migrate_media_to_bucket.default_storage"
    )
    def test_dry_run_does_not_upload(self, storage):
        memory_storage = InMemoryStorage()
        storage.exists.side_effect = memory_storage.exists

        with override_settings(MEDIA_ROOT=self.media_root):
            call_command("migrate_media_to_bucket", dry_run=True)

        storage.save.assert_not_called()

    @override_settings(USE_RAILWAY_BUCKET=True)
    @patch(
        "tracker.management.commands.migrate_media_to_bucket.default_storage"
    )
    def test_conflicting_object_is_not_overwritten(self, storage):
        memory_storage = InMemoryStorage()
        memory_storage.files["tutor_cvs/sample.pdf"] = b"different contents"
        storage.exists.side_effect = memory_storage.exists
        storage.open.side_effect = memory_storage.open

        with override_settings(MEDIA_ROOT=self.media_root):
            with self.assertRaises(CommandError):
                call_command("migrate_media_to_bucket")

        self.assertEqual(
            memory_storage.files["tutor_cvs/sample.pdf"],
            b"different contents",
        )
        storage.save.assert_not_called()

    @override_settings(USE_RAILWAY_BUCKET=False)
    def test_requires_bucket_storage_to_be_enabled(self):
        with override_settings(MEDIA_ROOT=self.media_root):
            with self.assertRaises(CommandError):
                call_command("migrate_media_to_bucket")

    @override_settings(USE_RAILWAY_BUCKET=True)
    @patch(
        "tracker.management.commands.migrate_media_to_bucket.default_storage"
    )
    def test_reports_bucket_credential_errors_without_uploading(
        self,
        storage,
    ):
        storage.exists.side_effect = ClientError(
            {
                "Error": {"Code": "InvalidAccessKeyId"},
                "ResponseMetadata": {"HTTPStatusCode": 403},
            },
            "HeadObject",
        )

        with override_settings(MEDIA_ROOT=self.media_root):
            with self.assertRaisesMessage(
                CommandError,
                "Verify the bucket's S3 credentials and permissions.",
            ):
                call_command("migrate_media_to_bucket")

        storage.save.assert_not_called()
