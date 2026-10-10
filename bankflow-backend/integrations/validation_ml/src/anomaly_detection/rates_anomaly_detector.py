"""
BankFlow-AI Rates Anomaly Detector
Component: Member 2 Responsibility
Detects market and statistical anomalies in foreign exchange (FX) rates according to BUSINESS_RULES.XLS:
- R-N8: Sell rate greater than buy rate (inverted spread anomaly)
- R-N9: Rate older than 7 days (stale rate flag)
- R-N10: Exchange-rate deviation greater than 5% from previous day (volatility spike)
- R-N11: Missing rate for commonly traded currency pairs (market completeness)
- R-N12: Buy-sell spread greater than 2 standard deviations from the norm (spread anomaly)
"""

from datetime import datetime, date
from typing import Any, Dict, List, Optional, Set, Tuple, Union
import pandas as pd

from src.validation.rates_validator import ValidationError, ValidationBatchResult


class RatesAnomalyDetector:
    """
    Evaluates FX rate records for rule-based anomalies documented in BUSINESS_RULES.XLS.
    Produces non-fatal anomaly warnings using the shared ValidationError interface.
    """

    def __init__(
        self,
        reference_date: Optional[date] = None,
        stale_days_threshold: int = 7,
        spike_deviation_threshold: float = 0.05,
        spread_std_multiplier: float = 2.0,
        previous_day_rates: Optional[Dict[Tuple[str, str], float]] = None,
        commonly_traded_pairs: Optional[Set[str]] = None,
        historical_spread_stats: Optional[Dict[str, Tuple[float, float]]] = None
    ):
        """
        Initializes the detector with configurable thresholds and external data dependencies.

        Args:
            reference_date: Fixed evaluation date for reproducible tests. Defaults to date.today().
            stale_days_threshold: Freshness threshold in days for R-N9 (default 7 days).
            spike_deviation_threshold: Percentage change for R-N10 (default 0.05 = 5%).
            spread_std_multiplier: Standard deviation multiplier for R-N12 (default 2.0).
            previous_day_rates: Dict mapping (currency_pair, rate_type) -> previous_exchange_rate.
            commonly_traded_pairs: Set of currency pairs (e.g., {'USD/EUR', 'USD/INR'}) required for R-N11.
            historical_spread_stats: Dict mapping currency_pair -> (mean_spread, std_spread).
        """
        self.reference_date = reference_date if reference_date is not None else date.today()
        self.stale_days_threshold = stale_days_threshold
        self.spike_deviation_threshold = spike_deviation_threshold
        self.spread_std_multiplier = spread_std_multiplier

        # External dependencies (injected)
        self.previous_day_rates = previous_day_rates
        self.commonly_traded_pairs = commonly_traded_pairs
        self.historical_spread_stats = historical_spread_stats

        # Diagnostic tracker for unavailable checks
        self.unavailable_checks: List[str] = []
        if self.previous_day_rates is None:
            self.unavailable_checks.append("R-N10 (Previous-day rates not provided)")
        if self.commonly_traded_pairs is None:
            self.unavailable_checks.append("R-N11 (Commonly traded pair catalogue not provided)")
        if self.historical_spread_stats is None:
            self.unavailable_checks.append("R-N12 (Historical spread statistics not provided)")

    def _parse_date(self, raw_date: Any) -> Optional[date]:
        """Safely parses dates in standard ISO or common formats."""
        if pd.isna(raw_date) or raw_date is None:
            return None
        if isinstance(raw_date, (datetime, pd.Timestamp)):
            return raw_date.date()
        if isinstance(raw_date, date):
            return raw_date

        val_str = str(raw_date).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(val_str, fmt).date()
            except ValueError:
                continue
        return None

    def detect_anomalies(
        self, data: Union[pd.DataFrame, List[Dict[str, Any]]]
    ) -> ValidationBatchResult:
        """
        Runs rule-based anomaly detection across a batch of FX rate records.
        """
        result = ValidationBatchResult()

        if data is None:
            return result

        if isinstance(data, pd.DataFrame):
            if data.empty:
                return result
            records = data.to_dict(orient="records")
        elif isinstance(data, list):
            if len(data) == 0:
                return result
            records = data
        else:
            raise TypeError("Input data must be a pandas DataFrame or a list of dictionaries.")

        result.total_records = len(records)
        anomalies: List[ValidationError] = []

        # Tracking for two-pass pair-level evaluations (R-N8 and R-N12)
        # Key: (currency_pair, date_str) -> {'buy': List[(row_idx, rate)], 'sell': List[(row_idx, rate)]}
        pair_date_quotes: Dict[Tuple[str, str], Dict[str, List[Tuple[int, float]]]] = {}
        batch_pairs_seen: Set[str] = set()

        # PASS 1: Per-record rule evaluations
        for idx, row in enumerate(records):
            pair = str(row.get("currency_pair", "")).strip().upper()
            rtype = str(row.get("rate_type", "")).strip().lower()
            raw_rate = row.get("exchange_rate")
            parsed_date = self._parse_date(row.get("rate_date"))
            date_str = parsed_date.strftime("%Y-%m-%d") if parsed_date else ""

            # Safely parse rate
            rate: Optional[float] = None
            if raw_rate is not None and not pd.isna(raw_rate):
                try:
                    rate = float(raw_rate)
                except (ValueError, TypeError):
                    rate = None

            if pair:
                batch_pairs_seen.add(pair)

            # Rule R-N9: Stale rate (older than 7 days without update)
            if parsed_date is not None:
                days_old = (self.reference_date - parsed_date).days
                if days_old > self.stale_days_threshold:
                    anomalies.append(ValidationError(
                        row_index=idx,
                        field_name="rate_date",
                        error_code="R-N9_STALE_RATE",
                        message=(
                            f"Rate date '{date_str}' is {days_old} days old, exceeding the "
                            f"{self.stale_days_threshold}-day freshness threshold."
                        ),
                        value=row.get("rate_date"),
                        is_warning=True
                    ))

            # Rule R-N10: Exchange rate deviation > 5% from previous day (spike anomaly)
            if self.previous_day_rates is not None:
                if pair and rtype and rate is not None:
                    prev_key = (pair, rtype)
                    if prev_key in self.previous_day_rates:
                        prev_rate = self.previous_day_rates[prev_key]
                        if prev_rate > 0:
                            pct_change = abs(rate - prev_rate) / prev_rate
                            if pct_change > self.spike_deviation_threshold:
                                anomalies.append(ValidationError(
                                    row_index=idx,
                                    field_name="exchange_rate",
                                    error_code="R-N10_EXCHANGE_RATE_SPIKE",
                                    message=(
                                        f"Exchange rate {rate:.6f} for {pair} ({rtype}) deviates by "
                                        f"{pct_change * 100:.2f}% from previous day rate ({prev_rate:.6f}), "
                                        f"exceeding the {self.spike_deviation_threshold * 100:.1f}% threshold."
                                    ),
                                    value=rate,
                                    is_warning=True
                                ))

            # Register for Pass 2 (pair-date spread checks)
            if pair and date_str and rtype in ("buy", "sell") and rate is not None:
                pair_date_key = (pair, date_str)
                if pair_date_key not in pair_date_quotes:
                    pair_date_quotes[pair_date_key] = {"buy": [], "sell": []}
                pair_date_quotes[pair_date_key][rtype].append((idx, rate))

        # PASS 2: Order-independent pair-level evaluation (R-N8 and R-N12)
        for (pair, dt_str), quotes in pair_date_quotes.items():
            buy_quotes = quotes.get("buy", [])
            sell_quotes = quotes.get("sell", [])

            if buy_quotes and sell_quotes:
                for buy_idx, b_rate in buy_quotes:
                    for sell_idx, s_rate in sell_quotes:
                        # Rule R-N8: Sell rate > Buy rate (inverted spread anomaly)
                        if s_rate > b_rate:
                            msg_n8 = (
                                f"Inverted spread anomaly for {pair} on {dt_str}: "
                                f"sell rate ({s_rate:.6f}) exceeds buy rate ({b_rate:.6f})."
                            )
                            for aff_idx, aff_rate in [(buy_idx, b_rate), (sell_idx, s_rate)]:
                                if not any(a.row_index == aff_idx and a.error_code == "R-N8_INVERTED_SPREAD" for a in anomalies):
                                    anomalies.append(ValidationError(
                                        row_index=aff_idx,
                                        field_name="exchange_rate",
                                        error_code="R-N8_INVERTED_SPREAD",
                                        message=msg_n8,
                                        value=aff_rate,
                                        is_warning=True
                                    ))

                        # Rule R-N12: Buy-sell spread > 2 standard deviations from normal
                        if self.historical_spread_stats is not None:
                            if pair in self.historical_spread_stats:
                                mean_spread, std_spread = self.historical_spread_stats[pair]
                                current_spread = abs(b_rate - s_rate)
                                threshold_spread = mean_spread + (self.spread_std_multiplier * std_spread)
                                if current_spread > threshold_spread:
                                    msg_n12 = (
                                        f"Spread anomaly for {pair} on {dt_str}: buy-sell spread "
                                        f"({current_spread:.6f}) exceeds normal threshold of {threshold_spread:.6f} "
                                        f"(mean: {mean_spread:.6f} + {self.spread_std_multiplier}σ: {std_spread:.6f})."
                                    )
                                    for aff_idx, aff_rate in [(buy_idx, b_rate), (sell_idx, s_rate)]:
                                        if not any(a.row_index == aff_idx and a.error_code == "R-N12_SPREAD_DEVIATION" for a in anomalies):
                                            anomalies.append(ValidationError(
                                                row_index=aff_idx,
                                                field_name="exchange_rate",
                                                error_code="R-N12_SPREAD_DEVIATION",
                                                message=msg_n12,
                                                value=aff_rate,
                                                is_warning=True
                                            ))

        # Rule R-N11: Missing rate for commonly traded pairs (e.g., USD/EUR)
        if self.commonly_traded_pairs is not None:
            missing_pairs = self.commonly_traded_pairs - batch_pairs_seen
            if missing_pairs:
                for missing in sorted(missing_pairs):
                    anomalies.append(ValidationError(
                        row_index=-1,  # Batch-level indicator
                        field_name="currency_pair",
                        error_code="R-N11_MISSING_COMMONLY_TRADED_PAIR",
                        message=f"Missing commonly traded currency pair '{missing}' from rates batch.",
                        value=missing,
                        is_warning=True
                    ))

        # Assemble final results
        result.warnings = anomalies
        result.valid_records_count = result.total_records
        result.invalid_records_count = 0
        result.valid_rows = records

        return result