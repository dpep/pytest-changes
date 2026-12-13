import collections
from datetime import timedelta
from decimal import Decimal
from typing import NamedTuple
from unittest import mock

import pytest

from pytest_changes import ChangeAssertionError, changes, unchanged

# the block or getter raises inside pytest.raises, so the plugin warns when the test returns
UNCHECKED = pytest.mark.filterwarnings("ignore::pytest_changes.ChangeWarning")


class Counter:
    def __init__(self, value=0):
        self.value = value


@pytest.fixture
def counter():
    return Counter()


def message(excinfo):
    return str(excinfo.value)


class TestAnyChange:
    def test_passes_when_value_changes(self, counter):
        with changes(counter, "value"):
            counter.value += 1

    def test_fails_when_value_stays(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value"):
            pass
        assert message(e) == "counter.value: expected to change, stayed 0"


class TestTo:
    def test_passes(self, counter):
        with changes(counter, "value", to=20):
            counter.value = 20

    def test_wrong_end(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", to=20):
            counter.value = 15
        assert message(e) == "counter.value: expected → 20, got 0 → 15"

    def test_strings(self):
        user = Counter("pending")
        with pytest.raises(ChangeAssertionError) as e, changes(user, "value", to="active"):
            user.value = "banned"
        assert message(e) == "user.value: expected → 'active', got 'pending' → 'banned'"

    def test_requires_a_change(self):
        user = Counter("active")
        with pytest.raises(ChangeAssertionError) as e, changes(user, "value", to="active"):
            pass
        assert (
            message(e) == "user.value: expected to change to 'active', but it was already 'active'"
        )

    def test_stayed_away_from_the_target(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", to=20):
            pass
        assert message(e) == "counter.value: expected → 20, stayed 0"


class TestBy:
    def test_passes(self, counter):
        with changes(counter, "value", by=20):
            counter.value += 20

    def test_fails(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by=20):
            counter.value += 15
        assert message(e) == "counter.value: expected Δ +20, got Δ +15 (0 → 15)"

    def test_negative(self, counter):
        with changes(counter, "value", by=-1):
            counter.value -= 1

    @pytest.mark.parametrize(
        ("start", "by"),
        [
            (0, 0),
            (0.0, 0.0),
            (Decimal(0), Decimal(0)),
            (0, pytest.approx(0, abs=1)),
            (0, mock.ANY),
            (timedelta(0), timedelta(0)),
        ],
        ids=repr,
    )
    def test_zero_passes_when_nothing_changed(self, start, by):
        box = Counter(start)
        with changes(box, "value", by=by):
            pass

    def test_zero_fails_when_it_changed(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by=0):
            counter.value += 1
        assert message(e) == "counter.value: expected Δ +0, got Δ +1 (0 → 1)"

    def test_neither_sized_nor_subtractable(self):
        user = Counter(object())
        with pytest.raises(TypeError) as e, changes(user, "value", by=1):
            user.value = object()
        assert str(e.value) == (
            "user.value: by= needs collections or values that subtract (object - object failed): "
            "return a number or a length from the getter"
        )
        assert e.value.__suppress_context__

    def test_cannot_subtract_traceback_ends_at_the_with_line(self, pytester):
        pytester.makepyfile(
            """
            from pytest_changes import changes

            def test_it():
                box = [object()]
                with changes(lambda: box[0], by=1):
                    box[0] = object()
            """
        )
        result = pytester.runpytest_subprocess()
        result.assert_outcomes(failed=1)
        assert "_core.py" not in result.stdout.str()
        assert "direct cause" not in result.stdout.str()

    def test_matcher(self):
        total = Counter(0.1)
        with changes(total, "value", by=pytest.approx(0.2)):
            total.value += 0.2


class TestByRange:
    @pytest.mark.parametrize("step", [1, 3])
    def test_passes_inside(self, counter, step):
        with changes(counter, "value", by=range(1, 4)):
            counter.value += step

    def test_fails_outside(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by=range(1, 4)):
            counter.value += 4
        assert message(e) == "counter.value: expected Δ in 1..3, got Δ +4 (0 → 4)"

    def test_negative(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by=range(-3, 0)):
            pass
        assert message(e) == "counter.value: expected Δ in -3..-1, did not change (stayed 0)"

    def test_step(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by=range(0, 9, 2)):
            counter.value += 3
        assert message(e) == "counter.value: expected Δ in range(0, 9, 2), got Δ +3 (0 → 3)"

    def test_counts_items(self):
        lib = Counter(["a"])
        with changes(lib, "value", by=range(1, 3)):
            lib.value = ["a", "b", "c"]

    @pytest.mark.parametrize("delta", [1.5, 2.0, Decimal(2)], ids=repr)
    def test_needs_integer_deltas(self, delta):
        balance = Counter(10)
        with pytest.raises(TypeError) as e, changes(balance, "value", by=range(1, 3)):
            balance.value += delta
        assert str(e.value) == (
            "balance.value: by=range(1, 3) needs integer deltas; for other values assert on c.delta"
        )

    def test_empty_raises_at_construction(self, counter):
        with pytest.raises(ValueError, match=r"range\(3, 1\) is empty"):
            changes(counter, "value", by=range(3, 1))


class TestByLength:
    def test_counts_items_added(self):
        books = ["a"]
        with changes(lambda: books, by=1):
            books.append("b")

    def test_counts_items_removed(self):
        books = ["a", "b"]
        with changes(lambda: books, by=-1):
            books.pop()

    def test_sets_count_rather_than_subtract(self):
        tags = {"a"}
        with changes(lambda: tags, by=1):
            tags.add("b")

    def test_strings_refuse(self):
        # "9" -> "14" would pass by=1 if strings counted characters
        hits = Counter("9")
        with pytest.raises(TypeError) as e, changes(hits, "value", by=1):
            hits.value = "14"
        assert message(e) == (
            "hits.value: by= needs collections or values that subtract (str - str failed): "
            "return a number or a length from the getter"
        )

    def test_sized_values_without_subtraction_refuse(self):
        queue = Counter(collections.deque("a"))
        with pytest.raises(TypeError), changes(queue, "value", by=1):
            queue.value = collections.deque("ab")

    def test_own_subtraction_wins_over_length(self):
        box = Counter(Sized(1))
        with changes(box, "value", by=100):
            box.value = Sized(2, sub=100)

    def test_matchers_count_items_too(self):
        tags = {"a"}
        with changes(lambda: tags, by=pytest.approx(1)):
            tags.add("b")

    def test_list_subclasses_count(self):
        class Items(list):
            pass

        items = Items(["a"])
        with changes(lambda: items, by=1):
            items.append("b")

    def test_dicts_and_tuples_count(self):
        box = Counter({"a": 1})
        with changes(box, "value", by=1):
            box.value = {"a": 1, "b": 2}
        box = Counter(("a",))
        with changes(box, "value", by=2):
            box.value = ("a", "b", "c")

    def test_counters_subtract_signed_counts(self):
        stock = Counter(collections.Counter(apple=1))
        with changes(stock, "value", by=collections.Counter(apple=2)):
            stock.value = collections.Counter(apple=3)

    def test_counter_subclasses_with_their_own_init(self):
        class Named(collections.Counter):
            def __init__(self, name, *args, **kwargs):
                self.name = name
                super().__init__(*args, **kwargs)

            def __reduce__(self):
                return (Named, (self.name, dict(self)))

        hits = Named("hits", a=1)
        with changes(lambda: hits, by=collections.Counter(a=1)):
            hits["a"] += 1

    def test_counter_decreases_count(self):
        # Counter's own `-` drops counts at or below zero, so it would hide the pears
        inv = collections.Counter(apples=1, pears=5)
        with (
            pytest.raises(ChangeAssertionError) as e,
            changes(lambda: inv, by=collections.Counter(apples=1)),
        ):
            inv["apples"] += 1
            inv["pears"] -= 5
        assert message(e) == (
            "inv: expected Δ Counter({'apples': 1}), got Δ Counter({'apples': 1, 'pears': -5}) "
            "(Counter({'pears': 5, 'apples': 1}) → Counter({'apples': 2, 'pears': 0}))"
        )

    def test_vectors_subtract(self):
        pos = Counter(Vec(0, 0))
        with changes(pos, "value", by=Vec(3, 4)):
            pos.value = Vec(3, 4)

    def test_unsized_len_falls_back_to_subtraction(self):
        # numpy's 0-d arrays define __len__ but raise TypeError from it
        box = Counter(Unsized(1))
        with changes(box, "value", by=100):
            box.value = Unsized(2, sub=100)

    def test_fails_with_lengths(self):
        lib = Counter(["a", "b", "c"])
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: lib.value, by=1):
            lib.value += ["d", "e"]
        assert message(e) == "lib.value: expected Δ +1, got Δ +2 (len 3 → 5)"

    def test_same_length_different_items(self):
        books = ["a"]
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: books, by=1):
            books[0] = "b"
        assert message(e) == "books: expected Δ +1, got Δ +0 (len 1 → 1)"

    def test_did_not_change(self):
        books = ["a", "b", "c"]
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: books, by=1):
            pass
        assert message(e) == "books: expected Δ +1, did not change (len stayed 3)"

    def test_long_values_stay_out_of_the_message(self):
        books = list(range(100))
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: books, by=1):
            books.extend([1, 2])
        assert message(e) == "books: expected Δ +1, got Δ +2 (len 100 → 102)"


class Sized:
    """Sized and subtractable, like a numpy array; `-` returns `sub`."""

    def __init__(self, n, sub=0):
        self.n, self.sub = n, sub

    def __len__(self):
        return self.n

    def __sub__(self, other):
        return self.sub

    def __eq__(self, other):
        return self.n == other.n


class Vec(NamedTuple):
    x: int
    y: int

    def __sub__(self, other):
        return Vec(self.x - other.x, self.y - other.y)


class Unsized(Sized):
    def __len__(self):
        raise TypeError("len() of unsized object")


class StrictInt(int):
    """Equal only to ints, as a type-checking matcher is."""

    def __eq__(self, other):
        return type(other) is int and int(self) == other

    __hash__ = int.__hash__


class TestMessages:
    def test_lookalike_deltas_show_their_types(self):
        # Decimal("0.1") != 0.1: the float is really 0.1000000000000000055...
        acct = Counter(Decimal(0))
        with pytest.raises(ChangeAssertionError) as e, changes(acct, "value", by=0.1):
            acct.value += Decimal("0.1")
        assert message(e) == (
            "acct.value: expected Δ 0.1, got Δ Decimal('0.1') (Decimal('0') → Decimal('0.1'))"
        )

    def test_stayed_shortens_long_values(self):
        items = list(range(30))
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: items):
            pass
        assert (
            message(e)
            == "items: expected to change, stayed [0, 1, 2, 3, 4, 5,...5, 26, 27, 28, 29]"
        )

    def test_by_shortens_long_values(self):
        big = Counter(10**50)
        with pytest.raises(ChangeAssertionError) as e, changes(big, "value", by=1):
            big.value += 2
        assert message(e) == (
            "big.value: expected Δ +1, got Δ +2 "
            "(100000000000000000...000000000000000000 → 100000000000000000...000000000000000002)"
        )

    def test_by_shortens_long_values_that_stayed(self):
        big = Counter(10**50)
        with pytest.raises(ChangeAssertionError) as e, changes(big, "value", by=1):
            pass
        assert message(e) == (
            "big.value: expected Δ +1, did not change (stayed 100000000000000000...000000000000000000)"
        )

    def test_non_number_deltas_use_repr(self):
        elapsed = Counter(timedelta(hours=5))
        with (
            pytest.raises(ChangeAssertionError) as e,
            changes(elapsed, "value", by=timedelta(hours=1)),
        ):
            elapsed.value -= timedelta(hours=1)
        assert message(e) == (
            "elapsed.value: expected Δ datetime.timedelta(seconds=3600), "
            "got Δ datetime.timedelta(days=-1, seconds=82800) "
            "(datetime.timedelta(seconds=18000) → datetime.timedelta(seconds=14400))"
        )

    def test_decimal_deltas_are_signed(self):
        price = Counter(Decimal("1.00"))
        with pytest.raises(ChangeAssertionError) as e, changes(price, "value", by=Decimal("0.50")):
            price.value += Decimal("0.25")
        assert message(e) == (
            "price.value: expected Δ +0.50, got Δ +0.25 (Decimal('1.00') → Decimal('1.25'))"
        )

    def test_whole_floats_read_as_ints(self):
        # metrics and computed totals are often floats even when they count
        requests = Counter(1.0)
        with pytest.raises(ChangeAssertionError) as e, changes(requests, "value", by=2):
            requests.value += 3
        assert message(e) == "requests.value: expected Δ +2, got Δ +3 (1 → 4)"

    @pytest.mark.parametrize(
        ("before", "after", "shown"),
        [
            (1.0, 4.0, "1 → 4"),
            (1.5, 4.0, "1.5 → 4.0"),
            (-0.0, 1.0, "-0 → 1"),
            (1e20, 2e20, "1e+20 → 2e+20"),
            (0.0, float("inf"), "0.0 → inf"),
            (Decimal("1.0"), Decimal("4.0"), "Decimal('1.0') → Decimal('4.0')"),
        ],
        ids=repr,
    )
    def test_floats_drop_the_point_only_when_all_are_whole(self, before, after, shown):
        gauge = Counter(before)
        with pytest.raises(ChangeAssertionError) as e, unchanged(gauge, "value"):
            gauge.value = after
        assert message(e) == f"gauge.value: expected no change, got {shown}"

    def test_a_fractional_expectation_keeps_every_point(self):
        gauge = Counter(1.0)
        with pytest.raises(ChangeAssertionError) as e, changes(gauge, "value", by=1.5):
            gauge.value = 4.0
        assert message(e) == "gauge.value: expected Δ +1.5, got Δ +3.0 (1.0 → 4.0)"

    def test_whole_floats_in_to_messages(self):
        gauge = Counter(1.0)
        with pytest.raises(ChangeAssertionError) as e, changes(gauge, "value", to=5):
            gauge.value = 4.0
        assert message(e) == "gauge.value: expected → 5, got 1 → 4"

    def test_whole_floats_that_stayed(self):
        gauge = Counter(4.0)
        with pytest.raises(ChangeAssertionError) as e, changes(gauge, "value", to=4):
            pass
        assert message(e) == "gauge.value: expected to change to 4, but it was already 4"

    def test_whole_floats_keep_the_point_to_tell_values_apart(self):
        gauge = Counter(0.0)
        with pytest.raises(ChangeAssertionError) as e, changes(gauge, "value", to=StrictInt(1)):
            gauge.value = 1.0
        assert message(e) == "gauge.value: expected → 1, got 0.0 → 1.0"

    def test_whole_float_deltas_keep_the_point_to_tell_values_apart(self):
        gauge = Counter(0.0)
        with pytest.raises(ChangeAssertionError) as e, changes(gauge, "value", by=StrictInt(1)):
            gauge.value = 1.0
        assert message(e) == "gauge.value: expected Δ +1, got Δ +1.0 (0.0 → 1.0)"

    def test_string_expectations_keep_their_quotes(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(counter, "value", by="1"):
            counter.value += 1
        assert message(e) == "counter.value: expected Δ '1', got Δ +1 (0 → 1)"


class TestGetter:
    def test_lambda(self, counter):
        with changes(lambda: counter.value, by=1):
            counter.value += 1

    def test_lambda_label(self, counter):
        with pytest.raises(ChangeAssertionError) as e, changes(lambda: counter.value):
            pass
        assert message(e) == "counter.value: expected to change, stayed 0"

    def test_function_label(self, counter):
        def total():
            return counter.value

        with pytest.raises(ChangeAssertionError) as e, changes(total):
            pass
        assert message(e) == "total(): expected to change, stayed 0"

    def test_label_argument(self, counter):
        with (
            pytest.raises(ChangeAssertionError) as e,
            changes(lambda: counter.value, label="counter"),
        ):
            pass
        assert message(e) == "counter: expected to change, stayed 0"

    def test_callable_object_with_attr_uses_attr(self):
        class Callable:
            value = 0

            def __call__(self):
                raise AssertionError("not the getter")

        obj = Callable()
        with changes(obj, "value", by=1):
            obj.value += 1

    def test_not_callable(self, counter):
        with pytest.raises(TypeError, match="callable"):
            changes(counter)

    @UNCHECKED
    def test_getter_error_before_the_block_names_the_label(self):
        with pytest.raises(ZeroDivisionError) as e, changes(lambda: 1 / 0, label="ratio"):
            pass
        assert "ratio" in e.value.__notes__[0]
        assert "before the block" in e.value.__notes__[0]

    @UNCHECKED
    def test_getter_error_after_the_block(self):
        state = {"ok": True}
        with pytest.raises(KeyError) as e, changes(lambda: state["ok"], label="state"):
            del state["ok"]
        assert "after the block" in e.value.__notes__[0]


class TestInspect:
    def test_exposes_before_after_and_delta(self, counter):
        with changes(counter, "value") as c:
            counter.value = 3
        assert (c.before, c.after, c.delta) == (0, 3, 3)
        assert c.label == "counter.value"

    def test_delta_counts_items_of_values_that_dont_subtract(self):
        books = ["a"]
        with changes(lambda: books) as c:
            books.append("b")
        assert c.delta == 1

    def test_delta_counts_collections_and_subtracts_the_rest(self):
        tags, pos = Counter({"a"}), Counter(Vec(0, 0))
        with changes(tags, "value") as t, changes(pos, "value") as p:
            tags.value = {"a", "b"}
            pos.value = Vec(3, 4)
        assert (t.delta, p.delta) == (1, Vec(3, 4))

    def test_counter_delta_keeps_decreases(self):
        inv = collections.Counter(apples=3)
        with changes(lambda: inv) as c:
            inv["apples"] -= 2
        assert c.delta == collections.Counter(apples=-2)

    def test_delta_of_values_neither_sized_nor_subtractable_raises(self):
        shelf = Counter(None)
        with changes(shelf, "value") as c:
            shelf.value = 1
        with pytest.raises(TypeError) as e:
            c.delta  # noqa: B018
        assert str(e.value) == (
            "shelf.value: delta needs collections or values that subtract (int - NoneType failed): "
            "return a number or a length from the getter"
        )

    def test_values_are_unset_until_read(self, counter):
        c = changes(counter, "value")
        with pytest.raises(AttributeError, match="read when the with block is entered"):
            c.before  # noqa: B018
        with c:
            counter.value = 1
            with pytest.raises(AttributeError, match="read when the with block exits"):
                c.after  # noqa: B018
            with pytest.raises(AttributeError, match="read when the with block exits"):
                c.delta  # noqa: B018

    @UNCHECKED
    def test_after_is_unset_when_the_block_raises(self, counter):
        with pytest.raises(ValueError), changes(counter, "value") as c:
            raise ValueError
        with pytest.raises(AttributeError) as e:
            c.after  # noqa: B018
        assert str(e.value) == "after isn't set: it wasn't read because the block raised"

    @UNCHECKED
    def test_after_is_unset_when_the_test_is_skipped(self, counter):
        with pytest.raises(pytest.skip.Exception), changes(counter, "value") as c:
            pytest.skip("not today")
        with pytest.raises(AttributeError, match="because the block raised"):
            c.delta  # noqa: B018


class TestBlockErrors:
    @UNCHECKED
    def test_skips_the_check_and_lets_the_error_through_untouched(self, counter):
        error = ValueError()
        with pytest.raises(ValueError) as e, changes(counter, "value", by=1):
            raise error
        assert e.value is error
        assert e.value.__context__ is None

    def test_expectation_outside_pytest_raises_checks_the_error_path(self):
        log = []

        def reject():
            log.append("rejected")
            raise ValueError

        with changes(lambda: len(log), by=1), pytest.raises(ValueError):
            reject()

        with pytest.raises(ChangeAssertionError) as e:  # noqa: SIM117
            with changes(lambda: len(log), by=1), pytest.raises(ValueError):
                raise ValueError
        assert message(e) == "len(log): expected Δ +1, did not change (stayed 1)"

    @UNCHECKED
    def test_plain_assertion_errors_pass_through(self, counter):
        with pytest.raises(AssertionError) as e, changes(counter, "value", by=1):
            raise AssertionError("mine")
        assert type(e.value) is AssertionError


class TestReentry:
    @UNCHECKED
    def test_nesting_the_same_context_raises(self, counter):
        context = changes(counter, "value", by=2)
        with pytest.raises(RuntimeError) as e, context:  # noqa: SIM117
            with context:
                pass
        assert str(e.value) == (
            "changes() is already in a with block: call changes() again for a nested one"
        )

    def test_sequential_reuse_checks_each_block_afresh(self, counter):
        context = unchanged(counter, "value")
        with context:
            pass
        with pytest.raises(ChangeAssertionError) as e, context:
            counter.value = 1
            with pytest.raises(AttributeError, match="read when the with block exits"):
                context.after  # noqa: B018
        assert message(e) == "counter.value: expected no change, got 0 → 1"
        with context:
            pass
        assert (context.before, context.after) == (1, 1)


class TestInvalidCombos:
    def test_to_and_by(self, counter):
        with pytest.raises(TypeError, match="cannot combine to and by"):
            changes(counter, "value", to=1, by=1)


class TestSignature:
    @pytest.mark.parametrize("make", [changes, unchanged])
    def test_getter_and_attr_are_positional_only(self, counter, make):
        with pytest.raises(TypeError, match="positional"):
            make(getter=counter, attr="value")
