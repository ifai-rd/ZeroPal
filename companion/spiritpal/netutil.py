"""连本机 / 局域网服务（GPT-SoVITS、Ollama）时不走系统代理。

实机：游戏 PC 开了 Windows 系统代理后，httpx 会读系统代理但不认里面的例外列表，
连发往 127.0.0.1:9880 的请求也被转给代理，代理回 502，GPT-SoVITS 就一直“切换权重失败”、退回默认女声。
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse


def is_local(url: str) -> bool:
    """本机或局域网地址（localhost、127.x、10.x、172.16-31.x、192.168.x、::1）。"""
    try:
        host = (urlparse(url if "://" in (url or "") else "http://" + (url or "")).hostname or "").lower()
    except ValueError:
        return False
    if not host:
        return False
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def client_kwargs(url: str) -> dict:
    """给 httpx.Client / httpx.get 的参数：本机和局域网地址不读系统代理。"""
    return {"trust_env": False} if is_local(url) else {}
