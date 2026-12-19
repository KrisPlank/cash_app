import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


_logger = logging.getLogger(__name__)


class CashRegisterSchedule(models.Model):
    _name = "cash.register.schedule"
    _description = "Scheduled Cash Transaction"
    _order = "next_run_date, id"
    _check_company_auto = True
    _rec_name = "description"

    register_id = fields.Many2one(
        "cash.register", required=True, ondelete="restrict", check_company=True
    )
    company_id = fields.Many2one(related="register_id.company_id", store=True)
    currency_id = fields.Many2one(related="register_id.currency_id")
    description = fields.Char(required=True)
    account_id = fields.Many2one(
        "account.account", required=True, check_company=True
    )
    debit = fields.Monetary(currency_field="currency_id", default=0.0)
    credit = fields.Monetary(currency_field="currency_id", default=0.0)
    frequency = fields.Selection(
        [
            ("once", "Once"),
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
            ("quarterly", "Quarterly"),
            ("yearly", "Yearly"),
        ],
        required=True,
        default="monthly",
    )
    start_date = fields.Date(required=True, default=fields.Date.context_today)
    end_date = fields.Date(
        help="The last date on which a transaction may be generated. Leave empty to run forever."
    )
    next_date = fields.Date(
        string="Next Recurring Date", readonly=True, copy=False
    )
    next_run_date = fields.Date(
        string="Next Transaction Date",
        compute="_compute_next_run_date",
        store=True,
    )
    additional_date_ids = fields.One2many(
        "cash.register.schedule.date", "schedule_id", string="Additional Dates"
    )
    timezone = fields.Char(
        required=True,
        readonly=True,
        default=lambda self: self.env.user.tz or "UTC",
        help="The creating user's time zone, used to determine when a date is due.",
    )
    state = fields.Selection(
        [
            ("running", "Running"),
            ("paused", "Paused"),
            ("completed", "Completed"),
            ("error", "Needs Attention"),
        ],
        default="running",
        required=True,
        readonly=True,
        copy=False,
    )
    has_generated = fields.Boolean(default=False, readonly=True, copy=False)
    last_error = fields.Text(readonly=True, copy=False)

    @api.depends(
        "next_date", "end_date", "additional_date_ids.date", "additional_date_ids.processed"
    )
    def _compute_next_run_date(self):
        for schedule in self:
            dates = [
                line.date for line in schedule.additional_date_ids
                if line.date and not line.processed
            ]
            if schedule.next_date and (
                not schedule.end_date or schedule.next_date <= schedule.end_date
            ):
                dates.append(schedule.next_date)
            schedule.next_run_date = min(dates) if dates else False

    @api.model
    def default_get(self, fields_list):
        requested = list(fields_list)
        if "next_date" in requested and "start_date" not in requested:
            requested.append("start_date")
        defaults = super().default_get(requested)
        if "next_date" in fields_list:
            defaults["next_date"] = defaults.get("start_date")
        if "start_date" not in fields_list:
            defaults.pop("start_date", None)
        return defaults

    @api.onchange("start_date")
    def _onchange_start_date(self):
        for schedule in self:
            if not schedule.has_generated:
                schedule.next_date = schedule.start_date

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            vals = dict(vals)
            vals["next_date"] = vals.get("start_date") or self.default_get(["start_date"]).get(
                "start_date"
            )
            prepared.append(vals)
        return super().create(prepared)

    def write(self, vals):
        if {"start_date", "frequency", "end_date", "additional_date_ids"}.intersection(vals):
            self._lock_for_additional_dates()
        if {"start_date", "frequency"}.intersection(vals) and any(
            schedule.has_generated for schedule in self
        ):
            raise UserError(
                _("The start date and frequency cannot be changed after a transaction is generated.")
            )
        result = super().write(vals)
        if "start_date" in vals:
            super(CashRegisterSchedule, self).write({"next_date": vals["start_date"]})
        if {"end_date", "start_date"}.intersection(vals):
            self._sync_completion()
        return result

    def unlink(self):
        transactions = self.env["cash.register.transaction"].search([
            ("schedule_id", "in", self.ids),
            ("generated_by_schedule", "=", False),
        ])
        transactions.write({"generated_by_schedule": True})
        return super().unlink()

    def _sync_completion(self, reactivate=False):
        for schedule in self:
            if schedule.state == "running" and not schedule.next_run_date:
                super(CashRegisterSchedule, schedule).write({"state": "completed"})
            elif reactivate and schedule.state == "completed" and schedule.next_run_date:
                super(CashRegisterSchedule, schedule).write({"state": "running"})

    def _lock_for_additional_dates(self):
        self.check_access("write")
        for schedule_id in sorted(self.ids):
            self.env.cr.execute(
                "SELECT id FROM cash_register_schedule WHERE id = %s FOR UPDATE",
                [schedule_id],
            )
        self.invalidate_recordset()

    @api.constrains("start_date", "end_date", "additional_date_ids")
    def _check_dates(self):
        for schedule in self:
            if schedule.end_date and schedule.end_date < schedule.start_date:
                raise ValidationError(_("The end date cannot be before the start date."))
            if any(
                line.date < schedule.start_date
                or (schedule.end_date and line.date > schedule.end_date)
                for line in schedule.additional_date_ids if line.date
            ):
                raise ValidationError(
                    _("Additional dates must be within the schedule's start and end dates.")
                )

    @api.constrains("debit", "credit", "currency_id")
    def _check_amounts(self):
        for schedule in self:
            if schedule.debit < 0 or schedule.credit < 0:
                raise ValidationError(_("Amounts cannot be negative."))
            if schedule.currency_id.is_zero(schedule.debit) == schedule.currency_id.is_zero(
                schedule.credit
            ):
                raise ValidationError(_("Enter an amount in either Deposit or Withdrawal."))

    @api.constrains("account_id", "register_id")
    def _check_category_account(self):
        for schedule in self:
            if schedule.account_id == schedule.register_id.journal_id.default_account_id:
                raise ValidationError(
                    _("Choose a category account other than the journal's liquidity account.")
                )

    def action_pause(self):
        self.write({"state": "paused"})

    def action_resume(self):
        for schedule in self:
            if not schedule.next_run_date:
                raise UserError(_(
                    "There are no upcoming transaction dates. Add an additional date "
                    "or, for a recurring schedule, extend or clear the end date before resuming."
                ))
        self.write({"state": "running", "last_error": False})

    def _is_past_regular_occurrence(self, day):
        self.ensure_one()
        if not self.has_generated:
            return False
        if self.frequency == "once":
            return day == self.start_date
        if day < self.start_date or day >= self.next_date:
            return False
        if self.frequency == "daily":
            return True
        if self.frequency == "weekly":
            return (day - self.start_date).days % 7 == 0
        interval = {"monthly": 1, "quarterly": 3, "yearly": 12}[self.frequency]
        months = (day.year - self.start_date.year) * 12 + day.month - self.start_date.month
        return months % interval == 0 and self.start_date + relativedelta(months=months) == day

    def _next_occurrence(self):
        self.ensure_one()
        if self.frequency == "once":
            return False
        if self.frequency == "daily":
            return self.next_date + timedelta(days=1)
        if self.frequency == "weekly":
            return self.next_date + timedelta(weeks=1)
        interval = {"monthly": 1, "quarterly": 3, "yearly": 12}[self.frequency]
        months = (
            (self.next_date.year - self.start_date.year) * 12
            + self.next_date.month
            - self.start_date.month
            + interval
        )
        return self.start_date + relativedelta(months=months)

    def _calendar_occurrence_dates(self, start, end):
        self.ensure_one()
        if self.end_date:
            end = min(end, self.end_date)
        if start > end:
            return []

        dates = {
            line.date for line in self.additional_date_ids
            if not line.processed and start <= line.date <= end
        }
        if not self.next_date:
            return sorted(dates)
        if self.frequency == "once":
            if start <= self.next_date <= end:
                dates.add(self.next_date)
            return sorted(dates)
        lower_bound = max(start, self.next_date)
        if lower_bound <= end:
            if self.frequency in ("daily", "weekly"):
                step = 1 if self.frequency == "daily" else 7
                elapsed = (lower_bound - self.start_date).days
                count = max(0, (elapsed + step - 1) // step)
                candidate = self.start_date + timedelta(days=count * step)
                while candidate <= end:
                    dates.add(candidate)
                    candidate += timedelta(days=step)
            else:
                step = {"monthly": 1, "quarterly": 3, "yearly": 12}[self.frequency]
                months = (
                    (lower_bound.year - self.start_date.year) * 12
                    + lower_bound.month - self.start_date.month
                )
                count = max(0, (months + step - 1) // step)
                candidate = self.start_date + relativedelta(months=count * step)
                if candidate < lower_bound:
                    count += 1
                    candidate = self.start_date + relativedelta(months=count * step)
                while candidate <= end:
                    dates.add(candidate)
                    count += 1
                    candidate = self.start_date + relativedelta(months=count * step)
        return sorted(dates)

    def get_calendar_occurrences(self, range_start, range_end):
        self.check_access("read")
        start = fields.Date.to_date(range_start)
        end = fields.Date.to_date(range_end)
        if not start or not end or start > end:
            raise ValidationError(_("Choose a valid calendar date range."))
        today = fields.Date.context_today(self)
        start = max(start, today)
        end = min(end, today + relativedelta(years=2))
        if start > end:
            return []
        return [
            {"schedule_id": schedule.id, "date": fields.Date.to_string(day)}
            for schedule in self
            for day in schedule._calendar_occurrence_dates(start, end)
        ]

    def _generate_due_transactions(self, today, limit=30):
        self.ensure_one()
        generated = 0
        while (
            self.state == "running"
            and self.next_run_date
            and self.next_run_date <= today
            and generated < limit
        ):
            due_date = self.next_run_date
            regular_due = due_date == self.next_date
            date_lines = self.additional_date_ids.filtered(
                lambda line: not line.processed and line.date == due_date
            )
            self.env["cash.register.transaction"].with_company(self.company_id).create({
                "register_id": self.register_id.id,
                "date": due_date,
                "description": self.description,
                "account_id": self.account_id.id,
                "debit": self.debit,
                "credit": self.credit,
                "schedule_id": self.id,
                "generated_by_schedule": True,
            })
            if date_lines:
                date_lines._mark_processed()
            vals = {"has_generated": True, "last_error": False}
            if regular_due:
                vals["next_date"] = self._next_occurrence()
            self.write(vals)
            self._sync_completion()
            generated += 1
        return generated

    @api.model
    def _cron_generate_transactions(self):
        latest_today = fields.Date.context_today(
            self.with_context(tz="UTC")
        ) + timedelta(days=1)
        schedules = self.sudo().search(
            [("state", "=", "running"), ("next_run_date", "<=", latest_today)],
            order="next_run_date, id",
            limit=200,
        )
        for schedule in schedules:
            try:
                with self.env.cr.savepoint():
                    self.env.cr.execute(
                        "SELECT id FROM cash_register_schedule WHERE id = %s "
                        "FOR UPDATE SKIP LOCKED",
                        [schedule.id],
                    )
                    if not self.env.cr.fetchone():
                        continue
                    schedule.invalidate_recordset()
                    if schedule.state != "running":
                        continue
                    today = fields.Date.context_today(
                        schedule.with_context(tz=schedule.timezone)
                    )
                    schedule._generate_due_transactions(today)
            except Exception as error:
                _logger.exception("Could not generate scheduled transaction %s", schedule.id)
                schedule.write({"state": "error", "last_error": str(error)})
            if not self.env["ir.cron"]._commit_progress(1):
                break


class CashRegisterScheduleDate(models.Model):
    _name = "cash.register.schedule.date"
    _description = "Additional Scheduled Transaction Date"
    _order = "date, id"
    _check_company_auto = True

    schedule_id = fields.Many2one(
        "cash.register.schedule", required=True, ondelete="cascade", check_company=True
    )
    company_id = fields.Many2one(related="schedule_id.company_id", store=True)
    date = fields.Date(required=True)
    processed = fields.Boolean(default=False, readonly=True, copy=False)

    _schedule_date_unique = models.Constraint(
        "unique(schedule_id, date)", "An additional date can only be listed once."
    )

    @api.constrains("date", "schedule_id")
    def _check_date_bounds(self):
        for line in self:
            if (
                line.date < line.schedule_id.start_date
                or (line.schedule_id.end_date and line.date > line.schedule_id.end_date)
            ):
                raise ValidationError(
                    _("Additional dates must be within the schedule's start and end dates.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            vals = dict(vals)
            if not vals.get("schedule_id") and self.env.context.get("default_schedule_id"):
                vals["schedule_id"] = self.env.context["default_schedule_id"]
            prepared.append(vals)
        schedules = self.env["cash.register.schedule"].browse(
            list({vals["schedule_id"] for vals in prepared if vals.get("schedule_id")})
        )
        schedules._lock_for_additional_dates()
        for vals in prepared:
            if vals.get("schedule_id") and vals.get("date"):
                schedule = schedules.browse(vals["schedule_id"])
                vals["processed"] = schedule._is_past_regular_occurrence(
                    fields.Date.to_date(vals["date"])
                )
            else:
                vals["processed"] = False
        lines = super().create(prepared)
        lines.mapped("schedule_id")._sync_completion(reactivate=True)
        return lines

    def write(self, vals):
        if "processed" in vals:
            raise UserError(_("Processed additional dates cannot be changed."))
        if "schedule_id" in vals:
            raise UserError(_("An additional date cannot be moved to another schedule."))
        schedules = self.mapped("schedule_id")
        schedules._lock_for_additional_dates()
        self.invalidate_recordset()
        if "date" in vals and any(line.processed for line in self):
            raise UserError(_("Processed additional dates cannot be changed."))
        result = super().write(vals)
        if "date" in vals:
            past_regular = self.filtered(
                lambda line: line.schedule_id._is_past_regular_occurrence(line.date)
            )
            if past_regular:
                past_regular._mark_processed()
        schedules._sync_completion(reactivate=True)
        return result

    def unlink(self):
        schedules = self.mapped("schedule_id")
        schedules._lock_for_additional_dates()
        self.invalidate_recordset()
        if any(line.processed for line in self):
            raise UserError(_("Processed additional dates cannot be deleted."))
        result = super().unlink()
        schedules._sync_completion()
        return result

    def _mark_processed(self):
        super(CashRegisterScheduleDate, self).write({"processed": True})


class CashRegisterTransaction(models.Model):
    _inherit = "cash.register.transaction"

    schedule_id = fields.Many2one(
        "cash.register.schedule",
        string="Scheduled Transaction",
        readonly=True,
        ondelete="set null",
        check_company=True,
        copy=False,
    )
    generated_by_schedule = fields.Boolean(readonly=True, copy=False)
    is_scheduled = fields.Boolean(
        string="Scheduled", compute="_compute_is_scheduled", store=True, copy=False
    )

    @api.depends("schedule_id", "generated_by_schedule")
    def _compute_is_scheduled(self):
        for transaction in self:
            transaction.is_scheduled = bool(
                transaction.generated_by_schedule or transaction.schedule_id
            )
