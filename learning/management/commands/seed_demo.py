from django.core.management.base import BaseCommand
import json

from learning.models import Badge, CoursePath, Dungeon, DungeonChest, DungeonItem, DungeonStage, Lesson, Module, MonsterType, Skill


class Command(BaseCommand):
    help = '导入 AI 学习路径系统示例数据'

    def handle(self, *args, **options):
        course_path, _ = CoursePath.objects.update_or_create(
            title='零基础 AI 启航路径',
            defaults={'description': '适合完全没有编程基础的学生，从 Python、数据、机器学习概念开始逐步入门。', 'difficulty': 'beginner', 'order': 1, 'color_theme': '#6C63FF', 'icon': 'AI'}
        )
        module, _ = Module.objects.update_or_create(course_path=course_path, title='Python 编程基础', defaults={'description': '学习变量、条件、循环和函数，为 AI 学习打基础。', 'order': 1})
        Lesson.objects.update_or_create(module=module, title='认识人工智能', defaults={'summary': '了解 AI 的定义、应用场景和学习路线。', 'content': '人工智能是让机器具备感知、学习、推理和决策能力的技术。', 'challenge_question': 'AI 的中文全称是什么？', 'challenge_answer': '人工智能', 'xp_reward': 60, 'estimated_minutes': 25, 'order': 1})
        Lesson.objects.update_or_create(module=module, title='Python 基础语法', defaults={'summary': '学习 Python 的基本语法和数据类型。', 'content': 'Python 是一种高级编程语言，以简洁的语法和强大的功能著称。', 'challenge_question': 'Python 中用于条件判断的关键字是什么？', 'challenge_answer': 'if', 'xp_reward': 50, 'estimated_minutes': 30, 'order': 2})
        Lesson.objects.update_or_create(module=module, title='机器学习概述', defaults={'summary': '了解机器学习的基本概念和分类。', 'content': '机器学习是人工智能的一个分支，让计算机从数据中学习模式。', 'challenge_question': '用于训练模型的数据集合称为什么？', 'challenge_answer': '训练集', 'xp_reward': 60, 'estimated_minutes': 25, 'order': 3})

        monster_types = [
            ('基础怪', '👾', '#6b7280', '基础类型怪物'),
            ('编程怪', '🐍', '#374151', '与编程相关的怪物'),
            ('数据怪', '📊', '#3b82f6', '与数据相关的怪物'),
            ('AI Boss', '🤖', '#ef4444', 'AI 主题的 Boss'),
            ('数学怪', '📐', '#8b5cf6', '数学相关的怪物'),
            ('神经网络怪', '🧠', '#ec4899', '神经网络主题怪物'),
        ]
        monster_type_map = {}
        for name, icon, color, desc in monster_types:
            mt, _ = MonsterType.objects.update_or_create(
                name=name,
                defaults={'icon': icon, 'color': color, 'description': desc}
            )
            monster_type_map[name] = mt

        skills = [
            ('知识斩', '释放知识之力攻击敌人', '⚔️', 20, 30, 0, 0, 'attack', 0),
            ('治愈之光', '恢复自身血量', '💚', 25, 0, 35, 0, 'heal', 1),
            ('护盾术', '获得护盾抵挡伤害', '🛡️', 30, 0, 0, 25, 'defense', 2),
            ('暴击术', '造成双倍伤害', '💥', 35, 50, 0, 0, 'special', 3),
        ]
        for name, desc, icon, energy, damage, heal, shield, skill_type, cooldown in skills:
            Skill.objects.update_or_create(
                name=name,
                defaults={
                    'description': desc,
                    'icon': icon,
                    'energy_cost': energy,
                    'damage_bonus': damage,
                    'heal_amount': heal,
                    'shield_amount': shield,
                    'skill_type': skill_type,
                    'cooldown_turns': cooldown,
                }
            )

        dungeon1, _ = Dungeon.objects.update_or_create(
            title='新手训练营',
            defaults={'subtitle': 'AI 基础副本', 'description': '面向零基础学生的首个副本，通过多种小游戏学习 AI 基础概念。', 'difficulty': 'easy', 'recommended_level': 1, 'xp_reward': 120, 'badge_reward_text': '解锁「AI 训练者」', 'order': 1}
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon1, title='第一层：AI 认知怪',
            defaults={
                'description': '回答人工智能相关题目，击败认知怪',
                'task_type': 'quiz', 'order': 1, 'xp_reward': 30,
                'target_answer': '人工智能', 'hint': 'AI 认知怪对基础概念最敏感。',
                'monster_name': 'AI 认知怪', 'monster_type': monster_type_map['基础怪'],
                'monster_hp': 100, 'monster_attack': 10,
                'weakness_answer': '人工智能', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'time_limit': 30,
                    'questions': [
                        {'q': 'AI 的中文全称是什么？', 'options': ['人工智能', '机器学习', '深度学习', '神经网络'], 'answer': 0},
                        {'q': 'Python 中用于条件判断的关键字是什么？', 'options': ['for', 'while', 'if', 'def'], 'answer': 2},
                        {'q': '用于训练模型的数据集合称为什么？', 'options': ['测试集', '验证集', '训练集', '数据集'], 'answer': 2},
                    ]
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon1, title='第二层：Python 影狼',
            defaults={
                'description': '快速输入 Python 代码击败影狼',
                'task_type': 'typing_race', 'order': 2, 'xp_reward': 35,
                'target_answer': '', 'hint': '影狼害怕精准的代码输入。',
                'monster_name': 'Python 影狼', 'monster_type': monster_type_map['编程怪'],
                'monster_hp': 110, 'monster_attack': 12,
                'weakness_answer': '', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'time_limit': 30,
                    'text': 'print("Hello, AI World!")\nname = "Python"\nprint(f"Hello, {name}")\nfor i in range(3):\n    print(f"Step {i+1}")'
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon1, title='第三层：数据守卫',
            defaults={
                'description': '记忆翻牌匹配 AI 术语与定义',
                'task_type': 'memory_match', 'order': 3, 'xp_reward': 40,
                'target_answer': '', 'hint': '数据守卫考验你的记忆力。',
                'monster_name': '数据守卫', 'monster_type': monster_type_map['AI Boss'],
                'monster_hp': 150, 'monster_attack': 18,
                'weakness_answer': '', 'weakness_multiplier': 3,
                'is_boss': True,
                'special_ability': '每回合有概率施放数据风暴',
                'game_config': json.dumps({
                    'time_limit': 60,
                    'pairs': [
                        ['AI', '人工智能'],
                        ['ML', '机器学习'],
                        ['DL', '深度学习'],
                        ['NN', '神经网络'],
                        ['CV', '计算机视觉'],
                        ['NLP', '自然语言处理']
                    ]
                }),
            }
        )

        chest_data1 = [
            ('初战宝箱', '首通奖励宝箱', 80, '回血药水', 1, 100, 1),
            ('勇者宝箱', '通关奖励宝箱', 120, '能量饮料', 2, 100, 2),
        ]
        for name, description, xp_reward, item_name, item_qty, drop_rate, order in chest_data1:
            DungeonChest.objects.update_or_create(
                dungeon=dungeon1,
                name=name,
                defaults={'description': description, 'xp_reward': xp_reward, 'item_reward_name': item_name, 'item_reward_quantity': item_qty, 'drop_rate': drop_rate, 'order': order}
            )

        dungeon2, _ = Dungeon.objects.update_or_create(
            title='数据迷宫',
            defaults={'subtitle': '机器学习进阶', 'description': '深入探索数据世界，挑战多种动态小游戏。', 'difficulty': 'normal', 'recommended_level': 3, 'xp_reward': 200, 'badge_reward_text': '解锁「数据大师」', 'order': 2}
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon2, title='数据沼泽',
            defaults={
                'description': '快速心算数学题，穿越数据沼泽',
                'task_type': 'math_speed', 'order': 1, 'xp_reward': 40,
                'target_answer': '', 'hint': '数据史莱姆害怕精确的计算。',
                'monster_name': '数据史莱姆', 'monster_type': monster_type_map['数据怪'],
                'monster_hp': 120, 'monster_attack': 14,
                'weakness_answer': '', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'time_limit': 45,
                    'problem_count': 10,
                    'operators': ['+', '-', '*']
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon2, title='特征森林',
            defaults={
                'description': '将代码块按正确顺序排列',
                'task_type': 'code_sort', 'order': 2, 'xp_reward': 45,
                'target_answer': '', 'hint': '特征树精害怕有序的代码逻辑。',
                'monster_name': '特征树精', 'monster_type': monster_type_map['数据怪'],
                'monster_hp': 140, 'monster_attack': 16,
                'weakness_answer': '', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'time_limit': 45,
                    'blocks': [
                        'from sklearn.datasets import load_iris',
                        'data = load_iris()',
                        'X, y = data.data, data.target',
                        'from sklearn.model_selection import train_test_split',
                        'X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)',
                    ],
                    'correct_order': [0, 1, 2, 3, 4]
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon2, title='模型Boss：神经网络',
            defaults={
                'description': '点击快速出现的目标，击败神经网络Boss',
                'task_type': 'click_reaction', 'order': 3, 'xp_reward': 60,
                'target_answer': '', 'hint': '神经网络Boss移动迅速，需要快速反应。',
                'monster_name': '神经网络Boss', 'monster_type': monster_type_map['神经网络怪'],
                'monster_hp': 200, 'monster_attack': 22,
                'weakness_answer': '', 'weakness_multiplier': 3,
                'is_boss': True,
                'special_ability': '可以释放梯度消失技能',
                'game_config': json.dumps({
                    'time_limit': 20,
                    'target_count': 15
                }),
            }
        )

        chest_data2 = [
            ('数据宝箱', '探索数据迷宫的奖励', 100, '能量饮料', 2, 100, 1),
            ('模型宝箱', '击败Boss后的奖励', 150, '暴击卷轴', 1, 80, 2),
        ]
        for name, description, xp_reward, item_name, item_qty, drop_rate, order in chest_data2:
            DungeonChest.objects.update_or_create(
                dungeon=dungeon2,
                name=name,
                defaults={'description': description, 'xp_reward': xp_reward, 'item_reward_name': item_name, 'item_reward_quantity': item_qty, 'drop_rate': drop_rate, 'order': order}
            )

        dungeon3, _ = Dungeon.objects.update_or_create(
            title='算法秘境',
            defaults={'subtitle': '高级算法挑战', 'description': '挑战各种经典算法问题，通过动态小游戏提升你的AI实力。', 'difficulty': 'hard', 'recommended_level': 5, 'xp_reward': 300, 'badge_reward_text': '解锁「算法王者」', 'order': 3}
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon3, title='排序峡谷',
            defaults={
                'description': '回答算法相关题目，击败排序巨魔',
                'task_type': 'quiz', 'order': 1, 'xp_reward': 50,
                'target_answer': '快速排序', 'hint': '平均O(nlogn)时间复杂度的排序算法。',
                'monster_name': '排序巨魔', 'monster_type': monster_type_map['数学怪'],
                'monster_hp': 150, 'monster_attack': 18,
                'weakness_answer': '快速排序', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'time_limit': 30,
                    'questions': [
                        {'q': '平均O(nlogn)时间复杂度的排序算法是？', 'options': ['冒泡排序', '快速排序', '插入排序', '选择排序'], 'answer': 1},
                        {'q': '带有启发式的最优路径搜索算法是？', 'options': ['BFS', 'DFS', 'A*', 'Dijkstra'], 'answer': 2},
                        {'q': 'CNN在图像识别中的全称是？', 'options': ['循环神经网络', '卷积神经网络', '生成对抗网络', '深度信念网络'], 'answer': 1},
                    ]
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon3, title='搜索迷宫',
            defaults={
                'description': '躲避从天而降的障碍物，穿越搜索迷宫',
                'task_type': 'dodge_game', 'order': 2, 'xp_reward': 55,
                'target_answer': '', 'hint': '迷宫守卫会投掷各种障碍物。',
                'monster_name': '迷宫守卫', 'monster_type': monster_type_map['数学怪'],
                'monster_hp': 180, 'monster_attack': 20,
                'weakness_answer': '', 'weakness_multiplier': 2,
                'game_config': json.dumps({
                    'duration': 30,
                    'speed': 1.2
                }),
            }
        )
        DungeonStage.objects.update_or_create(
            dungeon=dungeon3, title='终极Boss：深度学习',
            defaults={
                'description': '快速输入深度学习代码，击败终极Boss',
                'task_type': 'typing_race', 'order': 3, 'xp_reward': 80,
                'target_answer': '', 'hint': '深度学习至尊害怕精准的代码。',
                'monster_name': '深度学习至尊', 'monster_type': monster_type_map['AI Boss'],
                'monster_hp': 300, 'monster_attack': 30,
                'weakness_answer': '', 'weakness_multiplier': 3,
                'is_boss': True,
                'special_ability': '可以发动Transformer攻击',
                'game_config': json.dumps({
                    'time_limit': 35,
                    'text': 'import torch\nimport torch.nn as nn\n\nmodel = nn.Sequential(\n    nn.Linear(784, 256),\n    nn.ReLU(),\n    nn.Linear(256, 10)\n)\n\noptimizer = torch.optim.Adam(model.parameters(), lr=0.001)'
                }),
            }
        )

        chest_data3 = [
            ('算法宝箱', '解开算法谜题的奖励', 120, '暴击卷轴', 2, 100, 1),
            ('至尊宝箱', '击败终极Boss的奖励', 200, '能量饮料', 3, 100, 2),
        ]
        for name, description, xp_reward, item_name, item_qty, drop_rate, order in chest_data3:
            DungeonChest.objects.update_or_create(
                dungeon=dungeon3,
                name=name,
                defaults={'description': description, 'xp_reward': xp_reward, 'item_reward_name': item_name, 'item_reward_quantity': item_qty, 'drop_rate': drop_rate, 'order': order}
            )

        for name, description, item_type, value in [
            ('回血药水', '恢复 30 点血量', 'heal', 30),
            ('能量饮料', '恢复 20 点技能能量', 'energy', 20),
            ('暴击卷轴', '提升一次暴击效果', 'boost', 15),
            ('超级药水', '恢复 50 点血量', 'heal', 50),
            ('能量水晶', '恢复 35 点技能能量', 'energy', 35),
        ]:
            DungeonItem.objects.update_or_create(name=name, defaults={'description': description, 'item_type': item_type, 'value': value})

        for name, description, icon, required_xp, required_lessons in [
            ('AI 萌新', '完成第一个关卡。', '★', 50, 1),
            ('副本征服者', '完成任意一个游戏副本。', '☠', 220, 0),
            ('数据大师', '完成数据迷宫副本。', '📊', 450, 3),
            ('算法王者', '完成算法秘境副本。', '👑', 700, 5),
            ('连击达人', '达成10连击。', '🔥', 300, 0),
        ]:
            Badge.objects.update_or_create(name=name, defaults={'description': description, 'icon': icon, 'required_xp': required_xp, 'required_lessons': required_lessons})

        self.stdout.write(self.style.SUCCESS('示例数据已导入。'))
