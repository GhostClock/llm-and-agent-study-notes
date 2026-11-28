
from pathlib import Path

from models import call_qwen

"""
    构建第4个版本的提示词内容《提示词-第四版.md》，并调用qwen模型得到结果.
"""

def build_prompt():
    project_dir = Path(__file__).resolve().parents[1]
    docs_dir = project_dir / 'docs'
    prompt_dir = project_dir / 'prompt'

    product_name_knowledge = (
        docs_dir / '产品名创作知识库.md'
    ).read_text(encoding='utf-8')
    product_name_forbidden_words = (
        docs_dir / '产品名和广告语禁用词库.md'
    ).read_text(encoding='utf-8')
    product_description_knowledge = (
        docs_dir / '产品描述创作知识库.md'
    ).read_text(encoding='utf-8')
    poster_slogan_knowledge = (
        docs_dir / '海报广告语创作知识库.md'
    ).read_text(encoding='utf-8')
    naming_vocabulary = (
        docs_dir / '产品命名词汇分类.md'
    ).read_text(encoding='utf-8')
    prompt_template = (
        prompt_dir / '提示词-第四版.md'
    ).read_text(encoding='utf-8')

    system_prompt = f'''{prompt_template}

## 参考知识库

### 产品名创作知识库
{product_name_knowledge}

### 产品名和广告语禁用词库
{product_name_forbidden_words}

### 产品描述创作知识库
{product_description_knowledge}

### 海报广告语创作知识库
{poster_slogan_knowledge}

### 产品命名词汇分类
{naming_vocabulary}
'''

    # 用户提供产品基础信息
    user_prompt = '''
- 产品介绍：经典芋泥新升级，芋泥香气更浓郁
- 主要元素：芋圆+冷冻紫薯芋泥+蜜香工夫奶茶
- 可选小料：按照奶茶系列添加小料
- 口味描述：经典厚芋泥奶茶新鲜升级，芋泥更香浓，更细腻，搭配软糯芋圆，双芋更香，口感更厚，超级满足。
- 宣传语需突出重点：突出芋泥新升级，更香更细腻
- 目标客群：学生、年轻上班族。
'''

    print(f'提示词长度：{len(system_prompt)}')
    return call_qwen(system_prompt, user_prompt)


if __name__ == '__main__':
    result = build_prompt()
    print(result)

    # 写入本地md文件，方便查看
    with open("prompt4结果.md", 'w', encoding='utf-8') as f:
        f.write(result)
