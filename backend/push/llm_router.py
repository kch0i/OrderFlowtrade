# -*- coding: utf-8 -*-
"""
[2026-06-26 17:55:00.000] [INFO] [LLM_ROUTER] 模型职责分流与自适应路由控制器
"""

import asyncio
import time
import logging
from enum import Enum
from typing import Dict, Any, List, Optional, Tuple
from pydantic import BaseModel, Field

from backend.config import settings, mask_sensitive_data

# 安全导入大模型库
try:
    import google.generativeai as genai
    HAS_GEMINI = True
except ImportError:
    HAS_GEMINI = False

try:
    from openai import AsyncOpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

# 设置模块日志记录器
logger = logging.getLogger("backend.push.llm_router")

# 全局性能指标
metrics = {
    "llm_total_calls": 0,
    "llm_router_routing_ratio": {
        "gemini": 0,
        "ds_pro": 0,
        "ds_flash": 0,
        "local": 0
    },
    "llm_average_latency_ms": 0.0
}

def get_llm_total_calls() -> int:
    """获取大模型调用总次数"""
    return metrics["llm_total_calls"]

def get_llm_router_routing_ratio() -> Dict[str, int]:
    """获取模型路由分布率"""
    return metrics["llm_router_routing_ratio"]

def get_llm_average_latency_ms() -> float:
    """获取大模型平均响应时间（毫秒）"""
    return metrics["llm_average_latency_ms"]


class TaskType(str, Enum):
    VISUAL_ANALYSIS = "VISUAL_ANALYSIS"       # 多模态截图解析 (GEX Chart / Trend Screen)
    NUMERIC_REPORT = "NUMERIC_REPORT"         # 纯数值逻辑时序计算汇报
    POST_TRADE_REVIEW = "POST_TRADE_REVIEW"   # 盘后交易对账与心理学复盘


class UrgencyLevel(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class TaskRequest(BaseModel):
    task_id: str
    task_type: TaskType
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    data_payload: Dict[str, Any]             # 包含 OFI, OBI, VPIN, GEX 等数值字典
    visual_payload: Optional[List[str]] = None # 图片文件绝对路径或 Base64 编码列表
    system_prompt_appendix: Optional[str] = None # 前端 UI 在线编辑注入的 System Prompt 补丁


class RoutingResult(BaseModel):
    routed_model: str                        # 选定的物理模型名称, e.g. "gemini-3.5-flash", "deepseek-v4-pro", "deepseek-v4-flash"
    prompt_used: str                         # 最终拼装 of 提示词原文
    generation_time_ms: float = 0.0          # LLM 耗时
    tokens_consumed: Dict[str, int]          # 输入输出 Token 计数
    analysis_content: str                    # 最终生成的 Markdown 文本报告


class LLMRouter:
    """大模型智能流向控制器"""
    def __init__(self, gemini_api_key: Optional[str] = None, deepseek_api_key: Optional[str] = None):
        self.gemini_api_key: str = gemini_api_key or settings.GEMINI_API_KEY
        self.deepseek_api_key: str = deepseek_api_key or settings.DEEPSEEK_API_KEY
        self.openai_client: Optional[Any] = None
        self._init_clients()

    def _init_clients(self) -> None:
        """初始化大模型物理 API Client"""
        if HAS_GEMINI and self.gemini_api_key:
            try:
                genai.configure(api_key=self.gemini_api_key)
                logger.info("[LLM_ROUTER] [INFO] Gemini client configured successfully.")
            except Exception as e:
                logger.error(f"[LLM_ROUTER] [ERROR] Failed to configure Gemini SDK: {e}")
        else:
            if not HAS_GEMINI:
                logger.warning("[LLM_ROUTER] [WARN] google-generativeai is not installed. Gemini calls will fall back.")

        if HAS_OPENAI and self.deepseek_api_key:
            try:
                self.openai_client = AsyncOpenAI(
                    api_key=self.deepseek_api_key,
                    base_url=settings.DEEPSEEK_BASE_URL
                )
                logger.info(f"[LLM_ROUTER] [INFO] AsyncOpenAI client initialized with base URL: {settings.DEEPSEEK_BASE_URL}")
            except Exception as e:
                logger.error(f"[LLM_ROUTER] [ERROR] Failed to initialize AsyncOpenAI client: {e}")
        else:
            if not HAS_OPENAI:
                logger.warning("[LLM_ROUTER] [WARN] openai SDK is not installed. DeepSeek calls will fall back.")

    async def route_task(self, request: TaskRequest) -> RoutingResult:
        """核心路由裁决引擎
        
        执行以下自适应决策树：
        1. 检查是否存在 visual_payload 或 VISUAL_ANALYSIS 类型。若有，强制分流至 Gemini 3.5 Flash 节点。
        2. 若为纯数值逻辑，检查行情是否异动。
        3. 判断是否触发 DeepSeek-V4-Pro (高紧急度) 还是 DeepSeek-V4-Flash (常规)。
        """
        start_time = time.time()
        
        # 1. 识别是否包含多模态图片或视觉分析类型
        is_visual = (request.task_type == TaskType.VISUAL_ANALYSIS) or (request.visual_payload is not None and len(request.visual_payload) > 0)
        
        target_model = ""
        prompt = self._build_prompt(request)
        
        if is_visual:
            target_model = settings.MODEL  # Gemini 3.5 Flash
        else:
            # 2 & 3. 纯数值自适应模型档位判定
            if self._should_trigger_pro(request.data_payload, request.urgency):
                target_model = settings.MODEL_2  # DeepSeek V4-Pro
            else:
                target_model = settings.MODEL_1  # DeepSeek V4-Flash
                
        logger.info(f"[LLM_ROUTER] [INFO] [LLM_ROUTER] Decided initial model route: [{target_model}] for Task: {request.task_id}")
        
        # 设定优雅降级备选链
        models_to_try = []
        if target_model == settings.MODEL_2:
            models_to_try = [settings.MODEL_2, settings.MODEL_1, settings.MODEL, "local_fallback"]
        elif target_model == settings.MODEL_1:
            models_to_try = [settings.MODEL_1, settings.MODEL, "local_fallback"]
        else:
            models_to_try = [settings.MODEL, "local_fallback"]
            
        result_text = ""
        actual_model = "local_fallback"
        tokens_consumed = {"input_tokens": 0, "output_tokens": 0}
        
        for model in models_to_try:
            try:
                if model == "local_fallback":
                    result_text = self._execute_local_fallback(request)
                    actual_model = "local_fallback"
                    logger.info(f"[LLM_ROUTER] [INFO] Reached absolute fallback. Executing Local Rule Engine.")
                    break
                    
                if model in (settings.MODEL_1, settings.MODEL_2):
                    if not HAS_OPENAI or self.openai_client is None:
                        raise RuntimeError("OpenAI Python SDK is missing or OpenAI client is not initialized.")
                    
                    # 60s 宽裕超时机制，防止网络抖动导致的误切 fallback
                    response = await asyncio.wait_for(
                        self.openai_client.chat.completions.create(
                            model=model,
                            messages=[
                                {"role": "system", "content": settings.DEEPSEEK_MATH_SYSTEM_PROMPT},
                                {"role": "user", "content": prompt}
                            ],
                            temperature=0.3,
                            max_tokens=2048
                        ),
                        timeout=60.0
                    )
                    result_text = response.choices[0].message.content
                    if response.usage:
                        tokens_consumed["input_tokens"] = response.usage.prompt_tokens
                        tokens_consumed["output_tokens"] = response.usage.completion_tokens
                    actual_model = model
                    logger.info(f"[LLM_ROUTER] [INFO] Successfully generated analysis via DeepSeek model: {model}")
                    break
                    
                elif model == settings.MODEL:
                    if not HAS_GEMINI:
                        raise RuntimeError("google-generativeai SDK is missing.")
                        
                    result_text, in_t, out_t = await self._call_gemini_api(prompt, request.visual_payload)
                    tokens_consumed["input_tokens"] = in_t
                    tokens_consumed["output_tokens"] = out_t
                    actual_model = model
                    logger.info(f"[LLM_ROUTER] [INFO] Successfully generated analysis via Gemini model: {model}")
                    break
                    
            except Exception as e:
                logger.warning(
                    f"[LLM_ROUTER] [WARN] API call failed for model [{model}] on Task {request.task_id}.\n"
                    f"Where: LLMRouter.route_task() -> call {model}\n"
                    f"Why: {e}\n"
                    f"Actionable Advice: Check internet connection, API Key funds, rate limits, or network timeouts. Proceeding to next backup model..."
                )
                
        # 计算运行耗时
        generation_time = (time.time() - start_time) * 1000.0
        
        # 累加指标数据
        global metrics
        metrics["llm_total_calls"] += 1
        metrics["llm_average_latency_ms"] = (
            (metrics["llm_average_latency_ms"] * (metrics["llm_total_calls"] - 1) + generation_time)
            / metrics["llm_total_calls"]
        )
        if actual_model == settings.MODEL:
            metrics["llm_router_routing_ratio"]["gemini"] += 1
        elif actual_model == settings.MODEL_2:
            metrics["llm_router_routing_ratio"]["ds_pro"] += 1
        elif actual_model == settings.MODEL_1:
            metrics["llm_router_routing_ratio"]["ds_flash"] += 1
        else:
            metrics["llm_router_routing_ratio"]["local"] += 1
            
        return RoutingResult(
            routed_model=actual_model,
            prompt_used=prompt,
            generation_time_ms=generation_time,
            tokens_consumed=tokens_consumed,
            analysis_content=result_text
        )

    def _should_trigger_pro(self, payload: Dict[str, Any], urgency: UrgencyLevel) -> bool:
        """自适应异动检测算法：读取 GEX/OFI/OBI/VPIN 是否突破极端百分位数"""
        # 1. 物理紧急度最高级别直接升档
        if urgency in (UrgencyLevel.HIGH, UrgencyLevel.CRITICAL):
            return True
            
        # 2. 提取市场微观指标的滚动历史分位数
        ofi_percentile = payload.get("ofi_percentile", 0.5)
        obi_percentile = payload.get("obi_percentile", 0.5)
        vpin_percentile = payload.get("vpin_percentile", 0.5)
        
        # 3. 检查是否发生 GEX Flip 线跨越或极其贴近平值
        spot_price = payload.get("spot_price", 0.0)
        gex_flip_line = payload.get("gex_flip_line", 0.0)
        gex_proximity = abs(spot_price - gex_flip_line) / spot_price if spot_price > 0 else 1.0
        
        # 4. 判断极值触发条件 (OFI/OBI 触发 2% 极端长尾，VPIN 触发 5% 严重毒性)
        if ofi_percentile >= 0.98 or ofi_percentile <= 0.02:
            return True
        if obi_percentile >= 0.98 or obi_percentile <= 0.02:
            return True
        if vpin_percentile >= 0.95:
            return True
        if gex_proximity <= 0.005:  # 股价与 Gamma Flip 翻转线距离在 0.5% 以内
            return True
            
        return False

    def _build_prompt(self, request: TaskRequest) -> str:
        """拼接系统 Prompt 模板与当前市场状态上下文"""
        payload = request.data_payload
        spot_price = payload.get("spot_price", 0.0)
        gex_flip_line = payload.get("gex_flip_line", 0.0)
        gex_proximity_pct = f"{abs(spot_price - gex_flip_line) / spot_price * 100:.2f}%" if spot_price > 0 else "N/A"
        
        # 兼容两种 key 命名约定：优先用 _value，fallback 到短名
        ofi_value = payload.get("ofi_value", payload.get("ofi", 0.0))
        ofi_percentile_pct = f"{payload.get('ofi_percentile', 0.5) * 100:.1f}%"

        obi_value = payload.get("obi_value", payload.get("obi", 0.0))
        obi_percentile_pct = f"{payload.get('obi_percentile', 0.5) * 100:.1f}%"

        vpin_value = payload.get("vpin_value", payload.get("vpin", 0.0))
        vpin_percentile_pct = f"{payload.get('vpin_percentile', 0.5) * 100:.1f}%"

        iv_shift_factor = payload.get("iv_shift_factor", payload.get("iv_shift", 1.0))
        
        context = (
            f"【当前 QQQ 实时微观数据快照】\n"
            f"- 现货股价: {spot_price} (距离零 Gamma 翻转线 {gex_proximity_pct})\n"
            f"- 订单流不平衡度 (OFI): {ofi_value} (30天历史分位数: {ofi_percentile_pct})\n"
            f"- 盘口挂单不平衡度 (OBI): {obi_value} (30天历史分位数: {obi_percentile_pct})\n"
            f"- 成交量毒性概率 (VPIN): {vpin_value} (30天历史分位数: {vpin_percentile_pct})\n"
            f"- 实时 IV 漂移因子 (Shift Factor): {iv_shift_factor}\n"
        )
        
        prompt = (
            f"你是一名拥有 15 年买方高频自营背景的 QQQ 期权做市商首席分析师。你熟稔做市商对冲盘（Delta/Gamma hedging）对现货的磁铁吸引力，并擅长在盘中根据 OFI、OBI、VPIN 指标探测知情机构大鳄的疯狂扫货踪迹。你的回答应符合量化专家语境，客观严谨并紧扣微观动力学。\n\n"
            f"{context}\n"
            f"请严格执行以下三步推理分析并返回 Markdown 报告：\n"
            f"1. 【物理定位分析】：解析当前现货股价所处的 Gamma 敞口区间（正/负 Gamma 磁铁区），研判做市商在当前位置是充当『减震器』还是『助推/加速器』。\n"
            f"2. 【买卖不平衡透视】：交叉印证 OFI、OBI 与 VPIN 分位数。判断当前成交是属于中性散户无序博弈，还是存在严重的机构内幕知情交易（毒性高企），推演当前买卖压力是否具备月度级别持续性。\n"
            f"3. 【对冲物理决策】：给出精确、不带情感倾向、包含具体期权策略（如 Sell Call/Buy Put/Iron Condor）的做市商视角风险防御应对指令。\n"
        )
        
        if request.system_prompt_appendix:
            prompt += f"\n{request.system_prompt_appendix}\n"
        elif settings.PROMPT_APPENDIX:
            prompt += f"\n{settings.PROMPT_APPENDIX}\n"
            
        return prompt

    async def _call_gemini_api(self, prompt: str, visual_payload: Optional[List[str]] = None) -> Tuple[str, int, int]:
        """物理调用 Gemini API"""
        from PIL import Image
        import base64
        import io
        
        contents = [settings.GEMINI_VISION_SYSTEM_PROMPT, prompt]
        
        if visual_payload:
            for item in visual_payload:
                try:
                    if item.startswith("data:image") or len(item) > 1000:
                        # Base64 格式
                        header, encoded = item.split(",", 1) if "," in item else ("", item)
                        img_data = base64.b64decode(encoded)
                        img = Image.open(io.BytesIO(img_data))
                        contents.append(img)
                    else:
                        # 物理路径格式
                        img = Image.open(item)
                        contents.append(img)
                except Exception as img_err:
                    logger.error(f"[LLM_ROUTER] [ERROR] Failed to load visual payload item: {mask_sensitive_data(item[:50])}. Error: {img_err}")
                    
        def _call():
            model = genai.GenerativeModel(settings.MODEL)
            response = model.generate_content(contents)
            return response
            
        response = await asyncio.to_thread(_call)
        
        in_tokens = 0
        out_tokens = 0
        try:
            if hasattr(response, "usage_metadata") and response.usage_metadata:
                in_tokens = response.usage_metadata.prompt_token_count
                out_tokens = response.usage_metadata.candidates_token_count
        except Exception:
            pass
            
        return response.text, in_tokens, out_tokens

    def _execute_local_fallback(self, request: TaskRequest) -> str:
        """无模型纯数值规则备用引擎"""
        payload = request.data_payload
        spot_price = payload.get("spot_price", 0.0)
        gex_flip_line = payload.get("gex_flip_line", 0.0)
        gex_proximity_pct = f"{abs(spot_price - gex_flip_line) / spot_price * 100:.2f}%" if spot_price > 0 else "N/A"
        
        # 兼容两种 key 命名约定
        ofi_value = payload.get("ofi_value", payload.get("ofi", 0.0))
        ofi_pct = payload.get("ofi_percentile", 0.5)

        obi_value = payload.get("obi_value", payload.get("obi", 0.0))
        obi_pct = payload.get("obi_percentile", 0.5)

        vpin_value = payload.get("vpin_value", payload.get("vpin", 0.0))
        vpin_pct = payload.get("vpin_percentile", 0.5)

        iv_shift_factor = payload.get("iv_shift_factor", payload.get("iv_shift", 1.0))
        
        # 1. 研判 Gamma 状态
        gamma_zone = "正 Gamma 区 (做市商充当减震器)" if spot_price > gex_flip_line else "负 Gamma 区 (做市商充当加速器，波动可能放大)"
        
        # 2. 研判知情交易压力
        imbalance_desc = "中性散户无序博弈"
        if ofi_pct >= 0.90 or obi_pct >= 0.90:
            imbalance_desc = "知情机构买方强烈扫货"
        elif ofi_pct <= 0.10 or obi_pct <= 0.10:
            imbalance_desc = "知情机构卖方强烈扫货"
            
        toxicity_desc = "极低成交量毒性，无机构抢跑风险" if vpin_pct < 0.80 else "成交量毒性高企，存在知情交易抢跑风险"
        
        # 3. 对冲建议决策
        strategy = "建议持有 Iron Condor 或进行温和 Sell OTM Call" if "正 Gamma" in gamma_zone else "建议防范波动突发放大，使用 Long Put 或做多波动率策略"
        if "知情机构买方" in imbalance_desc:
            strategy += "，并密切关注买盘持续性，可轻仓跟多"
        elif "知情机构卖方" in imbalance_desc:
            strategy += "，注意下行风险，可做空或买入 Put 保护"
            
        fallback_md = (
            f"# [⚠️ AI 分析服务当前离线 - 切换至本地硬规则引擎输出]\n\n"
            f"## 一、 市场微观物理指标快照\n"
            f"- **现货股价**: {spot_price} (距离零 Gamma 翻转线 {gex_proximity_pct})\n"
            f"- **订单流不平衡度 (OFI)**: {ofi_value} (历史分位数: {ofi_pct * 100:.1f}%)\n"
            f"- **盘口挂单不平衡度 (OBI)**: {obi_value} (历史分位数: {obi_pct * 100:.1f}%)\n"
            f"- **成交量毒性概率 (VPIN)**: {vpin_value} (历史分位数: {vpin_pct * 100:.1f}%)\n"
            f"- **实时 IV 漂移因子 (Shift Factor)**: {iv_shift_factor}\n\n"
            f"## 二、 本地硬规则诊断分析\n"
            f"1. **Gamma 敞口区间**: {gamma_zone}\n"
            f"2. **买卖压力交叉印证**: {imbalance_desc} ({toxicity_desc})\n"
            f"3. **物理防御策略参考**: {strategy}\n"
        )
        return fallback_md
