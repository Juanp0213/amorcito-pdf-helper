"""Balance checks. Values are never changed, only flagged.

Row check: balance printed on the previous row + amount = balance printed on this row.
Each row is compared with the *printed* balance above it, so one misread never cascades,
and the pattern of failures points at the wrong cell:

- only row i fails, and the amount with the opposite sign fits   -> "signo"  (Valor)
- rows i and i+1 fail, and prev + amount[i] + amount[i+1] fits   -> "saldo"  (Saldo of row i)
- only row i fails                                               -> "valor o fila faltante" (Valor)
"""

from decimal import Decimal

from amorcito.statement import Check, Row, Statement

SIGN, BALANCE, AMOUNT_OR_MISSING = "signo", "saldo", "valor o fila faltante"
TOLERANCE = Decimal("0.005")


def _eq(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def check_rows(rows: list[Row], opening: Decimal | None, closing: Decimal | None = None) -> int:
    """Flag rows whose balance does not follow. Returns how many rows were verified OK."""
    n = len(rows)
    prevs: list[Decimal | None] = []
    ok: list[bool | None] = []
    prev = opening
    for r in rows:
        prevs.append(prev)
        if prev is None or r.amount is None or r.balance is None:
            ok.append(None)
        else:
            ok.append(_eq(prev + r.amount, r.balance))
        # Continue from the printed balance; if it is unreadable, from the computed one.
        if r.balance is not None:
            prev = r.balance
        elif prev is not None and r.amount is not None:
            prev = prev + r.amount
        else:
            prev = None

    i = 0
    while i < n:
        if ok[i] is False:
            r, p = rows[i], prevs[i]
            nxt = rows[i + 1] if i + 1 < n else None
            if (nxt is not None and ok[i + 1] is False and nxt.amount is not None
                    and nxt.balance is not None and _eq(p + r.amount + nxt.amount, nxt.balance)):
                r.flag(BALANCE, "balance")  # row i+1 is correct: its failure came from this balance
                i += 2
                continue
            if nxt is None and closing is not None and _eq(p + r.amount, closing):
                r.flag(BALANCE, "balance")
            elif _eq(p - r.amount, r.balance):
                r.flag(SIGN, "amount")
            else:
                r.flag(AMOUNT_OR_MISSING, "amount")
        i += 1
    return sum(1 for x in ok if x)


def _fmt(x: Decimal | None) -> str:
    return "?" if x is None else f"{x:,.2f}"


def run_checks(st: Statement) -> None:
    s = st.summary
    opening, credits, debits, closing = (s.get(k) for k in
                                         ("opening_balance", "total_credits", "total_debits", "closing_balance"))
    verified = check_rows(st.rows, opening, closing)
    checks = [Check("Filas verificadas (saldo anterior + valor = saldo)",
                    not st.flagged,
                    f"{verified} de {len(st.rows)} filas cuadran; {len(st.flagged)} para revisar")]

    if not s:
        checks.append(Check("Resumen del extracto", None, "No se encontró el cuadro de resumen"))
    else:
        unreadable = any(r.amount is None for r in st.rows)
        note = " (hay valores ilegibles)" if unreadable else ""
        sum_credits = sum((r.amount for r in st.rows if r.amount is not None and r.amount > 0), Decimal(0))
        sum_debits = -sum((r.amount for r in st.rows if r.amount is not None and r.amount < 0), Decimal(0))
        last = st.rows[-1].balance if st.rows else None

        def check(name, expected, found, extra=""):
            if expected is None or found is None:
                return Check(name, None, "Falta un valor para comparar")
            return Check(name, _eq(expected, found), f"esperado {_fmt(expected)}, obtenido {_fmt(found)}{extra}")

        resumen = (opening + credits - debits) if None not in (opening, credits, debits) else None
        checks += [
            check("Saldo anterior + abonos - cargos = saldo actual", closing, resumen),
            check("Suma de créditos = total abonos", credits, sum_credits, note),
            check("Suma de débitos = total cargos", debits, sum_debits, note),
            check("Último saldo = saldo actual", closing, last),
        ]
    st.checks = checks
