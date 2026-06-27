# -*- coding: utf-8 -*-
import asyncio
import logging
import sys

# 强制设置 sys.stdout 编码为 utf-8
sys.stdout.reconfigure(encoding='utf-8')

# 配置日志输出到终端，使用 UTF-8
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
    stream=sys.stdout
)

async def main():
    print("=== 开始手动运行 AI 导师复盘步进机测试 ===")
    
    # 1. 物理加载 settings 并输出 webhook URL 
    from backend.config import settings
    print(f"配置文件中的 WECHAT_WEBHOOK_URL: {settings.WECHAT_WEBHOOK_URL}")
    print(f"GEMINI_API_KEY: {settings.GEMINI_API_KEY[:10]}...")
    print(f"DEEPSEEK_API_KEY: {settings.DEEPSEEK_API_KEY[:10]}...")
    
    # 2. 初始化数据库
    from backend.db.connection import db_provider
    db_provider.initialize()
    print("数据库初始化成功！")
    
    # 3. 初始化 wechat_throttler 和 llm_router
    from backend.push.wechat_throttler import WeChatThrottler
    from backend.push.llm_router import LLMRouter
    import backend.main as main_mod
    
    # 实例化 wechat_throttler
    wt = WeChatThrottler()
    await wt.start()
    main_mod.wechat_throttler = wt
    print("WeChat Throttler 启动完毕！")
    
    # 实例化 llm_router
    lr = LLMRouter()
    main_mod.llm_router = lr
    print("LLMRouter 启动完毕！")
    
    # 4. 执行 run_llm_review_stepper
    print("\n--- 开始调用 run_llm_review_stepper ---")
    try:
        await main_mod.run_llm_review_stepper()
        print("\n--- run_llm_review_stepper 执行完毕 ---")
    except Exception as e:
        print(f"运行 stepper 时发生异常: {e}")
        import traceback
        traceback.print_exc()
        
    # 5. 等待 5 秒，给 wechat_throttler 异步队列消费和推送的时间
    print("\n等待 wechat_throttler 消费队列消息并发送...")
    await asyncio.sleep(5)
    
    # 停止 wt
    await wt.stop()
    print("测试完毕！")

if __name__ == "__main__":
    asyncio.run(main())
