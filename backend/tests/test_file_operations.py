import asyncio
import io
import json
import os
from pathlib import Path
import tempfile
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from urllib.parse import urlencode
import zipfile

from fastapi import UploadFile

with patch.dict(os.environ, {"SECRET_KEY": "local-test-key", "PASSWORD": "local-test-password", "USERNAME": "tester"}):
    from app.auth.security import create_access_token, get_password_hash, verify_password
    from app.config import settings
    from app.main import app
    from app.services.file_service import batch_move_files, create_download_archive, delete_file, list_files
    from app.services.upload_service import UploadTooLargeError, save_upload_file


class ManagedFiles:
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(directory.cleanup)
        self.temp = Path(directory.name)
        self.root = self.temp / "managed"
        self.root.mkdir()
        root_setting = patch.object(settings, "root_path", str(self.root))
        root_setting.start()
        self.addCleanup(root_setting.stop)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


class FileOperationTests(ManagedFiles, TestCase):
    def test_configured_root_is_protected_even_when_relative(self):
        data = self.write("keep.txt", "keep")
        with patch.object(settings, "root_path", str(self.root.relative_to(Path.cwd()))):
            with self.assertRaises(PermissionError):
                delete_file("")
            self.assertEqual(batch_move_files(["."], "/", overwrite=True)[:2], (0, 1))
        self.assertTrue(data.is_file())

    def test_same_location_move_preserves_source(self):
        data = self.write("keep.txt", "keep")
        self.assertEqual(batch_move_files(["keep.txt"], "/", overwrite=True)[:2], (0, 1))
        self.assertEqual(data.read_text(), "keep")

    def test_failed_overwrite_restores_previous_target(self):
        source = self.write("source/item.txt", "new")
        target = self.write("target/item.txt", "previous")
        rename = Path.rename

        def fail_source_rename(path, destination):
            if path == source:
                raise PermissionError("模拟移动失败")
            return rename(path, destination)

        with patch.object(Path, "rename", fail_source_rename):
            self.assertEqual(batch_move_files(["source/item.txt"], "target", overwrite=True)[:2], (0, 1))
        self.assertEqual(source.read_text(), "new")
        self.assertEqual(target.read_text(), "previous")

    def test_overwrite_moves_file(self):
        source = self.write("source/item.txt", "new")
        target = self.write("target/item.txt", "previous")
        self.assertEqual(batch_move_files(["source/item.txt"], "target", overwrite=True)[:2], (1, 0))
        self.assertFalse(source.exists())
        self.assertEqual(target.read_text(), "new")

    def test_archive_preserves_unicode_names(self):
        source = self.write("files/记录.txt", "sample")
        with patch.object(tempfile, "tempdir", str(self.temp)):
            zip_path, count = create_download_archive([source.parent], include_directory_name=False)
        with zipfile.ZipFile(zip_path) as archive:
            self.assertEqual(count, 1)
            self.assertEqual(archive.namelist(), ["记录.txt"])
            self.assertEqual(archive.read("记录.txt"), b"sample")

    def test_archive_skips_symlinks_and_delete_keeps_target(self):
        source = self.write("files/notes.txt", "sample")
        link = source.with_name("alias.txt")
        try:
            link.symlink_to(source)
        except OSError:
            self.skipTest("当前环境无法创建符号链接")

        with patch.object(tempfile, "tempdir", str(self.temp)):
            zip_path, count = create_download_archive([source.parent], include_directory_name=False)
        with zipfile.ZipFile(zip_path) as archive:
            self.assertEqual(count, 1)
            self.assertEqual(archive.namelist(), ["notes.txt"])
        delete_file("files/alias.txt")
        self.assertFalse(link.is_symlink())
        self.assertTrue(source.is_file())

    def test_long_password_checks_full_value(self):
        password = "远程文件管理" * 10
        encoded = get_password_hash(password)
        self.assertTrue(verify_password(password, encoded))
        self.assertFalse(verify_password(password[:-1], encoded))


class UploadAndApiTests(ManagedFiles, IsolatedAsyncioTestCase):
    async def test_concurrent_uploads_with_same_name_keep_both_files(self):
        async def upload(content):
            with io.BytesIO(content) as body:
                return await save_upload_file(UploadFile(body, filename="notes.txt"), "/")

        results = await asyncio.gather(upload(b"first"), upload(b"second"))
        self.assertEqual({result["file_name"] for result in results}, {"notes.txt", "notes_1.txt"})
        self.assertEqual({Path(result["file_path"]).read_bytes() for result in results}, {b"first", b"second"})

    async def test_streaming_size_limit_removes_incomplete_upload(self):
        with patch.object(settings, "max_upload_size", 4), io.BytesIO(b"oversize") as body:
            with self.assertRaises(UploadTooLargeError):
                await save_upload_file(UploadFile(body, filename="notes.txt"), "/")
        self.assertFalse((self.root / "notes.txt").exists())

    async def test_openclaw_folder_is_listed(self):
        self.write(".openclaw/notes.txt", "sample")
        self.assertEqual([entry.name for entry in await list_files()], [".openclaw"])
        self.assertEqual([entry.path for entry in await list_files(".openclaw")], [".openclaw/notes.txt"])

    async def test_login_and_multipart_upload(self):
        form = urlencode({"username": settings.username, "password": settings.password}).encode()
        status, _, body = await self.request(
            "/api/auth/login", method="POST", data=form,
            content_type="application/x-www-form-urlencoded"
        )
        self.assertEqual(status, 200, body)
        token = json.loads(body)["access_token"]

        multipart = (
            b"--test-boundary\r\n"
            b'Content-Disposition: form-data; name="file"; filename="notes.txt"\r\n'
            b"Content-Type: text/plain\r\n\r\n"
            b"sample\r\n--test-boundary--\r\n"
        )
        status, _, body = await self.request(
            "/api/upload/", token, method="POST", data=multipart,
            content_type="multipart/form-data; boundary=test-boundary", path="/"
        )
        self.assertEqual(status, 200, body)
        self.assertEqual((self.root / "notes.txt").read_bytes(), b"sample")

    async def test_folder_download_cleans_temporary_archive(self):
        self.write("档案/notes.txt", "sample")
        token = create_access_token({"sub": settings.username})
        with patch.object(tempfile, "tempdir", str(self.temp)):
            status, headers, body = await self.request("/api/files/download-folder", token, path="档案")
        self.assertEqual(status, 200)
        self.assertIn(b"filename*=utf-8''", headers[b"content-disposition"])
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertEqual(archive.read("notes.txt"), b"sample")
        self.assertEqual(list(self.temp.glob("*.zip")), [])

    async def test_protected_routes_and_unicode_media(self):
        self.write("中文.svg", "<svg xmlns='http://www.w3.org/2000/svg'/>")
        status, _, _ = await self.request("/api/auth/me")
        self.assertEqual(status, 401)

        token = create_access_token({"sub": settings.username})
        status, _, body = await self.request("/api/auth/me", token)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["username"], settings.username)

        status, headers, body = await self.request("/api/files/preview/stream", token, path="中文.svg")
        self.assertEqual(status, 200)
        self.assertIn(b"filename*=utf-8''", headers[b"content-disposition"])
        self.assertEqual(headers[b"cache-control"], b"private, no-store")
        self.assertTrue(body.startswith(b"<svg"))

    async def request(self, endpoint, token=None, *, method="GET", data=b"", content_type=None, **params):
        messages = []
        headers = [(b"authorization", f"Bearer {token}".encode())] if token else []
        if content_type:
            headers.append((b"content-type", content_type.encode()))
        request_sent = False
        response_finished = asyncio.Event()

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": data, "more_body": False}
            await response_finished.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                response_finished.set()

        await app(
            {"type": "http", "http_version": "1.1", "method": method, "scheme": "http", "path": endpoint,
             "root_path": "", "headers": headers, "query_string": urlencode(params).encode()},
            receive, send
        )
        start, *body = messages
        return start["status"], dict(start["headers"]), b"".join(part["body"] for part in body)
