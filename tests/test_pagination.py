import pytest

from helpers import make_customer, make_standard, make_technician
from truemark.customers import list_customers
from truemark.errors import ValidationError
from truemark.standards import list_standards
from truemark.store import Store
from truemark.technicians import list_technicians


def test_customer_pages_are_exhaustive_and_disjoint(store: Store) -> None:
    codes = [f"C{index:02d}" for index in range(25)]
    for code in codes:
        make_customer(store, code)
    seen: list[str] = []
    offset = 0
    while True:
        page = list_customers(store, limit=10, offset=offset)
        if not page:
            break
        seen.extend(customer.code for customer in page)
        offset += len(page)
    assert seen == codes
    assert list_customers(store, limit=10, offset=25) == []
    assert [c.code for c in list_customers(store, offset=23)] == ["C23", "C24"]


def test_page_validation_refuses_bad_sizes(store: Store) -> None:
    make_customer(store)
    for limit, offset in ((0, 0), (-1, 0), (501, 0), (10, -1)):
        with pytest.raises(ValidationError):
            list_customers(store, limit=limit, offset=offset)


def test_technician_and_standard_pages(store: Store) -> None:
    for index in range(3):
        make_technician(store, code=f"T{index}")
        make_standard(store, code=f"STD-{index}")
    assert [t.code for t in list_technicians(store, limit=2, offset=2)] == ["T2"]
    assert [s.code for s in list_standards(store, limit=2)] == ["STD-0", "STD-1"]
    assert [s.code for s in list_standards(store, limit=2, offset=2)] == ["STD-2"]
