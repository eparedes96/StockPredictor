import polars as pl
import pytest

from stockpredictor.transform.normalize import RobustZ, rank_normalize


def test_rank_range_and_values_by_hand():
    df = pl.DataFrame({"date": [1, 1, 1, 1, 2, 2], "x": [3.0, 1.0, 2.0, 4.0, 5.0, 7.0]})
    out = rank_normalize(df, ["x"])
    assert out["x"].to_list() == pytest.approx([1 / 6, -0.5, -1 / 6, 0.5, -0.5, 0.5])


def test_rank_ties_nulls_and_single_name():
    df = pl.DataFrame({"date": [1, 1, 1, 1, 2], "x": [1.0, 1.0, None, 3.0, 9.0]})
    out = rank_normalize(df, ["x"])["x"].to_list()
    assert out[0] == out[1] == pytest.approx(-0.25) and out[2] is None
    assert out[3] == pytest.approx(0.5) and out[4] == 0.0


def test_rank_min_names_nulls_small_dates():
    df = pl.DataFrame({"date": [1, 1, 2, 2, 2], "x": [1.0, 2.0, 1.0, 2.0, 3.0]})
    out = rank_normalize(df, ["x"], min_names=3)["x"].to_list()
    assert out[:2] == [None, None] and out[2:] == pytest.approx([-0.5, 0.0, 0.5])


def test_rank_is_scale_and_monotone_invariant():
    df = pl.DataFrame({"date": [1] * 5, "x": [0.1, -3.0, 2.0, 0.7, 9.0]})
    a = rank_normalize(df, ["x"])["x"].to_list()
    b = rank_normalize(df.with_columns(pl.col("x").exp()), ["x"])["x"].to_list()
    assert a == pytest.approx(b)


def test_robust_z_fit_only_on_train_and_roundtrip():
    train = pl.DataFrame({"x": [float(i) for i in range(1, 101)] + [1e6]})
    test = pl.DataFrame({"x": [50.0, 1e9]})
    z = RobustZ().fit(train, ["x"])
    before = dict(z.state["x"])
    out = z.transform(test)["x"].to_list()
    assert z.state["x"] == before  # transformar no cambia el estado
    assert out[1] == pytest.approx((z.state["x"]["hi"] - before["med"]) / before["scale"])
    z2 = RobustZ.from_dict(z.to_dict())
    assert z2.transform(test)["x"].to_list() == out
    # perturbar el test no altera el estado
    z.fit(train, ["x"])
    assert z.state["x"] == before


def test_robust_z_requires_fit():
    with pytest.raises(RuntimeError):
        RobustZ().transform(pl.DataFrame({"x": [1.0]}))
