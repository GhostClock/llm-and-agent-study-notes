
file_path = "../docs/01_订单中心需求文档.md"
file_path = "../docs/02_生产巡检记录.txt"

with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

print(content)
