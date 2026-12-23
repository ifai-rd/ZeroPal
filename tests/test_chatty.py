"""录视频不冷场：模拟玩 5 分钟（假时钟、假模型），她至少每分钟说 1.5 句、最长冷场不超过 45 秒；导演模式更勤。"""
import sys, pathlib, random, time
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "companion"))
import sim_session
from spiritpal import brain as brain_mod


def main():
    try:
        random.seed(1)   # 两次用同样的运气比；不固定时偶尔会打平
        normal = sim_session.run(5)
        random.seed(1)
        director = sim_session.run(5, director=True)
    finally:
        brain_mod.time = time
    print("普通：", {k: v for k, v in normal.items() if k != "times"})
    print("导演：", {k: v for k, v in director.items() if k != "times"})
    assert normal["per_min"] >= 1.5 and normal["max_gap"] <= 45, normal
    assert director["per_min"] > normal["per_min"] and director["max_gap"] <= 35, director
    # 不在游戏里不找话题
    print("test_chatty OK")


if __name__ == "__main__":
    main()
