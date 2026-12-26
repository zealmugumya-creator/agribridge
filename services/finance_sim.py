# Copyright (C) 2026 zealmugumya-creator. All rights reserved.

"""An in-memory marketplace that runs the REAL money code against a faithful copy of the
database ledger rules, so the whole lifecycle can be proven without touching production.

What is real: services.ledger (receipt, settlement), services.fee_service (fee hold, earn,
refund, provider fee), services.fees and services.distribution (plans, reserves,
settlement planning). What is simulated: the database (SimLedger mirrors `post_journal`
from migration 0013: balanced, positive 2-dp amounts, known account, unique reference that
returns the existing journal on a repeat) and the payment provider (SimBank).

`SimBank` is an independent record of cash. After every scenario the ledger's cash
accounts must equal it, which catches a ledger that is internally balanced but wrong.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from services import distribution as dist
from services import fee_service, fees, ledger

ZERO = Decimal(0)

ACCOUNTS = {
    "PROVIDER_CLEARING": ("asset", "debit"), "COD_CASH_HELD": ("asset", "debit"),
    "FARMER_PAYABLE": ("liability", "credit"), "TRANSPORTER_PAYABLE": ("liability", "credit"),
    "CUSTOMER_REFUND_PAYABLE": ("liability", "credit"), "SUSPENSE_OVERPAYMENT": ("liability", "credit"),
    "COMMISSION_REVENUE": ("revenue", "credit"), "DELIVERY_REVENUE": ("revenue", "credit"),
    "LOGISTICS_EXPENSE": ("expense", "debit"),
    "BUYER_FEE_HELD": ("liability", "credit"), "BUYER_FEE_REVENUE": ("revenue", "credit"),
    "PROVIDER_FEE_EXPENSE": ("expense", "debit"),
    "REFUND_RESERVE": ("liability", "credit"), "DISPUTE_RESERVE": ("liability", "credit"),
    "LOGISTICS_RESERVE": ("liability", "credit"),
    "REFUND_LOSS_EXPENSE": ("expense", "debit"), "RESERVE_RELEASE_INCOME": ("revenue", "credit"),
}


class Result:
    def __init__(self, ok, data=None, error=""):
        self.ok, self.data, self.error = ok, data, error


class SimLedger:
    """Mirrors public.post_journal (0013): the same refusals, the same idempotency."""

    def __init__(self, clock=None):
        self.journals: dict[str, dict] = {}
        self.refused: list[tuple[str, str]] = []
        self.clock = clock or (lambda: datetime(2026, 1, 1, tzinfo=UTC))

    def rpc(self, fn, args):
        if fn != "post_journal":
            return Result(False, error=f"unexpected rpc {fn}")
        ref = (args.get("p_reference") or "").strip()
        if not ref:
            return self._refuse(ref, "reference is required")
        if ref in self.journals:                 # repeat: return the original, post nothing
            return Result(True, data=self.journals[ref]["id"])
        lines = args.get("p_lines")
        if not isinstance(lines, list) or len(lines) < 2:
            return self._refuse(ref, "a journal needs at least two lines")
        deb = cred = ZERO
        for i, ln in enumerate(lines, 1):
            amt = Decimal(str(ln.get("amount")))
            if ln.get("side") not in ("debit", "credit"):
                return self._refuse(ref, f"line {i}: bad side")
            if amt <= 0 or amt != amt.quantize(Decimal("0.01")):
                return self._refuse(ref, f"line {i}: amount must be positive with at most 2 decimals")
            if ln.get("account") not in ACCOUNTS:
                return self._refuse(ref, f"line {i}: unknown account {ln.get('account')}")
            if ln["side"] == "debit":
                deb += amt
            else:
                cred += amt
        if deb != cred:
            return self._refuse(ref, f"journal is not balanced (debits {deb}, credits {cred})")
        jid = f"J{len(self.journals) + 1:05d}"
        self.journals[ref] = {"id": jid, "reference": ref, "kind": args.get("p_kind"),
                              "payment_ref": args.get("p_payment_ref"), "metadata": args.get("p_metadata") or {},
                              "lines": [dict(ln, amount=Decimal(str(ln["amount"]))) for ln in lines],
                              "seq": len(self.journals) + 1,
                              "posted_at": self.clock()}
        return Result(True, data=jid)

    def _refuse(self, ref, why):
        self.refused.append((ref, why))
        return Result(False, error=why)

    # ── reading ──
    def balance(self, code: str) -> Decimal:
        typ, normal = ACCOUNTS[code]
        d = c = ZERO
        for j in self.journals.values():
            for ln in j["lines"]:
                if ln["account"] == code:
                    if ln["side"] == "debit":
                        d += ln["amount"]
                    else:
                        c += ln["amount"]
        return d - c if normal == "debit" else c - d

    def balances(self) -> dict[str, Decimal]:
        return {code: self.balance(code) for code in ACCOUNTS}

    def total_debits_credits(self) -> tuple[Decimal, Decimal]:
        d = c = ZERO
        for j in self.journals.values():
            for ln in j["lines"]:
                if ln["side"] == "debit":
                    d += ln["amount"]
                else:
                    c += ln["amount"]
        return d, c


@dataclass
class SimBank:
    """Independent cash record: what actually moved at the provider."""
    received: Decimal = ZERO
    sent: Decimal = ZERO
    fees: Decimal = ZERO
    cash_collected: Decimal = ZERO
    cash_paid_out: Decimal = ZERO
    transfers: list = field(default_factory=list)
    fail_next: int = 0           # make the next N transfers fail

    @property
    def provider_balance(self) -> Decimal:
        return self.received - self.sent - self.fees

    @property
    def cash_balance(self) -> Decimal:
        return self.cash_collected - self.cash_paid_out


@dataclass
class SimOrder:
    id: str
    ref: str
    farmer: str
    transporter: str | None
    plan: dist.OrderPlan
    method: str
    channel: str
    quoted_total: Decimal
    charged: Decimal
    status: str = "paid"
    delivered_at: datetime | None = None
    farmer_payout: dict | None = None
    transporter_payout: dict | None = None
    refunded: bool = False


class Sim:
    """One marketplace. Call place_order / deliver / run_settlement / refund in any order."""

    def __init__(self, params: dict | None = None, *, now: datetime | None = None, gateways=None):
        self.params = fees.merge_with_defaults(params)
        self.gateways = gateways or fees.DEFAULT_GATEWAY_COSTS
        self.led = SimLedger(clock=lambda: self.now)
        self.bank = SimBank()
        self.now = now or datetime(2026, 1, 5, 6, 0, tzinfo=UTC)   # a Monday
        self.orders: dict[str, SimOrder] = {}
        self.attempts: list[dict] = []
        self.completed: dict[str, int] = {}
        self.blocked: list[dict] = []
        self.refund_reserve_used = ZERO
        self._n = 0

    # ── helpers ────────────────────────────────────────────────────────────
    def _post(self, reference, kind, lines, payment_ref=None, metadata=None):
        res = self.led.rpc("post_journal", {"p_reference": reference, "p_kind": kind, "p_description": reference,
                                            "p_lines": lines, "p_payment_ref": payment_ref, "p_actor": None,
                                            "p_metadata": metadata or {}, "p_currency": "UGX"})
        assert res.ok, f"{reference}: {res.error}"
        return res

    def _gw(self, method):
        return self.gateways.get({"momo": "mtn_momo", "airtel": "airtel_momo"}.get(method, method)) or self.gateways["card"]

    # ── 1. checkout ────────────────────────────────────────────────────────
    def place_order(self, *, farmer="f1", amount, method="momo", transport_fee=0, transporter=None,
                    provider_fee_override=None) -> SimOrder | None:
        self._n += 1
        oid, ref = f"o{self._n}", f"AB-{self._n}"
        plan = dist.plan_order(self.params, amount, payment_method=method, transport_fee=transport_fee,
                               seller_completed_orders=self.completed.get(farmer, 0),
                               gateways=self.gateways, variable={"sms_per_order_ugx": 105})
        # Buyer is shown plan.buyer_total BEFORE paying. If policy blocks the order, stop here.
        if not plan.allowed:
            self.blocked.append({"order": oid, "reasons": plan.reasons})
            return None
        channel = {"cash": ledger.ACCOUNT_COD_CASH_HELD}.get(method, ledger.ACCOUNT_PROVIDER_CLEARING)
        quoted = plan.buyer_total
        charged = quoted                                   # the buyer pays exactly the quote
        prefix = "cod" if method == "cash" else "payment"
        post = ledger.post_verified_payment(
            self.led, tx_ref=ref, orders=[{"id": oid, "total_amount": int(amount), "status": "pending"}],
            received=charged, provider=method, reference_prefix=prefix,
            debit_account=channel, kind="cod_payment" if method == "cash" else "customer_payment")
        assert post.ok, post.error
        if method == "cash":
            self.bank.cash_collected += charged
        else:
            self.bank.received += charged
        if plan.buyer_fee > 0:
            assert fee_service.post_fee_hold(self.led, ref, plan.buyer_fee)["ok"]
        if plan.transport_fee > 0:
            self._post(f"transporthold:{ref}", "transport_hold", dist.transport_hold_lines(plan.transport_fee),
                       metadata={"payment_ref": ref})
        # the provider deducts its collection fee from what it passes to us
        if method != "cash":
            actual = provider_fee_override if provider_fee_override is not None else plan.collection_cost
            self._book_provider_fee(ref, "collection", actual, method)
        o = SimOrder(oid, ref, farmer, transporter, plan, method, channel, quoted, charged)
        self.orders[oid] = o
        return o

    def _book_provider_fee(self, ref, kind, amount, method):
        amt = ledger.money(amount)
        if amt <= 0:
            return
        self.bank.fees += amt
        r = fee_service.post_provider_fee(self.led, ref, kind, amt, method)
        assert r["ok"], r

    # ── 2. delivery ────────────────────────────────────────────────────────
    def deliver(self, order_id, *, hours_after=0):
        o = self.orders[order_id]
        assert o.status == "paid"
        o.status = "delivered"
        o.delivered_at = self.now + timedelta(hours=hours_after)
        p = o.plan
        o.farmer_payout = {"id": f"fp-{o.id}", "payee_type": "farmer", "payee_id": o.farmer, "source_id": f"fp-{o.id}",
                           "order": o.id, "gross": p.order_amount, "fee": p.farmer_commission, "net_amount": p.farmer_net,
                           "status": "pending", "approved": False, "delivered_at": o.delivered_at}
        if p.transport_fee > 0:
            o.transporter_payout = {"id": f"tp-{o.id}", "payee_type": "transporter", "payee_id": o.transporter or "t1",
                                    "source_id": f"tp-{o.id}", "order": o.id, "gross": p.transport_fee,
                                    "fee": p.transporter_levy, "net_amount": p.transporter_net,
                                    "status": "pending", "approved": False, "delivered_at": o.delivered_at}
        self.completed[o.farmer] = self.completed.get(o.farmer, 0) + 1

    def approve_all(self):
        for o in self.orders.values():
            for pay in (o.farmer_payout, o.transporter_payout):
                if pay and pay["status"] == "pending":
                    pay["approved"] = True

    # ── 3. settlement ──────────────────────────────────────────────────────
    def _obligations(self):
        return [pay for o in self.orders.values() for pay in (o.farmer_payout, o.transporter_payout)
                if pay and not o.refunded]

    def _live_keys(self):
        return {(a["payee_type"], a["source_id"]) for a in self.attempts
                if a["status"] in ("pending", "processing", "successful")}

    def run_settlement(self, *, due: bool | None = None):
        plan = dist.plan_settlements(self.params, self._obligations(), now=self.now,
                                     live_keys=self._live_keys(), run_due=due)
        results = []
        for batch in plan["batches"]:
            results.append(self._execute_batch(batch))
        return plan, results

    def _execute_batch(self, batch):
        key = dist.batch_key(batch["payee_type"], batch["payee_id"], batch["source_ids"])
        # create attempts (the database partial unique index forbids a second live attempt)
        for sid in batch["source_ids"]:
            if (batch["payee_type"], sid) in self._live_keys():
                raise AssertionError("duplicate live payout attempt")
            self.attempts.append({"payee_type": batch["payee_type"], "source_id": sid, "batch": key,
                                  "status": "pending"})
        mine = [a for a in self.attempts if a["batch"] == key and a["status"] == "pending"]
        for a in mine:
            assert dist.can_transition(a["status"], "processing")
            a["status"] = "processing"
        total = Decimal(batch["total"])
        if self.bank.fail_next > 0:
            self.bank.fail_next -= 1
            for a in mine:
                assert dist.can_transition("processing", "failed")
                a["status"] = "failed"
            return {"batch": key, "status": "failed", "total": total}
        gw = self._gw("momo")
        fee = fees.payout_cost(gw, total, 1)        # ONE transfer fee for the whole batch
        self.bank.transfers.append((key, total, fee))
        for sid in batch["source_ids"]:
            self._post_party_settlement(batch["payee_type"], sid)
        self._book_provider_fee(key, "payout", fee, "momo")
        for a in mine:
            assert dist.can_transition("processing", "successful")
            a["status"] = "successful"
        return {"batch": key, "status": "successful", "total": total, "fee": fee}

    def _post_party_settlement(self, payee_type, source_id):
        o = next(x for x in self.orders.values()
                 if source_id in ((x.farmer_payout or {}).get("source_id"), (x.transporter_payout or {}).get("source_id")))
        p = o.plan
        if payee_type == "farmer":
            pay = o.farmer_payout
            row = {"id": pay["id"], "order_id": o.id, "farmer_id": o.farmer, "gross_amount": int(p.order_amount),
                   "commission_pct": 0, "commission_amount": int(p.farmer_commission), "net_amount": int(p.farmer_net)}
            pct = (p.farmer_commission * 100 / p.order_amount) if p.order_amount else ZERO
            row["commission_pct"] = float(round(pct, 2))
            r = ledger.post_settlement(self.led, payout=row, channel_account=o.channel, provider=o.method,
                                       provider_ref=f"TXN-{pay['id']}")
            assert r.ok, r.error
            if p.buyer_fee > 0:
                assert fee_service.post_fee_earned(self.led, pay["id"], o.id, p.buyer_fee)["ok"]
            if p.refund_reserve + p.dispute_reserve > 0:
                self._post(f"reserve:fee:{pay['id']}", "reserve_allocation",
                           dist.reserve_lines(commission=p.farmer_commission, buyer_fee=p.buyer_fee, levy=0,
                                              refund=p.refund_reserve, dispute=p.dispute_reserve, logistics=0))
            pay["status"] = "paid"
        else:
            pay = o.transporter_payout
            self._post(f"tsettle:{pay['id']}", "transporter_settlement",
                       dist.transporter_settlement_lines(p.transport_fee, p.transporter_levy, o.channel))
            if p.logistics_reserve > 0:
                self._post(f"reserve:logistics:{pay['id']}", "reserve_allocation",
                           dist.reserve_lines(commission=0, buyer_fee=0, levy=p.transporter_levy,
                                              refund=0, dispute=0, logistics=p.logistics_reserve))
            pay["status"] = "paid"
        if o.channel == ledger.ACCOUNT_COD_CASH_HELD:
            self.bank.cash_paid_out += pay["net_amount"]
        else:
            self.bank.sent += pay["net_amount"]

    # ── 4. refunds ─────────────────────────────────────────────────────────
    def refund(self, order_id, *, reason="buyer cancelled"):
        """Full refund of everything the buyer paid."""
        o = self.orders[order_id]
        assert not o.refunded
        p = o.plan
        farmer_paid = bool(o.farmer_payout and o.farmer_payout["status"] == "paid")
        transp_paid = bool(o.transporter_payout and o.transporter_payout["status"] == "paid")
        o.refunded = True
        o.status = "refunded"
        if p.buyer_fee > 0:
            # fee still held (undelivered) goes back; if already earned the reserve covers it below
            if not farmer_paid:
                assert fee_service.post_fee_refund(self.led, o.ref, o.id, p.buyer_fee, reason)["ok"]
        if not farmer_paid:
            self._post(f"refundrec:farmer:{o.id}", "refund_recognition",
                       dist.refund_recognition_lines(ledger.ACCOUNT_FARMER_PAYABLE, p.order_amount))
        else:
            self._fund_from_reserve(o, p.order_amount, "farmer paid before refund")
        if p.buyer_fee > 0 and farmer_paid:
            self._fund_from_reserve(o, p.buyer_fee, "fee already earned", ref_suffix="fee")
        if p.transport_fee > 0:
            if not transp_paid:
                self._post(f"refundrec:transport:{o.id}", "refund_recognition",
                           dist.refund_recognition_lines(dist.ACCOUNT_TRANSPORTER_PAYABLE, p.transport_fee))
            else:
                self._fund_from_reserve(o, p.transport_fee, "transporter paid before refund",
                                        ref_suffix="transport", account=dist.ACCOUNT_LOGISTICS_RESERVE)
        # pay the buyer back what was charged
        total = p.buyer_total
        self._post(f"refundpay:{o.id}", "refund_payment", [
            ledger._line(ledger.ACCOUNT_CUSTOMER_REFUND_PAYABLE, "debit", total, "refund paid to buyer"),
            ledger._line(o.channel, "credit", total, "refund paid out")])
        if o.channel == ledger.ACCOUNT_COD_CASH_HELD:
            self.bank.cash_paid_out += total
        else:
            self.bank.sent += total
        for pay in (o.farmer_payout, o.transporter_payout):
            if pay and pay["status"] == "pending":
                pay["status"] = "cancelled"

    def _fund_from_reserve(self, o, amount, why, ref_suffix="goods", account=dist.ACCOUNT_REFUND_RESERVE):
        avail = self.led.balance(account)
        lines = dist.reserve_use_lines(account, amount, avail)
        self._post(f"refundfund:{ref_suffix}:{o.id}", "reserve_use", lines, metadata={"why": why})

    # ── time ───────────────────────────────────────────────────────────────
    def advance(self, **kw):
        self.now += timedelta(**kw)

    # ── reporting inputs ───────────────────────────────────────────────────
    def report_journals(self) -> list[dict]:
        return [{"reference": r, "kind": j["kind"], "posted_at": j["posted_at"], "payment_ref": j["payment_ref"],
                 "metadata": j["metadata"],
                 "lines": [{"account": ln["account"], "side": ln["side"], "amount": ln["amount"]} for ln in j["lines"]]}
                for r, j in self.led.journals.items()]

    def report_ctx(self) -> dict:
        ids, methods, batches = {}, {}, {}
        for o in self.orders.values():
            ids[o.ref] = ids[o.id] = o.ref
            methods[o.ref] = o.method
            for pay in (o.farmer_payout, o.transporter_payout):
                if pay:
                    ids[pay["id"]] = o.ref
        for a in self.attempts:
            if a["status"] == "successful":
                pay = next(p for o in self.orders.values() for p in (o.farmer_payout, o.transporter_payout)
                           if p and p["source_id"] == a["source_id"])
                batches.setdefault(a["batch"], {})[pay["id"]] = Decimal(pay["net_amount"])
        return {"ids": ids, "methods": methods, "batches": batches}

    # ── evidence ───────────────────────────────────────────────────────────
    def verify(self) -> list[str]:
        """Every check that must hold. An empty list is a pass."""
        out: list[str] = []
        led = self.led
        for ref, j in led.journals.items():
            d = sum((ln["amount"] for ln in j["lines"] if ln["side"] == "debit"), ZERO)
            c = sum((ln["amount"] for ln in j["lines"] if ln["side"] == "credit"), ZERO)
            if d != c:
                out.append(f"journal {ref} unbalanced")
        if led.refused:
            out.append(f"{len(led.refused)} journal(s) refused: {led.refused[:2]}")
        b = led.balances()
        assets = b["PROVIDER_CLEARING"] + b["COD_CASH_HELD"]
        liab = sum(v for k, v in b.items() if ACCOUNTS[k][0] == "liability")
        rev = sum(v for k, v in b.items() if ACCOUNTS[k][0] == "revenue")
        exp = sum(v for k, v in b.items() if ACCOUNTS[k][0] == "expense")
        if assets != liab + rev - exp:
            out.append(f"accounting equation broken: assets {assets} != liabilities {liab} + profit {rev - exp}")
        if b["PROVIDER_CLEARING"] != self.bank.provider_balance:
            out.append(f"ledger provider cash {b['PROVIDER_CLEARING']} != bank {self.bank.provider_balance}")
        if b["COD_CASH_HELD"] != self.bank.cash_balance:
            out.append(f"ledger cash {b['COD_CASH_HELD']} != cash on hand {self.bank.cash_balance}")
        for k, v in b.items():
            # Cash may dip below zero when processing costs exceed income on loss-making orders
            # (the company tops up its float); every liability and reserve must never be negative.
            if v < 0 and ACCOUNTS[k][0] != "asset":
                out.append(f"{k} is negative ({v})")
        for o in self.orders.values():
            if o.charged != o.quoted_total:
                out.append(f"{o.id}: buyer charged {o.charged} but was quoted {o.quoted_total}")
            for msg in dist.conservation_check(o.plan):
                out.append(f"{o.id}: {msg}")
            if o.farmer_payout and o.farmer_payout["status"] == "paid":
                if o.farmer_payout["net_amount"] != o.plan.order_amount - o.plan.farmer_commission:
                    out.append(f"{o.id}: farmer net wrong")
            lim = Decimal(str(self.params["guardrails"]["max_total_take_pct"]))
            take = o.plan.farmer_commission + o.plan.buyer_fee
            if take > o.plan.order_amount * lim / 100 + 1:
                out.append(f"{o.id}: fees exceed the {lim}% ceiling")
        if any(a["status"] in ("pending", "processing", "successful") for a in self.attempts):
            keys = [(a["payee_type"], a["source_id"]) for a in self.attempts
                    if a["status"] in ("pending", "processing", "successful")]
            if len(keys) != len(set(keys)):
                out.append("duplicate live payout attempt")
        return out

    def profit_report(self) -> dict:
        b = self.led.balances()
        gross_rev = (b["COMMISSION_REVENUE"] + b["BUYER_FEE_REVENUE"] + b["DELIVERY_REVENUE"] + b["RESERVE_RELEASE_INCOME"])
        reserves = {k: b[k] for k in dist.RESERVE_ACCOUNTS}
        reserves_total = sum(reserves.values(), ZERO)
        expenses = b["PROVIDER_FEE_EXPENSE"] + b["LOGISTICS_EXPENSE"] + b["REFUND_LOSS_EXPENSE"]
        return {"revenue_after_reserves": gross_rev, "reserves": reserves, "reserves_total": reserves_total,
                "expenses": expenses, "net_profit": gross_rev - expenses,
                "profit_before_reserves": gross_rev + reserves_total - expenses,
                "liabilities": {k: b[k] for k in ("FARMER_PAYABLE", "TRANSPORTER_PAYABLE", "CUSTOMER_REFUND_PAYABLE",
                                                   "SUSPENSE_OVERPAYMENT", "BUYER_FEE_HELD")},
                "cash": {"provider": b["PROVIDER_CLEARING"], "cod": b["COD_CASH_HELD"]}}
