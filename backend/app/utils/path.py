from pathlib import Path


class PathOutsideRootError(ValueError):
    """路径超出管理根目录。"""


def validate_path(path: str, root_path: str, *, follow_final_symlink: bool = True) -> Path:
    """
    验证并规范化路径

    Args:
        path: 用户提供的路径
        root_path: 根目录路径
        follow_final_symlink: 是否解析最后一段路径，移动和删除链接时保留链接本身

    Returns:
        规范化后的Path对象

    Raises:
        ValueError: 路径不安全时
    """
    root = Path(root_path).resolve()

    # 处理空路径或相对路径
    if not path or path == "." or path == "/":
        return root

    target = root / path
    if follow_final_symlink or target.name in ("", ".."):
        target = target.resolve()
    else:
        target = target.parent.resolve() / target.name

    if not target.is_relative_to(root):
        raise PathOutsideRootError("访问被拒绝：路径超出允许的范围")

    return target


def is_safe_path(target_path: Path, root_path: Path) -> bool:
    """
    检查路径是否安全（不越界）

    Args:
        target_path: 目标路径
        root_path: 根路径

    Returns:
        是否安全
    """
    try:
        target_path.resolve().relative_to(root_path.resolve())
        return True
    except ValueError:
        return False


def resolve_browser_path(path: str, root_path: str, current_path: str) -> Path:
    """解析快速跳转输入，并将所有候选路径限制在管理根目录内。"""
    root = Path(root_path).resolve()
    user_path = Path(path)

    if path.startswith(("./", "../", ".\\", "..\\")) or path in (".", ".."):
        current = validate_path(current_path, root_path)
        return validate_path(str(current / user_path), root_path)

    is_home_path = path == "~" or path.startswith(("~/", "~\\"))
    target = None
    if is_home_path:
        home_relative = path[1:].lstrip("/\\")
    else:
        target = validate_path(path, root_path)
        if not user_path.parts or user_path.anchor or target.exists():
            return target

        # 保留从列表复制的根目录相对路径，找不到时再查当前目录。
        current = validate_path(current_path, root_path)
        if current != root:
            candidate = validate_path(str(current / user_path), root_path)
            if candidate.exists():
                return candidate

        if not user_path.parts[0].startswith("."):
            return target
        home_relative = path

    home = Path.home()
    if is_safe_path(home, root):
        candidate = validate_path(str(home / home_relative), root_path)
        if candidate.exists():
            return candidate

    # 兼容原有的 root 目录别名。
    legacy_target = validate_path(str(root / "root" / home_relative), root_path)
    if target is None or legacy_target.exists():
        return legacy_target

    return target


def get_relative_path(file_path: Path, root_path: Path) -> str:
    """
    获取相对于根目录的路径

    Args:
        file_path: 文件完整路径
        root_path: 根目录路径

    Returns:
        相对路径字符串
    """
    try:
        return file_path.resolve().relative_to(root_path.resolve()).as_posix()
    except ValueError:
        return str(file_path)
