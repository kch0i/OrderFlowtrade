"""
[GEX Model] 期权 Gamma 风险敞口 (GEX) 累加与零对冲翻转能级 (Gamma Flip) 定位器
100% 内存计算模型，无 I/O，依赖底层 Black-Scholes Greeks 算子进行全链对冲敞口汇总。

物理假设与量化模型来源:
1. Squeezemetrics. (2015). GEX: Gamma Exposure. (做市商 Gamma 对冲反馈天平模型)
   - 零售买入 Call -> 做市商卖出 Call -> 做市商正 Gamma (平抑波动)
   - 零售买入 Put -> 做市商卖出 Put -> 做市商负 Gamma (放大波动/追涨杀跌)
"""

import re
import logging
from datetime import datetime
import pandas as pd
import numpy as np
from typing import Tuple, Dict, Any, List, Optional
from backend.math_engines.bs_greeks import bs_greeks

# --- 统一日志标准 ---
class CorporateFormatter(logging.Formatter):
    """
    符合企业级标准的日志格式化器
    格式: [YYYY-MM-DD HH:mm:ss.SSS] [LEVEL] [MODULE] message
    """
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created)
        return dt.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]

    def format(self, record):
        record.asctime = self.formatTime(record)
        module_name = record.name
        return f"[{record.asctime}] [{record.levelname}] [{module_name}] {record.getMessage()}"

def get_logger(name: str) -> logging.Logger:
    """获取配置好的 Logger"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(CorporateFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    return logger

logger = get_logger("GEX Model")


class GexModel:
    """
    期权 Gamma 敞口计算与做市商对冲结构模型。
    支持 0DTE 期权链代码正则提取、ATM 隐波偏置自适应修正、日内/模拟 GEX 曲线重绘与 Gamma 翻转零点高精度二分逼近搜索。
    """
    
    # 匹配 Futu US Option 格式: US.TICKERYYMMDDC/P行权价*1000
    # 例如: US.QQQ260626C450000 ➔ 看涨 (C), 提取行权价 450000 -> 450.0
    OPTION_CODE_PATTERN = re.compile(r"^US\.([A-Z]+)\d{6}([CP])(\d+)$")

    @classmethod
    def parse_strike_and_type(cls, option_code: str) -> Optional[Tuple[float, str]]:
        """
        静态强正则解析方法。从富途期权代码中解析出行权价 K 与期权方向 (CALL/PUT)。
        
        :param option_code: 富途期权合约代码 (e.g. 'US.QQQ260626C450000')
        :return: 元组 (行权价 K, 类型 'CALL'/'PUT')，若解析失败则返回 None
        """
        if not option_code:
            return None
        
        # 剥离前后空白字符
        code_clean = option_code.strip()
        match = cls.OPTION_CODE_PATTERN.match(code_clean)
        if not match:
            return None
            
        _, opt_type_char, strike_scaled_str = match.groups()
        opt_type = "CALL" if opt_type_char == "C" else "PUT"
        
        try:
            # 富途期权行权价放大了 1000 倍，需还原
            strike_price = float(strike_scaled_str) / 1000.0
            return strike_price, opt_type
        except Exception as e:
            logger.error(f"parse_strike_and_type -> Error parsing strike value in '{option_code}': {str(e)}")
            return None

    @staticmethod
    def calculate_atm_iv_shift(
        option_chain_df: pd.DataFrame, 
        spot_price: float, 
        pre_market_base_ivs: Dict[float, float]
    ) -> float:
        """
        寻找平值 (ATM) 周边 5 档 0DTE 合约，计算隐含波动率盘中实时偏离因子 (IV Shift Factor)。
        
        :param option_chain_df: 含有 'option', 'iv' 字段的 DataFrame
        :param spot_price: QQQ 标的现货最新价 S (单位: 美元)
        :param pre_market_base_ivs: 盘前预存的行权价->基准IV字典 (e.g. {450.0: 0.185, 451.0: 0.187})
        :return: 隐波漂移校准因子 (IV_Shift_Factor, 默认 1.0 代表不偏移)
        """
        if option_chain_df.empty or not pre_market_base_ivs or spot_price <= 0.0:
            return 1.0

        try:
            # 1. 解析出链中所有行权价
            strikes = []
            for code in option_chain_df['option']:
                res = GexModel.parse_strike_and_type(code)
                if res:
                    strikes.append(res[0])
                else:
                    strikes.append(np.nan)
            
            df_temp = option_chain_df.copy()
            df_temp['strike'] = strikes
            df_temp = df_temp.dropna(subset=['strike'])
            
            unique_strikes = sorted(df_temp['strike'].unique().tolist())
            if not unique_strikes:
                return 1.0

            # 2. 二分定位，找出最靠近现价的行权价 K_ATM
            import bisect
            idx = bisect.bisect_left(unique_strikes, spot_price)
            
            # 定位最近的那个
            if idx == 0:
                k_atm = unique_strikes[0]
                idx_atm = 0
            elif idx >= len(unique_strikes):
                k_atm = unique_strikes[-1]
                idx_atm = len(unique_strikes) - 1
            else:
                k_left = unique_strikes[idx-1]
                k_right = unique_strikes[idx]
                if abs(k_left - spot_price) < abs(k_right - spot_price):
                    k_atm = k_left
                    idx_atm = idx - 1
                else:
                    k_atm = k_right
                    idx_atm = idx

            # 3. 向上向下各取 2 档，组成 5 档平值行权价区间
            start_idx = max(0, idx_atm - 2)
            end_idx = min(len(unique_strikes), start_idx + 5)
            # 保证尽可能取满 5 档
            if end_idx - start_idx < 5:
                start_idx = max(0, end_idx - 5)
                
            atm_strikes = unique_strikes[start_idx:end_idx]

            # 4. 计算 5 档行权价的实时 IV 与盘前静态基准 IV 的比例
            real_sum = 0.0
            pre_sum = 0.0
            valid_count = 0

            for strike in atm_strikes:
                pre_iv = pre_market_base_ivs.get(strike)
                if pre_iv is None or pre_iv <= 1e-4:
                    continue
                
                # 找出链中对应的行权价的所有合约的平均实时 IV
                strike_rows = df_temp[df_temp['strike'] == strike]
                if strike_rows.empty:
                    continue
                
                real_iv_avg = strike_rows['iv'].mean()
                if pd.isna(real_iv_avg) or real_iv_avg <= 1e-4:
                    continue
                
                real_sum += real_iv_avg
                pre_sum += pre_iv
                valid_count += 1

            if valid_count > 0 and pre_sum > 0.0:
                shift_factor = real_sum / pre_sum
                # 限幅保护，防数据畸变导致的异常缩放 (限制在 0.2 ~ 5.0 之间)
                shift_factor = max(0.2, min(shift_factor, 5.0))
                logger.info(f"ATM IV Shift Factor computed over {valid_count} strikes: {shift_factor:.4f}")
                return shift_factor
                
        except Exception as e:
            logger.error(f"calculate_atm_iv_shift -> Exception: {str(e)}")
            
        return 1.0

    def calculate_gex_profile(
        self, 
        option_chain_df: pd.DataFrame, 
        spot_price: float, 
        r: float, 
        q: float, 
        iv_shift_factor: float = 1.0,
        simulated_spot_shift_pct: float = 0.0,
        simulated_iv_shift_pct: float = 0.0
    ) -> pd.DataFrame:
        """
        计算全链各个行权价上的 Gamma 敞口分布。
        
        :param option_chain_df: 输入原始期权链，内含 'option', 'open_interest', 'iv', 'T' (年化到期时间)
        :param spot_price: 标的 QQQ 最新价 (单位: 美元)
        :param r: 无风险利率
        :param q: 标的年化股息率
        :param iv_shift_factor: 当前计算出的盘中 IV Shift 校准系数
        :param simulated_spot_shift_pct: 调试控制台偏置：模拟股价百分比变化（如 +0.02 代表 QQQ 上涨 2%）
        :param simulated_iv_shift_pct: 调试控制台偏置：模拟隐波百分比变化（如 -0.10 代表全链隐波暴降 10%）
        :return: 包含 ['strike', 'call_gex', 'put_gex', 'total_gex', 'raw_gamma'] 的 DataFrame
        """
        if option_chain_df.empty or spot_price <= 0.0:
            return pd.DataFrame(columns=['strike', 'call_gex', 'put_gex', 'total_gex', 'raw_gamma'])

        # 1. 注入偏置价格 (调参沙盒模拟)
        S = spot_price * (1.0 + simulated_spot_shift_pct)
        if S <= 0.0:
            return pd.DataFrame(columns=['strike', 'call_gex', 'put_gex', 'total_gex', 'raw_gamma'])

        # 解析行权价与类型
        parsed = [self.parse_strike_and_type(code) for code in option_chain_df['option']]
        
        strikes = []
        opt_types = []
        for p in parsed:
            if p:
                strikes.append(p[0])
                opt_types.append(p[1])
            else:
                strikes.append(np.nan)
                opt_types.append(None)

        df = option_chain_df.copy()
        df['strike'] = strikes
        df['type'] = opt_types
        df = df.dropna(subset=['strike', 'type'])

        call_gex_list = []
        put_gex_list = []
        raw_gamma_list = []

        for _, row in df.iterrows():
            # IV 校准缩放
            # 如果 df 中含 pre_market 基准 'base_iv' 字段，则采用，否则用当前 'iv'
            base_iv = row.get('base_iv', row['iv'])
            if pd.isna(base_iv):
                base_iv = row['iv']
                
            sigma_scaled = base_iv * iv_shift_factor * (1.0 + simulated_iv_shift_pct)

            # 隐波异常保护 (IV <= 0.01% 直接归零 Gamma)
            if sigma_scaled <= 0.0001 or pd.isna(sigma_scaled):
                gamma = 0.0
                delta = 0.0
            else:
                # 调用无状态高精度 B-S 希腊字母算子
                greeks = bs_greeks(
                    S=S, 
                    K=row['strike'], 
                    T=row['T'], 
                    r=r, 
                    q=q, 
                    sigma=sigma_scaled, 
                    option_type=row['type']
                )
                gamma = greeks.get('gamma', 0.0)
                delta = greeks.get('delta', 0.0)

            # 针对深虚值/深实值期权 (Delta 极靠边缘 [0.0, 0.02) 和 (0.98, 1.0] 的绝对值)
            # 强制 Gamma Clipping 过滤流动性噪点
            abs_delta = abs(delta)
            if abs_delta < 0.02 or abs_delta > 0.98:
                gamma = 0.0

            raw_gamma_list.append(gamma)

            # Squeezemetrics GEX 核心公式:
            # GEX = OI * Gamma * S^2 * 0.5 * 100
            # S^2 带有正股价二次幂放大效应
            oi = float(row['open_interest']) if not pd.isna(row['open_interest']) else 0.0
            gex_val = oi * gamma * (S ** 2) * 0.5 * 100.0

            if row['type'] == 'CALL':
                call_gex_list.append(gex_val)
                put_gex_list.append(0.0)
            else:
                call_gex_list.append(0.0)
                # 看跌期权为做市商卖出对冲端负敞口
                put_gex_list.append(-gex_val)

        df['raw_gamma'] = raw_gamma_list
        df['call_gex'] = call_gex_list
        df['put_gex'] = put_gex_list
        df['total_gex'] = df['call_gex'] + df['put_gex']

        # 按行权价聚合累加
        grouped = df.groupby('strike')[['call_gex', 'put_gex', 'total_gex', 'raw_gamma']].sum().reset_index()
        grouped = grouped.sort_values(by='strike').reset_index(drop=True)
        
        return grouped

    def find_gamma_flip_point(
        self, 
        option_chain_df: pd.DataFrame,
        spot_price: float,
        r: float,
        q: float,
        iv_shift_factor: float = 1.0,
        simulated_iv_shift_pct: float = 0.0
    ) -> float:
        """
        高精度二分迭代搜索算法。定位做市商 Gamma 多空对冲天平翻转零点 (Gamma Flip Line)。
        在这个股价下，全链做市商的总 Gamma 敞口正好为 0 (从正 Gamma 区转为负 Gamma 追涨杀跌区)。
        
        :param option_chain_df: 原始期权链 DataFrame
        :param spot_price: 标的 QQQ 最新价 S (单位: 美元)
        :param r: 无风险利率
        :param q: 年化红利支付率
        :param iv_shift_factor: 盘中 IV 漂移系数
        :param simulated_iv_shift_pct: 隐波偏置
        :return: 零敞口能级对应的 QQQ 股价 (美元)。若区间内无翻转零点，则返回 0.0。
        """
        if option_chain_df.empty or spot_price <= 0.0:
            return 0.0

        # 定义左/右两端边界 (当前现价 +/- 10% 区间，属于美股 0DTE 日内剧震极限)
        s_left = 0.9 * spot_price
        s_right = 1.1 * spot_price

        # 辅助目标函数: 计算特定股价 S_tilde 下的全链总 Gamma Exposure
        def f_gex(S_tilde: float) -> float:
            shift_pct = (S_tilde - spot_price) / spot_price
            profile = self.calculate_gex_profile(
                option_chain_df=option_chain_df,
                spot_price=spot_price,
                r=r,
                q=q,
                iv_shift_factor=iv_shift_factor,
                simulated_spot_shift_pct=shift_pct,
                simulated_iv_shift_pct=simulated_iv_shift_pct
            )
            return float(profile['total_gex'].sum())

        try:
            # 评估两端目标函数值
            y_left = f_gex(s_left)
            y_right = f_gex(s_right)

            # 若同号，说明在当前区间内没有翻转点 (比如全盘正 Gamma 或负 Gamma 爆表)
            if y_left * y_right > 0.0:
                logger.warning(f"Gamma Flip Point not found in interval [{s_left:.2f}, {s_right:.2f}]. "
                               f"GEX at boundaries: Left={y_left:.2f}, Right={y_right:.2f}. Fallback to 0.0.")
                return 0.0

            # 存在异号，执行二分迭代逼近 (最大迭代 50 次，高精度容差 10^-4)
            max_iter = 50
            tolerance = 1e-4
            
            for i in range(max_iter):
                s_mid = 0.5 * (s_left + s_right)
                y_mid = f_gex(s_mid)

                # 若满足逼近条件或边界极其收敛，则退出
                if abs(y_mid) < tolerance or (s_right - s_left) < tolerance:
                    logger.info(f"Gamma Flip Zero Line converged in {i+1} iterations: S*={s_mid:.4f}, Net GEX={y_mid:.4f}")
                    return float(s_mid)

                # 判断零值在哪个半区
                # 如果 f(s_left) 与 f(s_mid) 异号，说明零点在左半区
                if y_left * y_mid < 0.0:
                    s_right = s_mid
                else:
                    s_left = s_mid
                    y_left = y_mid # 保持 y_left 状态与 s_left 一致

            # 最终收敛
            final_val = 0.5 * (s_left + s_right)
            logger.info(f"Gamma Flip search complete. Final S*={final_val:.4f}")
            return float(final_val)

        except Exception as e:
            logger.error(f"find_gamma_flip_point -> Exceptional search crash: {str(e)}")
            return 0.0
