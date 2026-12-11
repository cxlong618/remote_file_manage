from pathlib import Path
from typing import List, Optional, Tuple
from datetime import datetime
import aiofiles
import errno
import os
import shutil
import stat
import tempfile
import zipfile

from ..models.file import FileInfo
from ..utils.path import validate_path, get_relative_path, is_safe_path, resolve_browser_path
from ..utils.preview import get_preview_type, is_previewable
from ..config import settings


async def list_files(path: str = "") -> List[FileInfo]:
    """
    列出目录中的文件和子目录

    Args:
        path: 相对于根目录的路径

    Returns:
        文件信息列表
    """
    root = Path(settings.root_path).resolve()
    full_path = validate_path(path, settings.root_path)

    if not full_path.exists():
        raise FileNotFoundError(f"目录不存在: {path}")

    if not full_path.is_dir():
        raise NotADirectoryError(f"不是目录: {path}")

    files = []

    # 遍历目录
    for item in full_path.iterdir():
        try:
            if not is_safe_path(item, root):
                continue
            # 获取文件信息
            stat = item.stat()
            is_dir = item.is_dir()

            # 判断是否可预览
            preview_type = None
            is_file_previewable = False
            if not is_dir:
                preview_type = get_preview_type(item.name)
                is_file_previewable = is_previewable(item.name)

            file_info = FileInfo(
                name=item.name,
                path=item.relative_to(root).as_posix(),
                is_dir=is_dir,
                size=stat.st_size if not is_dir else 0,
                modified_time=datetime.fromtimestamp(stat.st_mtime),
                preview_type=preview_type,
                is_previewable=is_file_previewable
            )
            files.append(file_info)
        except (OSError, RuntimeError):
            # 跳过无权限访问的文件
            continue

    # 排序：目录在前，然后按名称排序
    files.sort(key=lambda x: (not x.is_dir, x.name.lower()))

    return files


async def get_file_info(path: str, current_path: Optional[str] = None) -> FileInfo:
    """
    获取文件详细信息

    Args:
        path: 相对于根目录的路径
        current_path: 快速跳转时所在的目录

    Returns:
        文件信息
    """
    if current_path is None:
        full_path = validate_path(path, settings.root_path)
    else:
        full_path = resolve_browser_path(path, settings.root_path, current_path)

    if not full_path.exists():
        raise FileNotFoundError(f"文件或目录不存在：{path}")

    stat = full_path.stat()
    is_dir = full_path.is_dir()

    preview_type = None
    is_file_previewable = False
    if not is_dir:
        preview_type = get_preview_type(full_path.name)
        is_file_previewable = is_previewable(full_path.name)

    return FileInfo(
        name=full_path.name,
        path=get_relative_path(full_path, Path(settings.root_path)),
        is_dir=is_dir,
        size=stat.st_size if not is_dir else 0,
        modified_time=datetime.fromtimestamp(stat.st_mtime),
        preview_type=preview_type,
        is_previewable=is_file_previewable
    )


def _remove_entry(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        path.unlink()
    else:
        shutil.rmtree(path)


def delete_file(path: str) -> bool:
    """删除目录项，保留符号链接指向的数据。"""
    full_path = validate_path(path, settings.root_path, follow_final_symlink=False)
    if full_path == Path(settings.root_path).resolve():
        raise PermissionError("不能删除根目录")

    _remove_entry(full_path)
    return True


async def read_text_file(file_path: str, max_size: int = 10 * 1024 * 1024) -> str:
    """
    读取文本文件内容

    Args:
        file_path: 相对于根目录的文件路径
        max_size: 最大文件大小

    Returns:
        文件内容
    """
    full_path = validate_path(file_path, settings.root_path)

    if not full_path.exists():
        raise FileNotFoundError(f"文件不存在: {file_path}")

    if not full_path.is_file():
        raise ValueError("只能预览普通文件")

    # 检查文件大小
    if full_path.stat().st_size > max_size:
        raise ValueError(f"文件过大（超过 {max_size // (1024*1024)}MB）")

    async with aiofiles.open(full_path, mode="rb") as f:
        content = await f.read(max_size + 1)
    if len(content) > max_size:
        raise ValueError(f"文件过大（超过 {max_size // (1024 * 1024)} MB）")

    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return content.decode("gbk")
        except UnicodeDecodeError:
            raise ValueError("无法解码文件内容")


def get_parent_path(path: str) -> Optional[str]:
    """
    获取父目录路径

    Args:
        path: 相对于根目录的路径

    Returns:
        父目录路径，根目录返回None
    """
    if not path or path == "." or path == "/":
        return None

    full_path = Path(path)
    parent = full_path.parent

    if parent == Path("."):
        return ""

    return parent.as_posix()


def batch_delete_files(paths: List[str]) -> Tuple[int, int, List[str]]:
    """批量删除文件及目录并记录逐项错误。"""
    deleted = 0
    errors = []

    for path in paths:
        try:
            delete_file(path)
            deleted += 1
        except FileNotFoundError:
            errors.append(f"{path}: 文件不存在")
        except (OSError, ValueError) as e:
            errors.append(f"{path}: {e}")

    return deleted, len(errors), errors


def _move_entry(source: Path, target: Path, overwrite: bool) -> None:
    if source == target:
        raise ValueError("源路径和目标路径相同")
    if target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("源路径和目标路径相互包含")

    backup = None
    if os.path.lexists(target):
        if not overwrite:
            raise FileExistsError("目标位置已存在同名文件")
        backup_dir = Path(tempfile.mkdtemp(dir=target.parent))
        backup = backup_dir / target.name
        try:
            target.rename(backup)
        except OSError:
            backup_dir.rmdir()
            raise

    copied = False
    try:
        try:
            source.rename(target)
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            with tempfile.TemporaryDirectory(dir=target.parent) as staging:
                staged = Path(staging) / source.name
                if source.is_dir() and not source.is_symlink():
                    shutil.copytree(source, staged, symlinks=True)
                else:
                    shutil.copy2(source, staged, follow_symlinks=False)
                staged.rename(target)
                copied = True
    except Exception:
        if backup is not None:
            backup.rename(target)
            backup.parent.rmdir()
        raise

    if backup is not None:
        shutil.rmtree(backup.parent)
    if copied:
        # 跨盘复制完整后才能清理源文件，清理失败时保留已复制的数据。
        _remove_entry(source)


def batch_move_files(paths: List[str], target_path: str, overwrite: bool = False) -> Tuple[int, int, List[str]]:
    """批量移动目录项并记录逐项错误。"""
    root = Path(settings.root_path).resolve()
    moved = 0
    errors = []

    try:
        target_dir = validate_path(target_path, settings.root_path)
        if not target_dir.exists():
            return 0, len(paths), [f"目标目录不存在: {target_path}"]
        if not target_dir.is_dir():
            return 0, len(paths), [f"目标不是目录: {target_path}"]
    except (OSError, ValueError) as e:
        return 0, len(paths), [f"目标目录错误: {e}"]

    for path in paths:
        try:
            source = validate_path(path, settings.root_path, follow_final_symlink=False)
            if source == root:
                raise PermissionError("不能移动根目录")
            if not os.path.lexists(source):
                raise FileNotFoundError("源文件不存在")
            _move_entry(source, target_dir / source.name, overwrite)
            moved += 1
        except (OSError, ValueError) as e:
            errors.append(f"{path}: {e}")

    return moved, len(errors), errors


class ArchiveTooLargeError(ValueError):
    """归档内容超过下载上限。"""


def _archive_entries(path: Path):
    if not path.is_dir():
        yield path
        return

    for directory, subdirectories, filenames in os.walk(path, followlinks=False):
        parent = Path(directory)
        if os.name == "nt":
            # Windows 目录联接不一定被 os.walk 视为符号链接。
            subdirectories[:] = [
                name for name in subdirectories
                if getattr((parent / name).lstat(), "st_reparse_tag", 0) != stat.IO_REPARSE_TAG_MOUNT_POINT
            ]
        yield from (parent / name for name in filenames)


def create_download_archive(
    paths: List[Path], *, include_directory_name: bool = True
) -> Tuple[Path, int]:
    """将管理根目录内的普通文件写入临时 ZIP。"""
    root = Path(settings.root_path).resolve()
    max_size = 500 * 1024 * 1024
    total_size = 0
    file_count = 0
    complete = False
    temp_archive = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    zip_path = Path(temp_archive.name)
    try:
        with temp_archive, zipfile.ZipFile(temp_archive, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in paths:
                is_dir = path.is_dir()
                base = path if is_dir and not include_directory_name else path.parent
                for entry in _archive_entries(path):
                    if entry.is_symlink() or not is_safe_path(entry, root) or not entry.is_file():
                        continue

                    total_size += entry.stat().st_size
                    if total_size > max_size:
                        raise ArchiveTooLargeError("归档文件总大小超过 500 MB")

                    archive.write(entry, entry.relative_to(base).as_posix())
                    file_count += 1
        complete = True
    finally:
        if not complete:
            zip_path.unlink(missing_ok=True)

    return zip_path, file_count
