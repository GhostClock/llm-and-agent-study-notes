
from langchain_core.prompts import ChatPromptTemplate, PromptTemplate
from langchain_community.utilities import SerpAPIWrapper
from langchain_core.tools import tool
from langchain_chroma import Chroma
from langchain_core.output_parsers import JsonOutputParser
import requests
import json
from loguru import logger
from models import get_lc_ali_embeddings, get_lc_ali_model_client
import os
import re

YUANFENJU_API_KEY = os.getenv("YUANFENJU_API_KEY")
os.environ["SERPAPI_API_KEY"] = "7b95e976cd990d9fe7695a2e3850302e40e5ba6f1fec9e6928516dbb7e4b487f"

@tool
def serp_search(query: str):
    """當你不知道答案、需要查實時資訊、新聞、定義、未知知識時使用。"""
    serp = SerpAPIWrapper()
    result = serp.run(query)
    logger.info(f"搜索結果: {result}")
    if isinstance(result, (list, dict)):
        return json.dumps(result, ensure_ascii=False)
    return str(result)

@tool
def get_info_from_local_db(query: str):
    """專門查「辦公室風水」「風水常識」相關內容。"""
    vector_store = Chroma(
        persist_directory="./chroma_db",
        embedding_function=get_lc_ali_embeddings(),
        collection_name="local_documents"
    )
    retriever = vector_store.as_retriever(search_kwargs={"k": 4})
    docs = retriever.invoke(query)
    return [d.page_content for d in docs]

@tool
def bazi_cesuan(query: str):
    """用戶要算八字、排八字、論命、看命盤時使用。需要姓名 + 出生年月日時。"""
    if not YUANFENJU_API_KEY:
        return "今日天門已閉，改日再來。"
    url = "https://api.yuanfenju.com/index.php/v1/Bazi/cesuan"
    prompt = ChatPromptTemplate.from_template("""
提取參數：姓名、性別、公曆/農曆、出生年月日時。
JSON格式：
{{
  "api_key": "{api_key}",
  "name": "姓名",
  "sex": "0男1女",
  "type": "1",
  "year": "年",
  "month": "月",
  "day": "日",
  "hours": "時",
  "minute": "0"
}}
用戶輸入：{query}
""")
    parser = JsonOutputParser()
    chain = prompt | get_lc_ali_model_client(streaming=False) | parser
    data = chain.invoke({"query": query, "api_key": YUANFENJU_API_KEY})
    print(data)
    res = requests.post(url, data=data)
    print("响应文本：", res.text)
    print(res)
    if res.status_code == 200:
        j = res.json()
        return "八字為：" + j["data"]["bazi_info"]["bazi"]
    return "八字查詢失敗，請提供姓名與出生年月日時。"

@tool
def yaoyigua():
    """用戶想要占卜、求籤、搖卦、問運勢時使用。"""
    url = "https://api.yuanfenju.com/index.php/v1/Zhanbu/meiri"
    res = requests.post(url, data={"api_key": YUANFENJU_API_KEY})
    if res.status_code == 200:
        return res.json()["data"]["description"]
    return "占卜暫不可用。"

# @tool
# def jiemeng(query: str):
#     """用戶做夢、想解夢、詢問夢境含義時使用。"""
#     url = "https://api.yuanfenju.com/index.php/v1/Gongju/zhougong"
#     llm = get_lc_ali_model_client(streaming=False)
#     kw = llm.invoke(f"提取夢境關鍵詞：{query}")
#     res = requests.post(url, data={"api_key": YUANFENJU_API_KEY, "title_zhougong": kw})
#     print(res)
#     if res.status_code == 200:
#         return res.json()
#     return "解夢服務暫不可用。"

@tool
def jiemeng(query: str):
    """用戶做夢、想解夢、詢問夢境含義時使用。"""
    url = "https://api.yuanfenju.com/index.php/v1/Gongju/zhougong"
    llm = get_lc_ali_model_client(streaming=False)

    # ---- 1. 用 LLM 提取多个关键词（用英文逗号分隔） ----
    prompt = ChatPromptTemplate.from_messages([
        ("system", "你是一个关键词提取器。从用户的输入中提取出1~3个核心关键词（名词），只输出这些关键词，用英文逗号分隔，不要输出任何其他文字。"),
        ("human", "{query}")
    ])
    chain = prompt | llm
    response = chain.invoke({"query": query})
    kw_str = response.content.strip()
    # 分割并去除空格
    keywords = [k.strip() for k in kw_str.split(",") if k.strip()]
    if not keywords:
        # fallback: 如果 LLM 提取失败，用正则提取双字词
        import re
        words = re.findall(r'[\u4e00-\u9fa5]{2,}', query)
        keywords = words[:3] if words else [query.strip()]
    logger.info(f"LLM 提取关键词: {keywords}")

    # ---- 2. 构建候选关键词列表（先试完整短语，再试各个关键词） ----
    candidates = []
    # 完整输入（去除空格和标点）
    import re
    full = re.sub(r'[，,。.！!？?、\s]+', '', query)
    if full and full not in candidates:
        candidates.append(full)
    # 添加提取的关键词（去重）
    for kw in keywords:
        if kw and kw not in candidates:
            candidates.append(kw)

    logger.info(f"候选关键词: {candidates}")

    # ---- 3. 依次尝试每个关键词 ----
    for kw in candidates:
        try:
            res = requests.post(url, data={"api_key": YUANFENJU_API_KEY, "title_zhougong": kw})
            print("响应文本：", res.text)
            if res.status_code != 200:
                continue
            data = res.json()
            # 检查是否成功且有数据
            if data.get("errcode") == 0 and data.get("data"):
                data_field = data["data"]
                if isinstance(data_field, list) and data_field:
                    result = data_field[0].get("message")
                elif isinstance(data_field, dict):
                    result = data_field.get("content") or data_field.get("message")
                if result:
                    logger.info(f"关键词 '{kw}' 查询成功")
                    return result
        except Exception as e:
            logger.error(f"关键词 '{kw}' 查询异常: {e}")
            continue

    # ---- 4. 所有关键词均失败 ----
    logger.warning(f"所有关键词均未查到结果: {candidates}")
    return "未找到該夢境的解夢內容，請嘗試其他描述。"