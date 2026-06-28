# -*- coding: utf-8 -*-
"""
[2026-06-26 17:55:00.000] [INFO] [CONFIG] 加载系统全局静态配置
"""

import logging
from typing import Dict, Any, Optional
from pydantic_settings import BaseSettings
from pydantic import Field

# 统一日志格式标准
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s.%(msecs)03d] [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("backend.config")


def mask_sensitive_data(val: str) -> str:
    """
    敏感数据物理脱敏脱灰红线: 只显示前 4 位和后 4 位，中间使用 *** 进行安全替换。
    """
    if not val:
        return ""
    if len(val) <= 8:
        return "***"
    return f"{val[:4]}***{val[-4:]}"


class Settings(BaseSettings):
    # 1. 基础服务配置
    ENV: str = Field(default="development", description="运行环境: development / production")
    HOST: str = Field(default="127.0.0.1", description="FastAPI 绑定主机的 IP")
    PORT: int = Field(default=8000, description="FastAPI 端口")
    
    # 2. 富途 API 连接参数
    FUTU_HOST: str = Field(default="127.0.0.1", description="Futu OpenD 运行的本地 IP")
    FUTU_PORT: int = Field(default=11111, description="Futu OpenD 监听的 TCP 端口")
    FUTU_ACC_ID: str = Field(default="", description="富途证券账户 ID")
    FUTU_TRD_ENV: str = Field(default="SIMULATE", description="运行环境: REAL (实盘) 或 SIMULATE (模拟)")
    FUTU_UNLOCK_PWD: str = Field(default="", description="富途交易账户解锁密码")
    FUTU_IS_SIMULATE: bool = Field(default=True, description="是否使用模拟盘账户")
    
    # 3. 算法参数与采样频次
    IV_SAMPLING_INTERVAL_SEC: int = Field(default=900, ge=1, description="IV 漂移采样的间隔秒数")
    VPIN_BUCKET_VOLUME: int = Field(default=10000, ge=1000, description="VPIN 桶的固定成交股数体积 V")
    HISTORICAL_NORM_DAYS: int = Field(default=30, ge=7, le=90, description="指标历史分位数归一化参考天数")

    # 3.1 数据保留策略（防止 storage.db 无限膨胀）
    DATA_RETENTION_TICKER_DAYS: int = Field(default=90, ge=7, description="逐笔成交历史保留天数")
    DATA_RETENTION_QUOTES_DAYS: int = Field(default=365, ge=30, description="行情报价历史保留天数")
    DATA_RETENTION_METRICS_DAYS: int = Field(default=365, ge=30, description="微观指标历史保留天数")
    DATA_RETENTION_GEX_DAYS: int = Field(default=365, ge=30, description="GEX 快照历史保留天数")
    DATA_RETENTION_ORDERBOOK_DAYS: int = Field(default=90, ge=7, description="摆盘快照历史保留天数")
    DATA_RETENTION_SIGNALS_DAYS: int = Field(default=365, ge=30, description="信号触发历史保留天数")
    DATA_RETENTION_STRATEGY_DAYS: int = Field(default=365, ge=30, description="策略推荐历史保留天数")
    
    # 4. 企业微信限流参数 (Token Bucket)
    WECHAT_WEBHOOK_URL: str = Field(default="", description="企业微信机器人 Webhook 地址")
    WECHAT_MAX_BURST: int = Field(default=15, le=20, description="令牌桶最大突发消息数（每分钟发送上限，预留安全红线）")
    WECHAT_REFILL_RATE_MIN: float = Field(default=15.0, description="每分钟令牌桶填充速率")
    WECHAT_TOKEN: str = Field(default="", description="微信回调安全 Token")
    WECHAT_ENCODING_AES_KEY: str = Field(default="", description="微信回调 EncodingAESKey")
    WECHAT_CORPID: str = Field(default="", description="企业微信 Corp ID")
    
    # 5. LLM API Key & URL 配置
    DEEPSEEK_API_KEY: str = Field(default="", description="DeepSeek API 密钥")
    DEEPSEEK_BASE_URL: str = Field(default="https://api.deepseek.com/v1", description="DeepSeek API 基础地址")
    GEMINI_API_KEY: str = Field(default="", description="Gemini API 密钥")
    GEMINI_BASE_URL: str = Field(default="https://generativelanguage.googleapis.com", description="Gemini 基础地址")
    
    MODEL_1: str = Field(default="deepseek-v4-flash", description="DeepSeek 盘整/例行模式模型")
    MODEL_2: str = Field(default="deepseek-v4-pro", description="DeepSeek 异动/高紧急模式模型")
    MODEL: str = Field(default="Gemini-3.5-Flash", description="Gemini 模型")
    
    # 6. WinnerStock 登录参数
    WINNERSTOCK_EMAIL: str = Field(default="", description="WinnerStock 登录邮箱")
    WINNERSTOCK_PASSWORD: str = Field(default="", description="WinnerStock 登录密码")
    
    # 7. 大模型提示词常数 (System Prompts)
    # 7.1 Gemini 3.5 Flash 视觉多模态分析 System Prompt
    GEMINI_VISION_SYSTEM_PROMPT: str = Field(
        default=(
            "You are an elite options market microstructure expert and vision researcher. "
            "You will be given option chain heatmaps, GEX curves, or market snapshot charts. "
            "Your task is to identify localized anomalies, support/resistance clustering, "
            "and potential market maker squeeze zones. Ground your advice purely on mathematical "
            "physics, volume imbalance, and Squeezemetrics theories."
        ),
        description="Gemini 视觉模型专家系统提示词"
    )
    
    # 7.2 DeepSeek V4 数理推算与心理偏差诊断 System Prompt
    DEEPSEEK_MATH_SYSTEM_PROMPT: str = Field(
        default=(
            "你是一位精通美股高频交易与市场微观物理的殿堂级量化导师。 "
            "你需要对传入的高频指标（OFI, OBI, VPIN）、GEX 零点偏移（G-Spot）以及用户多腿持仓组合进行严密的数学和心理审计。 "
            "请遵循以下诊断逻辑：\n"
            "1. 【数理诊断】：分析交易瞬间前后的挂单流不平衡度（OFI）和量毒性（VPIN）。\n"
            "2. 【心理审计】：诊断操盘手是否存在『过度交易』、『逆势抄底（恐慌追价）』或『处置效应』等经典行为偏差。\n"
            "3. 【对冲建议】：给出极其精准的 Gamma / Delta 敞口对冲调整方案，坚决拒绝说空话，必须给出物理操作。 "
            "请使用高度专业、严谨且富有穿透力的中文 Markdown 语言进行输出。"
        ),
        description="DeepSeek 数理模型专家系统提示词"
    )
    
    # 7.3 提示词追加附录 (Appendix)
    PROMPT_APPENDIX: str = Field(
        default="注：所有对冲操作需考虑摩擦成本与 0DTE 尾盘 Gamma 爆裂效应。不要建议散户无法执行的多腿复杂展期。",
        description="追加的 AI 导师提示词附录"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


# 全局单例
settings = Settings()

# 敏感信息物理脱敏打印
logger.info("=== 全局静态配置加载完成 ===")
logger.info(f"运行环境 (ENV): {settings.ENV}")
logger.info(f"API 绑定端口: {settings.HOST}:{settings.PORT}")
logger.info(f"富途 OpenD 目标: {settings.FUTU_HOST}:{settings.FUTU_PORT}")
logger.info(f"富途账户 ID: {mask_sensitive_data(settings.FUTU_ACC_ID)}")
logger.info(f"富途交易密码已配置: {'YES' if settings.FUTU_UNLOCK_PWD else 'NO'}")
logger.info(f"企业微信 Webhook: {mask_sensitive_data(settings.WECHAT_WEBHOOK_URL)}")
logger.info(f"DeepSeek 密钥: {mask_sensitive_data(settings.DEEPSEEK_API_KEY)}")
logger.info(f"Gemini 密钥: {mask_sensitive_data(settings.GEMINI_API_KEY)}")
logger.info(f"WinnerStock 密码已配置: {'YES' if settings.WINNERSTOCK_PASSWORD else 'NO'}")
