import pytest

from invoice.split import apply_discount, split_amount, with_vat


@pytest.mark.parametrize("total,payers", [(1000, 3), (1, 2), (99999, 7), (500, 5)])
def test_split_adds_up_and_is_fair(total, payers):
    parts = split_amount(total, payers)
    assert len(parts) == payers
    assert sum(parts) == total
    assert max(parts) - min(parts) <= 1


def test_split_rejects_zero_payers():
    with pytest.raises(ValueError):
        split_amount(100, 0)


@pytest.mark.parametrize("percent,expected", [(10, 900), (0, 1000), (100, 0), (150, 0), (-20, 1000)])
def test_discount_is_clamped(percent, expected):
    assert apply_discount(1000, percent) == expected


@pytest.mark.parametrize("net,vat,expected", [(1000, 27, 1270), (999, 27, 1269), (1, 27, 1), (2, 27, 3)])
def test_vat_rounds_half_up(net, vat, expected):
    assert with_vat(net, vat) == expected


def test_split_gives_leftover_cents_to_first_payers():
    assert split_amount(1000, 3) == [334, 333, 333]
    assert split_amount(1001, 3) == [334, 334, 333]


def test_discount_keeps_whole_cents_half_up():
    assert apply_discount(999, 15) == 849  # 849.15 -> 849
    assert apply_discount(1001, 50) == 501  # 500.5 -> 501, half-up
