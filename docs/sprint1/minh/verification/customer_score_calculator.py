"""Customer Score calculator for S1-ANL-05 (bonus, ahead of Sprint 2).

    $env:PYTHONPATH = "src"
    python docs/sprint1/minh/verification/customer_score_calculator.py
    Remove-Item Env:PYTHONPATH

Writes verification/customer_score_dataset_sample.json and prints the tables
for docs/sprint1/minh/customer_score_definition.md section 4.
"""

import json
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from rfm_calculator import CASE_DIRS, compute_rfm, run_case


class TierBand(NamedTuple):
    name: str
    min_sum: int
    max_sum: int


class TierSplit(NamedTuple):
    gold_cutoff: int
    gold: int
    silver: int
    bronze: int


# customer_score_definition.md section 3: proposed thresholds, not yet approved
# by the Lead. Kept as a table separate from the logic below so that changing a
# threshold touches data, not logic.
TIER_BANDS = (
    TierBand("Gold", 10, 15),
    TierBand("Silver", 7, 9),
    TierBand("Bronze", 3, 6),
)

# rfm_feature_specification.md section 2.2 D: rfm_sum = r_score + f_score +
# m_score, each in 1..5.
RFM_SUM_MIN = 3
RFM_SUM_MAX = 15


def calc_customer_tier(rfm_sum: int) -> str:
    if not RFM_SUM_MIN <= rfm_sum <= RFM_SUM_MAX:
        # A sum outside the range means the upstream RFM layer is broken;
        # guessing a tier here would bury that in the sample output.
        raise ValueError(f"rfm_sum={rfm_sum} outside {RFM_SUM_MIN}..{RFM_SUM_MAX}")
    for band in TIER_BANDS:
        if band.min_sum <= rfm_sum <= band.max_sum:
            return band.name
    raise ValueError(f"TIER_BANDS leaves rfm_sum={rfm_sum} uncovered")


def explain_tier(r_score: int, f_score: int, m_score: int) -> str:
    # Sprint 2 requires an explainable score (SPRINT_2_SEGMENTATION_INSIGHT.md,
    # "Giải thích score"), so the reason travels with the row instead of the
    # caller having to rebuild it. Takes the three scores rather than a row so
    # the sum it explains cannot disagree with the tier it names. Vietnamese
    # text below is output read by the Lead, not a comment.
    rfm_sum = r_score + f_score + m_score
    tier = calc_customer_tier(rfm_sum)
    band = next(candidate for candidate in TIER_BANDS if candidate.name == tier)
    return (
        f"rfm_sum={rfm_sum} (R{r_score}+F{f_score}+M{m_score}) "
        f"thuộc dải {tier} [{band.min_sum}..{band.max_sum}]"
    )


def compute_customer_score(rfm_row: dict) -> dict:
    # customer_score_definition.md section 2: customer_tier and score_explanation
    # are extended columns appended to the 11 Sprint 1 columns and the 8 RFM
    # columns of S1-ANL-04, so neither set may be overwritten here.
    return {
        **rfm_row,
        "customer_tier": calc_customer_tier(rfm_row["rfm_sum"]),
        "score_explanation": explain_tier(
            rfm_row["r_score"], rfm_row["f_score"], rfm_row["m_score"]
        ),
    }


def sensitivity(all_rows: list[dict], gold_cutoffs: tuple[int, ...]) -> list[TierSplit]:
    # customer_score_definition.md section 4.2: the Lead has to see how many
    # customers each candidate Gold cutoff captures before fixing one. Bronze is
    # held at its configured ceiling so only the Gold/Silver split moves.
    bronze_ceiling = next(band.max_sum for band in TIER_BANDS if band.name == "Bronze")
    sums = [row["rfm_sum"] for row in all_rows]
    bronze = sum(1 for value in sums if value <= bronze_ceiling)

    splits = []
    for cutoff in gold_cutoffs:
        gold = sum(1 for value in sums if value >= cutoff)
        splits.append(TierSplit(cutoff, gold, len(sums) - gold - bronze, bronze))
    return splits


def main():
    print(f"Chạy Customer Score Calculator trên {len(CASE_DIRS)} case...\n")

    all_rows: list[dict] = []
    for case_dir in CASE_DIRS:
        for feature_row in run_case(case_dir):
            all_rows.append(compute_customer_score(compute_rfm(feature_row)))
        print(f"  {case_dir.name}: xong")

    out_path = HERE / "customer_score_dataset_sample.json"
    out_path.write_text(
        json.dumps(all_rows, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\nOutput: {out_path}  ({len(all_rows)} rows)\n")

    total = len(all_rows)
    print("PHÂN BỐ HẠNG (paste vào customer_score_definition.md §4.1)\n")
    print("| Hạng | rfm_sum | Số customer | Tỷ lệ |")
    print("|---|:---:|:---:|:---:|")
    dist = Counter(row["customer_tier"] for row in all_rows)
    for band in TIER_BANDS:
        count = dist.get(band.name, 0)
        print(f"| {band.name} | {band.min_sum} - {band.max_sum} | {count} | {count / total:.0%} |")

    print("\nĐỘ NHẠY THEO NGƯỠNG GOLD (§4.2)\n")
    print("| Ngưỡng Gold | Gold | Silver | Bronze |")
    print("|:---:|:---:|:---:|:---:|")
    for split in sensitivity(all_rows, gold_cutoffs=(9, 10, 11, 12)):
        print(
            f"| >= {split.gold_cutoff} | {split.gold} ({split.gold / total:.0%}) "
            f"| {split.silver} ({split.silver / total:.0%}) "
            f"| {split.bronze} ({split.bronze / total:.0%}) |"
        )

    print("\nDOANH THU THEO HẠNG (§4.3)\n")
    print("| Hạng | total_revenue thấp nhất | cao nhất |")
    print("|---|---:|---:|")
    for band in TIER_BANDS:
        revenues = sorted(
            float(row["total_revenue"] or 0)
            for row in all_rows
            if row["customer_tier"] == band.name
        )
        if revenues:
            print(f"| {band.name} | {revenues[0]:.2f} | {revenues[-1]:.2f} |")

    print(f"\nTổng: {total} dòng customer từ {len(CASE_DIRS)} case fixture.")
    print("Ngưỡng là ĐỀ XUẤT, chưa được Lead phê duyệt — KHÔNG phải model production.")


if __name__ == "__main__":
    main()
