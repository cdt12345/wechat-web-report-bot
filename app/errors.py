"""统一异常类型。所有可预期的失败都继承 BotError，方便 CLI 给出友好提示。"""


class BotError(Exception):
    """项目内所有业务异常的基类。"""


class ConfigError(BotError):
    """配置文件缺失、格式错误或引用不存在。"""


class FetchError(BotError):
    """抓取网页 / 接口失败。"""


class ExtractError(BotError):
    """从页面内容中提取字段失败。"""


class RenderError(BotError):
    """模板渲染失败。"""


class SendError(BotError):
    """通过某个通道发送消息失败。"""
