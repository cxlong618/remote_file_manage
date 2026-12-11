from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import List


class Settings(BaseSettings):
    """应用配置"""
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # 应用信息
    app_name: str = "Remote File Manager"
    app_version: str = "1.0.0"

    # 服务器配置
    host: str = "0.0.0.0"
    port: int = 8000

    # 文件系统配置
    root_path: str = "/home/user/files"

    # 安全配置
    secret_key: str = Field(min_length=1)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7天

    # 用户认证
    username: str = "admin"
    password: str = Field(min_length=1)

    # CORS配置
    cors_origins: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # 文件上传配置
    max_upload_size: int = 104857600  # 100MB

settings = Settings()
