import os
from pathlib import Path, PureWindowsPath
from fastapi import UploadFile
from starlette.concurrency import run_in_threadpool

from ..utils.path import validate_path
from ..config import settings


class UploadTooLargeError(ValueError):
    """文件超过单文件上传上限。"""


def validate_upload_size(size: int) -> None:
    if size > settings.max_upload_size:
        raise UploadTooLargeError(f"文件过大（最大 {settings.max_upload_size // (1024 * 1024)} MB）")


async def save_upload_file(
    upload_file: UploadFile,
    destination: str
) -> dict:
    """
    保存上传的文件

    Args:
        upload_file: 上传的文件对象
        destination: 目标目录（相对于根目录）

    Returns:
        包含文件信息的字典
    """
    # 验证目标路径
    dest_path = validate_path(destination, settings.root_path)

    if not dest_path.exists():
        raise FileNotFoundError(f"目标目录不存在: {destination}")

    if not dest_path.is_dir():
        raise NotADirectoryError(f"目标不是目录: {destination}")

    filename = upload_file.filename
    if (
        not filename or filename in (".", "..") or "\x00" in filename
        or PureWindowsPath(filename).name != filename
    ):
        raise ValueError("上传文件名无效")
    if os.name == "nt":
        is_reserved = getattr(os.path, "isreserved", None)
        reserved_name = is_reserved(filename) if is_reserved else PureWindowsPath(filename).is_reserved()
        if reserved_name or ":" in filename or filename.endswith((".", " ")):
            raise ValueError("上传文件名无效")

    if upload_file.size is not None:
        validate_upload_size(upload_file.size)

    original_path = dest_path / filename
    file_path = original_path
    counter = 1
    while True:
        if not os.path.lexists(file_path):
            try:
                output = file_path.open("xb")
                break
            except FileExistsError:
                pass
        file_path = dest_path / f"{original_path.stem}_{counter}{original_path.suffix}"
        counter += 1

    file_size = 0
    complete = False
    try:
        with output:
            while chunk := await upload_file.read(1024 * 1024):
                file_size += len(chunk)
                validate_upload_size(file_size)
                await run_in_threadpool(output.write, chunk)
        complete = True
    finally:
        if not complete:
            file_path.unlink(missing_ok=True)

    return {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "file_size": file_size,
        "success": True
    }


async def upload_multiple_files(
    files: list[UploadFile],
    destination: str
) -> list[dict]:
    """
    上传多个文件

    Args:
        files: 上传的文件列表
        destination: 目标目录

    Returns:
        上传结果列表
    """
    results = []

    for file in files:
        try:
            result = await save_upload_file(file, destination)
            results.append({
                **result,
                "original_filename": file.filename,
                "message": "上传成功"
            })
        except Exception as e:
            results.append({
                "success": False,
                "original_filename": file.filename,
                "message": str(e)
            })

    return results
