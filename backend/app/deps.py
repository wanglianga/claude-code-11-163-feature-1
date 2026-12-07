"""共享鉴权依赖：演示用内存会话与 X-Username 当前用户解析。"""

from __future__ import annotations

from fastapi import Header, HTTPException

from .models import User

# 演示用会话：token(username) -> User（内存态，重启失效；虚构平台不做生产级鉴权）。
SESSIONS: dict[str, User] = {}


def get_current_user(x_username: str | None = Header(default=None)) -> User:
    if not x_username:
        raise HTTPException(401, "未登录")
    user = SESSIONS.get(x_username)
    if not user:
        raise HTTPException(401, "会话已失效，请重新登录")
    return user
