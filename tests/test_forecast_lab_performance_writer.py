import json
import unittest
from unittest.mock import patch

from tradingagents.forecast_lab.performance_writer import generate_commentary


def cohort(market, n=12):
    return {
        "scored_count": n,
        "metrics": {
            "debate_calibration": {
                "n": n,
                "mean_probability": 0.38,
                "observed_rate": 0.75,
            },
            "single_vs_debate": {
                "n": n,
                "single_brier": 0.22,
                "debate_brier": 0.32,
                "distinct_tickers": 4,
                "distinct_entry_dates": 3,
            },
        },
        "stats": {"comparisons": [], "calibration": []},
        "new_outcomes": [
            {
                "case_id": 12,
                "ticker": "KO" if market == "us" else "005930.KS",
                "market": market,
                "data_session": "2026-11-24",
                "observed_at": "2026-12-01T00:00:00Z",
                "actual": 1,
                "entry_open": 90,
                "exit_close": 99,
                "probabilities": {"single": 0.52, "debate": 0.27},
            }
        ],
        "previous": {
            "as_of": "2026-11-30T00:00:00Z",
            "scored_count": n - 1,
            "metrics": {
                "single_vs_debate": {
                    "n": n - 1,
                    "single_brier": 0.22,
                    "debate_brier": 0.30,
                }
            },
        },
    }


def commentary():
    return {
        "headline": {
            "text": "이번에도 토론은 실제 상승 가능성을 낮게 봤어요.",
            "evidence": ["new_debate"],
        },
        "calibration": {
            "text": "토론은 누적 표본에서도 실제보다 조심스러웠습니다.",
            "evidence": ["overall"],
        },
        "methods": {
            "text": "같은 사례로 비교해도 토론 쪽 오차가 더 컸습니다.",
            "evidence": ["paired"],
        },
        "memory": {"text": "[[pending]]", "evidence": ["pending"]},
    }


class PerformanceWriterTests(unittest.TestCase):
    @patch("tradingagents.forecast_lab.performance_writer.invoke_codex")
    def test_one_turn_all_markets_with_real_facts_only_and_prior_metrics(self, invoke):
        rows = {s: cohort("kr" if s == "kr" else "us") for s in ("all", "kr", "us")}
        rows["all"]["new_outcomes"] += rows["kr"]["new_outcomes"]
        rows["kr"]["new_outcomes"][0]["arbitrary"] = "PRIVATE-ACCOUNT-DATA"
        rows["all"]["previous"]["headline"] = "지난 글" * 5000
        result = {s: commentary() for s in rows}
        result["kr"]["methods"]["text"] = "[[paired]] 토론의 오차가 더 컸습니다."
        invoke.return_value = json.dumps(result, ensure_ascii=False)
        answer = generate_commentary({"scopes": rows})
        invoke.assert_called_once()
        _, prompt, timeout = invoke.call_args.args
        evidence = json.loads(prompt.splitlines()[-1])
        self.assertNotIn("PRIVATE-ACCOUNT-DATA", prompt)
        self.assertLess(len(prompt), 15000)
        self.assertLessEqual(timeout, 300)
        self.assertIn("2건 중 2건", evidence["all"]["facts"]["headline"]["batch"])
        self.assertIn("0.230", evidence["kr"]["facts"]["methods"]["batch_pair"])
        self.assertEqual(
            evidence["us"]["previous"]["metrics"]["single_vs_debate"]["n"], 11
        )
        self.assertEqual(evidence["kr"]["recent_examples"][0]["ticker"], "005930.KS")
        self.assertEqual(set(answer), set(rows))
        self.assertEqual(answer["us"]["headline"], commentary()["headline"]["text"])
        self.assertIn("0.220", answer["kr"]["methods"])
        self.assertNotIn("[[", str(answer))

    @patch("tradingagents.forecast_lab.performance_writer.invoke_codex")
    def test_multiversion_is_not_no_samples_and_remains_distinct_from_zero_pairs(
        self, invoke
    ):
        row = cohort("kr")
        row["metrics"] = {"debate_calibration": None, "single_vs_debate": None}
        row["stats"] = {
            "calibration": [{"method": "debate", "n": 5}],
            "comparisons": [
                {"control": "single", "treated": "debate", "n": 5},
                {"control": "single", "treated": "memory", "n": 1},
                {"control": "single", "treated": "memory", "n": 2},
            ],
        }
        output = commentary()
        for field in ("calibration", "methods", "memory"):
            output[field] = {"text": "[[pending]]", "evidence": ["pending"]}
        invoke.return_value = json.dumps({"kr": output})
        result = generate_commentary({"scopes": {"kr": row}})["kr"]
        self.assertTrue(
            all("실험 조건" in result[k] for k in ("calibration", "methods", "memory"))
        )
        self.assertNotIn("0.250", invoke.call_args.args[1].splitlines()[-1])

    @patch("tradingagents.forecast_lab.performance_writer.invoke_codex")
    def test_memory_direction_from_paired_brier_only(self, invoke):
        row = cohort("kr")
        row["stats"]["comparisons"] = [
            {
                "control": "single",
                "treated": "memory",
                "n": 4,
                "control_brier": 0.36,
                "treated_brier": 0.17,
            }
        ]
        result = commentary()
        result["memory"] = {
            "text": "[[paired]] 다른 진입일에도 이 차이가 이어지는지 봐야 합니다.",
            "evidence": ["paired"],
        }
        invoke.return_value = json.dumps({"kr": result})
        text = generate_commentary({"scopes": {"kr": row}})["kr"]["memory"]
        self.assertIn("기억 미제공 0.360", text)
        self.assertIn("기억 제공 0.170", text)

    @patch("tradingagents.forecast_lab.performance_writer.invoke_codex")
    def test_abort_for_bad_claims_scope_markup_raw_numbers_and_transport(self, invoke):
        payload = {"scopes": {"us": cohort("us")}}
        for field, text, keys in (
            ("methods", "정답률이 99%가 됐습니다.", ["paired"]),
            ("memory", "기억을 주면 성과가 좋아졌습니다.", ["pending"]),
            ("methods", "**상승**", ["paired"]),
            ("methods", "지금 매수하세요.", ["paired"]),
            ("headline", "[[batch]] 관찰됐습니다.", ["batch"]),
            ("headline", "기억을 주면 확률 오차가 줄었습니다.", ["batch"]),
            ("headline", "단독 모델이 더 좋았습니다.", ["total"]),
            ("methods", "좋아졌습니다.", ["absent"]),
            ("methods", "[[paired]]", ["paired"]),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                made = commentary()
                made[field] = {"text": text, "evidence": keys}
                invoke.return_value = json.dumps({"us": made})
                generate_commentary(payload)
        invoke.return_value = json.dumps({"kr": commentary()})
        with self.assertRaises(ValueError):
            generate_commentary(payload)
        invoke.side_effect = TimeoutError("mock bounded error")
        with self.assertRaises(TimeoutError):
            generate_commentary(payload)
