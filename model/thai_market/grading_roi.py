"""
Thai Pokémon TCG Grading & Fee-Adjusted ROI Engine (THB).

Computes realistic net proceeds, expected grading profit, P10 downside risk,
and break-even gem-10 rate for Thai collectors grading cards via:
  - PSA (PSA 9 / PSA 10) vs CGC (CGC 9 / CGC 10 / CGC Pristine 10)
  - Full Thai cost stack:
      * Raw card acquisition + domestic shipping
      * Thai middleman grading fee + PSA declared-value upcharge step-function
      * Round-trip international shipping & transit insurance (batch-allocated)
      * Thailand import customs / 7% VAT expected risk
      * Exit platform fees & FX spread:
          - eBay International (~13.5% FVF + 3.0% FX spread + outbound intl shipping)
          - Shopee / Lazada (~9.0% commission/payment/campaign fee)
          - Facebook Groups / Local Meetup (~1.0% escrow/admin + domestic shipping)
      * Grading turnaround horizon (PSA ~10 weeks, CGC ~6 weeks)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PlatformFeeProfile:
    name: str
    fee_rate: float          # Platform commission + payment fee
    fx_spread_rate: float    # FX conversion loss (non-zero for USD/eBay payouts)
    outbound_ship_thb: float # Seller-borne outbound shipping/packaging (THB)


EXIT_PLATFORMS: Dict[str, PlatformFeeProfile] = {
    "facebook_local": PlatformFeeProfile(
        name="Facebook Group / Local Meetup",
        fee_rate=0.01,        # ~0-2% escrow/admin average
        fx_spread_rate=0.00,
        outbound_ship_thb=50.0,
    ),
    "shopee_lazada": PlatformFeeProfile(
        name="Shopee / Lazada TH",
        fee_rate=0.095,       # ~7-11% commission + transaction + campaign fee
        fx_spread_rate=0.00,
        outbound_ship_thb=40.0,
    ),
    "ebay_intl": PlatformFeeProfile(
        name="eBay International (USD)",
        fee_rate=0.1425,      # ~13.25% FVF + ~1% intl fee
        fx_spread_rate=0.03,  # Payoneer / bank USD->THB spread
        outbound_ship_thb=450.0,
    ),
}


@dataclass
class ThaiGradingConfig:
    """Configurable Thai middleman grading, shipping, insurance, and customs parameters (THB)."""
    # PSA Thailand middleman base fee (Bulk/Value tier) & turnaround
    psa_base_fee_thb: float = 850.0
    psa_turnaround_weeks: int = 10
    # PSA declared-value upcharge brackets: (max_graded_value_thb, extra_upcharge_thb)
    psa_upcharge_brackets: Tuple[Tuple[float, float], ...] = (
        (6800.0, 0.0),       # <= $200 Value Bulk
        (17000.0, 550.0),    # <= $500 Value Plus
        (51000.0, 1950.0),   # <= $1,500 Regular
        (102000.0, 4200.0),  # <= $3,000 Express
        (float("inf"), 8500.0),
    )

    # CGC Thailand middleman base fee (Bulk/Economy) & turnaround
    cgc_base_fee_thb: float = 580.0
    cgc_turnaround_weeks: int = 6
    cgc_upcharge_brackets: Tuple[Tuple[float, float], ...] = (
        (17000.0, 0.0),      # <= $500 Bulk/Economy
        (34000.0, 450.0),    # <= $1,000 Standard
        (float("inf"), 1500.0),
    )

    # Round-trip international shipping & insurance per card (batch submission via TH middleman)
    roundtrip_ship_thb: float = 280.0
    insurance_rate: float = 0.012          # 1.2% transit insurance on declared value
    domestic_inbound_ship_thb: float = 50.0

    # Thailand customs / VAT 7% risk on re-import
    # (Lower when using DDP middleman ~0.10-0.15; higher ~0.45+ if submitting directly)
    customs_inspect_prob: float = 0.15
    vat_rate: float = 0.07
    customs_handling_thb: float = 250.0

    # Default empirical Thai modern/vintage grade multipliers relative to Raw THB
    # (CGC 10 typically trades ~0.78-0.85x of PSA 10; CGC 9 ~0.85x of PSA 9)
    psa10_mult_modern: float = 2.60
    psa9_mult_modern: float = 1.25
    psa8_mult_modern: float = 0.85
    cgc10_to_psa10_ratio: float = 0.82
    cgc9_to_psa9_ratio: float = 0.85

    # Default expected grade probabilities calibrated with CardHunt PSA report
    # (CardHunt overall median = 33.6% on tough cards; clean pack-fresh JP/TH NM modern ~50-55%)
    prob_grade_10: float = 0.50
    prob_grade_9: float = 0.38
    prob_grade_8_or_less: float = 0.12
    prob_grade_10_tough_card: float = 0.34  # CardHunt empirical median Gem-10 rate


def _lookup_upcharge(graded_val_thb: float, brackets: Tuple[Tuple[float, float], ...]) -> float:
    for cap, fee in brackets:
        if graded_val_thb <= cap:
            return fee
    return brackets[-1][1]


def compute_net_proceeds_thb(gross_price_thb: float, platform_key: str) -> float:
    """Net cash received in THB after platform fees, FX spread, and outbound shipping."""
    prof = EXIT_PLATFORMS[platform_key]
    net = gross_price_thb * (1.0 - prof.fee_rate - prof.fx_spread_rate) - prof.outbound_ship_thb
    return max(0.0, float(net))


def compute_grading_cost_thb(
    raw_price_thb: float,
    expected_graded_val_thb: float,
    company: str = "psa",
    cfg: ThaiGradingConfig = ThaiGradingConfig(),
) -> Dict[str, float]:
    """Full itemized Thai grading cost stack in THB."""
    comp = company.lower().strip()
    if comp == "psa":
        base_fee = cfg.psa_base_fee_thb
        upcharge = _lookup_upcharge(expected_graded_val_thb, cfg.psa_upcharge_brackets)
    elif comp == "cgc":
        base_fee = cfg.cgc_base_fee_thb
        upcharge = _lookup_upcharge(expected_graded_val_thb, cfg.cgc_upcharge_brackets)
    else:
        raise ValueError(f"Unsupported grading company: {company}")

    declared_val = max(raw_price_thb, 0.7 * expected_graded_val_thb)
    insurance = round(declared_val * cfg.insurance_rate, 2)
    expected_customs = round(
        cfg.customs_inspect_prob * (declared_val * cfg.vat_rate + cfg.customs_handling_thb), 2
    )
    grading_overhead = base_fee + upcharge + cfg.roundtrip_ship_thb + insurance + expected_customs + cfg.domestic_inbound_ship_thb
    total_cost = raw_price_thb + grading_overhead

    return {
        "raw_price_thb": round(raw_price_thb, 2),
        "middleman_base_fee_thb": round(base_fee, 2),
        "upcharge_thb": round(upcharge, 2),
        "roundtrip_ship_thb": round(cfg.roundtrip_ship_thb, 2),
        "insurance_thb": insurance,
        "expected_customs_vat_thb": expected_customs,
        "grading_overhead_thb": round(grading_overhead, 2),
        "total_cost_thb": round(total_cost, 2),
    }


def evaluate_card_grading_roi(
    raw_price_thb: float,
    forecast_p10_ret: float,
    forecast_p50_ret: float,
    forecast_p90_ret: float,
    company: str = "psa",
    exit_platform: str = "facebook_local",
    psa10_mult: float | None = None,
    psa9_mult: float | None = None,
    prob_10: float | None = None,
    prob_9: float | None = None,
    cfg: ThaiGradingConfig = ThaiGradingConfig(),
) -> Dict[str, float | str]:
    """
    Evaluate expected grading profit, ROI %, P10 downside profit, and break-even Gem-10 rate
    at the company's turnaround horizon (scaling 4-week forecast log-returns to turnaround weeks).
    """
    comp = company.lower().strip()
    turnaround_w = cfg.psa_turnaround_weeks if comp == "psa" else cfg.cgc_turnaround_weeks
    scale = turnaround_w / 4.0
    sqrt_scale = np.sqrt(scale)

    # Scale 4-week log-return quantiles to turnaround horizon
    r50 = float(np.clip(forecast_p50_ret * scale, -0.7, 0.7))
    lo_sp = max(0.03, forecast_p50_ret - forecast_p10_ret) * sqrt_scale
    hi_sp = max(0.03, forecast_p90_ret - forecast_p50_ret) * sqrt_scale
    r10 = float(np.clip(r50 - lo_sp, -1.0, 0.5))
    r90 = float(np.clip(r50 + hi_sp, -0.5, 1.2))

    raw_t_p10 = raw_price_thb * np.exp(r10)
    raw_t_p50 = raw_price_thb * np.exp(r50)
    raw_t_p90 = raw_price_thb * np.exp(r90)

    m10 = psa10_mult if psa10_mult is not None else cfg.psa10_mult_modern
    m9 = psa9_mult if psa9_mult is not None else cfg.psa9_mult_modern
    if comp == "cgc":
        m10 = m10 * cfg.cgc10_to_psa10_ratio
        m9 = m9 * cfg.cgc9_to_psa9_ratio
    m8 = cfg.psa8_mult_modern

    p10_prob = prob_10 if prob_10 is not None else cfg.prob_grade_10
    p9_prob = prob_9 if prob_9 is not None else cfg.prob_grade_9
    p8_prob = max(0.0, 1.0 - p10_prob - p9_prob)

    # Gross graded prices at turnaround P50
    g10_p50 = raw_t_p50 * m10
    g9_p50 = raw_t_p50 * m9
    g8_p50 = raw_t_p50 * m8

    # Net proceeds at P10 / P50 / P90
    net10_p50 = compute_net_proceeds_thb(g10_p50, exit_platform)
    net9_p50 = compute_net_proceeds_thb(g9_p50, exit_platform)
    net8_p50 = compute_net_proceeds_thb(g8_p50, exit_platform)

    net10_p10 = compute_net_proceeds_thb(raw_t_p10 * m10, exit_platform)
    net9_p10 = compute_net_proceeds_thb(raw_t_p10 * m9, exit_platform)
    net8_p10 = compute_net_proceeds_thb(raw_t_p10 * m8, exit_platform)

    net10_p90 = compute_net_proceeds_thb(raw_t_p90 * m10, exit_platform)
    net9_p90 = compute_net_proceeds_thb(raw_t_p90 * m9, exit_platform)
    net8_p90 = compute_net_proceeds_thb(raw_t_p90 * m8, exit_platform)

    exp_gross_graded = p10_prob * g10_p50 + p9_prob * g9_p50 + p8_prob * g8_p50
    costs = compute_grading_cost_thb(raw_price_thb, exp_gross_graded, company=comp, cfg=cfg)
    tot_cost = costs["total_cost_thb"]

    exp_net_p50 = p10_prob * net10_p50 + p9_prob * net9_p50 + p8_prob * net8_p50
    exp_net_p10 = p10_prob * net10_p10 + p9_prob * net9_p10 + p8_prob * net8_p10
    exp_net_p90 = p10_prob * net10_p90 + p9_prob * net9_p90 + p8_prob * net8_p90

    exp_profit_p50 = exp_net_p50 - tot_cost
    exp_profit_p10 = exp_net_p10 - tot_cost
    exp_profit_p90 = exp_net_p90 - tot_cost
    exp_roi_pct = (exp_profit_p50 / max(1.0, tot_cost)) * 100.0

    # Compare against simply selling Raw locally on Facebook after holding turnaround
    raw_sell_net_p50 = compute_net_proceeds_thb(raw_t_p50, "facebook_local")
    raw_hold_profit_p50 = raw_sell_net_p50 - raw_price_thb
    grading_alpha_vs_raw_thb = exp_profit_p50 - raw_hold_profit_p50

    # Break-even Gem-10 rate (assuming remaining probability gets Grade 9)
    denom = net10_p50 - net9_p50
    if denom > 1e-6:
        be_gem10 = float(np.clip((tot_cost - net9_p50) / denom, 0.0, 1.5))
    else:
        be_gem10 = 1.5

    return {
        "company": comp.upper(),
        "exit_platform": exit_platform,
        "turnaround_weeks": turnaround_w,
        "raw_price_thb": round(raw_price_thb, 2),
        "total_cost_thb": round(tot_cost, 2),
        "grading_overhead_thb": costs["grading_overhead_thb"],
        "expected_customs_vat_thb": costs["expected_customs_vat_thb"],
        "grade10_net_p50_thb": round(net10_p50, 2),
        "grade9_net_p50_thb": round(net9_p50, 2),
        "expected_net_p50_thb": round(exp_net_p50, 2),
        "expected_profit_p50_thb": round(exp_profit_p50, 2),
        "expected_profit_p10_thb": round(exp_profit_p10, 2),
        "expected_profit_p90_thb": round(exp_profit_p90, 2),
        "expected_roi_pct": round(exp_roi_pct, 2),
        "grading_alpha_vs_raw_thb": round(grading_alpha_vs_raw_thb, 2),
        "breakeven_gem10_rate": round(be_gem10, 3),
    }


def compare_grading_options_table(
    raw_price_thb: float,
    forecast_p10_ret: float,
    forecast_p50_ret: float,
    forecast_p90_ret: float,
    cfg: ThaiGradingConfig = ThaiGradingConfig(),
) -> pd.DataFrame:
    """Compare all (PSA/CGC) x (Facebook/Shopee/eBay) grading exit strategies in THB."""
    rows: List[Dict] = []
    for comp in ("psa", "cgc"):
        for plat in ("facebook_local", "shopee_lazada", "ebay_intl"):
            rows.append(
                evaluate_card_grading_roi(
                    raw_price_thb=raw_price_thb,
                    forecast_p10_ret=forecast_p10_ret,
                    forecast_p50_ret=forecast_p50_ret,
                    forecast_p90_ret=forecast_p90_ret,
                    company=comp,
                    exit_platform=plat,
                    cfg=cfg,
                )
            )
    return pd.DataFrame(rows).sort_values("expected_profit_p50_thb", ascending=False).reset_index(drop=True)
