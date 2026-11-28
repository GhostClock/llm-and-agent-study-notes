import os
import json
import requests
import re

headers = {
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "Pragma": "no-cache",
    "Referer": "https://data.eastmoney.com/bbsj/yjbb/600031.html",
    "Sec-Fetch-Dest": "script",
    "Sec-Fetch-Mode": "no-cors",
    "Sec-Fetch-Site": "same-site",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "sec-ch-ua": "\"Google Chrome\";v=\"131\", \"Chromium\";v=\"131\", \"Not_A Brand\";v=\"24\"",
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": "\"macOS\""
}
# 脱敏说明：已移除原始抓取脚本中的个人浏览器 Cookie 与 JSESSIONID；如需携带 Cookie，请通过环境变量注入
cookies = {
    "JSESSIONID": os.getenv("EASTMONEY_JSESSIONID", ""),
}
url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
params = {
    "callback": "jQuery112302185816462860557_1733128140166",
    "sortColumns": "REPORTDATE",
    "sortTypes": "-1",
    "pageSize": "50",
    "pageNumber": "1",
    "columns": "ALL",
    "filter": "(SECURITY_CODE=\"600031\")",
    "reportName": "RPT_LICO_FN_CPD"
}

response = requests.get(url, headers=headers, cookies=cookies, params=params)
Target_data_json = re.search('.*?"data":(.*?),"count".*?', response.text,re.S).group(1)
# print(Target_data_json,type(Target_data_json))

Target_data_dict = json.loads(Target_data_json)
print(len(Target_data_dict), type(Target_data_dict))
# for i in  Target_data_dict:
#     print(i)

# 写入JSON数据
with open('三一重工.json', 'w', encoding='utf-8') as f:
    # 确保中文能正确写入，设置ensure_ascii=False
    json.dump(Target_data_dict[:20], f, ensure_ascii=False, indent=4)
