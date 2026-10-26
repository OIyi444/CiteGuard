"""Open connections to the existing CiteGuard MySQL database."""

import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

"""Connect with the local settings and the dedicated application account."""
# Load .env beside this file, regardless of the terminal directory. / 从此文件旁读取 .env，不依赖终端目录。
# Existing environment variables take precedence. / 已存在的环境变量优先于 .env。
load_dotenv(Path(__file__).with_name(".env"))

def get_connection():

    # Use only the dedicated application account. / 只允许使用专用应用账户连接 MySQL。
    user = os.getenv("DB_USER", "citeguard_app")
    if user != "citeguard_app":
        raise ValueError("DB_USER must be citeguard_app")

    # Require its password before connecting. / 连接前检查应用账户密码是否已设置。
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise ValueError("Set DB_PASSWORD in .env")

    # The caller closes this connection after use. / 呼叫此函数的代码负责在使用后关闭连接。
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME", "citeguard_db"),
        user=user,
        password=password,
        connection_timeout=5,
    )
