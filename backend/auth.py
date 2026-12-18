from __future__ import annotations

from typing import Awaitable, Callable

import httpx

from .config import Settings


class AuthError(Exception):
    """可展示的登录错误。"""


class AuthUnavailable(Exception):
    """微信登录服务暂时不可用。"""


async def exchange_wechat_code(code: str, settings: Settings) -> str:
    if not settings.wechat_appid or not settings.wechat_secret:
        raise AuthUnavailable("服务器未配置微信登录")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                "https://api.weixin.qq.com/sns/jscode2session",
                params={
                    "appid": settings.wechat_appid,
                    "secret": settings.wechat_secret,
                    "js_code": code,
                    "grant_type": "authorization_code",
                },
            )
    except httpx.HTTPError as exc:
        raise AuthUnavailable("微信登录服务暂时不可用") from exc
    if response.status_code != 200:
        raise AuthUnavailable("微信登录服务暂时不可用")
    try:
        data = response.json()
    except ValueError as exc:
        raise AuthUnavailable("微信登录服务返回异常") from exc
    if data.get("errcode") or not data.get("openid"):
        raise AuthError("微信登录失败")
    return str(data["openid"])


async def resolve_openid(
    code: str,
    settings: Settings,
    exchange: Callable[[str, Settings], Awaitable[str]] | None = None,
) -> str:
    if settings.auth_mode == "local":
        return "local:" + code
    return await (exchange or exchange_wechat_code)(code, settings)
