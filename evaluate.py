import json
from pathlib import Path
import pandas as pd
import agent as a

SEED = a.SEED
TRUTH = {SEED["issues"][x["key"]]: x for x in json.loads(Path("data/issues.json").read_text(encoding="utf-8"))}

def triage_right(number, kind, dup=None):
    truth = TRUTH[number]
    want_dup = SEED["issues"].get(truth.get("duplicate_of")) if truth["kind"] == "duplicate" else None
    dup = int(dup) if kind == "duplicate" and dup is not None and dup == dup else None
    return kind == truth["kind"] and dup == want_dup

def summary(df):
    out = []
    for name, d in df.groupby("состав", sort=False):
        right = sum(triage_right(r["задача"], r["триаж"], r["дубликат"]) for _, r in d.iterrows())
        fixed = int(((d["проверки"] == True) & (d["приёмка"] == True)).sum())
        false_pr = int(((d["проверки"] == True) & (d["приёмка"] != True)).sum())
        rubles = d["рублей"].sum()

        correct = sum(
            triage_right(r["задача"], r["триаж"], r["дубликат"])
            and (TRUTH[r["задача"]]["kind"] != "bug"
                 or (r["проверки"] == True and r["приёмка"] == True))
            for _, r in d.iterrows()
        )

        out.append({"состав": name, "триаж верно": right, "починено из 6": fixed, "ложных PR": false_pr,
                    "рублей за прогон": round(rubles, 2), "верных, %": round(correct / len(d) * 100, 1),
                    "вызовов на задачу": round(d["вызовов"].mean(), 1),
                    "токенов на задачу": round(d["токенов"].mean()),
                    "рублей на задачу": round(rubles / len(d), 2),
                    "рублей за верную": round(rubles / correct, 2) if correct else None,
                    "секунд на задачу": round(d["секунд"].mean(), 2)})
    return pd.DataFrame(out)

if __name__ == "__main__":
    a.MODE = "dry"
    runs = []

    for name in ["всё на mini", "команда", "всё на Sonnet"]:
        a.CALLS.clear()
        runs.append(pd.DataFrame(a.on_duty(a.TEAMS[name], name)))

    duty = pd.concat(runs, ignore_index=True)
    print(summary(duty).to_string(index=False))