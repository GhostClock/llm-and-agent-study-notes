import json
import os
import pytest
from tools import verify_seo_compliance, verify_cultural_compliance

def test_generated_campaign_structure():
    files = [f for f in os.listdir(".") if f.startswith("campaign_") and f.endswith(".json")]
    if not files:
        pytest.skip("未找到生成的 campaign 文件")
    latest = max(files, key=os.path.getctime)
    with open(latest, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert "product" in data
    assert "campaigns" in data
    for market in ["us", "japan", "germany"]:
        assert market in data["campaigns"]
        for platform in ["amazon", "google"]:
            assert platform in data["campaigns"][market]
            assert len(data["campaigns"][market][platform]) > 0

def test_seo_compliance():
    files = [f for f in os.listdir(".") if f.startswith("campaign_") and f.endswith(".json")]
    if not files:
        pytest.skip("未找到生成的 campaign 文件")
    latest = max(files, key=os.path.getctime)
    with open(latest, "r", encoding="utf-8") as f:
        data = json.load(f)
    us_amazon = data["campaigns"]["us"]["amazon"]
    us_google = data["campaigns"]["us"]["google"]
    assert verify_seo_compliance.invoke({"text": us_amazon, "market": "us"}) == "PASS"
    assert verify_seo_compliance.invoke({"text": us_google, "market": "us"}) == "PASS"

def test_cultural_compliance():
    files = [f for f in os.listdir(".") if f.startswith("campaign_") and f.endswith(".json")]
    if not files:
        pytest.skip("未找到生成的 campaign 文件")
    latest = max(files, key=os.path.getctime)
    with open(latest, "r", encoding="utf-8") as f:
        data = json.load(f)
    for market, texts in data["campaigns"].items():
        amazon_text = texts["amazon"]
        assert verify_cultural_compliance.invoke({"text": amazon_text, "market": market}) == "PASS"