



import pandas as pd
# from futu import OpenSecTradeContext, TrdMarket, SecurityFirm, RET_OK
# trd_ctx = OpenSecTradeContext(filter_trdmarket=TrdMarket.US, host='127.0.0.1', port=11111)
# ret, data = trd_ctx.history_order_list_query(start = '2026-06-01 00:00:00',end = '2026-06-24 23:59:59',)
# if ret == RET_OK:
#     print(data)
#     if data.shape[0] > 0:  # 如果订单列表不为空
#         data.to_csv('test_preview.csv', index=False)
#         print(data['order_id'][0])  # 获取持仓第一个订单号
#         print(data['order_id'].values.tolist())  # 转为 list
# else:
#     print('history_order_list_query error: ', data)
# trd_ctx.close()



from futu import *
import time
quote_ctx = OpenQuoteContext(host='127.0.0.1', port=11111)
ret1, data1 = quote_ctx.get_option_expiration_date(code='HK.00700')

filter1 = OptionDataFilter()
filter1.delta_min = 0
filter1.delta_max = 0.1

if ret1 == RET_OK:
    expiration_date_list = data1['strike_time'].values.tolist()
    for date in expiration_date_list:
        ret2, data2 = quote_ctx.get_option_chain(code='US.QQQ', start="2026-06-26", end="2026-06-30", data_filter=None)
        if ret2 == RET_OK:
            data2.to_csv('option_chain_preview.csv', index=False)
            print(data2)
            print(data2['code'][0])  # 取第一条的股票代码
            print(data2['code'].values.tolist())  # 转为 list
        else:
            print('error:', data2)
        time.sleep(3)
else:
    print('error:', data1)
quote_ctx.close() # 结束后记得关闭当条连接，防止连接条数用尽
