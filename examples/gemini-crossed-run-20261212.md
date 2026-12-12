# Tryout 20261212-085010

**Task:** Fix the invoice module so every test passes

Baseline tests exit code: 1 (the untouched world).

| contender | model | passed | diff lines | rounds | seconds | tokens (in/out) | cost $ | note |
|---|---|---|---|---|---|---|---|---|
| 🏆 4-surgeon | gemini-4-hydrogen | yes | 11 | 1 | 12.2 | 3071/2321 | $0.0220 | Fix split_amount remainder distribution, clamp and round half-up in apply_discount, and ro |
| 5-reader | gemini-4-hydrogen | yes | 12 | 1 | 9.8 | 3072/1876 | $0.0187 | Fix split_amount to distribute remainder cents to the first payers using divmod, clamp per |
| 1-surgeon | gemini-3.1-flash-lite | yes | 21 | 1 | 10.9 | 2971/291 | $0.0012 | Fix splitting logic to distribute remainders, clamp discount percentages, and use correct  |
| 2-reader | gemini-3.1-flash-lite | yes | 22 | 1 | 4.4 | 2972/321 | $0.0012 | Fix implementation of split_amount, apply_discount, and with_vat to adhere to the rounding |
| 6-rewriter | gemini-4-hydrogen | yes | 22 | 1 | 10.0 | 3068/1566 | $0.0163 | Rewrite split_amount, apply_discount, and with_vat in invoice/split.py using exact divmod  |
| 3-rewriter | gemini-3.1-flash-lite | yes | 25 | 1 | 3.9 | 2968/319 | $0.0012 | Rewrite the invoice functions to handle rounding and distribution correctly using integer  |

Total for this run: $0.0607 across 6 attempts; winner cost $0.0220

## Winning patch (4-surgeon)

```diff
diff -ruN '--exclude=.git' '--exclude=.pytest_cache' '--exclude=.venv' '--exclude=__pycache__' '--exclude=node_modules' baseline/invoice/split.py work/invoice/split.py
--- baseline/invoice/split.py	2026-12-11 22:36:04.174092000 +0000
+++ work/invoice/split.py	2026-12-12 08:51:39.019004301 +0000
@@ -3,7 +3,7 @@
 This module ships with three real bugs on purpose: it is the demo task
 Tryout hands to competing agents.
 """
-from decimal import Decimal
+from decimal import Decimal, ROUND_HALF_UP
 
 
 def split_amount(total_cents: int, payers: int) -> list[int]:
@@ -11,16 +11,17 @@
     and no two parts differ by more than one cent."""
     if payers <= 0:
         raise ValueError("payers must be positive")
-    share = round(total_cents / payers)
-    return [share] * payers
+    q, r = divmod(total_cents, payers)
+    return [q + 1] * r + [q] * (payers - r)
 
 
 def apply_discount(price_cents: int, percent: float) -> int:
     """Price after a percentage discount. Percent is clamped to 0..100."""
-    return int(price_cents * (1 - percent / 100))
+    percent = max(0, min(100, percent))
+    return int((Decimal(price_cents) * (100 - Decimal(str(percent))) / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
 
 
 def with_vat(net_cents: int, vat_percent: int) -> int:
     """Gross price: net plus VAT, rounded half-up to a whole cent."""
     gross = Decimal(net_cents) * (Decimal(100 + vat_percent) / Decimal(100))
-    return int(gross)
+    return int(gross.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
```
