from datetime import datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class CashAppDashboard(models.Model):
    _name = "cash.app.dashboard"
    _description = "Cash App Dashboard"

    name = fields.Char(required=True, default="Cash")

    @api.model
    def get_dashboard_data(self):
        today = fields.Date.context_today(self)
        current_week_start = today - timedelta(days=today.weekday())
        first_week_start = current_week_start - timedelta(weeks=5)
        week_starts = [
            first_week_start + timedelta(weeks=index) for index in range(6)
        ]
        registers = self.env["cash.register"].search([], order="name, id")
        weekly_data = {
            register.id: [
                {
                    "start": fields.Date.to_string(week_start),
                    "income": 0.0,
                    "expense": 0.0,
                }
                for week_start in week_starts
            ]
            for register in registers
        }

        if registers:
            transactions = self.env["cash.register.transaction"].search(
                [
                    ("register_id", "in", registers.ids),
                    ("state", "=", "posted"),
                    ("date", ">=", first_week_start),
                    ("date", "<=", today),
                ],
                order="date, id",
            )
            for transaction in transactions:
                week_index = (transaction.date - first_week_start).days // 7
                week = weekly_data[transaction.register_id.id][week_index]
                week["income"] += transaction.debit
                week["expense"] += transaction.credit

        draft_totals = {register.id: {"count": 0, "net": 0.0} for register in registers}
        scheduled_drafts = {"count": 0, "net": 0.0}
        for transaction in self.env["cash.register.transaction"].search([
            ("state", "=", "draft"),
        ]):
            net = transaction.debit - transaction.credit
            register_total = draft_totals.get(transaction.register_id.id)
            if register_total is not None:
                register_total["count"] += 1
                register_total["net"] += net
            if transaction.is_scheduled:
                scheduled_drafts["count"] += 1
                scheduled_drafts["net"] += transaction.currency_id._convert(
                    net, self.env.company.currency_id, transaction.company_id, today,
                    round=False,
                )

        for register in registers:
            total = draft_totals[register.id]
            total["net"] = register.currency_id.round(total["net"])
        scheduled_drafts["net"] = self.env.company.currency_id.round(
            scheduled_drafts["net"]
        )

        return {
            "registers": [
                {
                    "id": register.id,
                    "name": register.display_name,
                    "balance": register.balance,
                    "pending_validation": draft_totals[register.id],
                    "currency": {
                        "symbol": register.currency_id.symbol or "",
                        "position": register.currency_id.position,
                        "decimal_places": register.currency_id.decimal_places,
                    },
                    "weeks": [
                        {
                            **week,
                            "net": week["income"] - week["expense"],
                        }
                        for week in weekly_data[register.id]
                    ],
                }
                for register in registers
            ],
            "scheduled": self._get_scheduled_summary(today),
            "pending_validation": scheduled_drafts["count"],
            "pending_validation_net": scheduled_drafts["net"],
        }

    @api.model
    def _get_scheduled_summary(self, today):
        currency = self.env.company.currency_id
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        year_start = today.replace(month=1, day=1)
        week_end = week_start + timedelta(days=6)
        month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        year_end = today.replace(month=12, day=31)
        periods = {
            "today": (today, today),
            "week": (week_start, week_end),
            "month": (month_start, month_end),
            "year": (year_start, year_end),
        }
        totals = {
            key: {"count": 0, "debit": 0.0, "credit": 0.0}
            for key in ("completed_month", *periods)
        }
        forecast = [
            {"start": fields.Date.to_string(month_start + relativedelta(months=index)),
             "debit": 0.0, "credit": 0.0}
            for index in range(6)
        ]
        forecast_end = month_start + relativedelta(months=6) - timedelta(days=1)

        def add(key, record, count=1):
            totals[key]["count"] += count
            for field in ("debit", "credit"):
                totals[key][field] += count * record.currency_id._convert(
                    record[field], currency, record.company_id, today, round=False
                )

        start = min(start for start, _ in periods.values())
        end = max(forecast_end, *(end for _, end in periods.values()))
        schedules = self.env["cash.register.schedule"].search([
            ("state", "=", "running"),
            ("next_run_date", "<=", end),
        ])
        for schedule in schedules:
            dates = schedule._calendar_occurrence_dates(start, end)
            for key, (period_start, period_end) in periods.items():
                count = sum(period_start <= day <= period_end for day in dates)
                if count:
                    add(key, schedule, count)
            forecast_dates = [day for day in dates if month_start <= day <= forecast_end]
            if forecast_dates:
                amounts = {
                    field: schedule.currency_id._convert(
                        schedule[field], currency, schedule.company_id, today, round=False
                    )
                    for field in ("debit", "credit")
                }
                for day in forecast_dates:
                    index = (day.year - today.year) * 12 + day.month - today.month
                    for field in ("debit", "credit"):
                        forecast[index][field] += amounts[field]

        # Search a UTC window wide enough to cover any local time zone.
        generated = self.env["cash.register.transaction"].search([
            ("is_scheduled", "=", True),
            ("create_date", ">=", datetime.combine(month_start, time.min) - timedelta(days=1)),
            ("create_date", "<", datetime.combine(today + timedelta(days=2), time.min)),
        ])
        for transaction in generated:
            generated_date = fields.Datetime.context_timestamp(
                self, transaction.create_date
            ).date()
            if month_start <= generated_date <= today:
                add("completed_month", transaction)
                if generated_date == today:
                    add("today", transaction)

        return {
            "currency": {
                "symbol": currency.symbol or "",
                "position": currency.position,
                "decimal_places": currency.decimal_places,
            },
            "totals": totals,
            "forecast": forecast,
        }

    def action_open_journals(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Choose a Bank or Cash Journal"),
            "res_model": "account.journal",
            "view_mode": "list",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_journal_list"
            ).id,
            "domain": [("type", "in", ["bank", "cash"])],
            "target": "current",
        }

    def action_open_registers(self):
        return self.env.ref("cash_app.action_cash_registers").read()[0]


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def action_open_cash_register(self):
        self.ensure_one()
        if self.type not in ("bank", "cash"):
            raise UserError(_("A cash register can only be created from a bank or cash journal."))
        register = self.env["cash.register"].search(
            [("journal_id", "=", self.id)], limit=1
        )
        if not register:
            register = self.env["cash.register"].create({"journal_id": self.id})
        return register.action_open_cash_register()


class CashRegister(models.Model):
    _name = "cash.register"
    _description = "Cash Register"
    _order = "name"
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    journal_id = fields.Many2one(
        "account.journal",
        required=True,
        ondelete="restrict",
        check_company=True,
    )
    company_id = fields.Many2one(
        related="journal_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        "res.currency", compute="_compute_currency_id", store=True
    )
    opening_balance = fields.Monetary(
        string="Opening Balance",
        currency_field="currency_id",
        default=0.0,
        help="Starting balance used when reconciling the first statement.",
    )
    balance = fields.Monetary(
        compute="_compute_balance",
        currency_field="currency_id",
        string="Register Balance",
    )
    transaction_ids = fields.One2many(
        "cash.register.transaction", "register_id", string="Transactions"
    )
    statement_ids = fields.One2many(
        "cash.register.statement", "register_id", string="Statements"
    )

    _sql_constraints = [
        (
            "cash_register_journal_unique",
            "unique(journal_id)",
            "A cash register already exists for this journal.",
        ),
    ]

    @api.depends("journal_id.name")
    def _compute_name(self):
        for register in self:
            register.name = register.journal_id.name or _("Cash Register")

    @api.depends(
        "journal_id.currency_id",
        "journal_id.default_account_id.currency_id",
        "company_id.currency_id",
    )
    def _compute_currency_id(self):
        for register in self:
            register.currency_id = (
                register.journal_id.currency_id
                or register.journal_id.default_account_id.currency_id
                or register.company_id.currency_id
            )

    @api.depends(
        "opening_balance",
        "transaction_ids.debit",
        "transaction_ids.credit",
        "transaction_ids.state",
    )
    def _compute_balance(self):
        for register in self:
            posted = register.transaction_ids.filtered(
                lambda transaction: transaction.state == "posted"
            )
            register.balance = register.opening_balance + sum(
                posted.mapped(lambda transaction: transaction.debit - transaction.credit)
            )

    @api.constrains("journal_id")
    def _check_journal(self):
        for register in self:
            journal = register.journal_id
            if journal.type not in ("bank", "cash"):
                raise ValidationError(
                    _("Cash registers require a bank or cash journal.")
                )
            if not journal.default_account_id:
                raise ValidationError(
                    _("Configure a default liquidity account on the journal first.")
                )

    def write(self, vals):
        if "opening_balance" in vals and any(
            register.transaction_ids.filtered(lambda tx: tx.state == "posted")
            or register.statement_ids
            for register in self
        ):
            raise UserError(
                _("The opening balance cannot be changed after posting transactions or creating statements.")
            )
        return super().write(vals)

    def action_open_cash_register(self):
        self.ensure_one()
        view_id = self.env.ref("cash_app.view_cash_register_form").id
        return {
            "type": "ir.actions.act_window",
            "name": self.display_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "view_id": view_id,
            "views": [[view_id, "form"]],
            "res_id": self.id,
            "target": "current",
        }

    def action_new_transaction(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New Transaction"),
            "res_model": "cash.register.transaction",
            "view_mode": "form",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_transaction_form"
            ).id,
            "target": "new",
            "context": {"default_register_id": self.id},
        }

    def action_open_transactions(self):
        self.ensure_one()
        action = self.env.ref("cash_app.action_cash_register_transactions").read()[0]
        action["context"] = {
            "default_register_id": self.id,
            "cash_transaction_list": True,
            "search_default_register_id": self.id,
        }
        return action

    def action_open_schedules(self):
        self.ensure_one()
        action = self.env.ref("cash_app.action_cash_register_schedules").read()[0]
        action["context"] = {
            "default_register_id": self.id,
            "search_default_register_id": self.id,
            "search_default_running": 1,
        }
        return action

    def action_new_statement(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("New Statement Reconciliation"),
            "res_model": "cash.register.statement",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_register_id": self.id,
                "default_statement_date": fields.Date.context_today(self),
            },
        }


class CashRegisterTransaction(models.Model):
    _name = "cash.register.transaction"
    _description = "Cash Register Transaction"
    _order = "date, id"
    _check_company_auto = True

    register_id = fields.Many2one(
        "cash.register", required=True, ondelete="restrict", check_company=True
    )
    journal_id = fields.Many2one(
        related="register_id.journal_id", store=True, readonly=True
    )
    company_id = fields.Many2one(
        related="register_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        related="register_id.currency_id", store=True, readonly=True
    )
    date = fields.Date(required=True, default=fields.Date.context_today)
    description = fields.Char(required=True)
    account_id = fields.Many2one(
        "account.account",
        string="Account",
        required=True,
        check_company=True,
    )
    debit = fields.Monetary(currency_field="currency_id", default=0.0)
    credit = fields.Monetary(currency_field="currency_id", default=0.0)
    balance = fields.Monetary(
        compute="_compute_balance",
        search="_search_balance",
        currency_field="currency_id",
    )
    is_reconciled = fields.Boolean(
        string="R", compute="_compute_is_reconciled", store=True
    )
    state = fields.Selection(
        [("draft", "Draft"), ("posted", "Posted")],
        required=True,
        default="draft",
        copy=False,
    )
    move_id = fields.Many2one(
        "account.move", string="Journal Entry", readonly=True, copy=False
    )
    statement_line_ids = fields.One2many(
        "cash.register.statement.line", "transaction_id", string="Statement Matches"
    )

    @api.depends("statement_line_ids.statement_id.state")
    def _compute_is_reconciled(self):
        for transaction in self:
            transaction.is_reconciled = any(
                line.statement_id.state == "reconciled"
                for line in transaction.statement_line_ids
            )

    @api.depends(
        "register_id",
        "register_id.opening_balance",
        "date",
        "debit",
        "credit",
        "state",
    )
    def _compute_balance(self):
        for transaction in self.filtered(lambda item: not item.register_id):
            transaction.balance = 0.0
        for register in self.mapped("register_id"):
            posted = self.search(
                [
                    ("register_id", "=", register.id),
                    ("state", "=", "posted"),
                ],
                order="date, id",
            )
            running_balance = register.opening_balance
            posted_balances = {}
            for transaction in posted:
                running_balance += transaction.debit - transaction.credit
                posted_balances[transaction.id] = running_balance

            for transaction in self.filtered(
                lambda item: item.register_id == register
            ):
                if isinstance(transaction.id, int) and transaction.id in posted_balances:
                    transaction.balance = posted_balances[transaction.id]
                    continue
                balance = register.opening_balance
                for posted_transaction in posted:
                    if not transaction.date or posted_transaction.date > transaction.date:
                        break
                    if (
                        posted_transaction.date < transaction.date
                        or not isinstance(transaction.id, int)
                        or posted_transaction.id <= transaction.id
                    ):
                        balance += (
                            posted_transaction.debit - posted_transaction.credit
                        )
                transaction.balance = balance

    @api.model
    def _search_balance(self, operator, value):
        if operator == "=?":
            if value is False or value is None:
                return []
            operator = "="

        supported_operators = {"=", "!=", ">", ">=", "<", "<=", "in", "not in"}
        if operator not in supported_operators:
            raise NotImplementedError(
                _("Balance search does not support the '%s' operator.") % operator
            )

        values = value if operator in {"in", "not in"} else [value]
        matched_ids = []
        for transaction in self.search([]):
            comparisons = [
                transaction.currency_id.compare_amounts(
                    transaction.balance, amount
                )
                for amount in values
            ]
            if operator == "=":
                matches = comparisons[0] == 0
            elif operator == "!=":
                matches = comparisons[0] != 0
            elif operator == ">":
                matches = comparisons[0] > 0
            elif operator == ">=":
                matches = comparisons[0] >= 0
            elif operator == "<":
                matches = comparisons[0] < 0
            elif operator == "<=":
                matches = comparisons[0] <= 0
            elif operator == "in":
                matches = 0 in comparisons
            else:
                matches = 0 not in comparisons
            if matches:
                matched_ids.append(transaction.id)
        return [("id", "in", matched_ids)]

    @api.constrains("debit", "credit", "currency_id")
    def _check_amounts(self):
        for transaction in self:
            if transaction.debit < 0 or transaction.credit < 0:
                raise ValidationError(_("Debit and credit amounts cannot be negative."))
            if transaction.currency_id.is_zero(transaction.debit) == (
                transaction.currency_id.is_zero(transaction.credit)
            ):
                raise ValidationError(
                    _("Enter an amount in either Debit or Credit, but not both.")
                )

    @api.constrains("account_id", "register_id")
    def _check_category_account(self):
        for transaction in self:
            if (
                transaction.account_id
                and transaction.register_id.journal_id.default_account_id
                == transaction.account_id
            ):
                raise ValidationError(
                    _("Choose a category account other than the journal's liquidity account.")
                )

    def write(self, vals):
        if {"state", "move_id"}.intersection(vals):
            raise UserError(
                _("Use the Post or Reset to Draft action to change a transaction's accounting state.")
            )
        protected_fields = {
            "register_id",
            "date",
            "description",
            "account_id",
            "debit",
            "credit",
        }
        if protected_fields.intersection(vals) and any(
            transaction.state == "posted" for transaction in self
        ):
            raise UserError(_("Posted transactions cannot be edited."))
        return super().write(vals)

    def _check_not_in_reconciled_statement(self):
        reconciled_lines = self.mapped("statement_line_ids").filtered(
            lambda line: line.statement_id.state == "reconciled"
        )
        if reconciled_lines:
            raise UserError(
                _("Transactions in a reconciled statement cannot be reset or deleted.")
            )

    def _remove_linked_accounting_moves(self):
        for transaction in self:
            move = transaction.move_id
            if not move:
                continue
            if move.state == "posted":
                move.line_ids.remove_move_reconcile()
                move.button_draft()
            move.unlink()

    def action_reset_to_draft(self):
        if any(transaction.state != "posted" for transaction in self):
            raise UserError(_("Only posted transactions can be reset to draft."))
        self._check_not_in_reconciled_statement()
        self.mapped("statement_line_ids").unlink()
        self._remove_linked_accounting_moves()
        for transaction in self:
            super(CashRegisterTransaction, transaction).write(
                {"move_id": False, "state": "draft"}
            )
        if self.env.context.get("cash_transaction_list"):
            return self._action_return_to_transaction_list()
        return True

    def _action_return_to_transaction_list(self):
        action = self.env.ref("cash_app.action_cash_register_transactions").read()[0]
        action["target"] = "main"
        return action

    def action_delete_transaction(self):
        self.ensure_one()
        register_id = self.register_id.id
        register_name = self.register_id.display_name
        self.unlink()
        if self.env.context.get("cash_transaction_list"):
            return self._action_return_to_transaction_list()
        return {
            "type": "ir.actions.act_window",
            "name": register_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "res_id": register_id,
            "target": "current",
        }

    @api.model
    def get_description_suggestions(self, register_id):
        register = self.env["cash.register"].search(
            [("id", "=", register_id)], limit=1
        )
        if not register:
            raise UserError(_("The selected cash register is unavailable."))
        transactions = self.search(
            [
                ("company_id", "=", register.company_id.id),
                ("state", "=", "posted"),
                ("description", "!=", False),
            ],
            order="date desc, id desc",
            limit=500,
        )
        return list(dict.fromkeys(transactions.mapped("description")))[:100]

    def unlink(self):
        self._check_not_in_reconciled_statement()
        self.mapped("statement_line_ids").unlink()
        self._remove_linked_accounting_moves()
        return super().unlink()

    def action_post(self):
        register_ids = self.mapped("register_id").ids
        if len(register_ids) != 1:
            raise UserError(_("Post transactions for one register at a time."))
        for transaction in self:
            if transaction.state != "draft":
                continue
            journal = transaction.register_id.journal_id
            liquidity_account = journal.default_account_id
            if not liquidity_account:
                raise UserError(
                    _("Configure a default liquidity account on the journal first.")
                )
            if (
                transaction.account_id.currency_id
                and transaction.account_id.currency_id != transaction.currency_id
            ):
                raise UserError(
                    _("The category account is restricted to a different currency.")
                )
            amount = transaction.debit or transaction.credit
            company = transaction.company_id
            company_amount = transaction.currency_id._convert(
                amount, company.currency_id, company, transaction.date
            )
            company_amount = company.currency_id.round(company_amount)
            bank_signed_amount = transaction.debit - transaction.credit
            line_name = transaction.description or _("Cash register transaction")
            move = self.env["account.move"].create(
                {
                    "move_type": "entry",
                    "date": transaction.date,
                    "journal_id": journal.id,
                    "company_id": company.id,
                    "ref": transaction.description,
                    "line_ids": [
                        Command.create(
                            {
                                "name": line_name,
                                "account_id": liquidity_account.id,
                                "debit": company_amount if bank_signed_amount > 0 else 0.0,
                                "credit": company_amount if bank_signed_amount < 0 else 0.0,
                                "currency_id": transaction.currency_id.id,
                                "amount_currency": bank_signed_amount,
                            }
                        ),
                        Command.create(
                            {
                                "name": line_name,
                                "account_id": transaction.account_id.id,
                                "debit": company_amount if bank_signed_amount < 0 else 0.0,
                                "credit": company_amount if bank_signed_amount > 0 else 0.0,
                                "currency_id": transaction.currency_id.id,
                                "amount_currency": -bank_signed_amount,
                            }
                        ),
                    ],
                }
            )
            move.action_post()
            super(CashRegisterTransaction, transaction).write(
                {"move_id": move.id, "state": "posted"}
            )
        register = self[:1].register_id
        if self.env.context.get("cash_transaction_list"):
            return self._action_return_to_transaction_list()
        return {
            "type": "ir.actions.act_window",
            "name": register.display_name,
            "res_model": "cash.register",
            "view_mode": "form",
            "view_id": self.env.ref("cash_app.view_cash_register_form").id,
            "res_id": register.id,
            "target": "main",
        }

    def action_post_and_new(self):
        self.ensure_one()
        register_id = self.register_id.id
        self.action_post()
        context = {"default_register_id": register_id}
        if self.env.context.get("cash_transaction_list"):
            context["cash_transaction_list"] = True
        return {
            "type": "ir.actions.act_window",
            "name": _("New Transaction"),
            "res_model": "cash.register.transaction",
            "view_mode": "form",
            "view_id": self.env.ref(
                "cash_app.view_cash_register_transaction_form"
            ).id,
            "target": "new",
            "context": context,
        }


class CashRegisterStatement(models.Model):
    _name = "cash.register.statement"
    _description = "Cash Register Statement"
    _order = "statement_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(compute="_compute_name", store=True)
    register_id = fields.Many2one(
        "cash.register", required=True, ondelete="restrict", check_company=True
    )
    company_id = fields.Many2one(
        related="register_id.company_id", store=True, readonly=True
    )
    currency_id = fields.Many2one(
        related="register_id.currency_id", store=True, readonly=True
    )
    statement_date = fields.Date(required=True, default=fields.Date.context_today)
    opening_balance = fields.Monetary(
        currency_field="currency_id", required=True, default=0.0
    )
    ending_balance = fields.Monetary(currency_field="currency_id", required=True)
    amount_remaining = fields.Monetary(
        compute="_compute_amount_remaining",
        currency_field="currency_id",
        string="Amount Left to Balance",
    )
    line_ids = fields.One2many(
        "cash.register.statement.line", "statement_id", string="Transactions"
    )
    state = fields.Selection(
        [("draft", "In Progress"), ("reconciled", "Reconciled")],
        required=True,
        default="draft",
        copy=False,
    )

    @api.depends("register_id", "statement_date")
    def _compute_name(self):
        for statement in self:
            statement.name = _("%(register)s - %(date)s") % {
                "register": statement.register_id.name or _("Cash Register"),
                "date": statement.statement_date or "",
            }

    @api.depends(
        "opening_balance",
        "ending_balance",
        "line_ids.selected",
        "line_ids.transaction_id.debit",
        "line_ids.transaction_id.credit",
    )
    def _compute_amount_remaining(self):
        for statement in self:
            selected = statement.line_ids.filtered("selected")
            cleared_amount = sum(
                line.transaction_id.debit - line.transaction_id.credit
                for line in selected
            )
            statement.amount_remaining = (
                statement.ending_balance - statement.opening_balance - cleared_amount
            )

    @api.onchange("register_id")
    def _onchange_register_id(self):
        if self.register_id:
            previous = self.search(
                [
                    ("register_id", "=", self.register_id.id),
                    ("state", "=", "reconciled"),
                ],
                order="statement_date desc, id desc",
                limit=1,
            )
            self.opening_balance = (
                previous.ending_balance
                if previous
                else self.register_id.opening_balance
            )

    @api.model_create_multi
    def create(self, vals_list):
        prepared_vals = []
        for vals in vals_list:
            vals = dict(vals)
            register_id = vals.get("register_id")
            if register_id and "opening_balance" not in vals:
                register = self.env["cash.register"].browse(register_id)
                previous = self.search(
                    [
                        ("register_id", "=", register.id),
                        ("state", "=", "reconciled"),
                    ],
                    order="statement_date desc, id desc",
                    limit=1,
                )
                vals["opening_balance"] = (
                    previous.ending_balance if previous else register.opening_balance
                )
            prepared_vals.append(vals)
        return super().create(prepared_vals)

    @api.constrains("register_id", "statement_date")
    def _check_statement_date(self):
        for statement in self:
            later_statement = self.search(
                [
                    ("register_id", "=", statement.register_id.id),
                    ("state", "=", "reconciled"),
                    ("statement_date", ">=", statement.statement_date),
                    ("id", "!=", statement.id),
                ],
                limit=1,
            )
            if later_statement:
                raise ValidationError(
                    _("A statement date must be later than the last reconciled statement.")
                )

    def write(self, vals):
        if "state" in vals:
            raise UserError(_("Use the Reconcile action to change a statement's state."))
        if any(statement.state == "reconciled" for statement in self):
            raise UserError(_("Reconciled statements cannot be edited."))
        return super().write(vals)

    def unlink(self):
        if any(statement.state == "reconciled" for statement in self):
            raise UserError(_("Reconciled statements cannot be deleted."))
        return super().unlink()

    def action_load_transactions(self):
        for statement in self:
            if statement.state != "draft":
                raise UserError(_("Only in-progress statements can load transactions."))
            statement.line_ids.unlink()
            already_linked = self.env["cash.register.statement.line"].search(
                [("statement_id", "!=", statement.id)]
            ).mapped("transaction_id").ids
            transactions = self.env["cash.register.transaction"].search(
                [
                    ("register_id", "=", statement.register_id.id),
                    ("state", "=", "posted"),
                    ("date", "<=", statement.statement_date),
                    ("id", "not in", already_linked),
                ],
                order="date, id",
            )
            self.env["cash.register.statement.line"].create(
                [
                    {
                        "statement_id": statement.id,
                        "transaction_id": transaction.id,
                    }
                    for transaction in transactions
                ]
            )
        return True

    def action_reconcile(self):
        for statement in self:
            if statement.state != "draft":
                continue
            if any(
                line.transaction_id.state != "posted"
                or line.transaction_id.date > statement.statement_date
                for line in statement.line_ids
            ):
                raise UserError(
                    _("Only posted transactions dated on or before the statement date can be reconciled.")
                )
            if not statement.currency_id.is_zero(statement.amount_remaining):
                raise UserError(
                    _("The statement can only be reconciled when the amount left to balance is zero.")
                )
            (statement.line_ids - statement.line_ids.filtered("selected")).unlink()
            super(CashRegisterStatement, statement).write({"state": "reconciled"})
        return True


class CashRegisterStatementLine(models.Model):
    _name = "cash.register.statement.line"
    _description = "Cash Register Statement Transaction"
    _order = "date, id"
    _check_company_auto = True

    statement_id = fields.Many2one(
        "cash.register.statement",
        required=True,
        ondelete="cascade",
        check_company=True,
    )
    company_id = fields.Many2one(
        related="statement_id.company_id", store=True, readonly=True
    )
    transaction_id = fields.Many2one(
        "cash.register.transaction", required=True, ondelete="restrict", check_company=True
    )
    selected = fields.Boolean(string="Reconcile", default=False)
    date = fields.Date(related="transaction_id.date", store=True, readonly=True)
    description = fields.Char(
        related="transaction_id.description", store=True, readonly=True
    )
    account_id = fields.Many2one(
        related="transaction_id.account_id", store=True, readonly=True
    )
    debit = fields.Monetary(
        related="transaction_id.debit",
        currency_field="currency_id",
        store=True,
        readonly=True,
    )
    credit = fields.Monetary(
        related="transaction_id.credit",
        currency_field="currency_id",
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        related="statement_id.currency_id", store=True, readonly=True
    )

    _sql_constraints = [
        (
            "cash_register_statement_transaction_unique",
            "unique(transaction_id)",
            "A transaction can only be included in one statement.",
        ),
    ]

    @api.constrains("statement_id", "transaction_id")
    def _check_same_register(self):
        for line in self:
            if line.statement_id.state == "reconciled":
                raise ValidationError(
                    _("Reconciled statements cannot be changed.")
                )
            if line.statement_id.register_id != line.transaction_id.register_id:
                raise ValidationError(
                    _("A statement can only contain transactions from its register.")
                )
            if line.transaction_id.state != "posted":
                raise ValidationError(
                    _("Only posted transactions can be included in a statement.")
                )
            if line.transaction_id.date > line.statement_id.statement_date:
                raise ValidationError(
                    _("A statement cannot contain transactions dated after its statement date.")
                )

    def write(self, vals):
        if any(line.statement_id.state == "reconciled" for line in self):
            raise UserError(_("Transactions in a reconciled statement cannot be edited."))
        return super().write(vals)

    def unlink(self):
        if any(line.statement_id.state == "reconciled" for line in self):
            raise UserError(_("Transactions in a reconciled statement cannot be deleted."))
        return super().unlink()
