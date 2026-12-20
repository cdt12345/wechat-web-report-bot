"""企业微信群机器人 Webhook 通道（官方接口，最稳定，但只能发到企业微信群，不能发给个人微信好友）。

配置：
  ops_group:
    type: wecom_webhook
    webhook_url: "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxx"
    msgtype: markdown        # markdown（默认，上限 4096 字节）或 text（上限 2048 字节）

文档：https://developer.work.weixin.qq.com/document/path/91770
注意：每个机器人每分钟最多 20 条消息；Webhook 不支持直接发图片，send_as=image 时会自动降级为发送文本。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from ..errors import SendError
from ..utils import chunk_text
from .base import BaseSender


class WeComWebhookSender(BaseSender):
    type_name = "wecom_webhook"
    supports_file = False

    def _post(self, payload: dict[str, Any]) -> None:
        url = str(self.cfg.get("webhook_url") or "")
        if not url or "REPLACE_ME" in url:
            raise SendError(f"sender `{self.name}` 的 webhook_url 未配置")
        try:
            resp = httpx.post(url, json=payload, timeout=15)
        except httpx.HTTPError as exc:
            raise SendError(f"企业微信 webhook 请求失败：{exc}") from exc
        if resp.status_code >= 400:
            raise SendError(f"企业微信 webhook HTTP {resp.status_code}：{resp.text[:200]}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise SendError(f"企业微信 webhook 返回非 JSON：{resp.text[:200]}") from exc
        if data.get("errcode") != 0:
            raise SendError(
                f"企业微信 webhook 返回错误 errcode={data.get('errcode')} errmsg={data.get('errmsg')}"
            )

    def send_text(self, to: str | None, text: str) -> str:
        msgtype = str(self.cfg.get("msgtype", "markdown"))
        if msgtype not in ("markdown", "text"):
            raise SendError(f"wecom_webhook 不支持 msgtype={msgtype}（可选 markdown / text）")
        # markdown 上限 4096 字节、text 上限 2048 字节，留一点余量
        chunks = chunk_text(text, 3900 if msgtype == "markdown" else 1900)
        for chunk in chunks:
            payload = {"msgtype": msgtype, msgtype: {"content": chunk}}
            self._post(payload)
        return f"wecom_webhook→群（{len(chunks)} 条）"
