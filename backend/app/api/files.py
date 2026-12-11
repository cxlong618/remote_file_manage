from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pathlib import Path
from typing import Optional
import mimetypes

from ..models.file import (
    FileListResponse,
    FileInfo,
    DeleteResponse,
    BatchDeleteRequest,
    BatchDeleteResponse,
    BatchMoveRequest,
    BatchMoveResponse,
    BatchDownloadRequest
)
from ..services.file_service import (
    list_files,
    get_file_info,
    delete_file,
    read_text_file,
    get_parent_path,
    batch_delete_files,
    batch_move_files,
    create_download_archive,
    ArchiveTooLargeError
)
from ..utils.path import PathOutsideRootError, validate_path
from ..utils.preview import is_media_previewable
from ..dependencies import get_current_user
from ..config import settings

router = APIRouter(prefix="/api/files", tags=["文件操作"])


@router.get("/list", response_model=FileListResponse, summary="获取文件列表")
async def get_file_list(
    path: str = "",
    current_user: str = Depends(get_current_user)
):
    """
    获取指定目录的文件列表

    - **path**: 相对于根目录的路径，空字符串表示根目录
    """
    try:
        files = await list_files(path)
        parent_path = get_parent_path(path)

        return FileListResponse(
            current_path=path or "/",
            files=files,
            parent_path=parent_path
        )
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except NotADirectoryError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except PermissionError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="没有权限读取该目录")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/info", response_model=FileInfo, summary="获取文件信息")
async def get_info(
    path: str,
    current_path: Optional[str] = None,
    current_user: str = Depends(get_current_user)
):
    """
    获取文件或目录的详细信息

    - **path**: 相对于根目录的路径
    - **current_path**: 快速跳转时所在的目录
    """
    try:
        return await get_file_info(path, current_path)
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except PermissionError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="没有权限读取该路径")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.delete("/", response_model=DeleteResponse, summary="删除文件或目录")
def delete_item(
    path: str,
    current_user: str = Depends(get_current_user)
):
    """
    删除指定的文件或目录

    - **path**: 相对于根目录的路径
    """
    try:
        delete_file(path)
        return DeleteResponse(success=True, message="删除成功")
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except (PathOutsideRootError, PermissionError) as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/preview/text", summary="预览文本文件")
async def preview_text(
    path: str,
    current_user: str = Depends(get_current_user)
):
    """
    预览文本文件内容（包括Markdown）

    - **path**: 相对于根目录的路径
    """
    try:
        content = await read_text_file(path)
        return {"content": content}
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except (PathOutsideRootError, PermissionError) as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/preview/stream", summary="流式传输媒体文件")
async def preview_media(
    path: str,
    current_user: str = Depends(get_current_user)
):
    """
    流式传输音视频文件

    - **path**: 相对于根目录的路径
    """
    try:
        full_path = validate_path(path, settings.root_path)

        if not full_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="文件不存在"
            )

        if not full_path.is_file() or not is_media_previewable(full_path.name):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="该文件类型不支持媒体预览"
            )

        mime_type, _ = mimetypes.guess_type(full_path.name)
        if not mime_type or not mime_type.startswith(("image/", "video/", "audio/")):
            mime_type = "application/octet-stream"

        return FileResponse(
            full_path,
            filename=full_path.name,
            media_type=mime_type,
            content_disposition_type="inline",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox"
            }
        )

    except (PathOutsideRootError, PermissionError) as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.get("/download", summary="下载文件")
async def download_file(
    path: str,
    current_user: str = Depends(get_current_user)
):
    """
    下载文件

    - **path**: 相对于根目录的路径
    """
    try:
        full_path = validate_path(path, settings.root_path)

        if not full_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="文件不存在"
            )

        if not full_path.is_file():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="只能下载普通文件"
            )

        return FileResponse(
            path=str(full_path),
            filename=full_path.name,
            media_type="application/octet-stream"
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


def _archive_response(zip_path: Path, filename: str) -> FileResponse:
    return FileResponse(
        zip_path,
        filename=filename,
        media_type="application/zip",
        background=BackgroundTask(zip_path.unlink, missing_ok=True)
    )


@router.get("/download-folder", summary="下载文件夹（压缩）")
def download_folder(
    path: str,
    current_user: str = Depends(get_current_user)
):
    try:
        full_path = validate_path(path, settings.root_path)
        if not full_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文件夹不存在")
        if not full_path.is_dir():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不是文件夹")

        zip_path, _ = create_download_archive([full_path], include_directory_name=False)
        return _archive_response(zip_path, f"{full_path.name or 'root'}.zip")
    except (PathOutsideRootError, PermissionError) as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ArchiveTooLargeError as e:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(e))
    except HTTPException:
        raise
    except OSError:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="无法生成 ZIP 文件")


@router.post("/batch-delete", response_model=BatchDeleteResponse, summary="批量删除文件")
def batch_delete(
    request: BatchDeleteRequest,
    current_user: str = Depends(get_current_user)
):
    """
    批量删除文件或目录

    - **paths**: 要删除的文件路径列表（相对于根目录）
    """
    try:
        deleted, failed, errors = batch_delete_files(request.paths)
        return BatchDeleteResponse(
            success=failed == 0,
            deleted=deleted,
            failed=failed,
            errors=errors
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/batch-move", response_model=BatchMoveResponse, summary="批量移动文件")
def batch_move(
    request: BatchMoveRequest,
    current_user: str = Depends(get_current_user)
):
    """
    批量移动文件或目录

    - **paths**: 要移动的文件路径列表（相对于根目录）
    - **target_path**: 目标目录路径（相对于根目录）
    - **overwrite**: 是否覆盖已存在的文件
    """
    try:
        moved, failed, errors = batch_move_files(
            request.paths,
            request.target_path,
            request.overwrite
        )
        return BatchMoveResponse(
            success=failed == 0,
            moved=moved,
            failed=failed,
            errors=errors
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )


@router.post("/batch-download", summary="批量下载文件（ZIP）")
def batch_download(
    request: BatchDownloadRequest,
    current_user: str = Depends(get_current_user)
):
    try:
        paths = [validate_path(path, settings.root_path) for path in request.paths]
        zip_path, file_count = create_download_archive(list(dict.fromkeys(paths)))
        if file_count == 0:
            zip_path.unlink()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="没有可下载的文件")

        return _archive_response(zip_path, "batch-download.zip")
    except (PathOutsideRootError, PermissionError) as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(e))
    except ArchiveTooLargeError as e:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(e))
    except HTTPException:
        raise
    except OSError:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="无法生成 ZIP 文件")
