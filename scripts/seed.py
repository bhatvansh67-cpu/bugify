"""Realistic local development seed script for Bugify.

Marks seeded records with clearly labeled fixture metadata (provider_repo_id prefix 'fixture:').
Runs the real Tree-sitter context indexer, static analyzer, test comparison, origin tracker,
and deterministic explanation pipeline.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "backend"))

from app.database import Base, get_engine, get_session_factory, reset_database_state
from app.models import AnalysisRun, Commit, FileRevision
from app.services.github import connect_repository, content_hash, detect_language, ingest_push_event
from app.services.pipeline import run_analysis_pipeline
from app.services.regression import compare_commits, import_test_run
from app.services.origin_tracker import compute_origin_candidates_for_comparison


BILLING_V1 = '''from decimal import Decimal


def calculate_discount(subtotal: Decimal, rate: Decimal) -> Decimal:
    """Compute bounded discount for an invoice subtotal."""
    if rate < 0 or rate > 1:
        raise ValueError("Discount rate must be between 0 and 1")
    return subtotal * rate


def apply_invoice_total(items: list[Decimal], discount_rate: Decimal) -> Decimal:
    subtotal = sum(items, Decimal("0"))
    discount = calculate_discount(subtotal, discount_rate)
    return max(subtotal - discount, Decimal("0"))
'''

BILLING_V2 = '''from decimal import Decimal


def calculate_discount(subtotal: Decimal, rate: Decimal, cache={}) -> Decimal:
    """Compute discount; note mutable default cache introduces state leakage."""
    try:
        if rate < 0 or rate > 1:
            return subtotal
        result = subtotal * rate
        cache["last"] = result
        return result
    except:
        return Decimal("0")


def apply_invoice_total(items: list[Decimal], discount_rate: Decimal) -> Decimal:
    subtotal = sum(items, Decimal("0"))
    if discount_rate == None:
        discount_rate = Decimal("0")
    discount = calculate_discount(subtotal, discount_rate)
    return subtotal - discount
'''

CHECKOUT_TS_V2 = '''export interface CartItem {
  sku: string;
  priceCents: number;
  qty: number;
}

export function computeCartTotal(items: CartItem[], coupon: any): number {
  let total = 0;
  for (const item of items) {
    total += item.priceCents * item.qty;
  }
  if (coupon == "SAVE10") {
    console.log("Applying coupon", coupon);
    return Math.round(total * 0.9);
  }
  try {
    return total;
  } catch (err) {}
  return total;
}
'''

PATCH_BILLING_V2 = '''@@ -1,14 +1,20 @@
 from decimal import Decimal
 
 
-def calculate_discount(subtotal: Decimal, rate: Decimal) -> Decimal:
-    """Compute bounded discount for an invoice subtotal."""
-    if rate < 0 or rate > 1:
-        raise ValueError("Discount rate must be between 0 and 1")
-    return subtotal * rate
+def calculate_discount(subtotal: Decimal, rate: Decimal, cache={}) -> Decimal:
+    """Compute discount; note mutable default cache introduces state leakage."""
+    try:
+        if rate < 0 or rate > 1:
+            return subtotal
+        result = subtotal * rate
+        cache["last"] = result
+        return result
+    except:
+        return Decimal("0")
 
 
 def apply_invoice_total(items: list[Decimal], discount_rate: Decimal) -> Decimal:
     subtotal = sum(items, Decimal("0"))
+    if discount_rate == None:
+        discount_rate = Decimal("0")
     discount = calculate_discount(subtotal, discount_rate)
-    return max(subtotal - discount, Decimal("0"))
+    return subtotal - discount
'''


def seed(database_url: str | None = None) -> None:
    if database_url:
        reset_database_state(database_url)
    Base.metadata.create_all(bind=get_engine())
    db = get_session_factory()()
    try:
        repo = connect_repository(
            db,
            owner="acme-dev",
            name="billing-engine",
            provider_repo_id="fixture:10042",
            default_branch="main",
            monitored_branches=["main", "release/v2"],
            sync_from_github=False,
        )

        now = datetime.now(timezone.utc)
        c1_sha = "a1b2c3d4e5f60000000000000000000000000001"
        c2_sha = "b2c3d4e5f6a10000000000000000000000000002"
        c3_sha = "c3d4e5f6a1b20000000000000000000000000003"

        ingest_push_event(
            db,
            delivery_id="fixture-delivery-001",
            event_type="push",
            payload={
                "ref": "refs/heads/main",
                "before": "0" * 40,
                "after": c1_sha,
                "repository": {"id": "fixture:10042", "owner": {"login": "acme-dev"}, "name": "billing-engine"},
                "commits": [
                    {
                        "id": c1_sha,
                        "message": "Initial billing discount calculation module",
                        "timestamp": (now - timedelta(days=3)).isoformat(),
                        "author": {"name": "Priya Nair", "email": "priya@acme-dev.example"},
                        "files": [
                            {
                                "path": "src/billing/discounts.py",
                                "status": "added",
                                "additions": 14,
                                "deletions": 0,
                                "content": BILLING_V1,
                                "patch": "@@ -0,0 +1,14 @@\n+def calculate_discount(subtotal, rate): ...",
                            }
                        ],
                    }
                ],
            },
        )

        ingest_push_event(
            db,
            delivery_id="fixture-delivery-002",
            event_type="push",
            payload={
                "ref": "refs/heads/main",
                "before": c1_sha,
                "after": c2_sha,
                "repository": {"id": "fixture:10042", "owner": {"login": "acme-dev"}, "name": "billing-engine"},
                "commits": [
                    {
                        "id": c2_sha,
                        "parents": [c1_sha],
                        "message": "Cache discount lookups and loosen rate validation",
                        "timestamp": (now - timedelta(days=1)).isoformat(),
                        "author": {"name": "Marcus Chen", "email": "marcus@acme-dev.example"},
                        "files": [
                            {
                                "path": "src/billing/discounts.py",
                                "status": "modified",
                                "additions": 12,
                                "deletions": 6,
                                "content": BILLING_V2,
                                "patch": PATCH_BILLING_V2,
                            },
                            {
                                "path": "README.md",
                                "status": "modified",
                                "additions": 3,
                                "deletions": 1,
                                "content": "# Billing Engine\nUpdated discount rules.",
                                "patch": "@@ -1 +1,2 @@\n # Billing Engine\n+Updated discount rules.",
                            },
                        ],
                    }
                ],
            },
        )

        ingest_push_event(
            db,
            delivery_id="fixture-delivery-003",
            event_type="push",
            payload={
                "ref": "refs/heads/main",
                "before": c2_sha,
                "after": c3_sha,
                "repository": {"id": "fixture:10042", "owner": {"login": "acme-dev"}, "name": "billing-engine"},
                "commits": [
                    {
                        "id": c3_sha,
                        "parents": [c2_sha],
                        "message": "Add TypeScript cart coupon helper for checkout UI",
                        "timestamp": (now - timedelta(hours=4)).isoformat(),
                        "author": {"name": "Elena Alvarez", "email": "elena@acme-dev.example"},
                        "files": [
                            {
                                "path": "web/src/checkout.ts",
                                "status": "added",
                                "additions": 19,
                                "deletions": 0,
                                "content": CHECKOUT_TS_V2,
                                "patch": "@@ -0,0 +1,19 @@\n+export function computeCartTotal(...) { ... }",
                            }
                        ],
                    }
                ],
            },
        )

        # Attach CI test runs to c1 (all pass) and c2 (regression!)
        from sqlalchemy import select

        c1 = db.scalar(select(Commit).where(Commit.repository_id == repo.id, Commit.sha == c1_sha))
        c2 = db.scalar(select(Commit).where(Commit.repository_id == repo.id, Commit.sha == c2_sha))
        assert c1 and c2

        import_test_run(
            db,
            commit=c1,
            provider_run_id="gh-actions-101",
            environment={"python": "3.13", "os": "ubuntu-24.04"},
            results=[
                {"stable_test_id": "tests/test_discounts.py::test_valid_discount", "outcome": "passed", "duration_ms": 42},
                {"stable_test_id": "tests/test_discounts.py::test_rejects_negative_rate", "outcome": "passed", "duration_ms": 18},
                {"stable_test_id": "tests/test_discounts.py::test_non_negative_total", "outcome": "passed", "duration_ms": 21},
            ],
            recorded_at=now - timedelta(days=3),
        )
        import_test_run(
            db,
            commit=c2,
            provider_run_id="gh-actions-102",
            environment={"python": "3.13", "os": "ubuntu-24.04"},
            results=[
                {"stable_test_id": "tests/test_discounts.py::test_valid_discount", "outcome": "passed", "duration_ms": 45},
                {
                    "stable_test_id": "tests/test_discounts.py::test_rejects_negative_rate",
                    "outcome": "failed",
                    "duration_ms": 19,
                    "failure_summary": "AssertionError: DID NOT RAISE ValueError for rate=-0.2",
                },
                {"stable_test_id": "tests/test_discounts.py::test_non_negative_total", "outcome": "skipped", "duration_ms": 0},
            ],
            recorded_at=now - timedelta(days=1),
        )

        # Execute full analysis pipeline on every queued run
        runs = list(db.scalars(select(AnalysisRun).order_by(AnalysisRun.created_at.asc())))
        for run in runs:
            if run.status == "queued":
                run_analysis_pipeline(db, run.id, generate_ai=True)

        comp = compare_commits(db, baseline_commit=c1, current_commit=c2, persist=True)
        compute_origin_candidates_for_comparison(db, comp)
        print(f"Seeded repository '{repo.owner}/{repo.name}' (id={repo.id}) with 3 commits and {len(runs)} analyses.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
