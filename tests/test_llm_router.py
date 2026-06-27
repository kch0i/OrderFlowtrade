# -*- coding: utf-8 -*-
"""
Path: tests/test_llm_router.py
Description: QQQ Option GEX & Microstructure System - LLM Adaptive Router testing suite.
"""

import unittest
import asyncio
import logging
from unittest.mock import MagicMock, AsyncMock, patch
from datetime import datetime

from backend.config import settings
from backend.push.llm_router import LLMRouter, TaskRequest, TaskType, UrgencyLevel, RoutingResult

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        return f"[{record.asctime}] [{record.levelname}] [{record.name}] {record.getMessage()}"

logger = logging.getLogger("TEST_LLM_ROUTER")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(CorporateFormatter())
    logger.addHandler(handler)
    logger.propagate = False


class TestLLMRouter(unittest.TestCase):
    """
    大模型智能路由、极值触发及多级优雅降级机制测试类
    """

    def setUp(self):
        """
        初始化 LLMRouter 以及标准测试负载
        """
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        
        # 实例化路由控制器，传入虚构的 API Key
        self.router = LLMRouter(
            gemini_api_key="AIza_mock_gemini_key_12345",
            deepseek_api_key="sk_mock_deepseek_key_12345"
        )
        
        # 准备标准平稳行情负载 (Routine Flat Market)
        self.routine_payload = {
            "spot_price": 450.0,
            "gex_flip_line": 440.0,
            "ofi_value": 0.1,
            "ofi_percentile": 0.5,
            "obi_value": 0.2,
            "obi_percentile": 0.5,
            "vpin_value": 0.15,
            "vpin_percentile": 0.4,
            "iv_shift_factor": 1.0
        }

    def tearDown(self):
        """
        关闭事件循环
        """
        self.loop.close()

    def test_should_trigger_pro_by_urgency(self):
        """
        验证高物理紧急度 (HIGH/CRITICAL) 强制升档为 DeepSeek V4-Pro (True)
        """
        # 1. 紧急度为 NORMAL，不升级
        self.assertFalse(self.router._should_trigger_pro(self.routine_payload, UrgencyLevel.NORMAL))
        
        # 2. 紧急度为 HIGH，升级
        self.assertTrue(self.router._should_trigger_pro(self.routine_payload, UrgencyLevel.HIGH))
        
        # 3. 紧急度为 CRITICAL，升级
        self.assertTrue(self.router._should_trigger_pro(self.routine_payload, UrgencyLevel.CRITICAL))
        
        logger.info("[TEST_LLM_ROUTER] Passed should_trigger_pro by urgency test.")

    def test_should_trigger_pro_by_extreme_percentiles(self):
        """
        验证 OFI, OBI, VPIN 在突破极端历史百分位数时触发升档
        """
        # 1. OFI 历史分位数 >= 98% (极右端)
        ofi_high_payload = self.routine_payload.copy()
        ofi_high_payload["ofi_percentile"] = 0.99
        self.assertTrue(self.router._should_trigger_pro(ofi_high_payload, UrgencyLevel.NORMAL))

        # 2. OFI 历史分位数 <= 2% (极左端)
        ofi_low_payload = self.routine_payload.copy()
        ofi_low_payload["ofi_percentile"] = 0.01
        self.assertTrue(self.router._should_trigger_pro(ofi_low_payload, UrgencyLevel.NORMAL))

        # 3. OBI 历史分位数 >= 98%
        obi_high_payload = self.routine_payload.copy()
        obi_high_payload["obi_percentile"] = 0.985
        self.assertTrue(self.router._should_trigger_pro(obi_high_payload, UrgencyLevel.NORMAL))

        # 4. VPIN 历史分位数 >= 95% (毒性严重)
        vpin_high_payload = self.routine_payload.copy()
        vpin_high_payload["vpin_percentile"] = 0.96
        self.assertTrue(self.router._should_trigger_pro(vpin_high_payload, UrgencyLevel.NORMAL))

        logger.info("[TEST_LLM_ROUTER] Passed should_trigger_pro by extreme percentiles test.")

    def test_should_trigger_pro_by_gex_flip_proximity(self):
        """
        验证现货股价与零 Gamma 翻转线极度贴近 (gex_proximity <= 0.005) 触发升档
        """
        # spot_price = 450.0, flip_line = 449.0 -> proximity = 1/450 ≈ 0.0022 <= 0.005 -> 触发升档
        near_flip_payload = self.routine_payload.copy()
        near_flip_payload["spot_price"] = 450.0
        near_flip_payload["gex_flip_line"] = 449.0
        
        self.assertTrue(self.router._should_trigger_pro(near_flip_payload, UrgencyLevel.NORMAL))

        # spot_price = 450.0, flip_line = 440.0 -> proximity = 10/450 ≈ 0.022 > 0.005 -> 不触发升档
        far_flip_payload = self.routine_payload.copy()
        far_flip_payload["spot_price"] = 450.0
        far_flip_payload["gex_flip_line"] = 440.0
        
        self.assertFalse(self.router._should_trigger_pro(far_flip_payload, UrgencyLevel.NORMAL))
        
        logger.info("[TEST_LLM_ROUTER] Passed should_trigger_pro by GEX flip proximity test.")

    def test_visual_analysis_routing(self):
        """
        验证存在 VISUAL_ANALYSIS 任务或包含图片 visual_payload 时，强制分流至 Gemini 3.5 Flash
        """
        # 1. 任务类型为 VISUAL_ANALYSIS，无图片
        req_visual_type = TaskRequest(
            task_id="task_vis_1",
            task_type=TaskType.VISUAL_ANALYSIS,
            urgency=UrgencyLevel.NORMAL,
            data_payload=self.routine_payload
        )
        
        # 2. 任务类型为 NUMERIC_REPORT，但包含图片
        req_visual_payload = TaskRequest(
            task_id="task_vis_2",
            task_type=TaskType.NUMERIC_REPORT,
            urgency=UrgencyLevel.NORMAL,
            data_payload=self.routine_payload,
            visual_payload=["d:/mock_path/chart.png"]
        )

        # 模拟 _call_gemini_api 避免真实的 API 物理网络交互
        async def mock_gemini(prompt, payload):
            return "Mocked Gemini Report", 100, 50

        self.router._call_gemini_api = mock_gemini

        with patch('backend.push.llm_router.HAS_GEMINI', True):
            res1 = self.loop.run_until_complete(self.router.route_task(req_visual_type))
            res2 = self.loop.run_until_complete(self.router.route_task(req_visual_payload))

        self.assertEqual(res1.routed_model, settings.MODEL)
        self.assertEqual(res2.routed_model, settings.MODEL)
        self.assertEqual(res1.analysis_content, "Mocked Gemini Report")
        self.assertEqual(res2.analysis_content, "Mocked Gemini Report")
        
        logger.info("[TEST_LLM_ROUTER] Passed visual analysis routing to Gemini 3.5 Flash test.")

    def test_graceful_fallback_to_local(self):
        """
        验证当所有物理模型调用完全瘫痪/超时/不可用时，系统最终优雅降级至本地 Local Rule Fallback 引擎并生成完整的 Markdown
        """
        # 构建一个高频狂飙的触发 Pro 极值的负载
        extreme_payload = self.routine_payload.copy()
        extreme_payload["ofi_percentile"] = 0.99
        
        req = TaskRequest(
            task_id="task_ext_1",
            task_type=TaskType.NUMERIC_REPORT,
            urgency=UrgencyLevel.NORMAL,
            data_payload=extreme_payload
        )

        # 模拟所有可能的物理 API 全崩溃 (报错)
        # 1. 模拟 OpenAI 客户端创建报错
        self.router.openai_client = MagicMock()
        self.router.openai_client.chat.completions.create = AsyncMock(side_effect=Exception("Connection timed out to DeepSeek"))
        
        # 2. 模拟 Gemini 接口也发生物理熔断
        async def mock_gemini_fail(prompt, payload):
            raise Exception("Gemini API Overloaded (429)")
        self.router._call_gemini_api = mock_gemini_fail

        # 执行路由调用
        res = self.loop.run_until_complete(self.router.route_task(req))

        # 期望返回实际模型为 "local_fallback"
        self.assertEqual(res.routed_model, "local_fallback")
        
        # 验证本地硬规则引擎输出是否格式优美，包含必要的数值指标和物理定位
        content = res.analysis_content
        self.assertIn("本地硬规则", content)
        self.assertIn("市场微观物理指标快照", content)
        self.assertIn("现货股价", content)
        self.assertIn("Gamma 敞口区间", content)
        self.assertIn("知情机构买方强烈扫货", content)
        
        logger.info("[TEST_LLM_ROUTER] Passed graceful multi-stage fallback to Local Rule Engine test.")

    def test_mask_sensitive_data_in_logs(self):
        """
        验证敏感数据脱敏：日志中不会暴露完整的秘钥、API 令牌、微信 URL 散列
        """
        # 测试 mask_sensitive_data
        from backend.config import mask_sensitive_data
        
        raw_token = "sk-6d579abcd1234efgh5678"
        masked_token = mask_sensitive_data(raw_token)
        # 应保留首部 4 位，末尾 4 位，中间用 *** 代替
        self.assertEqual(masked_token, "sk-6***5678")
        
        raw_key = "AIzasyH389XnLks98218X_9281"
        masked_key = mask_sensitive_data(raw_key)
        self.assertEqual(masked_key, "AIza***9281")
        
        logger.info(f"[TEST_LLM_ROUTER] Masking test check: {raw_token} -> {masked_token}")
        logger.info("[TEST_LLM_ROUTER] Passed sensitive token masking validation test.")


if __name__ == "__main__":
    unittest.main()
