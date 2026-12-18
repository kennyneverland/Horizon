from pathlib import Path

from src.ai.prompting import analysis

ROOT = Path(__file__).resolve().parents[1]


def test_shared_rubric_lists_five_noise_classes() -> None:
    rules = analysis.ANALYSIS_RULES
    for phrase in [
        "生活/人物/娱乐/消费医疗创业",
        "海外公司招聘、扩编、单一人事变动",
        "泛泛的 AI 工具/模型发布",
        "香港本地养老金、收费",
        "券商评级复述、单一目标价调整",
    ]:
        assert phrase in rules
    assert "tradability" not in rules


def test_profiles_add_noise_exclusions() -> None:
    expected = {
        "tech-news": ["单一生育/医美/诊所类消费医疗创业公司", "美国政治人物言论"],
        "ai-hardware": ["海外公司招聘、扩编"],
        "ai-app": ["泛泛的 AI 工具/模型发布"],
        "china-market": ["香港本地养老金、收费、零售", "券商评级复述"],
        "finance-news": ["券商评级复述"],
    }
    for profile, phrases in expected.items():
        text = (ROOT / "profiles" / profile / "analysis.md").read_text(encoding="utf-8")
        for phrase in phrases:
            assert phrase in text, (profile, phrase)
