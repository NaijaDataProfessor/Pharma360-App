import unittest

import pandas as pd

from modules.product_intelligence import (
    add_product_recommendations,
    build_complete_demand_series,
    calculate_xyz_metrics,
    classify_abc_products,
    classify_xyz_products,
)


class ProductAbcXyzTests(unittest.TestCase):
    def test_abc_assigns_boundary_crossing_product_to_reached_band(self):
        products = pd.DataFrame({
            "product_id": ["p1", "p2", "p3", "p4"],
            "product_name": ["First", "Second", "Third", "No revenue"],
            "total_revenue": [75, 15, 10, 0],
        })

        classified = classify_abc_products(products).set_index("product_id")

        self.assertEqual(
            classified.loc[["p1", "p2", "p3", "p4"], "abc_class"].tolist(),
            ["A", "B", "C", "No revenue"],
        )
        self.assertAlmostEqual(
            classified.loc[["p1", "p2", "p3"], "revenue_share_pct"].sum(),
            100,
        )

    def test_product_classes_use_plain_language_labels(self):
        products = pd.DataFrame({
            "abc_class": ["A"],
            "xyz_class": ["X"],
        })

        labeled = add_product_recommendations(products).iloc[0]

        self.assertEqual(labeled["revenue_group"], "Top revenue contributors")
        self.assertEqual(labeled["demand_pattern"], "Steady sales")
        self.assertEqual(
            labeled["product_profile"],
            "Top revenue contributors + Steady sales",
        )

    def test_xyz_metrics_compute_cv_for_classifiable_demand(self):
        low_cv_metrics = calculate_xyz_metrics([75, 125, 75, 125, 75, 125])

        self.assertAlmostEqual(low_cv_metrics["demand_cv"], 0.25)
        self.assertEqual(low_cv_metrics["xyz_class"], "Classifiable")

    def test_xyz_assigns_lowest_cv_twenty_percent_of_classifiable_products_to_x(self):
        product_ids = [f"p{index:02}" for index in range(10)]
        products = pd.DataFrame({"product_id": product_ids + ["no_demand", "short"]})
        period_rows = []
        periods = pd.date_range("2025-01-01", periods=6, freq="MS")

        for product_id in product_ids[:2]:
            for period in periods:
                period_rows.append({
                    "product_id": product_id,
                    "period_start": period,
                    "units_sold": 10,
                })

        for index in range(2, 9):
            product_id = product_ids[index]
            for period_index, period in enumerate(periods):
                period_rows.append({
                    "product_id": product_id,
                    "period_start": period,
                    "units_sold": 10 + index
                    if period_index == 5
                    else 10,
                })

        for period_index, period in enumerate(periods):
            if period_index in {0, 5}:
                period_rows.append({
                    "product_id": product_ids[9],
                    "period_start": period,
                    "units_sold": 60 if period_index == 0 else 1,
                })

        period_rows.append({
            "product_id": "short",
            "period_start": periods[-1],
            "units_sold": 3,
        })
        demand = pd.DataFrame(period_rows)

        classified = classify_xyz_products(
            products,
            demand,
            "2025-06-30",
            "Monthly",
        ).set_index("product_id")

        self.assertEqual(
            classified.loc[product_ids[:2], "xyz_class"].tolist(),
            ["X", "X"],
        )
        self.assertEqual(
            int(classified["xyz_class"].isin(["X", "Y", "Z"]).sum()),
            10,
        )
        self.assertEqual(
            int((classified["xyz_class"] == "X").sum()),
            2,
        )
        self.assertEqual(
            int((classified["xyz_class"] == "Y").sum()),
            3,
        )
        self.assertEqual(
            int((classified["xyz_class"] == "Z").sum()),
            5,
        )
        self.assertEqual(classified.loc["no_demand", "xyz_class"], "No demand")
        self.assertEqual(
            classified.loc["short", "xyz_class"],
            "Insufficient history",
        )
        self.assertEqual(classified.loc[product_ids[9], "xyz_class"], "Z")

    def test_xyz_marks_no_demand_and_short_history_separately(self):
        no_demand = calculate_xyz_metrics([0, 0, 0, 0, 0, 0])
        short_history = calculate_xyz_metrics([8, 12])

        self.assertEqual(no_demand["xyz_class"], "No demand")
        self.assertEqual(short_history["xyz_class"], "Insufficient history")

    def test_monthly_demand_series_includes_zero_periods_after_first_sale(self):
        rows = pd.DataFrame({
            "period_start": ["2025-01-01", "2025-03-01"],
            "units_sold": [5, 2],
        })

        demand = build_complete_demand_series(
            rows,
            "2025-03-31",
            "Monthly",
        )

        self.assertEqual(demand.tolist(), [5, 0, 2])

    def test_weekly_demand_series_includes_zero_periods_after_first_sale(self):
        rows = pd.DataFrame({
            "period_start": ["2025-01-06", "2025-01-20"],
            "units_sold": [4, 3],
        })

        demand = build_complete_demand_series(
            rows,
            "2025-01-26",
            "Weekly",
        )

        self.assertEqual(demand.tolist(), [4, 0, 3])


if __name__ == "__main__":
    unittest.main()
