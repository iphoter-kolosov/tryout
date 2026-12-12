# Tryout 20261211-233432

**Task:** Fix the invoice module so every test passes

Baseline tests exit code: 1 (the untouched world).

| contender | model | passed | diff lines | rounds | seconds | note |
|---|---|---|---|---|---|---|
| 🏆 1-surgeon | gpt-6-luna | yes | 12 | 1 | 6.5 | Update invoice calculations to distribute remainder cents fairly and clamp and round monet |
| 3-rewriter | gpt-6.2-astra | yes | 23 | 1 | 9.2 | Distribute leftover cents to the first payers, clamp discounts to 0–100%, and round discou |
| 2-reader | gpt-6.1-terra | yes | 23 | 1 | 10.3 | Split totals fairly with leftovers assigned first, reject nonpositive payer counts, clamp  |

## Winning patch (1-surgeon)

```diff
diff -ruN '--exclude=.git' '--exclude=.pytest_cache' '--exclude=.venv' '--exclude=__pycache__' '--exclude=node_modules' baseline/invoice/split.py work/invoice/split.py
--- baseline/invoice/split.py	2026-12-11 22:36:04.174092000 +0000
+++ work/invoice/split.py	2026-12-11 23:34:53.452490439 +0000
@@ -3,7 +3,7 @@
 This module ships with three real bugs on purpose: it is the demo task
 Tryout hands to competing agents.
 """
-from decimal import Decimal
+from decimal import Decimal, ROUND_HALF_UP
 
 
 def split_amount(total_cents: int, payers: int) -> list[int]:
@@ -11,16 +11,18 @@
     and no two parts differ by more than one cent."""
     if payers <= 0:
         raise ValueError("payers must be positive")
-    share = round(total_cents / payers)
-    return [share] * payers
+    share, remainder = divmod(total_cents, payers)
+    return [share + 1] * remainder + [share] * (payers - remainder)
 
 
 def apply_discount(price_cents: int, percent: float) -> int:
     """Price after a percentage discount. Percent is clamped to 0..100."""
-    return int(price_cents * (1 - percent / 100))
+    percent = max(0, min(100, percent))
+    amount = Decimal(price_cents) * (Decimal(100) - Decimal(str(percent))) / Decimal(100)
+    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
 
 
 def with_vat(net_cents: int, vat_percent: int) -> int:
     """Gross price: net plus VAT, rounded half-up to a whole cent."""
     gross = Decimal(net_cents) * (Decimal(100 + vat_percent) / Decimal(100))
-    return int(gross)
+    return int(gross.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
```
