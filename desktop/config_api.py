"""ThinOS configuration wire format and serialized, asynchronous local HTTP."""
from __future__ import annotations

import ipaddress
import json
import re
import unicodedata

from PySide6.QtCore import QObject, QUrl
from device_policy import LABELS, SECURITY
from redirection import validate_redirect
from moonlight_settings import validate as validate_stream
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkRequest


def endpoint(origin: str) -> QUrl:
    match = re.fullmatch(r"http://([0-9.]+|\[::1\])(?::([1-9][0-9]{0,4}))?/?", origin)
    if match:
        host, port = match.groups()
        if ipaddress.ip_address(host.strip("[]")).is_loopback and int(port or 80) <= 65535:
            return QUrl(origin.rstrip("/") + "/api/config")
    raise ValueError("仅支持本机回环地址，例如 http://127.0.0.1:8765")


def valid_token(text: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", text))


DELAYS = (0, 3, 5, 10, 15, 30)
FIELDS = {"id", "name", "host", "port", "username", "domain", "audio", "clipboard"}


def valid_host(host: str) -> bool:
    if re.fullmatch(r"[0-9.]+", host):
        try:
            ipaddress.IPv4Address(host)
            return True
        except ValueError:
            return False
    return len(host) <= 253 and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.split(".")
    )


def check(config: dict) -> None:
    """Check untrusted responses too, before they can reach the session launcher."""
    def require(ok, message="配置格式无效"):
        if not ok:
            raise ValueError(message)

    require(isinstance(config, dict) and set(config) - {"devicePolicy", "securityPolicy"} == {
        "revision", "profiles", "defaultId", "autoConnect", "delay"
    })
    if "securityPolicy" in config:
        policy = config["securityPolicy"]
        require(isinstance(policy, dict) and policy.keys() in (SECURITY.keys(), SECURITY.keys() - {'scrcpy'})
                and all(type(value) is bool for value in policy.values()), "安全策略格式无效")
    if "devicePolicy" in config:
        policy = config["devicePolicy"]
        require(isinstance(policy, dict) and policy.keys() == LABELS.keys()
                and all(type(value) is bool for value in policy.values()), "设备权限格式无效")
    require(type(config["revision"]) is int and config["revision"] > 0)
    require(type(config["delay"]) is int and config["delay"] in DELAYS)
    require(type(config["autoConnect"]) is bool and isinstance(config["defaultId"], str))
    profiles = config["profiles"]
    require(isinstance(profiles, list) and len(profiles) <= 32)
    seen = set()
    for i, profile in enumerate(profiles, 1):
        require(isinstance(profile, dict))
        stream = "moonlight" in profile
        fields = {"id", "name", "host", "moonlight"} if stream else FIELDS
        if not stream and "redirect" in profile:
            validate_redirect(profile["redirect"])
            require(set(profile) == fields | {"redirect"})
        else:
            require(set(profile) == fields)
        for field in fields - {"port", "audio", "clipboard", "moonlight"}:
            value = profile[field]
            require(isinstance(value, str) and value == value.strip() and
                    not any(unicodedata.category(c) in {"Cc", "Cs"} for c in value),
                    f"第 {i} 个桌面：文字格式无效")
        pid = profile["id"]
        require(re.fullmatch(r"[a-z0-9-]{8,40}", pid) and pid not in seen)
        seen.add(pid)
        require(1 <= len(profile["name"]) <= 32, f"第 {i} 个桌面：请输入 1–32 字的名称")
        require(valid_host(profile["host"]), f"第 {i} 个桌面：请输入 IPv4 地址或有效主机名")
        if stream:
            validate_stream(profile["moonlight"])
            continue
        require(type(profile["audio"]) is bool and type(profile["clipboard"]) is bool)
        require(type(profile["port"]) is int and 1 <= profile["port"] <= 65535,
                f"第 {i} 个桌面：端口范围为 1–65535")
        require(re.fullmatch(r"(?!-)[^/\\,:\s]{1,128}", profile["username"]),
                f"第 {i} 个桌面：请检查用户名，域名请单独填写")
        require(re.fullmatch(r"[A-Za-z0-9._-]{0,64}", profile["domain"]),
                f"第 {i} 个桌面：域名仅支持字母、数字和 . _ -")
    require(not config["defaultId"] or config["defaultId"] in seen, "请选择有效的默认桌面")
    require(not config["autoConnect"] or config["defaultId"], "自动连接需要默认桌面")


class ConfigAPI(QObject):
    """At most one request. A user action may preempt a poll, never vice versa."""

    def __init__(self, origin, parent=None):
        super().__init__(parent)
        self.url = endpoint(origin)
        self.network = QNetworkAccessManager(self)
        self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
        self.pending = None

    def cancel(self):
        reply, self.pending = self.pending, None
        if reply is not None:
            reply.abort()

    def _request(self, path, token=None):
        url = QUrl(self.url)
        url.setPath(path)
        req = QNetworkRequest(url)
        req.setTransferTimeout(5000)
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        if token is not None:
            if not valid_token(token):
                raise ValueError("会话格式无效")
            req.setRawHeader(b"Authorization", b"Bearer " + token.encode("ascii"))
        return req

    def local(self, path, token, method, data=None):
        request = self._request(path, token)
        if method == "GET":
            return self.network.get(request)
        if method == "DELETE":
            return self.network.deleteResource(request)
        request.setRawHeader(b"Content-Type", b"application/json")
        return self.network.post(request, json.dumps(data).encode())

    def logout(self, token):
        if token:
            req = self._request("/api/logout", token)
            req.setRawHeader(b"Content-Type", b"application/json")
            reply = self.network.post(req, b"{}")
            reply.finished.connect(reply.deleteLater)

    def login(self, username, secret, callback):
        self.cancel()
        req = self._request("/api/login")
        req.setRawHeader(b"Content-Type", b"application/json")
        payload = json.dumps({"username": username, "password": secret}, ensure_ascii=False).encode()
        self._receive(self.network.post(req, payload), callback, login=True)

    def request(self, token, callback, config=None):
        self.cancel()
        req = self._request("/api/config", token)
        if config is None:
            reply = self.network.get(req)
        else:
            req.setRawHeader(b"Content-Type", b"application/json")
            reply = self.network.put(req, json.dumps(config, ensure_ascii=False).encode())
        self._receive(reply, callback)

    def _receive(self, reply, callback, login=False):
        self.pending = reply

        def finished():
            reply.deleteLater()
            if reply is not self.pending:
                return
            self.pending = None
            code = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
            raw = bytes(reply.readAll())
            if code == 200:
                try:
                    data = json.loads(raw)
                    if login:
                        roles = [bytes(value) for key, value in reply.rawHeaderPairs()
                                 if bytes(key).lower() == b"x-thinos-role"]
                        if roles != [b"admin"]:
                            callback(403, None, "未确认管理员权限，请重新解锁。")
                            return
                        if not isinstance(data["session"], str) or not valid_token(data["session"]):
                            raise ValueError()
                        check(data["config"])
                    else:
                        check(data)
                except (ValueError, RecursionError, KeyError, TypeError):
                    callback(0, None, "配置响应格式无效")
                else:
                    callback(code, data, "")
                return
            message = {
                400: "请检查配置内容", 401: "用户名或密码错误" if login else "登录已失效，请重新登录",
                403: "需要管理员权限", 429: "尝试过于频繁，请稍后重试",
                409: "配置已更新，请重新载入", 0: "无法连接到本机配置服务"
            }.get(code, f"配置服务错误（{code}）")
            if code in (400, 429, 503):
                try:
                    error = json.loads(raw)["error"]
                    if isinstance(error, str) and error.strip():
                        message = error[:140]
                except (ValueError, TypeError, KeyError, RecursionError):
                    pass
            callback(code, None, message)

        reply.finished.connect(finished)
