
from pathlib import Path

from models import call_qwen

"""
    构建第2个版本的提示词内容《提示词-第二版.md》，并调用qwen模型得到结果.
"""

def build_prompt():
    project_dir = Path(__file__).resolve().parents[1]
    prompt_dir = project_dir / 'prompt'

    prompt_template = (
        prompt_dir / '提示词-第二版.md'
    ).read_text(encoding='utf-8')

    # 系统提示词：固定部分
    system_prompt = f'''{prompt_template}'''

    # 用户提示词：用户提供产品基础信息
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
    with open("prompt2结果.md", 'w', encoding='utf-8') as f:
        f.write(result)

